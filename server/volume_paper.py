"""БУМАГА (без денег и без Telegram): лонг «возврат после огромного объёма», идея Анастасии, с 24.12.2026. Вызывает squeeze.py раз в сутки — дневные свечи те же.
Сигнальная свеча: оборот ≥10 × медианы 20 дней, ≥$1M и рекорд за 20 дней → за 10 дней первое закрытие за её телом, именно НИЖЕ, на обороте <3 × медианы →
за следующие 8 дней дневное закрытие на верху тела или выше → лонг по открытию дня. Стоп 20%, тейк 50%, 14 дней; рядом — стоп 15% и подвижный 20/10.
Файл volume_paper.csv: строки «вход» и «итог». История (big_day_close*.py): +4,8% (2021–24, 50 сделок), +4,4% (2025–26, 136)."""
import csv
import os
import statistics

from common import DATA, get, kyiv

LOG = os.path.join(DATA, "volume_paper.csv")
D = 86400
HEAD = ["время (Киев)", "событие", "монета", "свеча с объёмом", "её объём ×", "день пробоя", "объём пробоя ×", "ждали дней", "вход", "L/S",
        "итог 20/50 %", "как закрылась", "итог 15/подвижный %", "ход 14 дн %", "макс %", "мин %"]


def setup(k, end):
    n = len(k) - 1
    if n < 22 or k[n][0] != end - D:
        return None
    best = None
    for i in range(max(20, n - 18), n - 1):
        prev = [x[5] for x in k[i - 20:i]]
        base = statistics.median(prev)
        if base <= 0 or k[i][5] < 1e6 or k[i][5] < 10 * base or k[i][5] <= max(prev) or k[n][0] - k[i][0] != (n - i) * D:
            continue
        lo, hi = min(k[i][1], k[i][4]), max(k[i][1], k[i][4])
        b = next((j for j in range(i + 1, min(i + 10, n) + 1) if k[j][4] > hi or k[j][4] < lo), None)
        if b is None or k[b][4] > hi or k[b][5] >= 3 * base or not 1 <= n - b <= 8:
            continue
        if next(j for j in range(b + 1, n + 2) if j > n or k[j][4] >= hi) != n:
            continue
        z = {"сиг": k[i][0], "x": round(k[i][5] / base, 1), "проб": k[b][0], "об": round(k[b][5] / base, 2), "ждали": n - b}
        if best is None or z["x"] > best["x"]:
            best = z
    return best


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def outcome(h, e):
    """h — часовые свечи с входа: [o, h, l, c]; (итог 20/50, как, итог 15/подвижный) в % без комиссии; None — ещё открыта."""
    a = how = b = None
    pk = 1.0
    for o, hi, lo, _ in h:
        o, hi, lo = o / e, hi / e, lo / e
        if a is None:
            if lo <= .8:
                a, how = min(.8, o), "стоп"
            elif hi >= 1.5:
                a, how = 1.5, "тейк"
        if b is None:
            if lo <= .85:
                b = min(.85, o)
            elif pk >= 1.2 and lo <= pk * .9:
                b = min(pk * .9, o)
        pk = max(pk, hi)
    return a, how, b


def step(st, found, end, crowd):
    """found — {монета: setup}; закрываем бумажные сделки, которым 14 дней, и записываем новые входы."""
    op = st.setdefault("paper", [])
    for p in list(op):
        if end < p["t"] + 14 * D:
            continue
        j = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "1h", "startTime": p["t"] * 1000, "endTime": (p["t"] + 14 * D) * 1000 - 1, "limit": 400})
        if j is None and end < p["t"] + 17 * D:
            continue                                                    # биржа не ответила — попробуем завтра
        h = [[float(x) for x in z[1:5]] for z in j or []]
        if h:
            e, last = p["e"], h[-1][3]
            a, how, b = outcome(h, e)
            pct = lambda v: round((v - 1) * 100 - .2, 2)  # noqa: E731
            write(**{"время (Киев)": kyiv(end * 1000), "событие": "итог", "монета": p["s"], "свеча с объёмом": p["сиг"], "вход": e,
                     "итог 20/50 %": pct(a or last / e), "как закрылась": how or "время", "итог 15/подвижный %": pct(b or last / e),
                     "ход 14 дн %": pct(last / e), "макс %": round((max(x[1] for x in h) / e - 1) * 100, 1), "мин %": round((min(x[2] for x in h) / e - 1) * 100, 1)})
        op.remove(p)
    for s, z in found.items():
        if any(p["s"] == s for p in op):
            continue                                                    # по монете уже есть бумажная сделка
        j = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "startTime": end * 1000, "limit": 1})
        if not j:
            continue
        e, sig = float(j[0][1]), kyiv(z["сиг"] * 1000, "%d.%m.%Y")
        write(**{"время (Киев)": kyiv(end * 1000), "событие": "вход", "монета": s, "свеча с объёмом": sig, "её объём ×": z["x"],
                 "день пробоя": kyiv(z["проб"] * 1000, "%d.%m"), "объём пробоя ×": z["об"], "ждали дней": z["ждали"], "вход": e, "L/S": crowd(s, end)})
        op.append({"s": s, "t": end, "e": e, "сиг": sig})
