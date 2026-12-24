"""Сверка server/squeeze.py с историей: те же функции, данные биржи. Ничего не торгует: очередь, Telegram и журнал отключены."""
import os, sys, tempfile, time, resource
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import csv, gzip
import squeeze as Q
Q.TQ.emit = lambda *a, **k: sys.exit("очередь в сверке запрещена"); D = 86400; T = lambda t: time.strftime("%d.%m.%y", time.gmtime(t))
print("память МБ (рабочая)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
R = [r for r in csv.DictReader(gzip.open("results/big_day/body_events.csv.gz", "rt")) if r["вход"] == "по"]
A = {}                                                              # история: свечная часть (условия 1–2)
for r in R:
    if float(r["x"]) >= 10 and float(r["край"]) == -1 and float(r["об день"]) >= 3: A.setdefault((r["s"], int(float(r["t"])) // 1000), []).append(r)
U = Q.coins(); print("монет", len(U), flush=True); now = int(time.time() // D * D); hi = max(t for _, t in A); lo = now - 28 * D; print("история до", T(hi))
S = [(k, v) for k, v in A.items() if float(v[0]["ls"]) < .5 and k[0] in U]; ok = 0
for (s, t), v in sorted(S, key=lambda q: q[0][1]):
    z = Q.setup(Q.days(s, t) or [], t); ok += z is not None
    if z is None: print("  нет:", s, T(t), [(r["x"], r["об день"], r["день"]) for r in v])
    time.sleep(.08)
print(f"СИГНАЛЫ ИСТОРИИ 2021–26: совпало {ok} из {len(S)}", flush=True)
t0 = time.time(); K = {s: Q.days(s, now, 80) for s in U}; print("все монеты, с", round(time.time() - t0), "без ответа", sum(v is None for v in K.values()), flush=True)
L = {}
for s, k in K.items():
    for e in range(lo, now + D, D):
        q = [x for x in k or [] if x[0] < e][-45:]
        if q and (z := Q.setup(q, e)): L[s, e] = z
H = {k for k in A if lo <= k[1] <= hi and k[0] in U}; J = {k for k in L if k[1] <= hi}
print(f"28 ДНЕЙ, свечная часть: живой {len(J)}, история {len(H)}, общих {len(J & H)}"); print("только живой", [(s, T(t), round(L[s, t]['x'], 1), round(L[s, t]['x дня'], 1)) for s, t in J - H]); print("только история", [(s, T(t), A[s, t][0]["x"], A[s, t][0]["об день"], A[s, t][0]["день"]) for s, t in H - J])
d0, d5, bad = [], [], []
for s, e in sorted(L, key=lambda q: q[1]):
    ls = Q.crowd(s, e); time.sleep(.1); h = float(A[s, e][0]["ls"]) if (s, e) in A else None
    if ls and h: d0.append(abs(ls / h - 1)); bad += [(s, T(e), ls, h)] if (ls < .5) != (h < .5) else []
    if ls and ls < .5: print("  СИГНАЛ живого кода:", s, T(e), "L/S", ls, "в истории", h, {a: round(b, 2) for a, b in L[s, e].items() if a != "день"})
    if ls is None: print("  нет L/S", s, T(e))
print("L/S живой против истории: средняя разница %", round(100 * sum(d0) / max(len(d0), 1), 2), "максимум", round(100 * max(d0 or [0]), 1), "разошлись по порогу", bad)
t0 = time.time(); j = Q.get("/futures/data/globalLongShortAccountRatio", {"symbol": "SOLUSDT", "period": "5m", "limit": 2}); print("последняя точка L/S отстаёт на, с", round(time.time() - int(j[-1]["timestamp"]) / 1000))
st = {"scan": now, "cand": {}, "done": []}; print("полная проверка дня:", Q.day({"last": 0}, now) if not {k for k in L if k[1] == now and (Q.crowd(*k) or 9) < .5} else "сегодня есть сигнал — не запускаю")

# бумага «возврат после огромного объёма»: совпадение с историей big_day_close
P = [r for r in csv.DictReader(gzip.open("results/big_day_close/all.csv.gz", "rt")) if r["напр"] == "1" and float(r["x"]) >= 10 and float(r["об"]) < 3 and float(r["ждали"]) <= 8 and float(r["рек20"]) > 1]
W = {(r["s"], int(r["t"]) // 1000) for r in P}; X = sorted(k for k in W if k[0] in U); good = 0
for s, t in X: v = Q.VP.setup(Q.days(s, t) or [], t); good += v is not None; time.sleep(.08); v or print("  бумага нет:", s, T(t))
print(f"БУМАГА: совпало {good} из {len(X)}"); G = {(s, e) for s, k in K.items() for e in range(lo, hi + D, D) if (q := [x for x in k or [] if x[0] < e][-45:]) and Q.VP.setup(q, e)}
H2 = {k for k in W if lo <= k[1] <= hi and k[0] in U}; print("28 дней: живой", len(G), "история", len(H2), "общих", len(G & H2), "лишние", [(s, T(t)) for s, t in G - H2]); print("сегодня:", [(s, v) for s, k in K.items() if (v := Q.VP.setup([x for x in k or [] if x[0] < now][-45:], now))])
