"""Итог счёта с DAYS дней назад: начисления по дням и монетам, баланс, открытые позиции (только чтение)."""
import datetime as dt, os, sys, time
from zoneinfo import ZoneInfo
sys.path.insert(0, "server")
import trader as T
K = ZoneInfo("Europe/Kyiv"); a = int(dt.datetime(2026, 12, 7, 0, 0, tzinfo=K).timestamp() * 1000); now = int(time.time() * 1000); seen = {}
while a < now:
    b = min(a + 86400000, now); c, j, _, _ = T.L.signed("GET", "/fapi/v1/income", {"startTime": a, "endTime": b, "limit": 1000})
    if not isinstance(j, list): print("SUM ошибка", c, str(j)[:200]); break
    if len(j) == 1000: print("SUM внимание: 1000 строк за день")
    for x in j: seen[(x["tranId"], x["incomeType"], x["symbol"], x["time"], x["income"])] = x
    a = b; time.sleep(.3)
S, D = {}, {}
for x in seen.values():
    v = float(x["income"]); k = x["incomeType"]; S[(k, x["asset"])] = S.get((k, x["asset"]), 0) + v; d = dt.datetime.fromtimestamp(x["time"] / 1000, K)
    if k in ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE"): D.setdefault((x["symbol"], k), [0, 0]); D[(x["symbol"], k)][0] += v
    else: print("INC", d.strftime("%d.%m %H:%M"), k, x["asset"], x["income"])
DD = {}
for x in seen.values():
    if x["incomeType"] in ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE"): d = dt.datetime.fromtimestamp(x["time"] / 1000, K).strftime("%d.%m"); DD[d] = DD.get(d, 0) + float(x["income"])
print("SUM дни", {k: round(v, 2) for k, v in sorted(DD.items())})
for k, v in sorted(S.items()): print("SUM", *k, round(v, 4))
for s in sorted({k[0] for k in D}): print("COIN", s, *[round(D.get((s, k), [0])[0], 3) for k in ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE")])
c, j, _, _ = T.L.signed("GET", "/fapi/v2/account", {})
print("SUM", {k: j.get(k) for k in ("totalWalletBalance", "totalUnrealizedProfit", "totalMarginBalance", "availableBalance")})
for p in j.get("positions", []):
    if float(p["positionAmt"]): print("POS", p["symbol"], p["positionAmt"], p["entryPrice"], p["unrealizedProfit"], p["updateTime"])
