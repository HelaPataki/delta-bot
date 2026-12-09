"""
СТАКАН (глубина, архив Binance bookDepth) — 09.12.2026.

Данные: снимки стакана фьючерса каждые ~30 с: сколько денег ($) стоит на покупку в пределах −1…−5% от цены и на продажу
в пределах +1…+5% (накопительно). Отдельных заявок нет — только суммы по уровням.
Признаки по часу (медиана снимков за час):
  продажи до +1/+2/+5% и покупки до −1/−2/−5% — в $ и в долях суточного оборота;
  перекос = покупки / продажи (на 2% и 5%): >1 — снизу «толще», чем сверху.

KIND=l3     — сигналы L3 (oos2, 2023–2026): как стакан в момент сигнала связан с итогом сделки.
KIND=pumps  — пампы 2026 (цена +40% за 24 ч): что было в стакане ДО начала пампа (за 72 ч … 0 ч), по сравнению
              с обычными днями тех же монет (5 случайных дней, далеко от пампов). Ищем подсказку и как рано она видна.
MODE=shard → combine.
"""

import datetime as dt
import glob
import io
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import tradfi
import vp_break as VB

KIND = os.environ.get("KIND", "l3")
OUT = f"results/book_{KIND}"
H = 3_600_000
LEVELS = (1, 2, 5)


_book = {}


