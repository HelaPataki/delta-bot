"""
Топ-трейдеры против толпы — помогает ли это нашим сигналам? 09.12.2026.

Для каждого исторического сигнала (oos2: L3, шорт фандинг/OI, дельта-лонг; 2023–2026) берём из архива Binance
(metrics, 5 мин) на момент сигнала:
  • толпа — L/S всех аккаунтов (glob), как в L3;
  • топ-трейдеры по счетам (top_acc) и по объёму позиций (top_pos) — крупнейшие 20% счетов по марже;
  • taker buy/sell (taker) — кто агрессивнее покупал/продавал за 5 мин;
  • изменение top_pos за 24 ч.
И смотрим, как от них зависит родной итог сделки (как в тестах ботов, % цены, с комиссией).
Вопрос: «толпа в шортах, а крупные — в лонгах» усиливает сигнал L3? и т.п. MODE=shard → combine.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import pump_life as PL

OUT = "results/top_traders"
H = 3_600_000


def signals():
    b = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    b = b[b["стратегия"].isin(["L3", "шорт", "лонг"])].reset_index(drop=True)
    b["T"] = b["вход"].astype("int64")
    b["день"] = pd.to_datetime(b["T"], unit="ms").dt.date
    return b


def coin(args):
    sym, g = args
    days = set()
    for d in g["день"]:
        days |= {d, d - dt.timedelta(days=1)}
    met = PL.metrics(sym, days)
    if met is None or met.empty:
        return []
    M = {c: PL.AsOf(met, c) for c in ("top_acc", "top_pos", "glob", "taker", "oi")}
    rows = []
    for _, r in g.iterrows():
        T = int(r["T"])
        row = {"стратегия": r["стратегия"], "монета": sym, "T": T, "год": pd.Timestamp(T, unit="ms").year,
               "итог %": r["родной итог %"]}
        for c in ("top_acc", "top_pos", "glob", "taker"):
            row[c] = M[c].at(T, 30 * 60_000)
        a, b0 = M["top_pos"].at(T, 30 * 60_000), M["top_pos"].at(T - 24 * H, 30 * 60_000)
        row["top_pos 24ч %"] = (a / b0 - 1) * 100 if np.isfinite(a) and np.isfinite(b0) and b0 else np.nan
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    S = signals()
    groups = [(s, g) for s, g in S.groupby("монета")][k_::n_]
    R = []

    def work(a):
        try:
            return coin(a)
        except Exception as e:  # noqa: BLE001
            print(a[0], repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(work, groups):
            R += r
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def bucket_table(x, col, bins, labels):
    x = x.dropna(subset=[col]).copy()
    x["к"] = pd.cut(x[col], bins, labels=labels)
    rows = []
    for k, g in x.groupby("к", observed=True):
        r = {col: k, "сделок": len(g), "средний %": round(g["итог %"].mean(), 2),
             "в плюсе": f"{(g['итог %'] > 0).mean() * 100:.0f}%"}
        for y in (2023, 2024, 2025, 2026):
            v = g[g["год"] == y]["итог %"]
            r[str(y)] = f"{v.mean():+.2f} ({len(v)})" if len(v) else "—"
        rows.append(r)
    return pd.DataFrame(rows).to_markdown(index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["крупные/толпа"] = A["top_pos"] / A["glob"]
    out = ["# Топ-трейдеры против толпы на наших сигналах", "", __doc__.strip(), ""]
    for s, x in A.groupby("стратегия"):
        out += [f"## {s} — {len(x)} сигналов, средний {x['итог %'].mean():+.2f}%, с данными {x['top_pos'].notna().sum()}", ""]
        out += ["### Топ-трейдеры по объёму позиций (top_pos: >1 — у крупных больше лонгов)", "",
                bucket_table(x, "top_pos", [0, 0.7, 1, 1.3, 1.7, 2.5, 100], ["<0,7", "0,7–1", "1–1,3", "1,3–1,7", "1,7–2,5", ">2,5"]), ""]
        out += ["### Топ-трейдеры по числу счетов (top_acc)", "",
                bucket_table(x, "top_acc", [0, 0.7, 1, 1.3, 1.7, 2.5, 100], ["<0,7", "0,7–1", "1–1,3", "1,3–1,7", "1,7–2,5", ">2,5"]), ""]
        out += ["### Крупные / толпа (top_pos ÷ L/S всех): >1 — крупные «лонговее» толпы", "",
                bucket_table(x, "крупные/толпа", [0, 0.8, 1, 1.2, 1.5, 2, 100], ["<0,8", "0,8–1", "1–1,2", "1,2–1,5", "1,5–2", ">2"]), ""]
        out += ["### Изменение top_pos за 24 ч, %", "",
                bucket_table(x, "top_pos 24ч %", [-1000, -20, -5, 5, 20, 1000], ["< −20%", "−20…−5%", "−5…+5%", "+5…+20%", "> +20%"]), ""]
        out += ["### Taker buy/sell на момент сигнала", "",
                bucket_table(x, "taker", [0, 0.7, 0.9, 1.1, 1.4, 100], ["<0,7", "0,7–0,9", "0,9–1,1", "1,1–1,4", ">1,4"]), ""]
    A.to_csv(f"{OUT}/top_traders_all.csv.gz", index=False)
    with open(f"{OUT}/top_traders_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
