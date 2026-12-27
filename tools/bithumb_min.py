import datetime as dt, requests
from zoneinfo import ZoneInfo
K = ZoneInfo("Europe/Kyiv")
for to, n in (("2026-12-27T03:10:00", 25), ("2026-12-21T08:00:00", 20)):
    r = requests.get("https://api.bithumb.com/v1/candles/minutes/1", params={"market": "KRW-MAGMA", "to": to + "Z", "count": n}, timeout=20).json()
    if not isinstance(r, list): print("BM", str(r)[:200]); continue
    for x in reversed(r): print("BM", dt.datetime.fromisoformat(x["candle_date_time_utc"] + "+00:00").astimezone(K).strftime("%d.%m %H:%M"), x["opening_price"], x["high_price"], x["trade_price"], f"{x['candle_acc_trade_price']/1e6:.1f} млн вон")
r = requests.get("https://api.bithumb.com/v1/candles/minutes/60", params={"market": "KRW-MAGMA", "count": 12}, timeout=20).json()
for x in reversed(r): print("BH", x["candle_date_time_kst"], x["trade_price"], f"{x['candle_acc_trade_price']/1e6:.0f} млн вон")
