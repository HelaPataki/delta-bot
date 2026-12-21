"""Шорт «фандинг + OI»: поиск фильтра, который отсеивает слабые сигналы (21.12.2026, просьба Анастасии).

Сделки: 2025-01 – 2026-09 results/short_tf (4 ч), 2026-10 – 12-20 results/short_recent. Итог — % цены с комиссией и
фандингом, как в боте. Признаки — на момент сигнала T (только прошлое):
  рынок: BTC за 24 ч и 7 дней; «альт-индекс» (медиана 30 крупных альтов) за 24 ч и 7 дней;
  одновременность: сколько монет дали сигнал в ту же 4h-свечу;
  интервал выплат фандинга (1/4/8 ч) на момент сигнала;
  монета: от максимума за 30 дней, тренд 7 дней, сколько дней есть часовые данные (молодость, до 700);
  спот: премия фьючерса к споту, доля объёма спота к фьючерсу за 24 ч (нет спота — отдельная группа);
  сила условий: фандинг за 24 ч, рост OI, цена за 24 ч, капитализация; время суток (UTC), день недели.
ПРОВЕРКА: группы (терции) задаём по 2025 году; фильтр «убрать худшую группу» засчитывается, только если улучшает
среднюю сделку и в 2026 (янв–сен), и в окт–дек 2026. MODE=prep → shard → combine.
"""
import datetime as dt
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/short_feat"
H, D = 3_600_000, 86_400_000
D0, D1 = dt.date(2024, 12, 1), dt.date(2026, 12, 20)
ALTS = ["ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "TRXUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT",
        "LTCUSDT", "BCHUSDT", "NEARUSDT", "UNIUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "SUIUSDT", "FILUSDT", "ATOMUSDT",
        "INJUSDT", "TIAUSDT", "SEIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT", "XLMUSDT", "ICPUSDT", "RENDERUSDT", "WLDUSDT"]


