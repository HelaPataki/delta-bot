import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open("big_day_order_filt_an.py").read().split('for X, T in ((17, 3), (10, 3), (10, 4), (17, 1e9)):')[0])
E = [c for c in x if c.startswith("с") and c[1].isdigit()]; ok = x.has & x.e_ls.notna(); lg = x["напр"] > 0
both = lambda q, a=1, b=1: q.has & (q.up == (q["напр"] > 0)) & (((q["напр"] > 0) & (q.e_ls < a)) | ((q["напр"] < 0) & (q.e_ls > b)))
def nd(z, days=14):
    k = []; last = {}
    for i, s, t in zip((z := z.sort_values("t")).index, z.s, z.t):
        if t >= last.get(s, 0): k.append(i); last[s] = t + days * 86400000
    return z.loc[k]
for X in (10, 17, 25, 40):
    for T in ((0, 1e9), (3, 1e9), (0, 5), (5, 1e9), (15, 1e9)): q = x[(x.x >= X) & (x["об"] >= T[0]) & (x["об"] < T[1])]; L(f"×{X} об {T[0]}–{T[1]:g} оба фильтра", q[both(q)])
q = x[(x.x >= 17)]; z = q[both(q)]; print("\nбез повторов монеты 14 дней"); L("×17 оба", nd(z)); L("×10 оба", nd(x[both(x)]))
print("\nноги, ×17, любой объём, без повторов"); z = nd(z)
for k, n, w in ((1, "ордер", "вниз → ордер ЛОНГ"), (1, "ждали 8", "вниз → 8дн ШОРТ"), (-1, "ордер", "вверх → ордер ШОРТ"), (-1, "ждали 8", "вверх → 8дн ЛОНГ")): L("  " + w, z[(z["край"] == k) & (z["нога"] == n)])
L("  все лонги", z[z["напр"] > 0]); L("  все шорты", z[z["напр"] < 0]); print("  годы 14д", {k: f"{g['ход 14д'].mean():+.1f} ({len(g)})" for k, g in z.groupby("y")}); print("  лонги", {k: f"{g['ход 14д'].mean():+.1f} ({len(g)})" for k, g in z[z["напр"] > 0].groupby("y")}, "шорты", {k: f"{g['ход 14д'].mean():+.1f} ({len(g)})" for k, g in z[z["напр"] < 0].groupby("y")})
for a, b in ((.7, 1), (.5, 1), (1, 1.5), (1, 2), (.7, 2), (.5, 2.5)): L(f"  пороги толпы: лонг<{a}, шорт>{b}", nd(q[both(q, a, b)]))
print("\nвыходы, ×17 оба без повторов: среднее ± / 21–24 | 25–26 | без 5% лучших 25–26")
for w, g in (("всё", z), ("лонги", z[z["напр"] > 0]), ("шорты", z[z["напр"] < 0])):
    r = []
    for c in E: a, b = g[g.y <= 2024][c].dropna(), g[g.y >= 2025][c].dropna(); r.append((c, a.mean(), se(a, g.d), b.mean(), se(b, g.d), b.sort_values()[:-len(b) // 20].mean()))
    r = pd.DataFrame(r, columns=["выход", "24", "±", "26", "±.", "26 без5%"]).round(2); print(w, "| в плюсе оба:", ((r["24"] > 0) & (r["26"] > 0)).sum(), "из", len(r)); print(r.assign(m=r[["24", "26"]].min(axis=1)).sort_values("m", ascending=False).head(6).to_string(index=False))
print("\nконтроль: та же линия+толпа, но вход СРАЗУ на закрытии пробоя (без ордера) и на 8-й день без разницы, сработал ли ордер")
