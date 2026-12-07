"""
Цена опоздания (07.12.2026): сколько теряет сделка, если войти не в момент сигнала, а на N минут позже.

СИГНАЛЫ — исторические сигналы наших ботов (oos2: шорт фандинг/OI, L3, листинг-шорт, дельта-лонг) за 2023–2026.
  Шорт, L3 и листинг входят ПО РЫНКУ — им опоздание стоит денег. Дельта-лонг входит условным ордером на POC —
  ему опоздание почти не вредит (показан для сравнения).
ЦЕНА ОПОЗДАНИЯ на N минут = насколько цена успела уйти В НАШУ сторону между моментом сигнала и входом
  (по открытию минутной свечи), % цены. Плюс = мы потеряли, минус = опоздание даже помогло.
  N = 1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 120 минут.
ДЕПОЗИТ: связка 4 ботов (4 слота, x2, сложный процент) — как в combo_idle, но у шорта/L3/листинга итог сделки
  уменьшен на цену опоздания (упрощение: стоп и тейк сдвигаются вместе с ценой входа).
РЕАЛЬНЫЕ ОПОЗДАНИЯ L3 из live-журнала (l3_signals.csv, колонка «пришёл через, мин») — для оценки «сколько стоит сейчас».
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import vp_break as VB

OUT = "results/delay_cost"
MIN = 60_000
DELAYS = (1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 120)


def signals():
    d = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    return d[["стратегия", "монета", "вход", "сторона", "родной итог %", "родной выход", "период"]].dropna(
        subset=["вход"]).reset_index(drop=True)


def coin(args):
    sym, g = args
    months = sorted({pd.Timestamp(int(t), unit="ms").date().replace(day=1) for t in g["вход"]} |
                    {(pd.Timestamp(int(t), unit="ms") + pd.Timedelta(hours=3)).date().replace(day=1) for t in g["вход"]})
    k = VB.monthly(sym, "1m", months)
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o = k.open.to_numpy(float)
    rows = []
    for idx, r in g.iterrows():
        T = int(r["вход"]) // MIN * MIN
        i = int(np.searchsorted(t, T))
        if i >= len(t) or t[i] - T > 5 * MIN:
            continue
        row = {"idx": idx}
        for dmin in DELAYS:
            j = int(np.searchsorted(t, T + dmin * MIN))
            row[f"{dmin}м"] = r["сторона"] * (o[j] / o[i] - 1) * 100 if j < len(t) else np.nan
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

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    import combo_idle as CI
    S = signals()
    P = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).set_index("idx")
    A = S.join(P, how="inner")
    cols = [f"{d}м" for d in DELAYS]
    out = ["# Цена опоздания", "", __doc__.strip(), "", f"Сигналов с минутными данными: {len(A)} из {len(S)}.", ""]
    rows = []
    for (s, per), x in A.groupby(["стратегия", "период"]):
        r = {"стратегия": s, "период": per, "сигналов": len(x), "родной итог ср. %": round(x["родной итог %"].mean(), 2)}
        for c in cols:
            r[c] = round(x[c].mean(), 2)
        rows.append(r)
    out += ["## 1. Средняя цена опоздания, % цены (плюс = потеряли)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s, x in A.groupby("стратегия"):
        r = {"стратегия": s}
        for c in cols:
            r[c] = round(x[c].median(), 2)
        rows.append(r)
    out += ["## 2. Медиана (все годы)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # реальные опоздания L3
    try:
        L = pd.read_csv("l3_signals.csv")
        late = pd.to_numeric(L.loc[L["событие"] == "сигнал", "пришёл через, мин"], errors="coerce").dropna()
        l3 = A[A["стратегия"] == "L3"]
        curve = {d: l3[f"{d}м"].mean() for d in DELAYS}
        xs, ys = np.array([0] + list(DELAYS)), np.array([0] + [curve[d] for d in DELAYS])
        est = np.interp(late.clip(upper=120), xs, ys)
        out += [f"## 3. L3 вживую: опоздание сигнала (live-журнал, {len(late)} сигналов): медиана {late.median():.0f} мин, "
                f"среднее {late.mean():.0f} мин, 75% — до {late.quantile(0.75):.0f} мин.",
                f"Оценка потерь из-за этого: в среднем {est.mean():.2f}% цены на сделку (без учёта твоей задержки на вход).", ""]
    except Exception as e:  # noqa: BLE001
        out += [f"(live-журнал L3 не прочитан: {e!r})", ""]
    # депозит
    rows = []
    for per, a, z in CI.PERIODS:
        ta, tb = pd.Timestamp(a).value // 10**6, pd.Timestamp(z).value // 10**6
        x = A[(A["вход"] >= ta) & (A["вход"] < tb)].copy()
        for dmin in (0, 2, 5, 10, 15, 30, 60):
            y = x.copy()
            hit = y["стратегия"] != "лонг"
            if dmin:
                y.loc[hit, "родной итог %"] = y.loc[hit, "родной итог %"] - y.loc[hit, f"{dmin}м"].fillna(0)
            b = y.rename(columns={"родной итог %": "итог", "родной выход": "выход"})[
                ["стратегия", "монета", "вход", "итог", "выход"]]
            rows.append({"период": per, "опоздание": f"{dmin} мин", **CI.sim(b, a, {})})
    out += ["## 4. Связка 4 ботов: $100, 4 слота, x2 — как меняется итог от опоздания", "",
            "(Шорт, L3 и листинг сдвинуты на цену опоздания; дельта-лонг — без изменений.)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/delay_cost_all.csv.gz", index=False)
    with open(f"{OUT}/delay_cost_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
