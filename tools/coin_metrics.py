"""Метрики монеты сейчас: 4h-свечи, толпа, топы, тейкеры, OI, фандинг, стакан, позиция (публичные данные + позиция; только чтение)."""
import datetime as dt, os, sys, requests
from zoneinfo import ZoneInfo
sys.path.insert(0, "server")
K = ZoneInfo("Europe/Kyiv"); S = os.environ["SYM"]; B = "https://fapi.binance.com"
g = lambda p, **k: requests.get(B + p, params={"symbol": S, **k}, timeout=20).json(); T = lambda t: dt.datetime.fromtimestamp(int(t) / 1000, K).strftime("%d.%m %H:%M")
for s in (S, "BTCUSDT"):
    for iv, n in (("4h", 30), ("1d", 14)) if s == S else (("1d", 6),):
        for k in requests.get(B + "/fapi/v1/klines", params={"symbol": s, "interval": iv, "limit": n}, timeout=20).json():
            q = float(k[7]); print("K", s, iv, T(k[0]), *k[1:5], f"оборот ${q/1e6:.2f}M", f"дельта {(2*float(k[10])/q-1)*100 if q else 0:+.1f}%")
H = {}
for nm, p, f in (("все", "globalLongShortAccountRatio", "longShortRatio"), ("топ_акк", "topLongShortAccountRatio", "longShortRatio"), ("топ_поз", "topLongShortPositionRatio", "longShortRatio"), ("тейк", "takerlongshortRatio", "buySellRatio"), ("OI$", "openInterestHist", "sumOpenInterestValue"), ("OI", "openInterestHist", "sumOpenInterest")):
    for x in g("/futures/data/" + p, period="4h", limit=42): H.setdefault(x["timestamp"], {})[nm] = round(float(x[f]), 3)
for t in sorted(H): print("M", T(t), H[t])
for x in g("/fapi/v1/fundingRate", limit=20): print("F", T(x["fundingTime"]), f"{float(x['fundingRate'])*100:+.4f}%")
x = g("/fapi/v1/premiumIndex"); print("N марк", x["markPrice"], "фандинг сейчас", f"{float(x['lastFundingRate'])*100:+.4f}%", "след.", T(x["nextFundingTime"]))
x = g("/fapi/v1/ticker/24hr"); print("N цена", x["lastPrice"], "24ч", x["priceChangePercent"], "оборот", x["quoteVolume"], "хай/лоу", x["highPrice"], x["lowPrice"])
b = g("/fapi/v1/depth", limit=1000); m = (float(b["bids"][0][0]) + float(b["asks"][0][0])) / 2
for p in (1, 2, 5, 10, 20): print(f"D ±{p}% покупки ${sum(float(a)*float(q) for a, q in b['bids'] if float(a) >= m*(1-p/100)):,.0f} продажи ${sum(float(a)*float(q) for a, q in b['asks'] if float(a) <= m*(1+p/100)):,.0f}")
for side in ("bids", "asks"): print("D стены", side, [(a, round(float(a)*float(q)), f"{(float(a)/m-1)*100:+.1f}%") for a, q in sorted(b[side], key=lambda z: -float(z[0])*float(z[1]))[:6]])
