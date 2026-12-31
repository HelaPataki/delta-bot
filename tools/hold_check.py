"""Чем кончилась бы сделка, если просто держать: цена, стоп, фандинг. Входы: SYM, FROM (epoch сек), ARGS = сторона,вход,стоп%,дней"""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path.insert(0, "server")
from common import get, kyiv
s, a = os.environ["SYM"], int(os.environ["FROM"]) * 1000; sd, e, st, dd = os.environ["ARGS"].split(","); sd = -1 if sd == "шорт" else 1; e = float(e); st = float(st); end = a + float(dd) * 86400000; K = []; t = a
while t < end:
    k = get("/fapi/v1/klines", {"symbol": s, "interval": "5m", "startTime": int(t), "endTime": int(end), "limit": 1000})
    if not k: break
    K += k; t = int(k[-1][0]) + 300000; time.sleep(1.5)
    if len(k) < 1000: break
F = [f for f in get("/fapi/v1/fundingRate", {"symbol": s, "startTime": a, "endTime": int(end), "limit": 1000})]
sl = e * (1 - sd * st / 100); hit = next((x for x in K if (float(x[3]) <= sl if sd > 0 else float(x[2]) >= sl)), None); last = K[-1]; tE = int(hit[0]) if hit else int(last[0]); pE = sl if hit else float(last[4])
fu = lambda q: -sd * sum(float(f["fundingRate"]) * float(f.get("markPrice") or e) / e for f in F if int(f["fundingTime"]) <= q) * 100
print("OK стоп", sl, "задет", kyiv(int(hit[0])) if hit else "нет", "| конец", kyiv(tE), pE, f"цена {sd*(pE/e-1)*100:+.2f}% фандинг {fu(tE):+.2f}% ({len(F)} выплат)"); print("OK макс", max((float(x[2]), kyiv(int(x[0]))) for x in K), "мин", min((float(x[3]), kyiv(int(x[0]))) for x in K))
D = {}
for x in K: D.setdefault(kyiv(int(x[0]))[:5], []).append(x)
for d, z in D.items(): q = int(z[-1][0]); print("OK", d, "закр", z[-1][4], f"итог с фандингом {sd*(float(z[-1][4])/e-1)*100+fu(q):+.1f}% фандинг {fu(q):+.1f}%")