def book_day(sym, d):
    k = (sym, d)
    if k in _book:
        return _book[k]
    url = f"{Hst.ARCHIVE}/data/futures/um/daily/bookDepth/{sym}/{sym}-bookDepth-{d:%Y-%m-%d}.zip"
    r = Hst.get(url)
    out = None
    if r is not None and r.status_code == 200:
        try:
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                df = pd.read_csv(z.open(z.namelist()[0]))
            df.columns = [c.strip().lower() for c in df.columns]
            ts = pd.to_datetime(df["timestamp"], utc=True)
            ms = (ts - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1ms")       # не зависит от точности даты
            df["h"] = ms.astype("int64") // H * H
            df["p"] = pd.to_numeric(df["percentage"], errors="coerce").round(1).astype(float)
            df["n"] = pd.to_numeric(df["notional"], errors="coerce")
            out = df.groupby(["h", "p"])["n"].median().unstack()       # час × уровень (накопительно)
        except Exception as e:  # noqa: BLE001
            print(sym, d, "bookDepth:", repr(e), file=sys.stderr, flush=True)
    if os.environ.get("BOOK_DEBUG") and len(_book) < 2:
        print("DEBUG", url, getattr(r, "status_code", None), None if out is None else (out.shape, list(out.columns)[:12],
              list(out.index[:2])), flush=True)
    if len(_book) > 300:
        _book.pop(next(iter(_book)))
    _book[k] = out
    return out


def feats_at(sym, hour_ms, vol24):
    d = dt.datetime.fromtimestamp(hour_ms / 1000, dt.timezone.utc).date()
    b = book_day(sym, d)
    if b is None or hour_ms not in b.index:
        return None
    row = b.loc[hour_ms]
    f = {}
    for lv in LEVELS:
        a, bd = row.get(float(lv)), row.get(float(-lv))
        if a is None or bd is None or not np.isfinite(a) or not np.isfinite(bd):
            return None
        f[f"продажи до +{lv}% $"] = a
        f[f"покупки до −{lv}% $"] = bd
        if vol24 and vol24 > 0:
            f[f"продажи +{lv}% / оборот"] = a / vol24
            f[f"покупки −{lv}% / оборот"] = bd / vol24
    f["перекос 2%"] = f["покупки до −2% $"] / f["продажи до +2% $"]
    f["перекос 5%"] = f["покупки до −5% $"] / f["продажи до +5% $"]
    return f


def kl1h(sym, d0, d1):
    k = VB.monthly(sym, "1h", Hst.months(d0, d1))
    if k is None or k.empty:
        return None
    k = k.set_index(k.open_time.astype("int64"))
    k["vol24"] = k.quote_volume.rolling(24).sum()
    return k


# ---------------- L3 ----------------
def l3_coin(args):
    sym, g = args
    d0 = pd.Timestamp(int(g["T"].min()), unit="ms").date() - dt.timedelta(days=2)
    d1 = pd.Timestamp(int(g["T"].max()), unit="ms").date()
    k = kl1h(sym, d0, d1)
    rows = []
    for _, r in g.iterrows():
        T = int(r["T"]) // H * H
        vol = k.vol24.get(T - H) if k is not None else None
        f = feats_at(sym, T - H, vol)                      # последний полный час перед сигналом
        if os.environ.get("BOOK_DEBUG") and not rows and not f:
            print("DEBUG miss", sym, T - H, flush=True)
        if f:
            rows.append({"монета": sym, "T": T, "год": pd.Timestamp(T, unit="ms").year, "итог %": r["родной итог %"], **f})
    return rows


# ---------------- пампы ----------------
def pump_coin(sym):
    k = kl1h(sym, dt.date(2025, 12, 1), dt.date(2026, 11, 30))
    if k is None or len(k) < 500:
        return []
    k = k[k.index >= pd.Timestamp("2026-01-01").value // 10**6]
    t, c, lo = k.index.to_numpy(), k.close.to_numpy(), k.low.to_numpy()
    events, last = [], -10**18
    for i in range(24, len(t)):
        if t[i] - t[i - 24] != 24 * H:
            continue
        j0 = i - 24 + int(np.argmin(lo[i - 24:i + 1]))
        if c[i] / lo[j0] - 1 < 0.40 or t[i] - last < 7 * 24 * H:
            continue
        last = t[i]
        events.append((int(t[j0]), int(t[i]), (c[i] / lo[j0] - 1) * 100))
    if not events:
        return []
    rows = []
    for S, P, size in events:                              # S — начало пампа (минимум перед ним), P — +40% достигнуто
        for off in (-72, -48, -24, -12, -6, -3, -2, -1, 0):
            h = S + off * H
            f = feats_at(sym, h, k.vol24.get(h))
            if f:
                rows.append({"тип": "памп", "монета": sym, "S": S, "часов до начала": -off,
                             "памп %": round(size), "до +40% за ч": (P - S) // H, **f})
    rng = np.random.default_rng(abs(hash(sym)) % 2**32)
    far = [x for x in t[::24] if all(abs(x - S) > 10 * 24 * H for S, _, _ in events)]
    for x in rng.choice(far, size=min(5, len(far)), replace=False) if far else []:
        for hh in range(0, 24, 3):
            h = int(x) + hh * H
            f = feats_at(sym, h, k.vol24.get(h))
            if f:
                rows.append({"тип": "обычный день", "монета": sym, "S": int(x), "часов до начала": None, **f})
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    R = []
    if KIND == "l3":
        b = pd.read_csv("results/oos2/oos2_signals.csv.gz")
        b = b[b["стратегия"] == "L3"].rename(columns={"вход": "T"})
        jobs = [(s, g) for s, g in b.groupby("монета")][k_::n_]
        fn = l3_coin
    else:
        jobs = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI][k_::n_]
        fn = pump_coin

    def work(a):
        try:
            return fn(a)
        except Exception as e:  # noqa: BLE001
            print(a if isinstance(a, str) else a[0], repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, jobs)):
            R += r
            if n % 25 == 0:
                print(f"{n}/{len(jobs)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


FEAT = ["перекос 2%", "перекос 5%", "продажи +2% / оборот", "продажи +5% / оборот", "покупки −2% / оборот",
        "покупки −5% / оборот", "продажи до +2% $", "покупки до −2% $"]


def combine_l3(A):
    out = ["# Стакан в момент сигнала L3", "", __doc__.strip(), "", f"Сигналов со стаканом: {len(A)} из 633.", ""]
    for col in FEAT[:6]:
        x = A.dropna(subset=[col]).copy()
        x["к"] = pd.qcut(x[col], 5, duplicates="drop")
        rows = []
        for k, g in x.groupby("к", observed=True):
            r = {col: str(k), "сделок": len(g), "средний %": round(g["итог %"].mean(), 2),
                 "в плюсе": f"{(g['итог %'] > 0).mean() * 100:.0f}%"}
            for y in (2023, 2024, 2025, 2026):
                v = g[g["год"] == y]["итог %"]
                r[str(y)] = f"{v.mean():+.2f} ({len(v)})" if len(v) else "—"
            rows.append(r)
        out += [f"## {col} (пятые части)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    return out


def combine_pumps(A):
    P, C = A[A["тип"] == "памп"], A[A["тип"] == "обычный день"]
    out = ["# Стакан ДО пампа (+40% за 24 ч), 2026", "", __doc__.strip(), "",
           f"Пампов со стаканом: {P.groupby(['монета', 'S']).ngroups}, монет: {P['монета'].nunique()}; "
           f"обычных часов для сравнения: {len(C)}.", "",
           "Ячейка: медиана отношения «значение до пампа / обычное значение этой же монеты» (1,00 — как обычно; "
           "1,50 — в полтора раза больше обычного). В скобках — доля пампов, где отношение > 1.", ""]
    base = C.groupby("монета")[FEAT].median()
    rows = []
    for col in FEAT:
        r = {"признак": col}
        for hh in (72, 48, 24, 12, 6, 3, 2, 1, 0):
            x = P[P["часов до начала"] == hh]
            ratio = (x[col].to_numpy() / base.reindex(x["монета"])[col].to_numpy())
            ratio = ratio[np.isfinite(ratio)]
            r[f"−{hh} ч" if hh else "начало"] = f"{np.median(ratio):.2f} ({(ratio > 1).mean() * 100:.0f}%)" if len(ratio) else "—"
        rows.append(r)
    out += ["## Как менялся стакан перед пампом", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # можно ли этим ловить: доля обычных часов, где признак так же «необычен»
    rows = []
    for col in FEAT[:6]:
        for hh in (24, 6, 1):
            x = P[P["часов до начала"] == hh]
            rp = (x[col].to_numpy() / base.reindex(x["монета"])[col].to_numpy())
            rc = (C[col].to_numpy() / base.reindex(C["монета"])[col].to_numpy())
            rp, rc = rp[np.isfinite(rp)], rc[np.isfinite(rc)]
            if len(rp) < 10:
                continue
            for q in (0.1, 0.9):
                thr = np.quantile(rc, q)
                hit = (rp <= thr).mean() if q < 0.5 else (rp >= thr).mean()
                rows.append({"признак": col, "за": f"{hh} ч", "порог (как у 10% обычных часов)": ("≤ " if q < 0.5 else "≥ ") + f"{thr:.2f}",
                             "доля пампов за порогом": f"{hit * 100:.0f}%", "у обычных часов": "10%"})
    out += ["## Ловится ли памп: сколько пампов выходят за порог, за который выходят лишь 10% обычных часов", "",
            "Если пампов за порогом заметно больше 10% (например 30–40%), признак — подсказка.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    return out


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    out = combine_l3(A) if KIND == "l3" else combine_pumps(A)
    A.to_csv(f"{OUT}/book_{KIND}_all.csv.gz", index=False)
    with open(f"{OUT}/book_{KIND}_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