def trades():
    a = pd.read_csv("results/short_tf/short_tf_all.csv.gz"); a = a[(a.tf == "4 ч") & (a["вход"] < pd.Timestamp("2026-10-01").value // 10**6)]
    b = pd.read_csv("results/short_recent/short_recent_all.csv.gz")
    cols = ["symbol", "T", "вход", "выход", "итог %", "фандинг %", "фандинг24", "OI24 %", "цена24 %", "капа $M"]
    return pd.concat([a[cols], b[cols]]).sort_values("T").reset_index(drop=True)


def prep():
    os.makedirs(OUT, exist_ok=True)
    T = trades()
    T.to_csv(f"{OUT}/trades.csv.gz", index=False)
    mk = {}
    with ThreadPoolExecutor(6) as ex:
        for s, k in zip(["BTCUSDT"] + ALTS, ex.map(lambda s: PL.klines_any("um", s, D0, D1), ["BTCUSDT"] + ALTS)):
            if k is not None:
                mk[s] = k.set_index("open_time").close
    M = pd.DataFrame(mk).sort_index()
    M.to_csv(f"{OUT}/market.csv.gz")
    print("сделок", len(T), "рынок", M.shape)


def at(series_t, series_v, q):
    i = np.searchsorted(series_t, q, side="right") - 1
    return series_v[i] if i >= 0 else np.nan


def coin(sym, rows):
    fu = PL.klines_any("um", sym, D0, D1)
    sp = PL.klines_any("spot", sym, D0, D1)
    fr = []
    for m in Hst.months(D0, D1):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]; fr.append(f)
    F = pd.concat(fr).drop_duplicates("t").sort_values("t") if fr else None
    out = []
    for r in rows:
        t = int(r["T"]); o = {"symbol": sym, "T": t}
        if fu is not None and len(fu):
            ft, fc, fh, fq = fu.open_time.to_numpy(), fu.close.to_numpy(), fu.high.to_numpy(), fu.quote_volume.to_numpy()
            j = np.searchsorted(ft, t) - 1                       # последняя закрытая часовая свеча
            if j >= 24:
                c = fc[j]
                o["от макс 30д %"] = (c / fh[max(0, j - 720):j + 1].max() - 1) * 100
                o["тренд 7д %"] = (c / fc[max(0, j - 168)] - 1) * 100
                o["дней данных"] = min(700, (j + 1) / 24)
                fvol = fq[max(0, j - 23):j + 1].sum()
                if sp is not None and len(sp):
                    st, scl, sq = sp.open_time.to_numpy(), sp.close.to_numpy(), sp.quote_volume.to_numpy()
                    k = np.searchsorted(st, t) - 1
                    if k >= 24 and abs(st[k] - ft[j]) <= H:
                        o["премия к споту %"] = (c / scl[k] - 1) * 100
                        o["спот/фьюч объём"] = sq[max(0, k - 23):k + 1].sum() / max(fvol, 1)
        if F is not None:
            o["интервал выплат ч"] = at(F.t.to_numpy(), F.hours.to_numpy(), t)
        out.append(o)
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    T = pd.read_csv(f"{OUT}/trades.csv.gz")
    syms = sorted(T.symbol.unique())[k_::n_]
    R = []

    def work(s):
        try:
            return coin(s, T[T.symbol == s].to_dict("records"))
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 10 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    T = pd.read_csv(f"{OUT}/trades.csv.gz")
    P = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    A = T.merge(P, on=["symbol", "T"], how="left")
    M = pd.read_csv(f"{OUT}/market.csv.gz", index_col=0).sort_index()
    mt = M.index.to_numpy()
    alts = M[[c for c in M.columns if c != "BTCUSDT"]]

    def chg(col_or_df, hours):
        res = []
        for t in A["T"]:
            j = np.searchsorted(mt, t) - 1
            if j < hours:
                res.append(np.nan); continue
            if isinstance(col_or_df, pd.Series):
                res.append((col_or_df.iloc[j] / col_or_df.iloc[j - hours] - 1) * 100)
            else:
                res.append(float(np.nanmedian((col_or_df.iloc[j] / col_or_df.iloc[j - hours] - 1).to_numpy() * 100)))
        return res
    A["BTC 24ч %"] = chg(M["BTCUSDT"], 24); A["BTC 7д %"] = chg(M["BTCUSDT"], 168)
    A["альты 24ч %"] = chg(alts, 24); A["альты 7д %"] = chg(alts, 168)
    A["сигналов в свечу"] = A.groupby("T")["symbol"].transform("size")
    dtm = pd.to_datetime(A["T"], unit="ms")
    A["час UTC"] = dtm.dt.hour; A["день недели"] = dtm.dt.dayofweek
    A["период"] = np.where(dtm < "2026-01-01", "2025", np.where(dtm < "2026-10-01", "2026 янв–сен", "окт–дек 2026"))
    A.to_csv(f"{OUT}/short_feat_all.csv.gz", index=False)
    per = ["2025", "2026 янв–сен", "окт–дек 2026"]
    base = A.groupby("период")["итог %"].agg(["size", "mean"]).reindex(per)
    L = ["# Шорт «фандинг + OI»: какие сигналы слабые", "", __doc__.strip(), "",
         "Без фильтра: " + "; ".join(f"{p}: {int(base.loc[p, 'size'])} сделок, {base.loc[p, 'mean']:+.2f}%" for p in per), ""]
    feats = ["BTC 24ч %", "BTC 7д %", "альты 24ч %", "альты 7д %", "сигналов в свечу", "интервал выплат ч", "от макс 30д %",
             "тренд 7д %", "дней данных", "премия к споту %", "спот/фьюч объём", "фандинг24", "OI24 %", "цена24 %", "капа $M",
             "час UTC", "день недели"]
    verdict = []
    for f in feats:
        x = A[f]
        tr = A[A["период"] == "2025"][f].dropna()
        if f in ("интервал выплат ч",):
            grp = x.map(lambda v: "нет данных" if pd.isna(v) else f"{v:g} ч")
        elif f in ("сигналов в свечу",):
            grp = x.map(lambda v: "1" if v == 1 else ("2" if v == 2 else "3+"))
        elif f == "день недели":
            grp = x.map(lambda v: "выходные" if v >= 5 else "будни")
        elif f == "час UTC":
            grp = x.map(lambda v: f"{int(v):02d}")
        else:
            if tr.nunique() < 3:
                continue
            q1, q2 = tr.quantile([1 / 3, 2 / 3])
            grp = x.map(lambda v: "нет данных" if pd.isna(v) else (f"≤ {q1:.3g}" if v <= q1 else (f"> {q2:.3g}" if v > q2 else f"{q1:.3g}…{q2:.3g}")))
        A["_g"] = grp
        t = A.pivot_table(index="_g", columns="период", values="итог %", aggfunc=["mean", "size"]).round(2)
        t.columns = [f"{a_} {b_}".replace("mean", "средн").replace("size", "n") for a_, b_ in t.columns]
        L += [f"## {f}", "", t.to_markdown(), ""]
        # кандидат: убрать худшую группу по 2025 (группа с ≥ 15 сделок в 2025)
        g25 = A[A["период"] == "2025"].groupby("_g")["итог %"].agg(["mean", "size"])
        g25 = g25[g25["size"] >= 15]
        if len(g25) < 2:
            continue
        worst = g25["mean"].idxmin()
        keep = A["_g"] != worst
        res = {"признак": f, "убрать группу": worst}
        ok = True
        for p in per:
            a_ = A[A["период"] == p]["итог %"]; k_ = A[(A["период"] == p) & keep]["итог %"]
            res[f"{p}: было"] = round(a_.mean(), 2); res[f"{p}: стало"] = round(k_.mean(), 2); res[f"{p}: осталось"] = f"{len(k_)}/{len(a_)}"
            if p != "2025" and not (k_.mean() > a_.mean() + 0.1):
                ok = False
        res["устойчиво"] = "да" if ok else "нет"
        verdict.append(res)
    V = pd.DataFrame(verdict)
    L[6:6] = ["## Итог: убрать худшую группу (выбрана по 2025) — помогает ли в 2026 и в окт–дек 2026", "",
              V.to_markdown(index=False), ""]
    open(f"{OUT}/short_feat_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:40]))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
