"""
Ежемесячная самопроверка стратегий (сервер). СДЕЛОК НЕ ДЕЛАЕТ.

1-го числа в 10:00 (Киев) берёт ВСЕ сигналы за прошлые 30 дней из очереди торгующего бота (delta-data/trade_queue.jsonl) —
и те, что бот открыл, и те, что пропустил из-за занятых слотов, — и прогоняет каждый по минутным свечам Binance
по тем же правилам выхода (стоп, тейк, подвижный стоп, безубыток, выход по времени, комиссия 0,1 %).
Сравнивает со своей историей 2026 года (results/combo2026_journal.csv): средний результат сделки и худший месяц.
Если стратегия за месяц хуже своего худшего месяца на истории — 🚨, это знак, что рынок поменялся.
Плюс реальные итоги торгующего бота за те же 30 дней ($ с комиссиями и фандингом).
Запуск вручную: python selfcheck.py --now
"""

import csv
import datetime as dt
import json
import os
import sys
import time
import traceback

from common import DATA, KYIV, get, kyiv, log, tg

QUEUE = os.path.join(DATA, "trade_queue.jsonl")
JOURNAL = os.path.join(DATA, "trader_trades.csv")
DONE = os.path.join(DATA, "selfcheck_month.txt")
FEE = 0.1
DAYS = 30
MIN_N = 5            # меньше сделок — вывод «мало данных», без тревоги
# история 2026 (results/combo2026_journal.csv, основная стратегия с фильтром L3): средний % цены на сделку,
# худший месяц (среди месяцев с ≥3 сделками), доля прибыльных
HIST = {"L3": (3.05, -5.10, 47), "листинг": (1.57, None, 67), "лонг": (0.99, -2.99, 39), "шорт": (1.37, -1.79, 51)}


def klines(sym, a_s, b_s):
    out, t = [], int(a_s * 1000)
    while t < b_s * 1000:
        j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1m", "startTime": t, "limit": 1500}, tries=3) or []
        if not j:
            break
        out += [(int(x[0]) / 1000, float(x[1]), float(x[2]), float(x[3]), float(x[4])) for x in j]
        t = int(j[-1][0]) + 60_000
        time.sleep(0.2)
    return out


def simulate(s):
    """% цены с комиссией, или None (уровень не задет / нет данных)."""
    sgn = 1 if s["side"] == "BUY" else -1
    t0 = s["t"]
    end_guess = max(s.get("close_at") or 0, t0 + (s.get("hold_h") or 0) * 3600, s.get("expires") or 0) or t0 + 72 * 3600
    bars = klines(s["sym"], t0, min(end_guess + 4 * 3600 + 120, time.time()))
    bars = [b for b in bars if b[0] + 60 > t0]
    if not bars:
        return None
    i = 0
    if s.get("entry") == "touch":
        lvl = s["level"]
        while i < len(bars) and bars[i][0] <= s["expires"] and not (bars[i][3] <= lvl <= bars[i][2]):
            i += 1
        if i >= len(bars) or bars[i][0] > s["expires"]:
            return None
        entry, t_in = lvl, bars[i][0]
    else:
        i = 1 if bars[0][0] < t0 else 0          # вход — открытие следующей минуты
        if i >= len(bars):
            return None
        entry, t_in = bars[i][1], bars[i][0]
    close_at = min(x for x in (s.get("close_at"), t_in + s["hold_h"] * 3600 if s.get("hold_h") else None, t_in + 30 * 86400) if x)
    sl = entry * (1 - sgn * s["sl_pct"] / 100)
    tp = entry * (1 + sgn * s["tp_pct"] / 100) if s.get("tp_pct") else None
    tr = s.get("trail")
    best = entry
    exit_px = None
    for t, o, h, l, c in bars[i:]:
        if t >= close_at:
            exit_px = o
            break
        lo, hi = (l, h) if sgn > 0 else (h, l)       # неблагоприятная / благоприятная крайность
        stop = sl
        if tr and sgn * (best / entry - 1) * 100 >= tr["activate_pct"]:
            stop = max(stop, best * (1 - tr["callback"] / 100)) if sgn > 0 else min(stop, best * (1 + tr["callback"] / 100))
        if (sgn > 0 and lo <= stop) or (sgn < 0 and lo >= stop):
            exit_px = stop
            break
        if tp and ((sgn > 0 and hi >= tp) or (sgn < 0 and hi <= tp)):
            exit_px = tp
            break
        best = max(best, h) if sgn > 0 else min(best, l)
        if s.get("be_pct") and sgn * (best / entry - 1) * 100 >= s["be_pct"]:
            sl = entry
        exit_px = c
    else:
        if bars[-1][0] < close_at and time.time() < close_at:
            return None                                 # сделка ещё не закончилась
    return sgn * (exit_px / entry - 1) * 100 - FEE


