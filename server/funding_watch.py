"""
Наблюдатель за выплатами фандинга (сервер в Токио, ТИХИЙ режим — без сделок).

Перед каждой выплатой (за ~90 с) берёт с Binance все монеты, ставку, интервал выплат и оборот за сутки.
Кандидаты: интервал 4 или 8 ч, оборот ≥ $20M, и
  ШОРТ — фандинг ≤ −1% в пересчёте на 8 ч (платят шорты), ЛОНГ — ≥ +0,3% (платят лонги).
Через ~5,5 мин после выплаты скачивает ВСЕ сделки (aggTrades) этих монет от T−60 с до T+305 с и считает:
  итог входа через 0 / 0,1 / 0,25 / 0,5 / 1 / 2 / 3 / 5 с, выход через 5 мин, комиссия 0,1%, стоп 3%;
  сколько $ прошло в первые 5 с. Пишет в delta-data/funding_watch.csv.
Сообщение в Telegram — по каждой ДНЕВНОЙ выплате (07:00–23:00 Киев) с кандидатами; ночные — одним итогом в 09:00.
Раз в сутки в 09:00 Киев — «сервер жив» + точность часов. Ничего не торгует.
"""

import csv
import datetime as dt
import os
import time
import traceback

from common import DATA, KYIV, get, kyiv, log, server_time, tg

FEE, STOP = 0.1, 3.0
DELAYS = (0, 0.1, 0.25, 0.5, 1, 2, 3, 5)
EXIT_S = 300
TH_SHORT, TH_LONG, MIN_TURN = -1.0, 0.3, 20e6
OUT = os.path.join(DATA, "funding_watch.csv")
COLS = (["время выплаты (Киев)", "t", "монета", "сторона", "фандинг за выплату %", "фандинг на 8ч %", "интервал ч",
         "оборот 24ч $", "цена до", "выход 5м", "$ первые 5с", "сделок в окне"]
        + [f"+{d}с" for d in DELAYS] + [f"+{d}с стоп" for d in DELAYS])


def snapshot():
    """Монеты-кандидаты к ближайшей выплате: {T: [dict]}."""
    pi = get("/fapi/v1/premiumIndex") or []
    info = {x["symbol"]: int(x.get("fundingIntervalHours") or 8) for x in (get("/fapi/v1/fundingInfo") or [])}
    tick = {x["symbol"]: float(x.get("quoteVolume") or 0) for x in (get("/fapi/v1/ticker/24hr") or [])}
    out = {}
    for x in pi:
        s = x["symbol"]
        if not s.endswith("USDT"):
            continue
        try:
            rate = float(x["lastFundingRate"]) * 100
            T = int(x["nextFundingTime"])
        except (KeyError, ValueError, TypeError):
            continue
        h = info.get(s, 8)
        r8 = rate * 8 / h
        side = "шорт" if r8 <= TH_SHORT else "лонг" if r8 >= TH_LONG else None
        if side and h in (4, 8) and tick.get(s, 0) >= MIN_TURN and T > 0:
            out.setdefault(T, []).append({"монета": s, "сторона": side, "rate": rate, "r8": r8, "h": h,
                                          "turn": tick.get(s, 0)})
    return out


def trades(sym, a, b):
    """Все aggTrades в [a, b) мс: [(t, цена, $)]."""
    res, start = [], a
    for _ in range(60):
        j = get("/fapi/v1/aggTrades", {"symbol": sym, "startTime": start, "endTime": b, "limit": 1000})
        if not j:
            break
        res += [(int(x["T"]), float(x["p"]), float(x["p"]) * float(x["q"])) for x in j]
        if len(j) < 1000:
            break
        start = int(j[-1]["T"]) + 1
        if start >= b:
            break
    return res


def analyse(T, c):
    tr = trades(c["монета"], T - 60_000, T + (EXIT_S + 5) * 1000)
    pre = [p for t, p, _ in tr if t < T]
    post = [(t, p) for t, p, _ in tr if T <= t < T + EXIT_S * 1000]
    if not pre or not post:
        return None
    side = -1 if c["сторона"] == "шорт" else 1
    ex = post[-1][1]
    row = {"время выплаты (Киев)": kyiv(T), "t": T, "монета": c["монета"], "сторона": c["сторона"],
           "фандинг за выплату %": round(c["rate"], 4), "фандинг на 8ч %": round(c["r8"], 3), "интервал ч": c["h"],
           "оборот 24ч $": round(c["turn"]), "цена до": pre[-1], "выход 5м": ex,
           "$ первые 5с": round(sum(v for t, _, v in tr if T <= t < T + 5000)), "сделок в окне": len(tr)}
    for d in DELAYS:
        j = next((k for k, (t, _) in enumerate(post) if t >= T + d * 1000), None)
        if j is None:
            row[f"+{d}с"] = row[f"+{d}с стоп"] = ""
            continue
        e = post[j][1]
        r = side * (ex / e - 1) * 100 - FEE
        seg = [p for _, p in post[j:]]
        hit = (max(seg) >= e * (1 + STOP / 100)) if side < 0 else (min(seg) <= e * (1 - STOP / 100))
        row[f"+{d}с"] = round(r, 3)
        row[f"+{d}с стоп"] = round(-STOP - FEE if hit else r, 3)
    return row


