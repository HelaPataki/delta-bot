"""Сделка по ФРС (19.12.2026, решение Анастасии): через час после решения ФРС по ставке — 10 самых ликвидных
монет (оборот фьючерса за 30 дней, без акций); если монета за первый час ушла ≥ 2%, входим в ту же сторону.
Берём 1–2 самые сильные. Тейк +5%, выход через 72 ч, аварийный стоп 15% (на истории не нужен). Общие 4 слота.

История (results/fomc_follow): 77 сделок 2023–26, в среднем +4,2%, медиана +4,9%, в плюсе 91%, каждый год +3…+5%.
Решение ФРС — 14:00 по Нью-Йорку (обычно 21:00 по Киеву). Даты — с сайта ФРС; на 2027 год они предварительные.
"""
import os
import sys
import time
import traceback
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trade_queue as TQ  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402
from tradfi import TRADFI  # noqa: E402

import datetime as dt  # noqa: E402

NY = ZoneInfo("America/New_York")
DATES = ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-11-17"]
TOP, MOVE, TAKE, STOP, HOLD_H, NMAX = 10, 2.0, 5.0, 15.0, 72, 2
STATE = os.path.join(DATA, "fomc_state.json")
H = 3600


def decisions():
    return [int(dt.datetime.fromisoformat(f"{d} 14:00").replace(tzinfo=NY).timestamp()) for d in DATES]


def top_liquid():
    info = get("/fapi/v1/exchangeInfo")
    syms = [s["symbol"] for s in info["symbols"] if s.get("contractType") == "PERPETUAL" and s["quoteAsset"] == "USDT"
            and s.get("status") == "TRADING" and s["symbol"] not in TRADFI and s["symbol"] != "BTCDOMUSDT"]
    vol = {}
    for s in syms:
        k = get("/fapi/v1/klines", {"symbol": s, "interval": "1d", "limit": 31})
        if k and len(k) > 5:
            vol[s] = sum(float(x[7]) for x in k[:-1])
        time.sleep(0.05)
    return sorted(vol, key=vol.get, reverse=True)[:TOP]


def save(st):
    import json
    st["alive"] = int(time.time())
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"))
    os.replace(tmp, STATE)


def load():
    import json
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"done": [], "top": {}}


def step(st):
    now = time.time()
    for T in decisions():
        key = str(T)
        if key in st["done"] or now > T + 3 * H:
            continue
        if T - 45 * 60 <= now < T + H and key not in st["top"]:
            st["top"][key] = top_liquid()
            tg(f"🏦 Сегодня решение ФРС в {kyiv(T * 1000, '%H:%M')}. В {kyiv((T + H) * 1000, '%H:%M')} проверю первый час "
               f"у 10 самых ликвидных монет ({', '.join(s.replace('USDT', '') for s in st['top'][key])}): "
               f"кто ушёл ≥ 2% — вход по ходу (1–2 монеты), тейк +5%, выход через 72 ч.")
        if now < T + H + 20:
            continue
        st["done"].append(key)
        top = st["top"].get(key) or top_liquid()
        moves = []
        for s in top:
            k = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "startTime": T * 1000, "limit": 1})
            if not k or int(k[0][0]) != T * 1000:
                continue
            m = (float(k[0][4]) / float(k[0][1]) - 1) * 100
            moves.append((abs(m), m, s))
        moves.sort(reverse=True)
        pick = [(m, s) for a, m, s in moves if a >= MOVE][:NMAX]
        line = ", ".join(f"{s.replace('USDT', '')} {m:+.1f}%" for a, m, s in moves[:6])
        if not pick:
            tg(f"🏦 ФРС {kyiv(T * 1000, '%d.%m')}: за первый час никто из топ-10 не ушёл на 2% ({line}) — сделок нет.")
            continue
        for m, s in pick:
            side = "BUY" if m > 0 else "SELL"
            TQ.emit("ФРС", s, side, sl_pct=STOP, tp_pct=TAKE, close_at=T + H + HOLD_H * H, candle=T,
                    note=f"первый час {m:+.1f}%")
            tg(f"{'🟢 ЛОНГ' if side == 'BUY' else '🔴 ШОРТ'} ФРС · {s}\nЗа первый час после решения {m:+.1f}% — "
               f"входим по ходу.\nТейк +{TAKE:g}% · аварийный стоп {STOP:g}% · выход через {HOLD_H} ч "
               f"({kyiv((T + H + HOLD_H * H) * 1000)}).\n🤖 Торгующий бот входит сам.")


def main():
    st = load()
    while True:
        try:
            step(st)
            save(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(30)


if __name__ == "__main__":
    main()
