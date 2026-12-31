"""Что дал бы пропуск выплат фандинга: выход за 8 с, вход через 2 с, комиссия 0,1%, по тикам. SYM, FROM, ARGS = сторона,вход,дней"""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path.insert(0, "server")
from common import get, kyiv
s, a = os.environ["SYM"], int(os.environ["FROM"]) * 1000; sd, e, dd = os.environ["ARGS"].split(","); sd = -1 if sd == "шорт" else 1; e = float(e); end = int(a + float(dd) * 86400000)
import csv, io, zipfile, urllib.request, bisect, datetime as dt
DAY = {}
def day(d):
    if d not in DAY:
        u = f"https://data.binance.vision/data/futures/um/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip"
        try: z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(u, timeout=60).read())); rows = [x for x in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))) if x[0].isdigit()]; DAY[d] = ([int(x[5]) for x in rows], [float(x[1]) for x in rows])
        except Exception as ee: print("OK нет архива", d, ee); DAY[d] = ([], [])
    return DAY[d]
def around(T):
    dd_ = lambda x: dt.datetime.fromtimestamp(x / 1000, dt.timezone.utc).strftime("%Y-%m-%d"); t1, p1 = day(dd_(T - 8000)); i = bisect.bisect_right(t1, T - 8000) - 1; t2, p2 = day(dd_(T + 2000)); j = bisect.bisect_left(t2, T + 2000)
    return ([p1[i]] if i >= 0 else []), ([p2[j]] if j < len(t2) else [])
F = get("/fapi/v1/fundingRate", {"symbol": s, "startTime": a, "endTime": end, "limit": 1000}); R = []
for f in F:
    T, r = int(f["fundingTime"]) // 60000 * 60000, float(f["fundingRate"]) * 100; m = float(f.get("markPrice") or e); pay = -sd * r * m / e; g = None
    if pay <= -.299 * m / e:
        A, B = around(T)
        if A and B: g = sd * (A[-1] - B[0]) / e * 100 - .1 * m / e   # польза/потеря от выхода и нового входа вместо выплаты
    R.append((T, r, pay, g))
tot = sum(p for _, _, p, _ in R); print("OK выплат", len(R), "сумма, %", round(tot, 2))
for th in (.3, .5, 1., 1.5):
    k = [(p, g) for _, r, p, g in R if g is not None and abs(r) >= th - .001]; net = tot - sum(p for p, _ in k) + sum(g for _, g in k); print(f"OK порог {th}%: пропусков {len(k)}, не заплатили {sum(p for p,_ in k):+.2f}%, цена и комиссия {sum(g for _,g in k):+.2f}%, фандинг+пропуски всего {net:+.2f}%")
for T, r, p, g in R:
    if abs(r) >= .999: print("OK", kyiv(T), round(r, 2), round(p, 2), None if g is None else round(g, 2))
print("OK без цены", sum(1 for _, r, p, g in R if abs(r) >= .3 and g is None))
