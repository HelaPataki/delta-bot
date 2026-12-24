"""Исполненные ордера по монетам SYM (через запятую) за HOURS часов: кто и чем открыл (только чтение)."""
import datetime as dt, os, sys, time
from zoneinfo import ZoneInfo
sys.path.insert(0, "server")
import trader as T
K = ZoneInfo("Europe/Kyiv")
for s in os.environ["SYM"].split(","):
    a = int((time.time() - float(os.environ["HOURS"]) * 3600) * 1000); now = int(time.time() * 1000)
    while a < now:
        b = min(a + 6 * 86400000, now); c, j, _, _ = T.L.signed("GET", "/fapi/v1/allOrders", {"symbol": s, "startTime": a, "endTime": b, "limit": 1000}); a = b
        if not isinstance(j, list): print("ORD ошибка", c, str(j)[:200]); continue
        for x in j: print("ORD", s, dt.datetime.fromtimestamp(x["time"] / 1000, K).strftime("%d.%m %H:%M:%S"), dt.datetime.fromtimestamp(x["updateTime"] / 1000, K).strftime("%d.%m %H:%M:%S"), x["side"], x["origType"], x["status"], x["executedQty"], x["avgPrice"], "RO" if x["reduceOnly"] else "", x["clientOrderId"][:14])
