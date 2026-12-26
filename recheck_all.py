"""Пересчёт решений 24–26.12 с правильным «сквизом» (полслота, макс 2)."""
import sys
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); assert K["кс"] == .5 and MAXS["кс"] == 2; N = 1000
def go(nm, z, h=12):
    global Z, CT, HRS
    Z = z.reset_index(drop=True); HRS = h; CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); o = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(N)]; e = np.array([r[0] for r in R]); o.append(f"−{sl}%: ${np.median(e):7,.0f} / 5% ${np.percentile(e,5):6,.0f} / худш ${e.min():6,.0f} / проc {np.median([r[1] for r in R]):.0f}%")
    print(f"{y} {nm:34s} " + " | ".join(o), flush=True)
c5 = ["стратегия", "монета", "вход", "выход", "r"]; B0 = Z.copy(); f14 = mk({}); f14 = f14[f14.y == y][c5]
go("сейчас (резерв 12 ч, ⚡ 5 дн)", B0); go("⚡ 14 дн", f14); go("без резерва", B0, 0); go("резерв 24 ч", B0, 24)
U = pd.read_csv("results/hold/unlock_delay.csv").set_index(["монета", "вход"]); u = B0["стратегия"] == "разблокировка"; cal = set(B0["вход"][u])
def sh(d, ms): z = B0.copy(); z.loc[u, "r"] += np.array([U.loc[(m, w), f"d{d}"] - U.loc[(m, w), "d0"] for m, w in zip(z["монета"][u], z["вход"][u])]); z.loc[u, "вход"] += ms; return z
go("разбл. 02:00, не видит закрытий", sh(0, -1)); go("разбл. 02:01", sh(1, 60000)); go("разбл. 02:07", sh(7, 420000))
z = sh(0, -1); z.loc[z["выход"].isin(cal) & (z["стратегия"] == "новости"), "выход"] -= 60000; go("новости закрыть 01:59", z)
