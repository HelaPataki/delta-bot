"""
L3 и вспышки фандинга: лучше ли сделки L3 на монетах, у которых перед входом были одиночные вспышки фандинга ×2.

Сделки — из l3_delay (691 сделка 2023–2026, тейк +20% / стоп −10%, 7 дней, вход без опоздания: колонка «pnl 0»).
Для каждой считаем по архиву фандинга Binance число вспышек за 3 / 7 / 14 / 30 дней до входа (вспышка — как в
pump_funding: одиночная выплата ≥ 0,02% за 8 ч, соседние < 0,015%; учитываем только подтверждённые к моменту входа),
максимум фандинга за 7 дней и интервал фандинга монеты.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import funding_entry as FE  # noqa: E402
import pump_funding as PF  # noqa: E402

DIR = "results/l3_funding"
SRC = "results/l3_delay/l3_delay_trades.csv.gz"
H, D = 3600 * 1000, 24 * 3600 * 1000


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    tr = pd.read_csv(SRC, usecols=["монета", "вход", "год", "pnl 0"])
    syms = sorted(tr["монета"].unique())[k_::n_]
    rows = []
    for s in syms:
        try:
            f = PF.funding_full(s)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
            f = None
        fl = FE.flashes(f) if f is not None else np.array([], np.int64)
        for r in tr[tr["монета"] == s].itertuples():
            t0 = int(r.вход)
            row = {"монета": s, "вход": t0}
            for d in (3, 7, 14, 30):
                row[f"вспышек {d}д"] = int(((fl > t0 - d * D) & (fl <= t0)).sum())
            if f is not None and (f.t <= t0).any():
                x = f[(f.t <= t0) & (f.t > t0 - 7 * D)]
                row["макс фандинг 7д %"] = float(x.rate8.max()) if len(x) else np.nan
                row["интервал ч"] = float(f.hours[f.t <= t0].iloc[-1])
            rows.append(row)
        print(s, len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def combine():
    fr = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30])
    tr = pd.read_csv(SRC, usecols=["монета", "вход", "год", "pnl 0"])
    d = tr.merge(fr, on=["монета", "вход"], how="left")
    d.to_csv(f"{DIR}/l3_funding_trades.csv.gz", index=False)
    d["период"] = np.where(d["год"] <= 2024, "2023–24", "2025–26")
    out = ["# L3 и вспышки фандинга перед входом", "",
           f"Сделки L3 (тейк +20% / стоп −10%, 7 дней): {len(d)}. Результат — средний % цены на сделку и доля тейков.", ""]

    def tab(col, bins, labels, sub=None, title=None):
        g = d if sub is None else d[sub]
        b = pd.cut(g[col], bins, labels=labels, right=False)
        rows = []
        for lb in labels:
            x = g[b == lb]
            if not len(x):
                continue
            r = {col: lb}
            for p in ("2023–24", "2025–26"):
                y = x[x["период"] == p]["pnl 0"]
                r[f"сделок {p}"] = len(y)
                r[f"в среднем {p}"] = f"{y.mean():+.2f}%" if len(y) else "—"
                r[f"тейков {p}"] = f"{(y > 0).mean() * 100:.0f}%" if len(y) else "—"
            for yr in range(2023, 2027):
                y = x[x["год"] == yr]["pnl 0"]
                r[str(yr)] = f"{y.mean():+.1f}% ({len(y)})" if len(y) else "—"
            rows.append(r)
        return [f"### {title or col}", "", pd.DataFrame(rows).to_markdown(index=False), ""]

    cb, cl = [0, 1, 2, 3, 6, 1000], ["0", "1", "2", "3–5", "6+"]
    for dd in (3, 7, 14, 30):
        out += tab(f"вспышек {dd}д", cb, cl)
    out += tab("макс фандинг 7д %", [-9, 0.0105, 0.019, 0.03, 0.06, 9], ["≤ нормы", "до ×2", "×2…×3", "×3…×6", "> ×6"])
    for h in (4, 8):
        out += tab("вспышек 14д", cb, cl, d["интервал ч"] == h, f"вспышек за 14д — монеты с фандингом раз в {h} ч")
    open(f"{DIR}/l3_funding_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
