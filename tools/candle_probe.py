"""Одна 15-минутка под лупой: минуты вокруг, OI/толпа 5м, похожие 15-минутки за DAYS дней, спот/Alpha, Upbit/Bithumb. Только чтение."""
import datetime as dt, os, requests, statistics as ST
from zoneinfo import ZoneInfo
K = ZoneInfo("Europe/Kyiv"); S = os.environ["SYM"]; b = S.replace("USDT", ""); F = "https://fapi.binance.com"; T0 = int(dt.datetime.strptime(os.environ["AT"], "%Y-%m-%d %H:%M").replace(tzinfo=K).timestamp() * 1000); DAYS = 21
def g(u, **k):
    try: return requests.get(u, params=k, timeout=20).json()
    except Exception as e: return {"err": repr(e)}
T = lambda t: dt.datetime.fromtimestamp(t / 1000, K).strftime("%d.%m %H:%M")
i = next((x for x in g(F + "/fapi/v1/exchangeInfo")["symbols"] if x["symbol"] == S), {}); print("I", i.get("contractType"), i.get("status"), "листинг", T(i.get("onboardDate", 0)), i.get("underlyingSubType"))
for k in g(F + "/fapi/v1/klines", symbol=S, interval="1m", startTime=T0 - 20 * 60000, limit=50): q = float(k[7]); print("1M", T(k[0]), k[1], k[2], k[3], k[4], f"${q/1e3:.0f}k д{(2*float(k[10])/q-1)*100 if q else 0:+.0f}% сделок {k[8]}")
X = []; a = T0 - DAYS * 86400000
while True:
    r = g(F + "/fapi/v1/klines", symbol=S, interval="15m", startTime=a, limit=1000)
    if not isinstance(r, list) or not r: break
    X += r; a = r[-1][0] + 1
    if len(r) < 1000: break
Q = [float(k[7]) for k in X if k[0] < T0]; med = ST.median(Q); print("15", "свечей до", len(Q), "медиана $%.0f" % med, "макс $%.0f" % max(Q))
for n, k in enumerate(X):
    q = float(k[7]); m = (float(k[4]) / float(k[1]) - 1) * 100; w = (float(k[2]) / float(k[1]) - 1) * 100
    if k[0] >= T0 - 2 * 3600000 or q >= 15 * med or abs(m) >= 4 or w >= 5:
        f = X[n + 1:n + 17]; print("15M", T(k[0]), f"{m:+.1f}% (хвост +{w:.1f}%)", f"${q/1e3:.0f}k ×{q/med:.0f} д{(2*float(k[10])/q-1)*100 if q else 0:+.0f}%", f"дальше 4ч макс {(max(float(z[2]) for z in f)/float(k[4])-1)*100:+.1f}% итог {(float(f[-1][4])/float(k[4])-1)*100:+.1f}%" if len(f) == 16 else "", "закр", k[4])
for k in g(F + "/fapi/v1/klines", symbol=S, interval="1d", limit=45): print("1D", T(k[0])[:5], k[4], f"${float(k[7])/1e6:.2f}M")
H = {}
for nm, p, f in (("все", "globalLongShortAccountRatio", "longShortRatio"), ("топ_акк", "topLongShortAccountRatio", "longShortRatio"), ("топ_поз", "topLongShortPositionRatio", "longShortRatio"), ("OI", "openInterestHist", "sumOpenInterest")):
    for per, st in (("4h", None), ("5m", T0 - 3600000)):
        r = g(F + "/futures/data/" + p, symbol=S, period=per, limit=90 if per == "4h" else 60, **({"startTime": st, "endTime": st + 5 * 3600000} if st else {}))
        for x in r if isinstance(r, list) else []: H.setdefault((per, int(x["timestamp"])), {})[nm] = round(float(x[f]), 3)
for k in sorted(H): print("M" + k[0], T(k[1]), H[k])
for x in g(F + "/fapi/v1/fundingRate", symbol=S, limit=14): print("F", T(x["fundingTime"]), f"{float(x['fundingRate'])*100:+.4f}%")
x = g("https://api.binance.com/api/v3/ticker/24hr", symbol=S); print("SPOT", x.get("quoteVolume"), x.get("msg"))
for m in ("KRW", "BTC", "USDT"): x = g("https://api.upbit.com/v1/ticker", markets=f"{m}-{b}"); print("UP", m, str(x)[:200])
print("BH", str(g(f"https://api.bithumb.com/v1/candles/minutes/60", market=f"KRW-{b}", count=5))[:600])
