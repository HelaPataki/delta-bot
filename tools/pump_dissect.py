"""Разбор пампа одной монеты: день/4h/5м, OI, толпа, топы, тейкеры, спот, Upbit, фандинг (только чтение, публичные данные)."""
import datetime as dt, os, requests
from zoneinfo import ZoneInfo
K = ZoneInfo("Europe/Kyiv"); S = os.environ["SYM"]; F = "https://fapi.binance.com"; SP = "https://api.binance.com"
g = lambda u, **k: requests.get(u, params=k, timeout=20).json(); T = lambda t: dt.datetime.fromtimestamp(int(t) / 1000, K).strftime("%d.%m %H:%M"); now = int(dt.datetime.now().timestamp() * 1000)
D = g(F + "/fapi/v1/klines", symbol=S, interval="1d", limit=200); c = [float(k[4]) for k in D]; v = [float(k[7]) for k in D]
for n in (20, 50, 100, 200): print("T MA", n, round(sum(c[-n-1:-1]) / len(c[-n-1:-1]), 6), "VWMA", round(sum(a * b for a, b in zip(c[-n-1:-1], v[-n-1:-1])) / sum(v[-n-1:-1]), 6))
for k in D[-75::3]: print("1D", T(k[0])[:5], "закр", k[4], "лоу", k[3], "хай", k[2], f"${float(k[7])/1e6:.2f}M")
lo = min(D, key=lambda k: float(k[3])); print("T мин за 200 дней", T(lo[0]), lo[3], "медиана оборота 20д $%.2fM" % (sorted(v[-21:-1])[10] / 1e6))
P = int(os.environ.get("T0") or 0) or now - 24 * 3600000
def series(u, lim=500, **k):
    r = g(u, symbol=S, limit=lim, **k); return r if isinstance(r, list) else []
H = {}
for nm, p, f in (("все", "globalLongShortAccountRatio", "longShortRatio"), ("топ_акк", "topLongShortAccountRatio", "longShortRatio"), ("топ_поз", "topLongShortPositionRatio", "longShortRatio"), ("тейк", "takerlongshortRatio", "buySellRatio"), ("OI", "openInterestHist", "sumOpenInterest")):
    for x in series(F + "/futures/data/" + p, period="1d", limit=30) if False else g(F + "/futures/data/" + p, symbol=S, period="1d", limit=30): H.setdefault(x["timestamp"], {})[nm] = round(float(x[f]), 3)
for t in sorted(H): print("M1D", T(t)[:5], H[t])
H = {}
for nm, p, f in (("все", "globalLongShortAccountRatio", "longShortRatio"), ("топ_акк", "topLongShortAccountRatio", "longShortRatio"), ("топ_поз", "topLongShortPositionRatio", "longShortRatio"), ("тейк", "takerlongshortRatio", "buySellRatio"), ("OI", "openInterestHist", "sumOpenInterest")):
    r = []
    for a in range(2):
        q = g(F + "/futures/data/" + p, symbol=S, period="5m", limit=500, startTime=P - 8 * 3600000 + a * 41 * 3600000, endTime=min(now, P - 8 * 3600000 + (a + 1) * 41 * 3600000)); r += q if isinstance(q, list) else []
    for x in r: H.setdefault(int(x["timestamp"]), {})[nm] = round(float(x[f]), 3)
k5 = {}
for a in range(3): 
    for k in g(F + "/fapi/v1/klines", symbol=S, interval="5m", limit=1000, startTime=P - 8 * 3600000 + a * 80 * 3600000) if P - 8 * 3600000 + a * 80 * 3600000 < now else []: k5[k[0]] = k
s5 = {}
try:
    for k in g(SP + "/api/v3/klines", symbol=S, interval="5m", limit=1000, startTime=P - 8 * 3600000): s5[k[0]] = k
except Exception as e: print("спот", e)
for t in sorted(k5):
    k = k5[t]; q = float(k[7]); s = s5.get(t); sq = float(s[7]) if s else 0
    print("5M", T(t), k[1], k[2], k[3], k[4], f"фьюч ${q/1e3:.1f}k д{(2*float(k[10])/q-1)*100 if q else 0:+.0f}% сделок {k[8]}", f"спот ${sq/1e3:.1f}k д{(2*float(s[10])/sq-1)*100 if sq else 0:+.0f}%", H.get(t, {}))
for x in g(F + "/fapi/v1/fundingRate", symbol=S, limit=100): print("F", T(x["fundingTime"]), f"{float(x['fundingRate'])*100:+.4f}%")
try:
    b = S.replace("USDT", ""); u = g("https://api.upbit.com/v1/candles/days", market=f"KRW-{b}", count=10); [print("U1D", x["candle_date_time_utc"], x["trade_price"], f"{x['candle_acc_trade_price']/1e9:.2f} млрд KRW") for x in u]
    u = g("https://api.upbit.com/v1/candles/minutes/60", market=f"KRW-{b}", count=30); [print("U1H", x["candle_date_time_kst"], x["trade_price"], f"{x['candle_acc_trade_price']/1e6:.0f} млн KRW") for x in u]
except Exception as e: print("U", repr(e), str(u)[:150])
