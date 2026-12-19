"""Делистинг-шорт: портрет монет, которые выбило стопом / сквизнуло, против остальных (19.12.2026).

Берёт results/delist_short/trades.csv (вариант «+1ч до делиста стоп 25») и для каждой монеты считает признаки
на момент входа (T+1 ч): ход цены за 7 и 30 дней до объявления, оборот фьючерса за сутки до объявления ($),
падение за первый час, фандинг (сумма за 24 ч до входа и средний за время сделки), OI и L/S по счетам на T
и изменение OI за первые сутки после объявления (архив metrics), максимальный рост от входа за время сделки.
Живых ботов не трогает.
"""
import datetime as dt
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2022-01-01")
import pump_life as PL  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402

OUT = "results/delist_short"
H, D = 3600_000, 86_400_000
V = "+1ч до делиста стоп 25"


def main():
    tr = pd.read_csv(f"{OUT}/trades.csv")
    ev = pd.read_csv(f"{OUT}/events.csv")
    tr = tr.merge(ev[["монета", "T", "делист"]], on="монета", how="left")
    rows = []
    for r in tr.itertuples():
        T = int(r.T)
        k = load_window(r.монета, T - 32 * D, T + 16 * D)
        if k is None or k.empty:
            continue
        k = k.set_index("open_time")
        te = (T + H + H - 1) // H * H
        if te not in k.index:
            continue
        p0 = k.open[te]
        pre = k.loc[:T - H]
        x = {"монета": r.монета, "тип": r.тип, "год": r.год}
        x["итог %"] = tr.loc[r.Index, V]
        x["ход 7д до %"] = round((pre.close.iloc[-1] / k.close.get(T - 7 * D // H * H, np.nan) - 1) * 100, 1) if len(pre) else None
        b30 = pre[pre.index <= T - 30 * D]
        x["ход 30д до %"] = round((pre.close.iloc[-1] / b30.close.iloc[-1] - 1) * 100, 1) if len(b30) and len(pre) else None
        x["оборот 24ч до, $млн"] = round(pre.tail(24).quote_volume.sum() / 1e6, 2) if len(pre) else None
        x["падение 1-й час %"] = round((p0 / pre.close.iloc[-1] - 1) * 100, 1) if len(pre) else None
        tdel = int(min(r.делист if r.делист == r.делист and r.делист else k.index.max(), T + 14 * D))
        w = k.loc[te:tdel - H]
        x["макс. рост от входа %"] = round((w.high.max() / p0 - 1) * 100, 1) if len(w) else None
        x["мин. от входа %"] = round((w.low.min() / p0 - 1) * 100, 1) if len(w) else None
        f = funding(r.монета, T - 2 * D, tdel)
        if f is not None and len(f):
            x["фандинг 24ч до входа %"] = round(f[(f.t > te - D) & (f.t <= te)].r.sum() * 100, 3)
            x["фандинг в сделке, сумма %"] = round(f[(f.t > te) & (f.t <= tdel)].r.sum() * 100, 3)
        d0 = dt.datetime.fromtimestamp(T / 1000, dt.timezone.utc).date()
        m = PL.metrics(r.монета, {d0 - dt.timedelta(days=1), d0, d0 + dt.timedelta(days=1)})
        if m is not None and len(m):
            a = m[m.t <= T]
            b = m[m.t <= T + D]
            if len(a):
                x["L/S по счетам на T"] = round(a.glob.iloc[-1], 2)
                x["OI на T, $млн"] = round(a.oiv.iloc[-1] / 1e6, 2) if "oiv" in a else None
            if len(a) and len(b):
                x["OI за сутки после %"] = round((b.oi.iloc[-1] / a.oi.iloc[-1] - 1) * 100, 1)
        rows.append(x)
    d = pd.DataFrame(rows)
    d["группа"] = np.where(d["итог %"] <= -24, "стоп", np.where(d["итог %"] >= 20, "большой плюс", "остальные"))
    d.to_csv(f"{OUT}/profile.csv", index=False)
    cols = [c for c in d.columns if c not in ("монета", "тип", "год", "группа")]
    L = ["# Делистинг-шорт: портрет стопов и сквизов", "", __doc__.strip(), "",
         f"Сделок: {len(d)}; {d['группа'].value_counts().to_dict()}", "",
         "## Медианы признаков по группам", "", d.groupby("группа")[cols].median().round(2).T.to_markdown(), "",
         "## Доля стопов по типу", "", d.groupby("тип")["группа"].value_counts(normalize=True).unstack().round(2).to_markdown(), ""]
    for c, qs in (("оборот 24ч до, $млн", None), ("OI на T, $млн", None), ("ход 30д до %", None),
                  ("падение 1-й час %", None), ("фандинг 24ч до входа %", None), ("L/S по счетам на T", None),
                  ("OI за сутки после %", None)):
        if c not in d or d[c].notna().sum() < 20:
            continue
        q = pd.qcut(d[c], 4, duplicates="drop")
        t = d.groupby(q, observed=True).agg(сделок=("итог %", "size"), среднее=("итог %", "mean"),
                                           медиана=("итог %", "median"), доля_стопов=("группа", lambda s: (s == "стоп").mean()))
        L += [f"## По четвертям: {c}", "", t.round(2).to_markdown(), ""]
    L += ["## Все стопы", "", d[d["группа"] == "стоп"].sort_values("год")[["монета", "тип", "год"] + cols].to_markdown(index=False), ""]
    open(f"{OUT}/profile_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:12000])


if __name__ == "__main__":
    main()
