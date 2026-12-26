"""Кто начал: Upbit или Binance (1м), и были ли пробные всплески раньше (5м за 10 дней). Только чтение."""
import datetime as dt, os, time, requests
from zoneinfo import ZoneInfo
K = ZoneInfo("Europe/Kyiv"); S = os.environ["SYM"]; b = S.replace("USDT", ""); g = lambda u, **k: requests.get(u, params=k, timeout=20).json(); T = lambda t: dt.datetime.fromtimestamp(t / 1000, K).strftime("%d.%m %H:%M")
t0 = int(dt.datetime(2026, 12, 26, 1, 50, tzinfo=K).timestamp() * 1000)
F = {k[0]: k for k in g("https://fapi.binance.com/fapi/v1/klines", symbol=S, interval="1m", startTime=t0, limit=75)}; P = {k[0]: k for k in g("https://api.binance.com/api/v3/klines", symbol=S, interval="1m", startTime=t0, limit=75)}
U = {int(dt.datetime.fromisoformat(x["candle_date_time_utc"] + "+00:00").timestamp() * 1000): x for x in g("https://api.upbit.com/v1/candles/minutes/1", market=f"KRW-{b}", to=dt.datetime.fromtimestamp((t0 + 75 * 60000) / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), count=75)}
for i in range(75):
    t = t0 + i * 60000; f, p, u = F.get(t), P.get(t), U.get(t); print("1M", T(t), "фьюч", f and (f[4], round(float(f[7]) / 1e3, 1)), "спот", p and (p[4], round(float(p[7]) / 1e3, 1)), "upbit", u and (u["trade_price"], round(u["candle_acc_trade_price"] / 1e6, 1)))
a = t0 - 12 * 86400000; X = []
while a < t0 + 15 * 60000: k = g("https://fapi.binance.com/fapi/v1/klines", symbol=S, interval="5m", startTime=a, endTime=t0 + 15 * 60000, limit=1000); X += k; a = k[-1][0] + 1; time.sleep(.2)
q = sorted(float(k[7]) for k in X); print("B 5м медиана $", round(q[len(q) // 2]), "99% $", round(q[int(len(q) * .99)]))
for k in X:
    if float(k[7]) > 40000: print("B", T(k[0]), f"${float(k[7])/1e3:.0f}k д{(2*float(k[10])/float(k[7])-1)*100:+.0f}%", f"{(float(k[4])/float(k[1])-1)*100:+.2f}%")
for x in g("https://api.upbit.com/v1/candles/days", market=f"KRW-{b}", count=40)[9:]: print("U1D", x["candle_date_time_utc"][:10], x["trade_price"], f"{x['candle_acc_trade_price']/1e9:.2f}")
try:
    n = g("https://api.upbit.com/v1/market/all", isDetails="true"); print("UW", [x for x in n if x["market"] == f"KRW-{b}"])
except Exception as e: print("UW", e)
