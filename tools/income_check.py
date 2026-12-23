"""Начисления по монете за N часов: фандинг, комиссия, результат (только чтение). SYM, HOURS."""
import datetime as dt, os, sys, time
from zoneinfo import ZoneInfo
sys.path.insert(0, "server")
import trader as T
s = os.environ.get("SYM", "DIAUSDT"); a = int((time.time() - float(os.environ.get("HOURS") or 6) * 3600) * 1000)
c, j, _, _ = T.L.signed("GET", "/fapi/v1/income", {"symbol": s, "startTime": a, "limit": 1000})
S = {}
for x in j if isinstance(j, list) else []:
    print("INC", dt.datetime.fromtimestamp(x["time"] / 1000, ZoneInfo("Europe/Kyiv")).strftime("%d.%m %H:%M:%S"), x["incomeType"], x["income"]); S[x["incomeType"]] = S.get(x["incomeType"], 0) + float(x["income"])
print("SUM", c, {k: round(v, 4) for k, v in S.items()}); print("POS", T.positions().get(s))
c, j, _, _ = T.L.signed("GET", "/fapi/v1/openAlgoOrders", {"symbol": s})
for x in (j if isinstance(j, list) else (j or {}).get("orders", [])): print("ORD", x.get("orderType") or x.get("type"), x.get("side"), x.get("triggerPrice"), x.get("algoStatus"))
