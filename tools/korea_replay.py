"""Сверка живого кода server/korea_pump.py с историей: те же функции, данные с биржи. Ничего не торгует: очередь и Telegram отключены."""
import os, sys, time, tempfile, statistics as S
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import pandas as pd, numpy as np, korea_pump as K
K.TQ.emit = lambda *a, **k: sys.exit("очередь в сверке запрещена"); H = 3600
v = pd.read_csv("results/upbit_more/volume.csv.gz"); v = v[v["сигнал"] == "сутки ×5, доля ≥50%"]; v["end"] = v.t // 1000
P = K.pairs(); INV = {s: m for m, s in P.items()}; print("пар", len(P), flush=True)
sg = v[(v["ход24"] >= 15) & v["монета"].isin(INV)].sort_values("end"); ok = 0; bad = []; D = {d: [] for d in (0, 1, 2, 4)}
for x in sg.itertuples():
    s, e = x.монета, int(x.end); fx = K.fx_series(e - K.WIN * H, e); r = K.check(INV[s], s, e, fx); i = len(r[0]) - 1; hit = bool(r[1]) and r[1][-1] == i and r[5][i] >= 15
    ok += hit
    if not hit: bad.append((s, time.strftime("%d.%m.%y %H", time.gmtime(e)), "последний всплеск ч назад", i - r[1][-1] if r[1] else None, f"доля {r[3][i]:.3f}/{x.доля:.3f} рост {r[5][i]:.1f}/{x.ход24:.1f} крат {r[2][i]/r[4][i]:.2f}/{x.крат:.2f} u24 {r[2][i]/1e6:.2f}"))
    f = K.klines(s, e, e + 76 * H)
    for d in D:
        if f is not None and len(f) >= 73:
            o = f[d, 1]; w = f[d:72]; D[d].append(-30.1 if (w[:, 2] >= o * 1.3).any() else (1 - f[72, 1] / o) * 100 - .1)
    time.sleep(.3)
print(f"СИГНАЛЫ ИСТОРИИ: совпало {ok} из {len(sg)}"); [print("  нет:", *b) for b in bad]
print("Опоздание входа, ч → среднее (без фандинга):", {d: (round(S.mean(z), 2), round(S.median(z), 1), len(z)) for d, z in D.items()}, flush=True)
now = int(time.time() // H * H); fx = K.fx_series(now - K.WIN * H, now); L = []
for m, s in P.items():
    r = K.check(m, s, now, fx); time.sleep(.6)
    if r is None: print("нет данных", m); continue
    for i in r[1]: L.append((s, int(r[0][i, 0]) + H, round(float(r[5][i]), 1)))
lo, hi = now - 28 * 24 * H, int(v.end.max()); A = {(s, e): c for s, e, c in L if lo <= e <= hi}; B = {(x.монета, int(x.end)): round(x.ход24, 1) for x in v.itertuples() if x.end >= lo and x.монета in INV}
nm = lambda k: k[0] + time.strftime(" %d.%m %H", time.gmtime(k[1]))  # noqa: E731
print(f"ВСЕ ВСПЛЕСКИ за 28 дней: живой код {len(A)}, история {len(B)}, общих {len(A.keys() & B.keys())}"); print("только живой:", [(nm(k), A[k]) for k in A.keys() - B.keys()]); print("только история:", [(nm(k), B[k]) for k in B.keys() - A.keys()])
print("сигналы (рост ≥15) живой:", [nm(k) for k in A if A[k] >= 15], "история:", [nm(k) for k in B if B[k] >= 15]); print("быстрый отсев сейчас:", K.prefilter(P))
