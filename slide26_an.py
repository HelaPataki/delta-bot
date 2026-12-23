"""Сползание альтов (капа ≤ $400M на тот момент): портрет и предсказуемость. 23.12.2026. Образец — GIGGLE 12–29.05.2026 (−24% за 17 дней).
СПОЛЗАНИЕ: за 17 дней закрытие −18…−60%, ровный наклон (R² лог-цены ≥ 0,6), ни один день не закрылся ниже −12% и не давал хай > +12% к прошлому закрытию.
ОБВАЛ: −18% и ниже, но был день ≤ −12%. КОНТРОЛЬ: все остальные монеты в те же даты (капа ≤ 400M, оборот ≥ $0,5M).
Признаки «до» — только данные, закрытые к началу окна."""
import numpy as np, pandas as pd
W = 17; D = 86_400_000
A = pd.read_csv("results/slide26/all.csv.gz").sort_values(["s", "t"]).reset_index(drop=True)
from tradfi import TRADFI
A = A[~A.s.isin(TRADFI)]; bt = A[A.s == "BTCUSDT"].set_index("t").c
def feats(g):
    g = g.copy(); c, h, l, q = g.c, g.h, g.l, g.q; pc = c.shift(1); r = c / pc - 1; hi = h / pc - 1; m = lambda x, n: x.rolling(n, min_periods=max(3, n // 2)); F = {}
    F["ход7"], F["ход30"], F["ход90"] = [(c / c.shift(n) - 1) * 100 for n in (7, 30, 90)]
    F["от хая30"] = (c / m(h, 30).max() - 1) * 100; F["от хая90"] = (c / m(h, 90).max() - 1) * 100
    big = (hi >= .2).astype(float); idx = pd.Series(np.arange(len(g)), index=g.index); F["дней с пампа20"] = (idx - idx.where(big > 0).ffill()).fillna(200); F["макс день30 %"] = m(hi, 30).max() * 100
    F["вол14"] = m(r, 14).std() * 100; F["диапазон7"] = m((h - l) / pc, 7).mean() * 100
    F["оборот7 $M"] = m(q, 7).median() / 1e6; F["об7/об30 до"] = m(q, 7).median() / m(q, 30).median().shift(7); F["об к пику90"] = m(q, 7).median() / m(q, 90).max() * 100; F["об/капа %"] = m(q, 7).median() / 1e4 / g.cap
    F["сделок7 тыс"] = m(g.n, 7).median() / 1e3; F["$ на сделку"] = m(q, 7).sum() / m(g.n, 7).sum(); F["спот/фьюч %"] = m(g.sq, 7).sum() / m(q, 7).sum() * 100; F["покупки %"] = m(g.tb, 7).mean() * 100
    F["OI/капа %"] = g.oiv / 1e4 / g.cap; F["OI/оборот"] = g.oiv / m(q, 7).median(); F["OI7 % монет"] = (g.oi / g.oi.shift(7) - 1) * 100; F["OI30 % монет"] = (g.oi / g.oi.shift(30) - 1) * 100
    F["фанд7 %/день"] = m(g.f, 7).mean(); F["фанд30 %/день"] = m(g.f, 30).mean(); F["толпа L/S"] = m(g.ls, 3).mean(); F["толпа Δ7"] = F["толпа L/S"] / F["толпа L/S"].shift(7) - 1; F["топ счета"] = m(g.ta, 3).mean(); F["топ позиции"] = m(g.tp, 3).mean(); F["толпа/топ поз"] = F["толпа L/S"] / F["топ позиции"]
    F["возраст"] = idx + (0 if g.t.iloc[0] > 1.7284e12 else 400); F["капа $M"] = g.cap
    lc = np.log(c.to_numpy()); n = len(g); x = np.arange(W + 1); r2 = np.full(n, np.nan); fr = np.full(n, np.nan); wr = np.full(n, np.nan); wh = np.full(n, np.nan)
    for i in range(n - W):
        y = lc[i:i + W + 1]; r2[i] = np.corrcoef(x, y)[0, 1] ** 2 if y.std() > 0 else 0; fr[i] = np.exp(y[-1] - y[0]) - 1; wr[i] = r.to_numpy()[i + 1:i + W + 1].min(); wh[i] = hi.to_numpy()[i + 1:i + W + 1].max()
    g = g.assign(**F, r2=r2, fr=fr * 100, wr=wr * 100, wh=wh * 100)
    fw = {}                                                                     # что было ВО ВРЕМЯ окна против 17 дней до
    med = lambda s: s.rolling(W, min_periods=8).median()
    for nm, s in (("об", q), ("сделки", g.n), ("спот", g.sq)): fw[nm + " во время/до"] = med(s).shift(-W) / med(s)
    fw["OI во время %"] = (g.oi.shift(-W) / g.oi - 1) * 100; fw["фанд во время %/день"] = g.f.rolling(W, min_periods=8).mean().shift(-W); fw["толпа во время"] = g.ls.rolling(W, min_periods=8).mean().shift(-W); fw["толпа Δ во время %"] = (g.ls.rolling(3).mean().shift(-W) / g.ls.rolling(3).mean() - 1) * 100; fw["топ поз во время"] = g.tp.rolling(W, min_periods=8).mean().shift(-W); fw["покупки во время %"] = g.tb.rolling(W, min_periods=8).mean().shift(-W) * 100; fw["об/капа во время %"] = med(q).shift(-W) / 1e4 / g.cap
    return g.assign(**fw)
if __name__ == "__main__":
    P = pd.concat([feats(g) for _, g in A.groupby("s", sort=False)]); P["btc17"] = P.t.map((bt.shift(-W) / bt - 1) * 100); P["btc30"] = P.t.map((bt / bt.shift(30) - 1) * 100)
    P["d"] = pd.to_datetime(P.t, unit="ms"); P = P[(P.d >= "2025-02-01") & P.fr.notna() & (P.cap <= 400) & (P["оборот7 $M"] >= .5)]
    P["фон17"] = P.groupby("t").fr.transform("median"); P["вид"] = np.where((P.fr <= -18) & (P.r2 >= .6) & (P.wr > -12) & (P.wh < 12), "сползание", np.where((P.fr <= -18), "обвал/рвано", "прочее"))
    P.to_pickle("/tmp/slide.pkl"); print(len(P), P.s.nunique(), P["вид"].value_counts(normalize=True).round(3).to_dict())
