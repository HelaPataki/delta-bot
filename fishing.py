"""Статья «Как готовят памп» (Momentum Trade, 29.12.2026): проверка признаков на всех монетах. 31.12.2026. Правила заданы до запуска.
А) сколько монет с теми же признаками НЕ улетели; Б) лонг у прошлых хаёв после ≥1/2/3 «заходов»; В) шорт после пика. Дневные свечи, стоп раньше цели, фандинг, −0,2%."""
import numpy as np, pandas as pd, re, warnings; warnings.filterwarnings("ignore")
D = 86400000; d = pd.read_csv("results/slide26/all.csv.gz"); nc = set(re.findall(r"[A-Z0-9]+USDT|[^\s,]+", open("results/candle15_brk/noncoin.txt").read())); d = d[~d.s.isin(nc) & ~d.s.str.replace("USDT", "").isin(nc)].sort_values(["s", "t"]).reset_index(drop=True)
print("монет", d.s.nunique()); g = d.groupby("s", sort=False); d["ath"] = g.h.cummax(); d["dd"] = d.c / d.ath - 1; x = g.c.diff(); up = x.clip(lower=0).groupby(d.s).transform(lambda v: v.ewm(alpha=1 / 14, min_periods=14).mean()); dn = (-x.clip(upper=0)).groupby(d.s).transform(lambda v: v.ewm(alpha=1 / 14, min_periods=14).mean()); d["rsi"] = 100 - 100 / (1 + up / dn)
d["fm"] = g.h.transform(lambda v: v[::-1].rolling(30, min_periods=1).max()[::-1].shift(-1)) / d.c; d["left"] = g.cumcount(ascending=False); d["y"] = pd.to_datetime(d.t, unit="ms").dt.year; d["age"] = g.cumcount()
b = d[(d.q >= 3e5) & (d.age >= 30) & (d.left >= 30)]
print("\nА) доля дней, после которых за 30 дней максимум ≥×5 / ≥×3 / ≥×1,5 | монет с признаком, из них дали ×5")
CN = {"любой день": b.c > 0, "ниже хая ≥60%": b.dd <= -.6, "+ RSI<45": (b.dd <= -.6) & (b.rsi < 45), "+ OI $1–5 млн": (b.dd <= -.6) & (b.rsi < 45) & b.oiv.between(1e6, 5e6), "+ толпа в лонгах ≥55%": (b.dd <= -.6) & (b.rsi < 45) & b.oiv.between(1e6, 5e6) & (b.ls >= 1.22), "НЕ ниже хая 60%": b.dd > -.6}
for y in (2025, 2026):
    for n, w in CN.items(): q = b[w & (b.y == y)]; print(y, f"{n:24}", f"{(q.fm>=5).mean():6.2%} {(q.fm>=3).mean():6.2%} {(q.fm>=1.5).mean():6.1%} | монет {q.s.nunique()} → {q[q.fm>=5].s.nunique()}")
p = b[(b.fm >= 5)]; print("у дней перед ×5: ниже хая ≥60%", f"{(p.dd<=-.6).mean():.0%}", "против всех", f"{(b.dd<=-.6).mean():.0%}", "| RSI<45", f"{(p.rsi<45).mean():.0%} против {(b.rsi<45).mean():.0%}")
R = []
for s, z in d.groupby("s", sort=False):
    if len(z) < 40: continue
    t, o, h, l, c, ls, f, q, y = (z[k].to_numpy(float) for k in ("t", "o", "h", "l", "c", "ls", "f", "q", "y")); f = np.nan_to_num(f)
    # заходы: рост ≥+50% от минимума 10 дней по хаю, затем падение ≥30% от хая захода (подтверждается по закрытию)
    ev = []; pk = None; ip = 0
    lastL = lastS = -99
    for i in range(10, len(z) - 1):
        lo = l[max(0, i - 10):i].min(); ev = [e for e in ev if i - e[0] <= 120]; k = len(ev); top = max((e[1] for e in ev), default=0)
        if k and q[i] >= 1e6 and i - lastL > 7 and c[i] >= top * .9 and c[i - 1] < top * .9:
            R.append(("Б", s, i, min(k, 3), c[i] >= top, ls[i], y[i])); lastL = i
        if pk is None:
            if h[i] >= lo * 1.5: pk = h[i]; ip = i; base = lo
        else:
            if h[i] > pk: pk = h[i]; ip = i
            if c[i] <= pk * .7:
                ev.append((ip, pk))
                if pk / base >= 3 and q[i] >= 1e6 and i - lastS > 7: R.append(("В", s, i, 3 + (pk / base >= 5), False, ls[i], y[i])); lastS = i
                pk = None
