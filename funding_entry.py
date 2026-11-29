"""
Вспышки фандинга: (1) сузить выбор и найти точный вход; (2) фильтр для лонга после огромного всплеска объёма.

Часть 1. Сигналы из funding_trade (3 и 6 вспышек за 14 дней, монеты с фандингом раз в 4 ч). Для каждого считаем
на момент сигнала: где цена относительно минимума 14 дней, изменение цены за 7 дней, L/S толпы.
Входы:
  сразу        — по открытию свечи сигнала (как в funding_trade);
  пробой 7д    — ждём до 7 дней первое закрытие 4h-свечи выше максимума 7 дней до сигнала, вход по открытию следующей;
  пробой 3д    — то же с максимумом 3 дней.
Сетка стоп 8/10/15/20/нет × тейк 20/30/50/100 × 14/30 дней (если в одной свече стоп и тейк — считаем стоп), комиссия 0,1%.

Часть 2. Сделки из vol_spike_exit (лонг через 24 ч после всплеска ×10, тейк 50 / стоп 20 и др.): сколько вспышек
фандинга было за 14 и 30 дней до всплеска — и как от этого зависит результат.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402

DIR = "results/funding_entry"
SIG = "results/funding_trade/trades.csv.gz"
SPK = "results/vol_spike_exit/trades.csv.gz"
H, D = 3600 * 1000, 24 * 3600 * 1000
FEE = 0.1
STOPS = (8, 10, 15, 20, 0)
TAKES = (20, 30, 50, 100)
DAYS = (14, 30)
ENTRIES = {"сразу": 0, "пробой 7д": 42, "пробой 3д": 18}


def flashes(f):
    x = f.copy()
    x["t"] = (x.t // H) * H
    x = x.drop_duplicates("t").reset_index(drop=True)
    hi = (x.rate8 >= PF.X2).to_numpy()
    norm = (x.rate8 < PF.NORM_HI).to_numpy()
    tc = [int(x.t.iloc[i + 1]) for i in range(1, len(x) - 1) if hi[i] and norm[i - 1] and norm[i + 1]]
    return np.array(tc, dtype=np.int64)


def grid(o, h, l, c, j):
    if j + 180 > len(o):
        return None
    e = o[j]
    hh, ll = h[j:j + 180] / e * 100 - 100, l[j:j + 180] / e * 100 - 100
    r = {}
    for st in STOPS:
        hs = np.flatnonzero(ll <= -st) if st else np.array([], int)
        for tk in TAKES:
            ht = np.flatnonzero(hh >= tk)
            for d in DAYS:
                m = d * 6
                si = hs[hs < m][0] if (hs < m).any() else 10**9
                ti = ht[ht < m][0] if (ht < m).any() else 10**9
                if si <= ti and si < 10**9:
                    v = -st
                elif ti < 10**9:
                    v = tk
                else:
                    v = c[j + m - 1] / e * 100 - 100
                r[f"{st}/{tk}/{d}"] = v - FEE
    return r


def part1(sym, sg):
    df = Hst.load_klines(sym, "4h")
    if df is None or len(df) < 200:
        return []
    ot = df.open_time.to_numpy().astype(np.int64)
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    days = {dt.datetime.fromtimestamp(int(t) / 1000, dt.timezone.utc).date() for t in sg.t_sig}
    days |= {d - dt.timedelta(days=1) for d in days}
    met = PL.metrics(sym, days)
    LS = PL.AsOf(met, "glob")
    out = []
    for r in sg.itertuples():
        i = int(np.searchsorted(ot, int(r.t)))
        if i < 90 or i >= len(ot):
            continue
        base = {"symbol": sym, "t": int(ot[i]), "N": int(r.N),
                "цена от мин 14д %": (c[i - 1] / l[i - 84:i].min() - 1) * 100,
                "цена за 7д %": (c[i - 1] / c[i - 43] - 1) * 100,
                "LS": LS.at(int(r.t_sig), 3 * H)}
        for name, n in ENTRIES.items():
            if n == 0:
                j = i
            else:
                lvl = h[i - n:i].max()
                hit = np.flatnonzero(c[i:i + 42] > lvl)
                if not len(hit):
                    continue
                j = i + int(hit[0]) + 1
            g = grid(o, h, l, c, j)
            if g is None:
                continue
            out.append({**base, "вход": name, "t_вход": int(ot[j]), "ждали дней": (j - i) / 6, **g})
    return out


def part2(sym, sp, f):
    fl = flashes(f) if f is not None else np.array([], np.int64)
    out = []
    for r in sp.itertuples():
        t0 = int(r.t) + 4 * H
        out.append({"symbol": sym, "t": int(r.t),
                    "вспышек 14д": int(((fl > t0 - 14 * D) & (fl <= t0)).sum()),
                    "вспышек 30д": int(((fl > t0 - 30 * D) & (fl <= t0)).sum()),
                    "интервал ч": float(f.hours[f.t <= t0].iloc[-1]) if f is not None and (f.t <= t0).any() else np.nan})
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    sig = pd.read_csv(SIG, usecols=["symbol", "t", "N", "t_sig", "интервал ч"])
    sig = sig[(sig.N >= 3) & (sig["интервал ч"] <= 4)]
    spk = pd.read_csv(SPK, usecols=["symbol", "t"])
    syms = sorted(set(sig.symbol) | set(spk.symbol))[k_::n_]
    r1, r2 = [], []
    for n, s in enumerate(syms):
        try:
            if (sig.symbol == s).any():
                r1 += part1(s, sig[sig.symbol == s])
            if (spk.symbol == s).any():
                r2 += part2(s, spk[spk.symbol == s], PF.funding_full(s))
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: {len(r1)} / {len(r2)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(r1).to_csv(f"{DIR}/parts/a{k_}.csv.gz", index=False)
    pd.DataFrame(r2).to_csv(f"{DIR}/parts/b{k_}.csv.gz", index=False)


def pct(v):
    return "—" if v != v else f"{v:+.2f}%"


def win(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


def rd(p):
    fs = [pd.read_csv(x) for x in glob.glob(f"{DIR}/parts/{p}*.csv.gz") if os.path.getsize(x) > 30]
    return pd.concat(fs, ignore_index=True).copy() if fs else pd.DataFrame()


SHOW = ["8/30/30", "8/50/30", "10/30/14", "10/50/30", "10/100/30", "15/50/30", "20/50/30", "0/50/30"]


def lab(col):
    st, tk, d = col.split("/")
    return f"{'нет' if st == '0' else st}/{tk}/{d}"


def combine():
    a, b = rd("a"), rd("b")
    out = ["# Вспышки фандинга: точный вход и фильтр для лонга после всплеска", ""]
    # ---------- часть 1 ----------
    a["год"] = pd.to_datetime(a.t, unit="ms").dt.year
    a["период"] = np.where(a["год"] <= 2024, "2022–24", "2025–26")
    a["мес"] = pd.to_datetime(a.t, unit="ms").dt.to_period("M")
    a.drop(columns=[c for c in a.columns if c.count("/") == 2]).to_csv(f"{DIR}/signals.csv.gz", index=False)
    gcols = [c for c in a.columns if c.count("/") == 2]
    filters = {
        "все": pd.Series(True, index=a.index),
        "цена ≤ +15% от мин 14д": a["цена от мин 14д %"] <= 15,
        "цена ≤ +30% от мин 14д": a["цена от мин 14д %"] <= 30,
        "цена > +30% от мин 14д": a["цена от мин 14д %"] > 30,
        "толпа ≤ 0,8": a.LS <= 0.8,
        "толпа ≤ 1,0": a.LS <= 1.0,
        "толпа > 1,3": a.LS > 1.3,
        "цена ≤ +30% и толпа ≤ 1,0": (a["цена от мин 14д %"] <= 30) & (a.LS <= 1.0),
        "цена ≤ +15% и толпа ≤ 0,8": (a["цена от мин 14д %"] <= 15) & (a.LS <= 0.8),
    }
    out += ["## Часть 1. Сузить выбор и найти вход (монеты с фандингом раз в 4 ч)", "",
            "Стоп / тейк / дней — % цены. «Лучший со стопом ≤ 10%» выбран по 2022–24, рядом — как он прошёл 2025–26.", ""]
    for n in (3, 6):
        for ent in ENTRIES:
            rows = []
            for fn, m in filters.items():
                g = a[m & (a.N == n) & (a["вход"] == ent)]
                e, l_ = g[g["период"] == "2022–24"], g[g["период"] == "2025–26"]
                if len(g) < 20:
                    continue
                r = {"фильтр": fn, "сделок 22–24": len(e), "сделок 25–26": len(l_),
                     "в месяц 25–26": f"{l_.groupby('мес').size().mean():.0f}" if len(l_) else "—"}
                for col in ("8/50/30", "10/50/30", "0/50/30"):
                    r[f"{lab(col)} 22–24"] = f"{pct(e[col].mean())} ({win(e[col])})"
                    r[f"{lab(col)} 25–26"] = f"{pct(l_[col].mean())} ({win(l_[col])})"
                tight = [c for c in gcols if c.split("/")[0] in ("8", "10")]
                if len(e) >= 15:
                    best = max(tight, key=lambda c: e[c].mean())
                    r["лучший со стопом ≤ 10%"] = (f"{lab(best)}: {pct(e[best].mean())} ({win(e[best])}) → "
                                                   f"{pct(l_[best].mean())} ({win(l_[best])})")
                rows.append(r)
            if rows:
                out += [f"### {n} вспышек, вход «{ent}»", "", pd.DataFrame(rows).fillna("—").to_markdown(index=False), ""]
    # подробно по самому строгому варианту
    for n in (3, 6):
        for ent in ("пробой 7д", "пробой 3д"):
            for fn in ("цена ≤ +30% и толпа ≤ 1,0", "цена ≤ +15% и толпа ≤ 0,8"):
                g = a[filters[fn] & (a.N == n) & (a["вход"] == ent)]
                if len(g) < 30:
                    continue
                rows = []
                for col in SHOW + ["8/20/14", "10/20/14", "10/30/30"]:
                    r = {"стоп / тейк / дней": lab(col)}
                    for p in ("2022–24", "2025–26"):
                        x = g[g["период"] == p][col]
                        r[f"{p} в среднем"], r[f"{p} в плюсе"] = pct(x.mean()), win(x)
                    for y in range(2023, 2027):
                        r[str(y)] = pct(g[g["год"] == y][col].mean())
                    rows.append(r)
                out += [f"### Подробно: {n} вспышек, «{ent}», {fn} (сделок {len(g)})", "",
                        pd.DataFrame(rows).to_markdown(index=False), ""]
    # ---------- часть 2 ----------
    sp = pd.read_csv(SPK)
    d = sp.merge(b, on=["symbol", "t"], how="inner")
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    out += ["## Часть 2. Лонг после огромного всплеска: были ли вспышки фандинга до всплеска", "",
            f"Сделок: {len(d)} (толпа на всплеске ≤ 1,2). Результат — % цены на сделку, в скобках — доля в плюсе.", ""]
    rules = [c[:-4] for c in sp.columns if c.endswith(" | %")]
    for ls_th in (1.2, 1.0):
        for col_f in ("вспышек 14д", "вспышек 30д"):
            g = d[d.LS <= ls_th]
            bins = pd.cut(g[col_f], [-1, 0, 2, 5, 999], labels=["0", "1–2", "3–5", "6+"])
            rows = []
            for bn in ["0", "1–2", "3–5", "6+"]:
                x = g[bins == bn]
                if not len(x):
                    continue
                r = {col_f: bn, "сделок 22–24": int((x["период"] == "2022–24").sum()),
                     "сделок 25–26": int((x["период"] == "2025–26").sum())}
                for rule in ("ТЕЙК 50 / СТОП 20", "ТЕЙК 30 / СТОП 20", "ТЕЙК 100 / СТОП 30"):
                    if f"{rule} | %" in x:
                        for p in ("2022–24", "2025–26"):
                            v = x[x["период"] == p][f"{rule} | %"]
                            r[f"{rule} {p}"] = f"{pct(v.mean())} ({win(v)})" if len(v) else "—"
                rows.append(r)
            out += [f"### Толпа ≤ {ls_th:g}, {col_f}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    d.to_csv(f"{DIR}/spike_flashes.csv.gz", index=False)
    del rules
    open(f"{DIR}/funding_entry_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
