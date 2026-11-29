"""
L3: можно ли поднять тейк для сигналов со вспышками фандинга.

Сделки и число вспышек — из l3_funding. Пересчитываем каждую по часовым свечам архива Binance: вход по открытию
часовой свечи в момент «вход», стоп −10% (и для сравнения −15%), тейк 20 / 25 / 30 / 40 / 50 / 75 / 100%,
срок 7 / 14 / 30 дней. Если в одном часе задеты стоп и тейк — считаем стоп. Комиссия 0,1%.
Группы: со вспышками (3+ за 14 дней, 3+ за 30 дней, фандинг > ×6 за 7 дней) и без вспышек.
В файле сделок — и момент выхода (часов от входа) для каждого варианта.
Плюс: до какого роста цена доходила раньше, чем до −10%.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

import pump_life as PL

DIR = "results/l3_flash_tp"
SRC = "results/l3_funding/l3_funding_trades.csv.gz"
H, D = 3600 * 1000, 24 * 3600 * 1000
FEE = 0.1
STOPS = (10, 15)
TAKES = (20, 25, 30, 40, 50, 75, 100)
DAYS = (7, 14, 30)
UPS = (20, 30, 50, 100)


def sim(k, t0):
    k = k[k.open_time >= t0].reset_index(drop=True)
    if len(k) < 24 or k.open_time.iloc[0] - t0 > 2 * H:
        return None
    o, h, l, c = (k[x].to_numpy() for x in ("open", "high", "low", "close"))
    e = o[0]
    hh, ll = h / e * 100 - 100, l / e * 100 - 100
    r = {"полных дней": len(k) / 24}
    for st in STOPS:
        hs = np.flatnonzero(ll <= -st)
        for tk in TAKES:
            ht = np.flatnonzero(hh >= tk)
            for d in DAYS:
                m = min(len(k), d * 24)
                si = hs[hs < m][0] if (hs < m).any() else 10**9
                ti = ht[ht < m][0] if (ht < m).any() else 10**9
                if si <= ti and si < 10**9:
                    v, hx = -st, si + 1
                elif ti < 10**9:
                    v, hx = tk, ti + 1
                else:
                    v, hx = c[m - 1] / e * 100 - 100, m
                r[f"{st}/{tk}/{d}"] = v - FEE
                r[f"часов {st}/{tk}/{d}"] = int(hx)
    # до какого роста дошла цена раньше −10% (за 30 дней)
    m = min(len(k), 30 * 24)
    hs = np.flatnonzero(ll[:m] <= -10)
    end = hs[0] if len(hs) else m
    r["рост до −10% (30д)"] = float(hh[:end].max()) if end > 0 else 0.0
    return r


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    tr = pd.read_csv(SRC)
    syms = sorted(tr["монета"].unique())[k_::n_]
    rows = []
    for s in syms:
        for r in tr[tr["монета"] == s].itertuples():
            t0 = int(r.вход)
            d0 = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
            try:
                k = PL.klines_any("um", s, d0, d0 + dt.timedelta(days=31))
                out = sim(k, t0) if k is not None else None
            except Exception as e:  # noqa: BLE001
                print(s, "ошибка", repr(e), flush=True)
                continue
            if out:
                rows.append({"монета": s, "вход": t0, **out})
        print(s, len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def pct(v):
    return "—" if v != v else f"{v:+.2f}%"


def combine():
    fr = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30])
    d = pd.read_csv(SRC).merge(fr, on=["монета", "вход"], how="inner").copy()
    d["период"] = np.where(d["год"] <= 2024, "2023–24", "2025–26")
    groups = {
        "3+ вспышек за 14д": d["вспышек 14д"] >= 3,
        "3+ вспышек за 30д": d["вспышек 30д"] >= 3,
        "6+ вспышек за 30д": d["вспышек 30д"] >= 6,
        "фандинг > ×6 за 7д": d["макс фандинг 7д %"] > 0.06,
        "без вспышек за 30д": d["вспышек 30д"] == 0,
        "все": pd.Series(True, index=d.index),
    }
    cols = [c for c in d.columns if c.count("/") == 2 and not c.startswith("часов")]
    out = ["# L3: тейк для сигналов со вспышками фандинга", "",
           "Пересчёт по часовым свечам: вход по открытию часа сигнала, если в одном часе стоп и тейк — стоп, комиссия 0,1%. "
           "Сейчас у бота: стоп 10 / тейк 20 / 7 дней.", "",
           f"Сверка: по 20/10/7 дней здесь в среднем {d['10/20/7'].mean():+.2f}% на сделку, в l3_delay — {d['pnl 0'].mean():+.2f}%.", ""]
    for gn, m in groups.items():
        g = d[m]
        if len(g) < 10:
            continue
        rows = []
        for col in cols:
            st, tk, dd = col.split("/")
            r = {"стоп / тейк / дней": col}
            for p in ("2023–24", "2025–26"):
                x = g[g["период"] == p][col]
                r[f"сделок {p}"] = len(x)
                r[f"в среднем {p}"] = pct(x.mean()) if len(x) else "—"
                r[f"в плюсе {p}"] = f"{(x > 0).mean() * 100:.0f}%" if len(x) else "—"
            for y in (2025, 2026):
                x = g[g["год"] == y][col]
                r[str(y)] = pct(x.mean()) if len(x) else "—"
            r["_s"] = g[g["период"] == "2025–26"][col].mean()
            rows.append(r)
        t = pd.DataFrame(rows)
        cur = t[t["стоп / тейк / дней"] == "10/20/7"]
        top = t.sort_values("_s", ascending=False).head(8)
        t2 = pd.concat([cur, top]).drop_duplicates("стоп / тейк / дней").drop(columns="_s")
        # таблица по тейкам при стопе 10 и 7/14 днях
        tk_rows = []
        for dd in (7, 14):
            for tk in TAKES:
                col = f"10/{tk}/{dd}"
                x = g[g["период"] == "2025–26"][col]
                y = g[g["период"] == "2023–24"][col]
                tk_rows.append({"тейк": f"{tk}%", "дней": dd,
                                "2025–26 в среднем": pct(x.mean()), "2025–26 тейков": f"{(x >= tk - 1).mean() * 100:.0f}%",
                                "2023–24 в среднем": pct(y.mean()) if len(y) else "—"})
        reach = []
        for u in UPS:
            for p in ("2023–24", "2025–26"):
                x = g[g["период"] == p]["рост до −10% (30д)"]
                if len(x):
                    reach.append({"дошла до": f"+{u}%", "период": p, "доля": f"{(x >= u).mean() * 100:.0f}%", "сделок": len(x)})
        out += [f"## {gn} (сделок {len(g)})", "",
                "Стоп 10%, разные тейки:", "", pd.DataFrame(tk_rows).to_markdown(index=False), "",
                "Текущий 10/20/7 и лучшие 8 вариантов по 2025–26:", "", t2.to_markdown(index=False), "",
                "Как часто цена доходила до +X% раньше, чем до −10% (за 30 дней):", "",
                pd.DataFrame(reach).pivot(index="дошла до", columns="период", values="доля").reindex([f"+{u}%" for u in UPS]).to_markdown(), ""]
    d.to_csv(f"{DIR}/l3_flash_tp_trades.csv.gz", index=False)
    open(f"{DIR}/l3_flash_tp_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
