"""Сверка server/quiet_paper.py с историей. Ничего не пишет в рабочие файлы и не торгует."""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import pandas as pd
import squeeze as Q, quiet_paper as P
Q.TQ.emit = lambda *a, **k: sys.exit("запрещено"); D = 86400; H = pd.read_csv("results/quiet_check.csv"); H["e"] = H.t // 1000 + D; U = set(Q.coins()); now = int(time.time() // D * D); lo, hi = int(H.e.min()), int(H.e.max()); K = {}
for s in sorted(U): K[s] = Q.days(s, now, 80); time.sleep(.12)
L = {(s, e): z for s, k in K.items() for e in range(lo, hi + D, D) if (q := [x for x in k or [] if x[0] < e][-45:]) and (z := P.setup(q, e))}
W = {(a, int(b)) for a, b in zip(H.s, H.e) if a in U}; print("OK свечная часть: живой", len(L), "история", len(W), "общих", len(set(L) & W), sorted(set(L) - W)[:6], sorted(W - set(L))[:6])
h = {(a, int(b)): (c, o, i) for a, b, c, o, i in zip(H.s, H.e, H.ls, H.oi14, H.imp)}; bad = n = 0; dif = []
for k in sorted(set(L) & W, key=lambda q: q[1]):
    if k[1] < now - 14 * D: continue
    ls, oi = P.SP.crowd_day(*k), P.oi_change(*k); n += 1; time.sleep(.3); a = ls is not None and oi is not None and ls < 1 and oi >= 0; b = h[k][0] < 1 and h[k][1] >= 0
    if oi is not None: dif.append(abs(oi - h[k][1] * 100))
    if a != b: bad += 1; print("OK разошлись", k, ls, oi, h[k])
print("OK решения: сверено", n, "разошлось", bad, "| OI средняя разница п.п.", round(sum(dif) / max(len(dif), 1), 2)); St = {}
for e in range(max(lo, now - 14 * D), hi + D, D): P.step(St, {s: z for (s, t), z in L.items() if t == e}, e); time.sleep(3)
P.step(St, {}, now); print("OK открыто", len(St["quiet"])); [print("OK", x.strip()) for x in open(P.LOG)]
print("OK прошлой ночью свечная часть:", [s for s, k in K.items() if k and P.setup(k[-45:], now)], "| сквиз на новых свечах считает:", sum(Q.setup(k[-45:], now) is not None for k in K.values() if k))
