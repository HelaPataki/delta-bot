import io, contextlib
s_ = open("big_day_order_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('res("бот сейчас')])
B_ = pd.read_csv("results/big_day_close/all.csv.gz"); B_["y"] = pd.to_datetime(B_.t, unit="ms").dt.year
g = B_[(B_["напр"] > 0) & (B_["ждали"] <= 8) & (B_["рек20"] > 1)]; A1 = g[(g.x >= 10) & (g["об"] < 3)]; ov = set(zip(S1.s, (S1.t // 86400000).astype(int))); print("−совпадений со сквизом ±7 дней", sum(any((s, int(t // 86400000) + k) in ov for k in range(-7, 8)) for s, t in zip(A1.s, A1.t)), "из", len(A1), flush=True)
def add3(x, y, z, k, mx, ex, pr=5.65, cap=0):
    K["ор"] = k; MAXS["ор"] = mx; PR["ор"] = pr; q = z[z.y == y].dropna(subset=[ex]); r = q[ex] + .1
    if cap: r = r.where(r.rank(ascending=False) > cap, np.minimum(r, 20))
    return pd.concat([x, pd.DataFrame({"стратегия": "ор", "монета": q.s, "вход": q.t.astype("int64"), "выход": (q.t + q["дн " + ex] * 86400000).astype("int64"), "r": r})]).reset_index(drop=True)
RSV = 0; res("бот сейчас (со сквизом)", now, n=1000)
for nm, z, ex, k, mx, r_, cap in (("с20 т50", A1, "с20 т50 14д", .5, 2, 0, 0), ("с20 т50 срез 5 лучших", A1, "с20 т50 14д", .5, 2, 0, 5), ("с15 т50", A1, "с15 т50 14д", .5, 2, 0, 0), ("с20 т30", A1, "с20 т30 14д", .5, 2, 0, 0), ("с15 подв", A1, "с15 тп 14д", .5, 2, 0, 0), ("с20 т50, слот 1", A1, "с20 т50 14д", 1, 2, 0, 0), ("с20 т50, ¼", A1, "с20 т50 14д", .25, 4, 0, 0), ("с20 т50, ×17", A1[A1.x >= 17], "с20 т50 14д", .5, 2, 0, 0), ("с20 т50, запас 1,5", A1, "с20 т50 14д", .5, 2, 1.5, 0)): RSV = r_; res("+ " + nm, lambda x, y: add3(now(x, y), y, z, k, mx, ex, cap=cap), n=1000)
RSV = 0; res("бот сейчас (со сквизом)", now, 1., 1000); res("+ с20 т50", lambda x, y: add3(now(x, y), y, A1, .5, 2, "с20 т50 14д"), 1., 1000)
