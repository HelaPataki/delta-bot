"""Фандинг декабря 2026 для сделок истории (в архиве его ещё нет): сумма ставок за время сделки, % цены, с API биржи. Только чтение."""
import sys, time; sys.path.insert(0, "server")
import pandas as pd; from common import get
C = int(pd.Timestamp("2026-12-01", tz="UTC").timestamp() * 1000); a = pd.read_csv("results/hold/trades.csv"); a = a[(a["выход"] >= C) & (a.v == "нов") & (a["стратегия"] != "ФРС")][["монета", "вход", "выход", "стратегия"]]
u = pd.read_csv("results/upbit_open/events.csv.gz"); u = u[(u["сигнал"] == "открытие ×100 p3 v1") & (u.t > C - 3 * 86400000)]; u = pd.DataFrame({"монета": u["монета"], "вход": u.t, "выход": u.t + 3 * 86400000, "стратегия": "ко"})
for x in pd.concat([a, u]).itertuples():
    s = x.монета if x.монета.endswith("USDT") else x.монета + "USDT"; r = get("/fapi/v1/fundingRate", {"symbol": s, "startTime": int(max(x.вход + 60000, C)), "endTime": int(x.выход + 60000), "limit": 1000})
    print("DF", x.стратегия, x.монета, int(x.вход), int(x.выход), round(sum(float(z["fundingRate"]) for z in r) * 100, 4) if r is not None else "нет", flush=True); time.sleep(.1)
