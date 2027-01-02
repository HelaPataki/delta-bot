"""Настоящие деньги по счёту (только чтение): доходы фьючерсов по видам и монетам."""
import sys, time, collections, datetime as dt
sys.path.insert(0, "server")
import trader as T
K = dt.timezone(dt.timedelta(hours=2)); ms = lambda *a: int(dt.datetime(*a, tzinfo=K).timestamp() * 1000); a, b = ms(2026, 12, 1), ms(2027, 1, 1); R = {}; t = a; now = int(time.time() * 1000)
while True:
    c, j, _, _ = T.L.signed("GET", "/fapi/v1/income", {"startTime": t, "endTime": now, "limit": 1000})
    if not isinstance(j, list): print("ACC ошибка", c, str(j)[:200]); break
    for x in j: R[(x["tranId"], x["incomeType"], x["symbol"], x["asset"], x["income"], x["time"])] = x
    if len(j) < 1000: break
    t = int(j[-1]["time"]); time.sleep(2)
R = sorted(R.values(), key=lambda x: int(x["time"])); f = lambda m: dt.datetime.fromtimestamp(int(m) / 1000, K).strftime("%d.%m %H:%M")
print("ACC записей", len(R), "первая", f(R[0]["time"]))
for n, w in (("декабрь", lambda x: int(x["time"]) < b), ("январь", lambda x: int(x["time"]) >= b)):
    S = collections.Counter()
    for x in R:
        if w(x): S[x["incomeType"] + " " + x["asset"]] += float(x["income"])
    print("ACC", n, {k: round(v, 4) for k, v in S.items()})
for x in R:
    if "TRANSFER" in x["incomeType"]: print("ACC перевод", f(x["time"]), x["incomeType"], x["asset"], x["income"])
D = collections.defaultdict(float)
for x in R:
    if "TRANSFER" not in x["incomeType"] and x["asset"] in ("USDT", "USDC"): D[x["symbol"], "дек" if int(x["time"]) < b else "янв"] += float(x["income"])
print("ACC по монетам", {f"{k[0]} {k[1]}": round(v, 2) for k, v in sorted(D.items(), key=lambda z: z[1])})
E1 = collections.defaultdict(float)
for x in R:
    if "TRANSFER" not in x["incomeType"] and x["asset"] in ("USDT", "USDC"): E1[f(x["time"])[:5]] += float(x["income"])
print("ACC по дням", {k: round(v, 2) for k, v in E1.items()}); S9 = collections.defaultdict(float); Q = {}
for x in R:
    if "TRANSFER" not in x["incomeType"] and ms(2026, 12, 9) <= int(x["time"]) < b: S9[x["symbol"]] += float(x["income"]); Q.setdefault(x["symbol"], [x["time"], 0])[1] = x["time"]
print("ACC с 9.12", round(sum(S9.values()), 2), {k: (round(v, 2), f(Q[k][0]), f(Q[k][1])) for k, v in S9.items()})
print("ACC счёт", T.account()); pos = T.positions()
c, j, _, _ = T.L.signed("GET", "/fapi/v2/account", {}); print("ACC кошелёк", j.get("totalWalletBalance"), "нереал", j.get("totalUnrealizedProfit"), "маржа", j.get("totalMarginBalance")); print("ACC позиции", [(p["symbol"], p["positionAmt"], p["entryPrice"], p["unrealizedProfit"]) for p in j.get("positions", []) if float(p["positionAmt"])])
