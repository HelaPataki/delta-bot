"""Шорт взлетевших акций: стопы, сроки, фон того же дня, и место в общей связке. 23.12.2026."""
import numpy as np, pandas as pd, io, contextlib
A = pd.read_csv("results/stocks/short_all.csv.gz"); A["d"] = pd.to_datetime(A.t, unit="ms").dt.date.astype(str)
ETF = {x + "USDT" for x in "SPY QQQ IWM TQQQ SQQQ SOXL SOXS SMH XBI XLE GDX TZA TMF TBT UVXY URNM BITO EWJ EWY EWZ EWZS KORU KODEX200 TSLL NVDL MSTU MUU SNXX SKUU STXX MVLL CSOPSAMSUNG2L CSOPSKHYNIX2L AMDL IBIT EIDO DAMD NVD ANDD ANUU AGPU SOXX IGV RAM SKDD BWET ARTY".split()}
A["этф"] = A.s.isin(ETF); se = lambda r, d: r.groupby(d).mean().std() / max(1, d.nunique()) ** .5
def pick(th, hd, cap=3, X=None):
    X = (A if X is None else X); X = X[(X["ход1"] >= th) & X[f"{hd}д с25"].notna()].sort_values(["s", "t"]); last = {}; K = []
    for i, s, n in zip(X.index, X.s, X["дней"]):
        if n - last.get(s, -99) >= hd: K.append(i); last[s] = n
    return X.loc[K].sort_values(["t", "ход1"], ascending=[True, False]).groupby("t").head(cap)
if __name__ == "__main__":
    o = []
    for th in (8, 12, 15):
        for hd in (3, 5, 10):
            X = pick(th, hd); bg = A.groupby("d")[f"{hd}д с25"].mean()
            for st in (15, 20, 25, 30, 40, 0):
                r = X[f"{hd}д с{st}"]; q = {"порог": th, "дней": hd, "стоп": st}
                for p, m in (("до 09", X.d < "2026-09-01"), ("09–12", X.d >= "2026-09-01")):
                    y = r[m].dropna(); q[p] = f"{y.mean():+.1f}±{se(y, X.d[y.index]):.1f} (+{(y > 0).mean():.0%}, n{len(y)})"
                    if st == 25: q["сверх фона " + p] = f"{(y - X.d[y.index].map(bg)).mean():+.1f}"
                q["худшая"] = round(r.min(), 1); q["без 5 лучших"] = round(r.sort_values()[:-5].mean(), 1); o.append(q)
    print(pd.DataFrame(o).fillna("").to_markdown(index=False))
    X = pick(12, 5); print(X.groupby("этф")["5д с25"].agg(["size", "mean"])); print("по месяцам", X.groupby(X.d.str[:7])["5д с25"].agg(["size", "mean"]).round(1).T.to_string())
    print("сразу в один день:", X.groupby("d").size().value_counts().to_dict(), "самый плохой день", X.groupby("d")["5д с25"].sum().sort_values().head(4).round(1).to_dict())
