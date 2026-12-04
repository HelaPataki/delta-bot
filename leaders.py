"""
Лидер сектора и догоняющие (идея 03.12.2026): если одна монета сектора резко выросла, догоняют ли остальные?

ДАННЫЕ: 1h-свечи всех USDT-перпетуалов 2024-01 … 2026-11; секторы — категории CoinGecko (как в pairs.py),
  без слишком широких («экосистемы», «биржевые токены», «инфраструктура»).
СОБЫТИЕ (по закрытию часа): монета сектора (оборот ≥ $10M в сутки) выросла за 4 ч на ≥ X% (X = 10 / 20%),
  «строгий лидер» (после замечания Анастасии про VVV 25.06 — это был отскок после пролива, а не рывок):
  дополнительно закрытие выше максимума прошлых 14 дней, закрытие в верхних 30% диапазона этих 4 ч (без длинной
  верхней тени) и объём за 4 ч ≥ 3× обычного (среднее за 7 дней); при падении — зеркально;
  «тихое накопление 24ч / 48ч»: рост за 24 / 48 ч на ≥ X%, но плавный — ни один час не дал больше трети
  этого роста, и закрытие у максимума окна (в верхних 30%); догоняющие — сдвинулись за то же окно меньше X/3;
  а остальные монеты сектора — в медиане меньше чем на X/3 (ещё «не поехали»). В секторе — не чаще раза в 24 ч.
  Зеркально: лидер упал на ≥ X%, остальные ещё нет.
ДОГОНЯЮЩИЕ: другие монеты сектора с оборотом ≥ $5M в сутки, которые за те же 4 ч сдвинулись меньше чем на 3%
  в сторону лидера. Сортируем по корреляции с лидером за 30 дней (часовые доходности).
ЧТО ДАЛЬШЕ (вход по открытию следующего часа): ход догоняющих за 1 / 4 / 12 / 24 / 72 ч — и «минус рынок»
  (средний ход всех ликвидных монет за то же время), чтобы отделить эффект сектора от общего движения.
СДЕЛКА: лонг (при падении лидера — шорт) 1 самой коррелированной / топ-3 / всех догоняющих поровну;
  тейк 5 / 10 / 20%, стоп 5 / 10%, держим 24 / 72 ч. Комиссия 0,1%; фандинг не учтён (сделки короткие).
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import glob
import itertools
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pairs as PR
import premium_spot as PS
import tradfi

OUT = "results/leaders"
T0 = pd.Timestamp("2024-01-01").value // 10**6
XS = (10, 20)
TAKES, STOPS, HOLDS = (5, 10, 20), (5, 10), (24, 72)
FEE = 0.1
SKIP = {"Solana Ecosystem", "Bitcoin Ecosystem", "Exchange-based Tokens", "Infrastructure"}


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(PS.STABLE)][k_::n_]
    out = []

    def work(s):
        try:
            k = PS.series("data/futures/um", s, "klines")
            if k is None or len(k) < 24 * 30:
                return None
            k = k[k.index >= T0 - 31 * 24 * 3600 * 1000]
            return k.assign(symbol=s).reset_index()
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return None

    with ThreadPoolExecutor(4) as ex:
        for n, f in enumerate(ex.map(work, syms)):
            if f is not None:
                out.append(f)
            if n % 20 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.concat(out).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)
    if k_ == 0:
        PR.OUT = OUT
        PR.sectors()


def combine():
    K = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    sect = json.load(open(f"{OUT}/parts/sectors.json"))
    piv = {x: K.pivot_table(index="t", columns="symbol", values=x) for x in ("o", "h", "l", "c", "qv")}
    O, Hh, L, C, QV = (piv[x] for x in ("o", "h", "l", "c", "qv"))
    syms = list(C.columns)
    t = C.index.to_numpy().astype("int64")
    turn = (QV.rolling(24 * 7, min_periods=24).sum() / 7).to_numpy()
    R4 = (C / C.shift(4) - 1).to_numpy() * 100
    RW = {"обычный": R4, "строгий": R4}
    MAXH, POSW = {}, {}
    for w in (24, 48):
        RW[f"тихий {w}ч"] = (C / C.shift(w) - 1).to_numpy() * 100
        r1 = (C / C.shift(1) - 1) * 100
        MAXH[(w, 1)] = r1.rolling(w).max().to_numpy()
        MAXH[(w, -1)] = (-r1).rolling(w).max().to_numpy()
        hw, lw = Hh.rolling(w).max(), L.rolling(w).min()
        POSW[w] = ((C - lw) / (hw - lw).where(hw > lw)).to_numpy()
    R1 = (C / C.shift(1) - 1)
    o, hh, ll = O.to_numpy(), Hh.to_numpy(), L.to_numpy()
    mkt_r = R1.where(turn >= 5e6).mean(axis=1).fillna(0).to_numpy()
    mkt_idx = np.cumprod(1 + mkt_r)
    groups = {}
    for i, s in enumerate(syms):
        for g in sect.get(PR.base(s), []):
            if g not in SKIP:
                groups.setdefault(g, []).append(i)
    groups = {g: v for g, v in groups.items() if len(v) >= 4}
    print("секторов:", len(groups), {g: len(v) for g, v in groups.items()}, flush=True)
    R1n = R1.to_numpy()
    n = len(t)
    HI14 = Hh.rolling(24 * 14, min_periods=24 * 7).max().shift(4).to_numpy()
    LO14 = L.rolling(24 * 14, min_periods=24 * 7).min().shift(4).to_numpy()
    H4, L4 = Hh.rolling(4).max().to_numpy(), L.rolling(4).min().to_numpy()
    cc = C.to_numpy()
    pos = (cc - L4) / np.where(H4 > L4, H4 - L4, np.nan)
    V4 = QV.rolling(4).sum().to_numpy()
    V4avg = (QV.rolling(24 * 7, min_periods=24).sum().shift(4) / 42).to_numpy()
    volx = V4 >= 3 * V4avg
    STRICT = {1: (cc > HI14) & (pos >= 0.7) & volx, -1: (cc < LO14) & (pos <= 0.3) & volx}
    rows = []
    for g, cols in groups.items():
        cols = np.array(cols)
        for X, sgn, mode in itertools.product(XS, (1, -1), ("обычный", "строгий", "тихий 24ч", "тихий 48ч")):
            last = -10**9
            RR = RW[mode]
            lagthr = 3 if mode in ("обычный", "строгий") else X / 3
            OK = None
            if mode == "строгий":
                OK = STRICT[sgn]
            elif mode.startswith("тихий"):
                w = int(mode.split()[1][:-1])
                pz = POSW[w] if sgn > 0 else 1 - POSW[w]
                OK = (MAXH[(w, sgn)] <= X / 3) & (pz >= 0.7)
            sub = (RR[:, cols] * sgn >= X) & (turn[:, cols] >= 10e6)
            if OK is not None:
                sub &= OK[:, cols]
            hours = np.where(sub.any(axis=1))[0]
            hours = hours[(hours >= max(24 * 30, int(np.searchsorted(t, T0)))) & (hours < n - 73)]
            for i in hours:
                r4 = RR[i, cols] * sgn
                liq = turn[i, cols] >= 10e6
                if OK is not None:
                    liq = liq & OK[i, cols]
                cand = np.where(liq & (r4 >= X))[0]
                if not len(cand) or i - last < 24:
                    continue
                others = np.delete(r4, cand)
                others = others[np.isfinite(others)]
                if len(others) < 3 or np.median(others) >= X / 3:
                    continue
                last = i
                lead = cols[cand[np.argmax(r4[cand])]]
                lag = [c_ for c_ in cols if c_ != lead and turn[i, c_] >= 5e6 and np.isfinite(RR[i, c_])
                       and RR[i, c_] * sgn < lagthr]
                if not lag:
                    continue
                w = R1n[i - 24 * 30 + 1:i + 1]
                cor = []
                for c_ in lag:
                    a, b = w[:, lead], w[:, c_]
                    m = np.isfinite(a) & np.isfinite(b)
                    cor.append(np.corrcoef(a[m], b[m])[0, 1] if m.sum() > 100 else -1)
                lag = [c_ for _, c_ in sorted(zip(cor, lag), reverse=True)]
                j = i + 1
                base = {"сектор": g, "t": int(t[i]), "лидер": syms[lead], "лидер за окно %": RR[i, lead],
                        "движение": "рост" if sgn > 0 else "падение", "порог %": X, "догоняющих": len(lag),
                        "режим": mode}
                for rank, c_ in enumerate(lag):
                    e = o[j, c_]
                    if not np.isfinite(e):
                        continue
                    r = dict(base, монета=syms[c_], ранг=rank + 1, корр=sorted(cor, reverse=True)[rank])
                    for hz in (1, 4, 12, 24, 72):
                        px = o[j + hz, c_]
                        r[f"ход {hz}ч %"] = sgn * (px / e - 1) * 100
                        r[f"ход {hz}ч − рынок"] = r[f"ход {hz}ч %"] - sgn * (mkt_idx[j + hz - 1] / mkt_idx[j - 1] - 1) * 100
                    for tk, st, hold in itertools.product(TAKES, STOPS, HOLDS):
                        hs, ls = hh[j:j + hold, c_], ll[j:j + hold, c_]
                        if sgn > 0:
                            bad, good = ls <= e * (1 - st / 100), hs >= e * (1 + tk / 100)
                        else:
                            bad, good = hs >= e * (1 + st / 100), ls <= e * (1 - tk / 100)
                        jb = np.argmax(bad) if bad.any() else 10**9
                        jg = np.argmax(good) if good.any() else 10**9
                        if jb == jg == 10**9:
                            res = sgn * (o[j + hold, c_] / e - 1) * 100
                        elif jb <= jg:
                            res = -st
                        else:
                            res = tk
                        r[f"тейк{tk} стоп{st} {hold}ч"] = res - FEE
                    rows.append(r)
        print(g, len(rows), flush=True)
    A = pd.DataFrame(rows)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    keep = [c for c in A.columns if not c.startswith("тейк") or c in ("тейк20 стоп5 72ч", "тейк10 стоп10 72ч")]
    A[A["ранг"] <= 3][keep].round(3).to_csv(f"{OUT}/leaders_all.csv.gz", index=False)   # целиком > 100 МБ

    out = ["# Лидер сектора и догоняющие", "", __doc__.strip(), "",
           f"Событий: {A.groupby(['сектор', 't', 'порог %']).ngroups}, строк (догоняющих): {len(A)}.", ""]
    rows = []
    for (md, mv, X), x in A.groupby(["режим", "движение", "порог %"]):
        for sel, y in (("самая коррелированная", x[x["ранг"] == 1]), ("топ-3", x[x["ранг"] <= 3]), ("все", x)):
            r = {"лидер": md, "движение лидера": mv, "порог %": X, "кого берём": sel, "строк": len(y),
                 "событий": y.groupby(["сектор", "t"]).ngroups}
            for hz in (4, 24, 72):
                r[f"ход {hz}ч %"] = round(y[f"ход {hz}ч %"].mean(), 2)
                r[f"− рынок {hz}ч"] = round(y[f"ход {hz}ч − рынок"].mean(), 2)
            r["доля в нашу сторону 24ч %"] = round((y["ход 24ч %"] > 0).mean() * 100)
            for yy in (2024, 2025, 2026):
                r[f"− рынок 24ч {yy}"] = round(y[y["год"] == yy]["ход 24ч − рынок"].mean(), 2)
            rows.append(r)
    out += ["## 1. Догоняют ли? (ход догоняющих в сторону лидера; «− рынок» — сверх общего рынка)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    tc = [c for c in A.columns if c.startswith("тейк")]
    rows = []
    for (md, mv, X), x in A.groupby(["режим", "движение", "порог %"]):
        for sel, y in (("самая коррелированная", x[x["ранг"] == 1]), ("топ-3", x[x["ранг"] <= 3])):
            for c in tc:
                v = y[c]
                r = {"лидер": md, "движение": mv, "порог %": X, "кого": sel, "сделка": c, "сделок": len(v),
                     "средний %": round(v.mean(), 2), "в плюсе %": round((v > 0).mean() * 100)}
                for yy in (2024, 2025, 2026):
                    r[str(yy)] = round(y[y["год"] == yy][c].mean(), 2)
                r["худший год"] = min(r["2024"], r["2025"], r["2026"])
                rows.append(r)
    T = pd.DataFrame(rows).sort_values("худший год", ascending=False)
    out += ["## 2. Сделки (лучшие 25 по худшему году)", "", T.head(25).to_markdown(index=False), "",
            "## 2б. Только строгий лидер — лучшие 15", "", T[T["лидер"] == "строгий"].head(15).to_markdown(index=False), "",
            "## 2в. Тихое накопление 24ч / 48ч — лучшие 15", "",
            T[T["лидер"].str.startswith("тихий")].head(15).to_markdown(index=False), ""]
    for md in ("строгий", "тихий 24ч", "тихий 48ч"):
        ex = A[(A["режим"] == md) & (A["ранг"] == 1) & (A["движение"] == "рост")].copy()
        ex["время"] = pd.to_datetime(ex["t"], unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m.%Y %H:%M")
        ex = ex.drop_duplicates(["сектор", "t"]).sort_values("t").tail(12)
        out += [f"## Последние события «{md}» (рост): для проверки на графике", "",
                ex[["время", "сектор", "лидер", "лидер за окно %", "монета", "ход 24ч %", "ход 72ч %"]].round(1)
                .to_markdown(index=False), ""]
    s = A[A["ранг"] == 1].groupby(["режим", "сектор", "движение"])["ход 24ч − рынок"].agg(["size", "mean"]).round(2)
    out += ["## 3. По секторам (самая коррелированная, ход 24ч − рынок)", "", s.to_markdown(), ""]
    with open(f"{OUT}/leaders_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
