"""БУМАГА (без денег и без Telegram): шорт после «корейского открытия», с 26.12.2026 (Анастасия). Вызывает korea_pump.py раз в сутки, в 03:00 по Киеву (01:00 UTC).
Час 00:00–01:00 UTC (новый день Upbit): оборот часа на Upbit ≥ 100 × медианы часа за 30 дней и ≥ $1M, фьючерс Binance за этот час ≥ +3%, рынку Upbit больше 31 дня →
шорт по открытию 01:00 UTC, стоп 30%, 3 дня (рядом — 7 дней). Пауза 72 ч на монету. Файл korea_open_paper.csv: строки «вход» и «итог» (через 7 дней, с фандингом и −0,1%).
История (upbit_open.py, 2023–26): +2,4 ± 0,5% за 3 дня, в плюсе 69%, стопов 8%; в связке вредит слотам, поэтому только бумага."""
import csv
import os

import numpy as np

from common import DATA, get, kyiv

LOG = os.path.join(DATA, "korea_open_paper.csv")
H, D = 3600, 86400
MULT, MIN_USD, RISE = 100, 1e6, 3.0
HEAD = ["время (Киев)", "событие", "монета", "рост за час %", "Upbit за час $", "× медианы", "вход", "итог 3 дня %", "итог 7 дней %", "стоп", "фандинг 3 дня %", "макс против %"]


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def check(KP, m, s, end, fx):
    """(рост %, оборот часа $, кратность) для часа, закрывшегося в end; None — нет данных или рынок моложе 31 дня."""
    k = KP.klines(s, end - 2 * H, end)
    if k is None or not len(k) or int(k[-1, 0]) != end - H:
        return None
    rise = (k[-1, 3] / k[-1, 1] - 1) * 100
    if rise < RISE:
        return rise, 0, 0
    uv, first = KP.upbit_hours(m, end - 33 * D, end)
    if uv is None or (first is not None and first > end - H - 31 * D):
        return None
    f, last = {}, np.nan
    for t in range(end - 33 * D, end, H):
        last = fx.get(t, last)
        f[t] = last
    u = [uv.get(t, (0, 0))[1] / f[t] for t in range(end - 721 * H, end, H)]
    med = float(np.median(u[:-1]))
    return rise, u[-1], u[-1] / max(med, 100)


def results(p):
    """Итог бумажной сделки по часовым свечам и фандингу; None — биржа не ответила."""
    j = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "1h", "startTime": p["t"] * 1000, "endTime": (p["t"] + 7 * D + H) * 1000 - 1, "limit": 200})
    r = get("/fapi/v1/fundingRate", {"symbol": p["s"], "startTime": p["t"] * 1000 + 60000, "endTime": (p["t"] + 7 * D) * 1000 + 60000, "limit": 1000})
    if j is None or r is None:
        return None
    fr = [(x["fundingTime"] / 1000, float(x["fundingRate"]) * 100) for x in r]
    out, e = {}, p["e"]
    for d in (3, 7):
        z = [x for x in j if x[0] / 1000 < p["t"] + d * D]
        if not z:
            return {}
        nxt = next((float(x[1]) for x in j if x[0] / 1000 >= p["t"] + d * D), float(z[-1][4]))
        px, t1, stop = nxt, p["t"] + d * D, ""
        for x in z:
            if float(x[2]) >= e * 1.3:
                px, t1, stop = max(e * 1.3, float(x[1])), x[0] / 1000 + H, "стоп"
                break
        fund = sum(v for t, v in fr if t <= t1 + 60)
        out[d] = (round((1 - px / e) * 100 + fund - .1, 2), stop, round(fund, 2))
    out["макс"] = round((max(float(x[2]) for x in j if x[0] / 1000 < p["t"] + 3 * D) / e - 1) * 100, 1)
    return out


def day(KP, st, end):
    """Раз в сутки на границе 01:00 UTC. False — данных не было, повторить."""
    op = st.setdefault("open_paper", [])
    for p in list(op):
        if end < p["t"] + 7 * D:
            continue
        r = results(p)
        if r is None and end < p["t"] + 10 * D:
            continue
        if r:
            write(**{"время (Киев)": kyiv(end * 1000), "событие": "итог", "монета": p["s"], "вход": p["e"], "итог 3 дня %": r[3][0], "итог 7 дней %": r[7][0],
                     "стоп": r[3][1] or (r[7][1] and "стоп после 3-го дня"), "фандинг 3 дня %": r[3][2], "макс против %": r["макс"]})
        op.remove(p)
    pr = {m: s for m, s in KP.pairs().items() if s not in ("BTCUSDT", "ETHUSDT")}
    ms, tk = sorted(pr) + ["KRW-BTC"], {}
    for i in range(0, len(ms), 100):
        x = KP.up("/ticker", markets=",".join(ms[i:i + 100]))
        if x is None:
            return False
        tk.update({z["market"]: z for z in x})
    b = get("/fapi/v1/ticker/price", {"symbol": "BTCUSDT"})
    if not b or "KRW-BTC" not in tk:
        return False
    fx1 = tk["KRW-BTC"]["trade_price"] / float(b["price"])
    cand = [m for m in pr if m in tk and tk[m]["acc_trade_price"] / fx1 >= .9 * MIN_USD]      # оборот с 00:00 UTC — быстрый отсев
    if not cand:
        return True
    fx = KP.fx_series(end - 33 * D, end)
    if not fx:
        return False
    for m in cand:
        s = pr[m]
        if any(p["s"] == s and end < p["t"] + 72 * H for p in op):
            continue
        c = check(KP, m, s, end, fx)
        if c is None or c[0] < RISE or c[1] < MIN_USD or c[2] < MULT:
            continue
        j = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "startTime": end * 1000, "limit": 1})
        if not j:
            continue
        e = float(j[0][1])
        op.append({"s": s, "t": end, "e": e})
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "вход", "монета": s, "рост за час %": round(c[0], 1), "Upbit за час $": round(c[1]), "× медианы": round(c[2]), "вход": e})
    return True
