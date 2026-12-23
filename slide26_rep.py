"""Отчёт по сползанию: 1) GIGGLE; 2) что ВО ВРЕМЯ; 3) что ДО против контроля того же дня; 4) растущие месяцы; 5) правила: подбор 2025, проверка 2026, шорт со стопом."""
import numpy as np, pandas as pd
P = pd.read_pickle("/tmp/slide.pkl"); P["y"] = P.d.dt.year; pd.set_option("display.width", 250)
F = ["ход7", "ход30", "ход90", "от хая30", "от хая90", "дней с пампа20", "макс день30 %", "вол14", "диапазон7", "оборот7 $M", "об7/об30 до", "об к пику90", "об/капа %", "сделок7 тыс", "$ на сделку", "спот/фьюч %", "покупки %", "OI/капа %", "OI/оборот", "OI7 % монет", "OI30 % монет", "фанд7 %/день", "фанд30 %/день", "толпа L/S", "толпа Δ7", "топ счета", "топ позиции", "толпа/топ поз", "возраст", "капа $M"]
DUR = [c for c in P.columns if "во время" in c]
g = P[(P.s == "GIGGLEUSDT") & (P.d >= "2026-05-08") & (P.d <= "2026-05-16")]; print("GIGGLE"); print(g[["d", "вид", "fr", "r2", "wr", "wh", "ход30", "оборот7 $M", "об/капа %", "OI/капа %", "фанд7 %/день", "толпа L/S", "топ позиции", "капа $M"] + DUR].round(2).T.to_string())
# эпизоды без наложений: самое ровное окно, потом следующее через ≥17 дней
S = P[P["вид"] == "сползание"].sort_values(["s", "r2"], ascending=[True, False]); K = []
for s, x in S.groupby("s"):
    used = []
    for i, t in zip(x.index, x.t):
        if all(abs(t - u) >= 17 * 86400000 for u in used): used.append(t); K.append(i)
E = P.loc[K]; print("\nэпизодов", len(E), "монет", E.s.nunique(), E.groupby("y").size().to_dict(), "среднее падение", E.fr.mean().round(1))
mo = P.assign(m=P.d.dt.strftime("%Y-%m")).groupby("m").agg(медиана_альтов_17д=("fr", "median"), btc=("btc17", "median"), доля_сползаний=("вид", lambda v: (v == "сползание").mean() * 100), обвалов=("вид", lambda v: (v == "обвал/рвано").mean() * 100)).round(1); print(mo.T.to_string())
C = P[(P["вид"] == "прочее")]
def cmp(E, C, cols, nm):
    o = []
    q = C.groupby("t")[cols].median()
    for c in cols:
        e = E[c]; b = E.t.map(q[c]); ok = e.notna() & b.notna(); r = P.groupby("t")[c].rank(pct=True)[E.index]
        o.append((c, round(e.median(), 3), round(b.median(), 3), round((e[ok] > b[ok]).mean() * 100), round(r.mean() * 100)))
    print("\n" + nm, len(E)); print(pd.DataFrame(o, columns=["признак", "сползание", "остальные", "выше остальных, %", "место 0–100"]).to_string(index=False))
E26 = E[E.y == 2026]; cmp(E26, C, DUR, "ВО ВРЕМЯ, 2026"); cmp(E26, C, F, "ДО, 2026"); cmp(E[E.y == 2025], C, F, "ДО, 2025")
up = P.groupby("t").fr.median(); up = up[up >= 0].index; cmp(E26[E26.t.isin(up)], C[C.t.isin(up)], DUR, "ВО ВРЕМЯ, 2026, когда альты росли"); cmp(E26[E26.t.isin(up)], C[C.t.isin(up)], F, "ДО, 2026, когда альты росли")
cmp(P[(P["вид"] == "обвал/рвано") & (P.y == 2026)].groupby("s").sample(1, random_state=1), C, F, "ДО: ОБВАЛЫ 2026 (для сравнения)")
E.to_csv("results/slide26/episodes.csv", index=False)
