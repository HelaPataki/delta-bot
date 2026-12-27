"""БУМАГА (без денег и без Telegram): «плавный памп», с 27.12.2026 (Анастасия, пример BTW). Вызывает squeeze.py раз в сутки — дневные свечи те же.
Рост ≥25% за 14 дней, за эти 14 дней ни одного дня с оборотом ≥×10 медианы 20 дней, закрытие в 5% от максимума 14 дней, оборот дня ≥ $1M, средний за день L/S всех счетов < 1
→ лонг по открытию дня, стоп 15%, после +50% подвижный стоп с откатом 20%, до 30 дней. По монете одна сделка сразу.
Файл smooth_paper.csv: «вход», «итог» (с фандингом, −0,2%). История (smooth_pump*.py): +5,3% (2025), +3,7% (2026) на сделку, в плюсе треть; в связке вредит слотам."""
import csv
import os
import statistics

from common import DATA, get, kyiv

LOG = os.path.join(DATA, "smooth_paper.csv")
D = 86400
GROW, K, BIG, TOP, MIN_USD, CROWD = .25, 14, 10, .95, 1e6, 1.0
STOP, ACT, CB, HOLD = .85, 1.5, .8, 30
HEAD = ["время (Киев)", "событие", "монета", "рост 14 дн %", "самый большой объём ×", "L/S за день", "вход", "итог %", "как закрылась", "дней", "фандинг %", "макс %", "мин %"]


def setup(k, end):
    """k — закрытые дневные свечи [t, o, h, l, c, оборот]; словарь или None."""
    n = len(k) - 1
    if n < 34 or k[n][0] != end - D or k[n - K][0] != end - (K + 1) * D or k[n][5] < MIN_USD:
        return None
    g = k[n][4] / k[n - K][4] - 1
    if g < GROW or k[n][4] < TOP * max(x[2] for x in k[n - K + 1:n + 1]):
        return None
    big = 0.
    for i in range(n - K + 1, n + 1):
        m = statistics.median(x[5] for x in k[i - 20:i])
        if m <= 0:
            return None
        big = max(big, k[i][5] / m)
    return {"рост": round(g * 100, 1), "x": round(big, 1)} if big < BIG else None


def crowd_day(s, end):
    """Средний L/S всех счетов за закрывшийся день (точки 5 мин); None — биржа не ответила."""
    j = get("/futures/data/globalLongShortAccountRatio", {"symbol": s, "period": "5m", "startTime": (end - D) * 1000, "endTime": end * 1000 - 1, "limit": 300})
    v = [float(x["longShortRatio"]) for x in j or []]
    return sum(v) / len(v) if len(v) > 100 else None


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def outcome(h, e):
    """h — часовые [t, o, h, l, c]; (цена выхода / вход, время, как) или None — открыта."""
    pk = 1.0
    for t, o, hi, lo, _ in h:
        tr = pk * CB if pk >= ACT else 0
        s = max(STOP, tr)
        if lo / e <= s:
            return min(s, o / e), t, "подвижный стоп" if tr > STOP else "стоп"
        pk = max(pk, hi / e)
    return None


def step(st, found, end):
    op = st.setdefault("smooth", [])
    for p in list(op):
        j = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "1h", "startTime": p["t"] * 1000, "endTime": min(end, p["t"] + HOLD * D) * 1000 - 1, "limit": 800})
        if not j:
            if end > p["t"] + (HOLD + 5) * D:
                op.remove(p)                                            # монеты больше нет
            continue
        h = [[int(z[0]) // 1000] + [float(x) for x in z[1:5]] for z in j]
        r = outcome(h, p["e"])
        if r is None:
            if end < p["t"] + HOLD * D:
                continue
            r = h[-1][4] / p["e"], h[-1][0] + 3600, "время"
        f = get("/fapi/v1/fundingRate", {"symbol": p["s"], "startTime": p["t"] * 1000 + 60000, "endTime": r[1] * 1000 + 60000, "limit": 1000})
        if f is None:
            continue
        fu, z = sum(float(x["fundingRate"]) for x in f) * 100, [x for x in h if x[0] <= r[1]]
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "итог", "монета": p["s"], "вход": p["e"], "итог %": round((r[0] - 1) * 100 - fu - .2, 2), "как закрылась": r[2],
                 "дней": round((r[1] - p["t"]) / D, 1), "фандинг %": round(-fu, 2), "макс %": round((max(x[2] for x in z) / p["e"] - 1) * 100, 1), "мин %": round((min(x[3] for x in z) / p["e"] - 1) * 100, 1)})
        op.remove(p)
    for s, z in found.items():
        if any(p["s"] == s for p in op):
            continue
        ls = crowd_day(s, end)
        if ls is None or ls >= CROWD:
            continue
        j = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "startTime": end * 1000, "limit": 1})
        if not j:
            continue
        e = float(j[0][1])
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "вход", "монета": s, "рост 14 дн %": z["рост"], "самый большой объём ×": z["x"], "L/S за день": round(ls, 3), "вход": e})
        op.append({"s": s, "t": end, "e": e})