def run(now=None):
    now = now or time.time()
    a = now - DAYS * 86400
    sigs = {}
    try:
        for line in open(QUEUE):
            try:
                s = json.loads(line)
            except ValueError:
                continue
            if a <= s["t"] <= now:
                sigs[s["id"]] = s
    except OSError:
        pass
    res = {}
    for s in sigs.values():
        try:
            r = simulate(s)
        except Exception:                           # noqa: BLE001
            log("самопроверка:", s["id"], traceback.format_exc()[-300:])
            r = None
        if r is not None:
            res.setdefault(s["strat"], []).append(r)
    lines = [f"🩺 Самопроверка стратегий за 30 дней (до {kyiv(int(now * 1000), '%d.%m')})",
             "Все сигналы, включая пропущенные из-за слотов, прогнаны по минутным свечам с нашими стопами и тейками.", ""]
    alarm = []
    names = {"разблокировка": "разблокировка"}
    for k in ["L3", "листинг", "разблокировка", "лонг", "шорт"]:
        v = res.get(k, [])
        h = HIST.get(k)
        title = {"лонг": "Дельта-лонг", "шорт": "Шорт (фандинг + OI)"}.get(k, names.get(k, k).capitalize())
        if not v:
            lines.append(f"• {title}: сигналов не было")
            continue
        avg = sum(v) / len(v)
        win = sum(x > 0 for x in v) / len(v) * 100
        txt = f"• {title}: сделок {len(v)}, в среднем {avg:+.2f}% цены, в плюсе {win:.0f}%"
        if h:
            txt += f" (история 2026: {h[0]:+.2f}%, в плюсе {h[2]}%)"
        if len(v) < MIN_N:
            txt += " — мало сделок для вывода"
        elif h and h[1] is not None and avg < h[1]:
            txt += f" 🚨 хуже худшего месяца истории ({h[1]:+.2f}%)"
            alarm.append(title)
        elif h and avg >= h[0] * 0.5:
            txt += " ✅"
        lines.append(txt)
    # реальные итоги бота
    usd, n = 0.0, 0
    try:
        for r in csv.DictReader(open(JOURNAL)):
            try:
                t = dt.datetime.strptime(r["закрыта (Киев)"], "%d.%m.%Y %H:%M").replace(tzinfo=KYIV).timestamp()
            except (KeyError, ValueError):
                continue
            if a <= t <= now and r.get("режим") == "live":
                usd += float(r.get("итог $") or 0)
                n += 1
    except OSError:
        pass
    lines += ["", f"Реально у торгующего бота: сделок {n}, итог {usd:+.2f}$ (с комиссиями и фандингом)."]
    lines.append("" if not alarm else
                 f"\n🚨 Хуже истории: {', '.join(alarm)}. Один плохой месяц ещё не приговор, но напиши Claude — разберём.")
    tg("\n".join(lines).rstrip())


def main():
    if "--now" in sys.argv:
        run()
        return
    while True:
        try:
            k = dt.datetime.now(KYIV)
            mark = k.strftime("%Y-%m")
            last = open(DONE).read().strip() if os.path.exists(DONE) else ""
            if k.day == 1 and k.hour >= 10 and last != mark:
                run()
                open(DONE, "w").write(mark)
            with open(os.path.join(DATA, "selfcheck_alive.txt"), "w") as f:
                f.write(k.isoformat())
        except Exception:                           # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(600)


if __name__ == "__main__":
    main()
