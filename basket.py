"""Корзина упавших монет без стопа (31.12.2026, догадка к статье о пампах). ЗАФИКСИРОВАНО ДО ЗАПУСКА.
Каждые 30 дней (30 разных стартовых дней) купить поровну ВСЕ монеты с признаком; без плеча, без стопа, в сделке нельзя потерять больше 100%. Выходы: держать 30/60/90 дней; тейк ×2/×3/×5; подвижный: после ×2 откат 30%. Фандинг, −0,3%. Рухнувшие и снятые с торгов включены (последняя цена).
Корзина сравнивается со всеми альтами в те же дни. Дневные свечи; откат от максимума прошлых дней."""
import numpy as np, pandas as pd, re, warnings; warnings.filterwarnings("ignore")
D = 86400000; d = pd.read_csv("results/slide26/all.csv.gz"); nc = set(re.findall(r"[^\s,]+", open("results/candle15_brk/noncoin.txt").read())); d = d[~d.s.isin(nc) & ~d.s.str.replace("USDT", "").isin(nc)].sort_values(["s", "t"]).reset_index(drop=True)
END = d.t.max(); g = d.groupby("s", sort=False); d["dd"] = d.c / g.h.cummax() - 1; x = g.c.diff(); w = lambda v: v.groupby(d.s).transform(lambda z: z.ewm(alpha=1 / 14, min_periods=14).mean()); d["rsi"] = 100 - 100 / (1 + w(x.clip(lower=0)) / w(-x.clip(upper=0))); d["age"] = g.cumcount(); d["q7"] = g.q.transform(lambda v: v.rolling(7).median()); d["up30"] = d.c / g.l.transform(lambda v: v.rolling(30, min_periods=10).min()) - 1
EX = {"держать 30д": (30, 0, 0), "держать 60д": (60, 0, 0), "держать 90д": (90, 0, 0), "тейк ×2, 60д": (60, 2, 0), "тейк ×3, 60д": (60, 3, 0), "тейк ×5, 90д": (90, 5, 0), "после ×2 откат 30%, 60д": (60, 0, 30), "после ×1,5 откат 20%, 60д": (60, 0, 20)}
R = []
for s, z in g:
    o, h, l, c, t = (z[k].to_numpy(float) for k in ("o", "h", "l", "c", "t")); cf = np.r_[0, np.nan_to_num(z.f.to_numpy(float)).cumsum()]; n = len(z)
    I = np.flatnonzero((z.q7 >= 3e5) & (z.age >= 60) & (z.t <= END - 90 * D)); I = I[I + 1 < n]
    for i in I:
        e = o[i + 1]; r = []
        for m, tk, cb in EX.values():
            j1 = min(i + 1 + m, n); H, L, O = h[i + 1:j1] / e, l[i + 1:j1] / e, o[i + 1:j1] / e; v = c[j1 - 1] / e; k = j1 - 1
            if tk:
                a = np.flatnonzero(H >= tk)
                if len(a): k = i + 1 + a[0]; v = max(tk, O[a[0]])
            elif cb:
                on = 2 if cb == 30 else 1.5; pk = np.r_[1, np.maximum.accumulate(H)[:-1]]; a = np.flatnonzero((pk >= on) & (L <= pk * (1 - cb / 100)))
                if len(a): k = i + 1 + a[0]; v = min(pk[a[0]] * (1 - cb / 100), O[a[0]])
            r.append(max(-100, (v - 1) * 100 - (cf[k + 1] - cf[i + 1]) - .3))
        R.append((s, t[i], z.dd.iat[i], z.rsi.iat[i], z.oiv.iat[i], z.up30.iat[i], z.ls.iat[i], *r))
A = pd.DataFrame(R, columns=["s", "t", "dd", "rsi", "oiv", "up30", "ls", *EX]); A["y"] = pd.to_datetime(A.t, unit="ms").dt.year; A["ph"] = (A.t // D) % 30
C = {"все альты": A.dd <= 0, "упали ≥60%": A.dd <= -.6, "≥60%, OI 1–5 млн": (A.dd <= -.6) & A.oiv.between(1e6, 5e6), "+ RSI<45": (A.dd <= -.6) & A.oiv.between(1e6, 5e6) & (A.rsi < 45), "≥90%, OI 1–5 млн": (A.dd <= -.9) & A.oiv.between(1e6, 5e6)}
print("колонки: средний на монету | медиана | доля в плюсе | без 1% лучших || корзина целиком: средний результат, доля корзин в плюсе, худшая | монет в корзине")
for y in (2025, 2026):
    for n, w_ in C.items():
        q = A[w_ & (A.y == y)]; b = q.groupby("t")
        for k in EX: v = q[k]; bb = b[k].mean(); print(y, f"{n:18} {k:26} {v.mean():+6.1f} {v.median():+6.1f} {(v>0).mean():4.0%} {v[v<v.quantile(.99)].mean():+6.1f} || {bb.mean():+6.1f} {(bb>0).mean():4.0%} {bb.min():+6.1f} | {b.size().median():.0f}")
        print()
# капитал $100: каждые 30 дней вся сумма в корзину «держать 30д», 30 стартовых дней
print("$100, вся сумма, корзина обновляется раз в 30 дней: медиана по 30 стартам (худший–лучший)")
for y in (2025, 2026):
    for n, w_ in C.items():
        q = A[w_ & (A.y == y)]; b = q.groupby(["ph", "t"])["держать 30д"].mean(); e = (1 + b / 100).groupby("ph").prod() * 100; print(y, f"{n:18} ${e.median():.0f} (${e.min():.0f}–${e.max():.0f}), корзин {b.groupby('ph').size().median():.0f}")
