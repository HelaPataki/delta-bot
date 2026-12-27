"""Сверка server/smooth_paper.py с историей (28 дней). Ничего не пишет и не торгует."""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import pandas as pd
import squeeze as Q, smooth_paper as SP
Q.TQ.emit = lambda *a, **k: sys.exit("запрещено"); D = 86400; H = pd.read_csv("results/smooth_check.csv"); H["e"] = H.t // 1000 + D; U = set(Q.coins()); now = int(time.time() // D * D); lo, hi = int(H.e.min()), int(H.e.max()); K = {}
for s in sorted(U): K[s] = Q.days(s, now, 80); time.sleep(.12)
L = {(s, e): z for s, k in K.items() for e in range(lo, hi + D, D) if (q := [x for x in k or [] if x[0] < e][-45:]) and (z := SP.setup(q, e))}
W = {(a, int(b)) for a, b in zip(H.s, H.e) if a in U}; print("OK свечная часть: живой", len(L), "история", len(W), "общих", len(set(L) & W), "только живой", sorted(set(L) - W)[:8], "только история", sorted(W - set(L))[:8])
h = {(a, int(b)): (c, d) for a, b, c, d in zip(H.s, H.e, H.ls, H.r)}; bad = n = 0; St = {}
for k in sorted(set(L) & W, key=lambda q: q[1]):
    if k[1] < now - 27 * D: continue
    ls = SP.crowd_day(*k); n += 1; time.sleep(.15)
    if ls is None or (ls < 1) != (h[k][0] < 1): bad += 1; print("OK разошлись L/S", k, ls, h[k][0])
print("OK толпа: сверено", n, "разошлось", bad)
for e in range(max(lo, now - 26 * D), hi + D, D): SP.step(St, {s: z for (s, t), z in L.items() if t == e}, e)
SP.step(St, {}, now); print("OK сделок в прогоне открыто", len(St["smooth"])); [print("OK", x.strip()) for x in open(SP.LOG)]
print("OK сегодня подошли бы:", [(s, z) for s, k in K.items() if k and (z := SP.setup(k[-45:], now))]); print("OK полный день «сквиза» собирается:", callable(Q.day))
