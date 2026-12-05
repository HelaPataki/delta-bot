"""
Пробой VAL дневного профиля — ШОРТ: проверка на 2022–2024 и фильтр рынка (05.12.2026).
Сигналы и выходы — как в vp_break.py (профиль 00:00–22:00 Киев, 300 строк, VA 70%; две часовые свечи подряд
закрылись ниже VAL → шорт по закрытию второй; W = ширина value area, не меньше 1%; до 48 ч; комиссия 0,1%).
Считаем 2022–2026 по годам: 2022 — падение, 2023 — рост, 2024 — смешанный, 2025–26 — падение альтов.
ФИЛЬТР РЫНКА: шорт только если BTC (дневное закрытие накануне) ниже своей 50-дневной средней.
СВЯЗКА: вместе с 4 ботами (сделки oos2: 2023–24 только L3 + листинг, 2025 и 2026 все 4), 4 общих слота, x2;
  шорт пробоя занимает не больше 1 или 2 слотов.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import supertrend as ST
import tradfi
import vp_break as X

OUT = "results/vp_break2"
X.D0 = dt.date(2021, 12, 1)
X.T0 = pd.Timestamp("2022-01-01", tz=X.KY)
VARS = ("1:1", "тейк 2W")
YEARS = ("2022", "2023", "2024", "2025", "2026")


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(ST.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return [r for r in X.coin(s) if r["сторона"] == -1]
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: шортов {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def btc_filter(A):
    months = list(Hst.months(X.D0 - dt.timedelta(days=90), dt.datetime.now(dt.timezone.utc).date()))
    b = X.monthly("BTCUSDT", "1d", months)
    b["ma50"] = b.close.rolling(50).mean()
    b["ниже"] = b.close < b.ma50
    ct = (b.open_time + 86400000).to_numpy().astype("int64")          # время закрытия дневки
    j = np.searchsorted(ct, A["t"].to_numpy().astype("int64"), side="right") - 1
    return np.where(j >= 0, b["ниже"].to_numpy()[np.clip(j, 0, None)], False)


def sim(x, start, cap=None, slots=4):
    x = x.sort_values("вход")
    eq, open_, busy, taken, peak, mdd, curve = 100.0, [], set(), 0, 100.0, 0.0, []

    def close_upto(tt):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in open_ if o[0] <= tt], key=lambda z: z[0]):
            eq += o[3] * 2 * o[2] / 100
            busy.discard(o[1])
            open_.remove(o)
            peak = max(peak, eq)
            mdd = max(mdd, (1 - eq / peak) * 100)
            curve.append((o[0], eq))

    for tt, sym, s, p, ex in zip(x["вход"], x["монета"], x["стратегия"], x["итог"], x["выход"]):
        close_upto(tt)
        if len(open_) >= slots or sym in busy or eq <= 1:
            continue
        if cap is not None and s == "vp" and sum(o[4] == "vp" for o in open_) >= cap:
            continue
        open_.append((ex, sym, p, eq / slots, s))
        busy.add(sym)
        taken += 1
    close_upto(10**15)
    if not curve:
        return {"сделок": 0}
    cv = pd.DataFrame(curve, columns=["t", "eq"])
    cv["m"] = pd.to_datetime(cv.t, unit="ms").dt.to_period("M")
    me = cv.groupby("m").eq.last()
    me = me.reindex(pd.period_range(pd.Timestamp(start).to_period("M"), me.index.max(), freq="M")).ffill().fillna(100)
    mret = me.pct_change().fillna(me.iloc[0] / 100 - 1) * 100
    days = max(1, (cv.t.max() - pd.Timestamp(start).value // 10**6) / 864e5)
    return {"сделок": taken, "$100 → $": round(eq), "≈ % в день": round(((eq / 100) ** (1 / days) - 1) * 100, 2),
            "макс. просадка %": round(mdd, 1), "худший месяц %": round(mret.min(), 1),
            "месяцев в плюсе": f"{(mret > 0).sum()} из {len(mret)}"}


def vp_rows(x, var):
    return pd.DataFrame({"стратегия": "vp", "монета": x["symbol"], "вход": x["t"], "итог": x[var],
                         "выход": x[var + " выход"]}).dropna()


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["день"].str[:4]
    A["BTC ниже MA50"] = btc_filter(A)
    A["кв"] = pd.to_datetime(A["t"], unit="ms").dt.to_period("Q").astype(str)
    groups = {"оборот ≥ $100M": A["оборот 24ч $"] >= 100e6, "все ≥ $20M": A.index == A.index}
    out = ["# Шорт на пробое VAL: 2022–2026, фильтр рынка, связка с ботами", "", __doc__.strip(), "",
           f"Шортов: {len(A)}, монет: {A.symbol.nunique()}.", ""]

    rows = []
    for g, m in groups.items():
        for flt in ("без фильтра", "BTC < MA50", "BTC > MA50"):
            for yr in YEARS:
                x = A[m & (A["год"] == yr)]
                if flt == "BTC < MA50":
                    x = x[x["BTC ниже MA50"]]
                elif flt == "BTC > MA50":
                    x = x[~x["BTC ниже MA50"]]
                r = {"монеты": g, "фильтр": flt, "год": yr, "n": len(x)}
                for v in VARS:
                    r[f"{v}: ср. %"] = round(x[v].mean(), 3) if len(x) else np.nan
                    r[f"{v}: +%"] = round((x[v] > 0).mean() * 100) if len(x) else np.nan
                rows.append(r)
    out += ["## 1. Средний итог сделки по годам", "", pd.DataFrame(rows).to_markdown(index=False), ""]

    big = A[groups["оборот ≥ $100M"]]
    q = big.groupby("кв")[list(VARS)].mean().round(2)
    q["n"] = big.groupby("кв").size()
    qf = big[big["BTC ниже MA50"]].groupby("кв")["тейк 2W"].mean().round(2)
    q["тейк 2W с фильтром"] = qf
    out += ["## 2. По кварталам (оборот ≥ $100M)", "", q.to_markdown(), ""]

    rows = []
    for yr in YEARS:
        start = f"{yr}-01-01"
        for flt in ("без фильтра", "BTC < MA50"):
            x = big[big["год"] == yr]
            if flt == "BTC < MA50":
                x = x[x["BTC ниже MA50"]]
            for v in VARS:
                rows.append({"год": yr, "фильтр": flt, "выход": v, **sim(vp_rows(x, v), start)})
    out += ["## 3. Только шорт пробоя: $100, 4 слота, x2 (оборот ≥ $100M)", "", pd.DataFrame(rows).to_markdown(index=False), ""]

    bots = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    bots = bots.rename(columns={"родной итог %": "итог", "родной выход": "выход"})[
        ["стратегия", "монета", "вход", "итог", "выход", "период"]]
    rows = []
    for per, a, b in (("2023–2024", "2023-01-01", "2025-01-01"), ("2025", "2025-01-01", "2026-01-01"),
                      ("2026", "2026-01-01", "2027-01-01")):
        ta, tb = pd.Timestamp(a).value // 10**6, pd.Timestamp(b).value // 10**6
        bx = bots[bots["период"] == per]
        rows.append({"период": per, "вариант": "4 бота (сейчас)", **sim(bx, a)})
        for flt in ("без фильтра", "BTC < MA50"):
            x = big[(big["t"] >= ta) & (big["t"] < tb)]
            if flt == "BTC < MA50":
                x = x[x["BTC ниже MA50"]]
            for cap in (1, 2):
                z = pd.concat([bx, vp_rows(x, "тейк 2W")])
                rows.append({"период": per, "вариант": f"+ шорт пробоя ({flt}), ≤ {cap} слот", **sim(z, a, cap)})
    out += ["## 4. Связка: 4 бота + шорт пробоя (тейк 2W, оборот ≥ $100M), 4 общих слота, x2", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]

    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/vp_break2_all.csv.gz", index=False)
    with open(f"{OUT}/vp_break2_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
