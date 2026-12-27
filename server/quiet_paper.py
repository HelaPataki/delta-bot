"""БУМАГА (без денег и без Telegram): «тихий набор у дна», с 27.12.2026 (Анастасия: вход ДО пампа, примеры BR 07.09, BTW 17.11). Вызывает squeeze.py раз в сутки.
Закрытие ≤ +20% от минимума 14 дней; рыночные покупки минус продажи за 14 дней ≥ 0; OI (в монетах) за 14 дней не упал; средний за день L/S всех счетов < 1; оборот дня ≥ $1M
→ лонг по открытию дня, стоп 15%, после +50% подвижный стоп с откатом 20%, до 30 дней. По монете одна сделка сразу.
Файл quiet_paper.csv: «вход» (с пометкой, был ли рывок ≥25% за 30 дней) и «итог» (с фандингом, −0,2%). История (early*.py): 2025 +6,2%, 2026 +5,3%; с рывком +12 / +10%; 2024 −5%."""
import csv
import os

import smooth_paper as SP
from common import DATA, get, kyiv

LOG = os.path.join(DATA, "quiet_paper.csv")
D = 86400
K, UP, MIN_USD, CROWD, IMP, HOLD = 14, 1.2, 1e6, 1.0, .25, SP.HOLD
HEAD = ["время (Киев)", "событие", "монета", "от дна 14 дн %", "покупки 14 дн % оборота", "OI 14 дн %", "L/S за день", "рывок за 30 дн %", "был рывок ≥25%", "дней с рывка", "покупки 7 дн %", "OI 7 дн %", "вход", "итог %", "как закрылась", "дней", "фандинг %",
        "макс %", "мин %"]


def setup(k, end):
    """k — закрытые дневные свечи [t, o, h, l, c, оборот, доля покупок]; словарь или None."""
    n = len(k) - 1
    if n < 31 or k[n][0] != end - D or k[n - K][0] != end - (K + 1) * D or k[n][5] < MIN_USD or len(k[n]) < 7:
        return None
    w = k[n - K + 1:]
    up, q = k[n][4] / min(x[3] for x in w), sum(x[5] for x in w)
    buy = sum((2 * x[6] - 1) * x[5] for x in w) / q * 100
    if up > UP or buy < 0:
        return None
    v = k[-7:]
    buy7 = sum((2 * x[6] - 1) * x[5] for x in v) / max(sum(x[5] for x in v), 1) * 100
    ago = next((i for i, x in enumerate(reversed(k[-30:])) if x[2] / x[1] - 1 >= IMP), "")
    return {"п7": round(buy7, 2), "дней": ago, "дно": round((up - 1) * 100, 1), "покупки": round(buy, 2), "рывок": round((max(x[2] / x[1] for x in k[-30:]) - 1) * 100, 1)}


def oi_change(s, end, days=K):
    """OI в монетах: последняя точка закрывшегося дня против последней точки 14 дней назад, %; None — нет данных."""
    v = []
    for e in (end, end - days * D):
        j = get("/futures/data/openInterestHist", {"symbol": s, "period": "5m", "startTime": (e - 1800) * 1000, "endTime": e * 1000 - 1, "limit": 10})
        if not j:
            return None
        v.append(float(max(j, key=lambda x: x["timestamp"])["sumOpenInterest"]))
    return (v[0] / v[1] - 1) * 100 if v[1] else None


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def step(st, found, end):
    op = st.setdefault("quiet", [])
    for p in list(op):
        j = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "1h", "startTime": p["t"] * 1000, "endTime": min(end, p["t"] + HOLD * D) * 1000 - 1, "limit": 800})
        if not j:
            if end > p["t"] + (HOLD + 5) * D:
                op.remove(p)
            continue
        h = [[int(z[0]) // 1000] + [float(x) for x in z[1:5]] for z in j]
        r = SP.outcome(h, p["e"])
        if r is None:
            if end < p["t"] + HOLD * D:
                continue
            r = h[-1][4] / p["e"], h[-1][0] + 3600, "время"
        f = get("/fapi/v1/fundingRate", {"symbol": p["s"], "startTime": p["t"] * 1000 + 60000, "endTime": r[1] * 1000 + 60000, "limit": 1000})
        if f is None:
            continue
        fu, z = sum(float(x["fundingRate"]) for x in f) * 100, [x for x in h if x[0] <= r[1]]
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "итог", "монета": p["s"], "был рывок ≥25%": p["b"], "вход": p["e"], "итог %": round((r[0] - 1) * 100 - fu - .2, 2), "как закрылась": r[2],
                 "дней": round((r[1] - p["t"]) / D, 1), "фандинг %": round(-fu, 2), "макс %": round((max(x[2] for x in z) / p["e"] - 1) * 100, 1), "мин %": round((min(x[3] for x in z) / p["e"] - 1) * 100, 1)})
        op.remove(p)
    for s, z in found.items():
        if any(p["s"] == s for p in op):
            continue
        ls = SP.crowd_day(s, end)
        if ls is None or ls >= CROWD:
            continue
        oi = oi_change(s, end)
        if oi is None or oi < 0:
            continue
        j = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "startTime": end * 1000, "limit": 1})
        if not j:
            continue
        o7 = oi_change(s, end, 7)                                       # для разбора в феврале, на вход не влияет
        e, b = float(j[0][1]), "да" if z["рывок"] >= IMP * 100 else "нет"
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "вход", "монета": s, "от дна 14 дн %": z["дно"], "покупки 14 дн % оборота": z["покупки"], "OI 14 дн %": round(oi, 1), "L/S за день": round(ls, 3),
                 "рывок за 30 дн %": z["рывок"], "был рывок ≥25%": b, "дней с рывка": z["дней"], "покупки 7 дн %": z["п7"], "OI 7 дн %": "" if o7 is None else round(o7, 1), "вход": e})
        op.append({"s": s, "t": end, "e": e, "b": b})
