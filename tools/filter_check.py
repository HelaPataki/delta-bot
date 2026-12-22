"""Прошли бы сделки фильтр оборота новостного шорта (только чтение): монета:дата падения (UTC)."""
import sys, calendar, time
sys.path[:0] = ["server", "."]
import news_watch as N
for a in sys.argv[1:]:
    s, d = a.split(":"); t0 = calendar.timegm(time.strptime(d, "%Y-%m-%d"))
    k = N.get("/fapi/v1/klines", {"symbol": s, "interval": "1d", "endTime": (t0 + 86400) * 1000 - 1, "limit": 8})
    ok, m, n = N.turn_ok(k, t0); p = N.get("/fapi/v1/ticker/price", {"symbol": s})
    print("FLT", s, d, "ДА" if ok else "НЕТ", f"медиана ${m/1e6:.1f}M дней {n} падение {(float(k[-1][4])/float(k[-2][4])-1)*100:.1f}% цена {p['price']} обороты", [round(float(x[7]) / 1e6, 1) for x in k])