def save(rows):
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def line(r):
    def f(k):
        v = r.get(k)
        return f"{v:+.2f}%" if isinstance(v, (int, float)) else "—"
    return (f"{'🔴 ШОРТ' if r['сторона'] == 'шорт' else '🟢 ЛОНГ'} {r['монета']} "
            f"(ф. {r['фандинг на 8ч %']:+.2f}%/8ч): 0с {f('+0с стоп')} · 0,25с {f('+0.25с стоп')} · 1с {f('+1с стоп')}")


def report(T, rows, n_cand, night):
    h = dt.datetime.fromtimestamp(T / 1000, KYIV).hour
    if rows and not (7 <= h < 23):            # ночью не будим — итог ночи придёт в 09:00
        night += [dict(r, выплата=kyiv(T, "%H:%M")) for r in rows]
        return
    if not rows:
        return
    lines = [f"👁 НАБЛЮДЕНИЕ (без сделок) · выплата {kyiv(T, '%H:%M')}", f"Монет-кандидатов: {n_cand}"]
    best = sorted(rows, key=lambda r: -abs(r["фандинг на 8ч %"]))[:6]
    for r in best:
        lines.append(line(r))
    lines.append("Итог сделки на 5 мин, % цены, с комиссией и стопом 3%.")
    tg("\n".join(lines))


def daily(stats, night):
    """Итог в 09:00: берём из файла (переживает перезапуски сервера), а не из памяти."""
    st, off, rtt = server_time()
    now = int(time.time() * 1000)
    rows = []
    try:
        with open(OUT) as f:
            for r in csv.DictReader(f):
                try:
                    t = int(r["t"])
                except (KeyError, ValueError):
                    continue
                if now - 24 * 3_600_000 <= t <= now:
                    for k in list(r):
                        if k.startswith("+") or k.startswith("фандинг"):
                            try:
                                r[k] = float(r[k])
                            except (TypeError, ValueError):
                                pass
                    r["_t"] = t
                    rows.append(r)
    except OSError:
        pass
    pays = len({r["_t"] for r in rows})
    txt = (f"🟢 Сервер жив ({kyiv(now)}).\n"
           f"За сутки: выплат с кандидатами {pays}, монет записано {len(rows)}.\n"
           f"Часы сервера: отклонение от Binance {off} мс, отклик Binance {rtt} мс.")
    nt = [r for r in rows if not (7 <= dt.datetime.fromtimestamp(r["_t"] / 1000, KYIV).hour < 23)]
    if nt:
        txt += f"\n\n🌙 Ночные выплаты (23:00–07:00), {len(nt)} монет:"
        for r in sorted(nt, key=lambda r: -abs(r["фандинг на 8ч %"]))[:12]:
            txt += f"\n{kyiv(r['_t'], '%H:%M')} " + line(r)
        v = [r.get("+0.25с стоп") for r in nt if isinstance(r.get("+0.25с стоп"), float)]
        if v:
            txt += f"\nВ среднем при входе через 0,25 с: {sum(v) / len(v):+.2f}% (в плюсе {sum(x > 0 for x in v)} из {len(v)})."
    night.clear()
    tg(txt)
    stats.update(pay=0, rows=0)


def main():
    st, off, rtt = server_time()
    tg(f"🚀 Сервер delta-bot запущен (Токио). Режим: наблюдение за фандингом, без сделок.\n"
       f"Отклик Binance: {rtt} мс, отклонение часов: {off} мс.")
    planned, done = {}, set()
    stats = {"pay": 0, "rows": 0}
    last_day = None
    last_err = 0
    night = []
    while True:
        try:
            now_ms = int(time.time() * 1000)
            with open(os.path.join(DATA, "heartbeat.txt"), "w") as hb:      # для GitHub: «сервер жив»
                hb.write(str(int(time.time())))
            # 1) за 90 с до ближайшей выплаты — снимок кандидатов
            # выплаты бывают каждый час (у монет с часовым интервалом) — смотрим ближайший час
            T_next = ((now_ms // 3_600_000) + 1) * 3_600_000
            if T_next - now_ms <= 90_000 and T_next not in planned:
                snap = snapshot()
                planned[T_next] = snap.get(T_next, [])
                log("снимок", kyiv(T_next), "кандидатов:", len(planned[T_next]))
            # 2) через 5,5 мин после выплаты — анализ
            for T in list(planned):
                if T in done or now_ms < T + (EXIT_S + 30) * 1000:
                    continue
                cands = planned[T]
                rows = [r for r in (analyse(T, c) for c in cands) if r]
                if rows:
                    save(rows)
                    stats["pay"] += 1
                    stats["rows"] += len(rows)
                report(T, rows, len(cands), night)
                done.add(T)
                log("выплата", kyiv(T), "записано", len(rows))
            for T in list(planned):
                if T < now_ms - 6 * 3_600_000:
                    planned.pop(T, None)
                    done.discard(T)
            # 3) раз в сутки в 09:00 Киев
            k = dt.datetime.now(KYIV)
            if k.hour == 9 and last_day != k.date():
                last_day = k.date()
                daily(stats, night)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            if time.time() - last_err > 3600:
                last_err = time.time()
                tg("⚠️ Ошибка в наблюдателе фандинга (сервер продолжает работать):\n" + traceback.format_exc()[-600:])
        time.sleep(15)


if __name__ == "__main__":
    main()
