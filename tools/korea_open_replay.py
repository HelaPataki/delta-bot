"""Сверка server/korea_open.py с историей upbit_open.py и пробный день MOVE. Без Telegram и очереди, файлы — во временной папке."""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import pandas as pd, korea_pump as K, korea_open as KO
K.TQ.emit = lambda *a, **k: sys.exit("очередь запрещена"); H = 3600
v = pd.read_csv("results/upbit_open/events.csv.gz"); P = K.pairs(); INV = {s: m for m, s in P.items()}
g = v[(v["сигнал"] == "открытие ×100 p3 v1") & v["монета"].isin(INV)].sort_values("t").tail(60); neg = v[(v["сигнал"] == "открытие ×20 p3 v0.3") & v["монета"].isin(INV) & ((v.ur < 95) | (v.uv < .95e6))].sort_values("t").tail(25); ok = 0; dr = []
for nm, q in (("сигнал", g), ("не сигнал", neg)):
    ok = 0
    for x in q.itertuples():
        e = int(x.t // 1000); fx = K.fx_series(e - 33 * 86400, e); c = KO.check(K, INV[x.монета], x.монета, e, fx); hit = bool(c) and c[0] >= KO.RISE and c[1] >= KO.MIN_USD and c[2] >= KO.MULT
        ok += hit == (nm == "сигнал")
        if hit != (nm == "сигнал"): print("  расхождение", nm, x.монета, time.strftime("%d.%m.%y", time.gmtime(e)), c, "история", round(x.ход1, 1), round(x.uv), round(x.ur))
        if nm == "сигнал" and time.time() > e + 8 * 86400:
            j = K.get("/fapi/v1/klines", {"symbol": x.монета, "interval": "1h", "startTime": e * 1000, "limit": 1}); r = KO.results({"s": x.монета, "t": e, "e": float(j[0][1])}); a, b = x._asdict(), None
            h3 = v.loc[x.Index, "Ш +0ч 3д"]; h7 = v.loc[x.Index, "Ш +0ч 7д"]; dr.append((x.монета, r[3][0], h3, r[7][0], h7))
        time.sleep(.2)
    print(nm, "совпало", ok, "из", len(q), flush=True)
d = pd.DataFrame(dr, columns=["s", "a3", "h3", "a7", "h7"]); print("итоги: сделок", len(d), "3д |разница| медиана", (d.a3 - d.h3).abs().median().round(3), "макс", (d.a3 - d.h3).abs().max().round(2), "7д", (d.a7 - d.h7).abs().median().round(3), (d.a7 - d.h7).abs().max().round(2)); print(d[(d.a3 - d.h3).abs() > .5].round(2).to_string())
e = int(pd.Timestamp("2026-12-26 01:00", tz="UTC").timestamp()); st = {}; t0 = time.time(); print("день 26.12:", KO.day(K, st, e), st, f"{time.time()-t0:.0f} с"); print(open(KO.LOG).read() if os.path.exists(KO.LOG) else "нет записей")