G = {s: z for s, z in d.groupby("s", sort=False)}


def run(s, i, sd, st, act, cb, days):
    z = G[s]; o, h, l, c = (z[k].to_numpy(float) for k in "ohlc"); f = np.nan_to_num(z.f.to_numpy(float)); e = o[i + 1]; pk = e; fu = 0
    for j in range(i + 1, min(i + 1 + days, len(z))):
        if sd > 0:
            s_ = e * (1 - st / 100); s_ = max(s_, pk * (1 - cb / 100)) if act and pk >= e * (1 + act / 100) else s_
            if l[j] <= s_: return (min(o[j], s_) / e - 1) * 100 - fu - .2
            pk = max(pk, h[j])
        else:
            s_ = e * (1 + st / 100)
            if h[j] >= s_: return (1 - max(o[j], s_) / e) * 100 - fu - .2
        fu += sd * f[j]
    return sd * (c[j] / e - 1) * 100 - fu - .2


R = pd.DataFrame(R, columns=["т", "s", "i", "k", "выше", "ls", "y"]); print("\nколонка фандинга, медиана", d.f.median())
S = lambda v: f"{v.mean():+5.1f}±{v.std()/max(len(v),1)**.5:3.1f} (мед {v.median():+5.1f}, без 3 лучших {v.drop(v.nlargest(3).index).mean() if len(v)>3 else np.nan:+5.1f}, {len(v)})"
B = R[R["т"] == "Б"].copy()
for nm, a in {"стоп15 +50/10 14д": (1, 15, 50, 10, 14), "стоп15 +50/20 30д": (1, 15, 50, 20, 30), "стоп15 +20/10 14д": (1, 15, 20, 10, 14)}.items():
    B["r"] = [run(s, i, *a) for s, i in zip(B.s, B.i)]; print("\nБ) лонг у прошлых хаёв,", nm)
    for n, w in {"все": B.k > 0, "1 заход": B.k == 1, "2 захода": B.k == 2, "3+ захода": B.k == 3, "2+ и толпа в шортах L/S<1": (B.k >= 2) & (B.ls < 1), "2+ и L/S<0,7": (B.k >= 2) & (B.ls < .7), "2+ L/S≥1": (B.k >= 2) & (B.ls >= 1), "2+ закрылись выше хая": (B.k >= 2) & B["выше"], "2+ выше хая и L/S<1": (B.k >= 2) & B["выше"] & (B.ls < 1)}.items(): print(f"  {n:28}", " | ".join(f"{y} {S(B[w & (B.y == y)].r)}" for y in (2025, 2026)))
W = R[R["т"] == "В"].copy()
for nm, a in {"стоп30 7д": (-1, 30, 0, 0, 7), "стоп30 14д": (-1, 30, 0, 0, 14), "стоп50 30д": (-1, 50, 0, 0, 30)}.items():
    W["r"] = [run(s, i, *a) for s, i in zip(W.s, W.i)]; print("В) шорт: рост ≥×3/×5, закрылись −30% от пика,", nm); [print(f"  {n:10}", " | ".join(f"{y} {S(W[w & (W.y == y)].r)}" for y in (2025, 2026))) for n, w in {"≥×3": W.k >= 3, "≥×5": W.k == 4}.items()]
R.to_csv("results/fishing.csv.gz", index=False)
