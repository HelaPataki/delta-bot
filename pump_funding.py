"""
«Мигающий» фандинг перед пампом: отдельные выплаты с фандингом ×2 к норме и выше, после которых он снова нормальный.
(Наблюдение Анастасии: у монет перед пампом проскакивает 0,01% за 4 часа при норме 0,005%, потом нормализуется.)

События — из pump_before (пампы +50% за ≤ 7 дней и обычные моменты, с 2022). Для каждого считаем по выплатам фандинга
ДО старта (в пересчёте на 8 ч; норма Binance — 0,01% за 8 ч = 0,005% за 4 ч):
  сколько выплат было ×2 и выше (≥ 0,02% за 8 ч) за 3 / 7 / 14 / 30 дней;
  сколько из них «вспышек» — одиночных: соседние выплаты нормальные (< ×1,5);
  максимум фандинга за 7 / 30 дней; интервал фандинга монеты (4 или 8 ч);
  сколько выплат было отрицательных.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402

SRC = "results/pump_before/events.csv.gz"
DIR = "results/pump_funding"
D = 24 * 3600 * 1000
X2, NORM_HI = 0.019, 0.015


def funding_full(sym):
    frames = []
    import datetime as dt
    for m in Hst.months(dt.date(2021, 11, 1), dt.datetime.now(dt.timezone.utc).date()):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]
            frames.append(f)
    if not frames:
        return None
    f = pd.concat(frames).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    f["rate8"] = f.rate * 8 / f.hours.where(f.hours > 0, 8) * 100
    return f


def feats(f, t0):
    x = f[f.t <= t0].reset_index(drop=True)
    r = {}
    if not len(x):
        return r
    hi = (x.rate8 >= X2).to_numpy()
    norm = (x.rate8 < NORM_HI).to_numpy()
    iso = np.zeros(len(x), bool)
    for i in range(len(x)):
        if hi[i] and (i == 0 or norm[i - 1]) and (i == len(x) - 1 or norm[i + 1]):
            iso[i] = True
    for d in (3, 7, 14, 30):
        m = (x.t > t0 - d * D).to_numpy()
        r[f"выплат ×2 за {d}д"] = int(hi[m].sum())
        r[f"вспышек за {d}д"] = int(iso[m].sum())
    m7, m30 = (x.t > t0 - 7 * D).to_numpy(), (x.t > t0 - 30 * D).to_numpy()
    r["макс фандинг 7д %"] = float(x.rate8[m7].max()) if m7.any() else np.nan
    r["макс фандинг 30д %"] = float(x.rate8[m30].max()) if m30.any() else np.nan
    r["отрицательных за 7д"] = int((x.rate8[m7] < 0).sum())
    r["интервал ч"] = float(x.hours.iloc[-1])
    return r


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    ev = pd.read_csv(SRC)[["symbol", "t", "тип", "год"]]
    syms = sorted(ev.symbol.unique())[k_::n_]
    rows = []
    for s in syms:
        try:
            f = funding_full(s)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
            continue
        if f is None:
            continue
        for r in ev[ev.symbol == s].itertuples():
            rows.append({"symbol": s, "t": int(r.t), **feats(f, int(r.t))})
        print(s, len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def combine():
    fr = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d = pd.read_csv(SRC, usecols=["symbol", "t", "тип", "год"]).merge(fr, on=["symbol", "t"], how="inner").copy()
    d.to_csv(f"{DIR}/events_funding.csv.gz", index=False)
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    d["y"] = d["тип"] == "памп"
    base = d.groupby("период").y.mean() * 100
    out = ["# «Мигающий» фандинг перед пампом", "",
           "Выплата «×2» — фандинг ≥ 0,02% за 8 ч (= 0,01% за 4 ч), в 2 раза выше нормы Binance. «Вспышка» — одиночная выплата ×2, "
           "до и после которой фандинг нормальный (< 0,015% за 8 ч). События — пампы +50% за ≤ 7 дней и обычные моменты из pump_before.", "",
           f"Средняя доля пампов среди событий: 2022–24 — {base.get('2022–24', np.nan):.0f}%, 2025–26 — {base.get('2025–26', np.nan):.0f}%.", ""]

    def tab(col, bins, labels, sub=None, title=None):
        g = d if sub is None else d[sub]
        b = pd.cut(g[col], bins, labels=labels, right=False)
        t = g.assign(_b=b).groupby(["_b", "период"], observed=True).y.agg(["size", "mean"]).unstack("период")
        tt = pd.DataFrame(index=t.index)
        for p in ("2022–24", "2025–26"):
            if ("size", p) in t:
                tt[f"событий {p}"] = t[("size", p)].fillna(0).astype(int)
                tt[f"доля пампов {p}"] = t[("mean", p)].map(lambda v: f"{v * 100:.0f}%" if v == v else "—")
        tt.index.name = col
        return [f"### {title or col}", "", tt.to_markdown(), ""]

    cnt_bins, cnt_lab = [0, 1, 2, 3, 6, 1000], ["0", "1", "2", "3–5", "6+"]
    for d_ in (3, 7, 14, 30):
        out += tab(f"вспышек за {d_}д", cnt_bins, cnt_lab)
    for d_ in (7, 30):
        out += tab(f"выплат ×2 за {d_}д", cnt_bins, cnt_lab)
    mx = [-9, 0.0105, 0.019, 0.03, 0.06, 9]
    mxl = ["≤ нормы", "до ×2", "×2…×3", "×3…×6", "> ×6"]
    out += tab("макс фандинг 7д %", mx, mxl)
    out += tab("макс фандинг 30д %", mx, mxl)
    for h in (4, 8):
        out += tab("вспышек за 14д", cnt_bins, cnt_lab, d["интервал ч"] == h, f"вспышек за 14д — монеты с фандингом раз в {h} ч")
    out += tab("отрицательных за 7д", [0, 1, 4, 10, 1000], ["0", "1–3", "4–9", "10+"])
    open(f"{DIR}/pump_funding_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
