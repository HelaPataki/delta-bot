"""
L3: входить ли по сигналу, который пришёл С ОПОЗДАНИЕМ, и до какого ухода цены. 08.12.2026.

СИГНАЛЫ — все исторические сигналы L3 (oos2, 2023–2026).
ОПОЗДАНИЕ — вход по открытию минутной свечи через 0 / 15 / 30 / 45 / 60 / 90 / 120 / 180 / 240 мин после закрытия свечи
  сигнала (вживую: медиана 21 мин, у четверти сигналов — больше часа, максимум ~4 ч).
СДЕЛКА пересчитана заново от своей цены входа: тейк +20% (+30% у «вспышек фандинга»), стоп −10%, закрыть через 7 дней
  от свечи сигнала; если в одной минуте задеты и тейк, и стоп — считаем стоп. Комиссия 0,1%.
УХОД ЦЕНЫ = насколько цена выросла (в нашу сторону) от закрытия свечи сигнала до входа, %.
ВОПРОС: правило «входить, только если цена ушла не больше чем на X%» — какое X лучше.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import vp_break as VB

OUT = "results/l3_late"
MIN = 60_000
DELAYS = (0, 15, 30, 45, 60, 90, 120, 180, 240)
HOLD = 7 * 24 * 60 * MIN
FEE = 0.1


def signals():
    b = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    b = b[b["стратегия"] == "L3"].reset_index(drop=True)
    b["тейк"] = np.where(b["родной итог %"] >= 25, 30, 20)
    return b


def coin(args):
    sym, g = args
    months = set()
    for t in g["вход"]:
        d = pd.Timestamp(int(t), unit="ms")
        for k in range(0, 9):
            months.add((d + pd.Timedelta(days=k)).date().replace(day=1))
    k = VB.monthly(sym, "1m", sorted(months))
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, hi, lo, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    rows = []
    for idx, r in g.iterrows():
        T = int(r["вход"]) // MIN * MIN
        i0 = int(np.searchsorted(t, T))
        if i0 >= len(t) or t[i0] - T > 5 * MIN:
            continue
        p0 = o[i0]
        end = int(np.searchsorted(t, T + HOLD)) - 1
        row = {"idx": idx, "монета": sym, "вход": T, "год": pd.Timestamp(T, unit="ms").year,
               "родной итог %": r["родной итог %"]}
        for d in DELAYS:
            j = int(np.searchsorted(t, T + d * MIN))
            if j >= len(t) or j > end:
                continue
            e = o[j]
            tp, sl = e * (1 + r["тейк"] / 100), e * 0.9
            res = None
            hit_sl = np.nonzero(lo[j:end + 1] <= sl)[0]
            hit_tp = np.nonzero(hi[j:end + 1] >= tp)[0]
            a = hit_sl[0] if len(hit_sl) else 10**9
            b_ = hit_tp[0] if len(hit_tp) else 10**9
            if a <= b_ and a < 10**9:
                res = -10.0
            elif b_ < 10**9:
                res = float(r["тейк"])
            else:
                res = (c[end] / e - 1) * 100
            row[f"уход {d}м"] = (e / p0 - 1) * 100
            row[f"итог {d}м"] = res - FEE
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
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    out = ["# L3: вход по опоздавшему сигналу — до какого ухода цены", "", __doc__.strip(), "",
           f"Сигналов: {len(A)}. Проверка расчёта: вход 0 мин — средний {A['итог 0м'].mean():+.2f}% "
           f"(в тесте oos2 {A['родной итог %'].mean():+.2f}%).", ""]
    rows = []
    for d in DELAYS:
        v, m = A[f"итог {d}м"].dropna(), A[f"уход {d}м"].dropna()
        rows.append({"опоздание": f"{d} мин", "сделок": len(v), "средний итог %": round(v.mean(), 2),
                     "в плюсе": f"{(v > 0).mean() * 100:.0f}%", "уход цены: медиана %": round(m.median(), 2),
                     "уход > 3%": f"{(m > 3).mean() * 100:.0f}%"})
    out += ["## 1. Если входить всегда", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # все опоздавшие входы (15–240 мин) вместе — по корзинам ухода
    L = []
    for d in DELAYS[1:]:
        L.append(pd.DataFrame({"d": d, "уход": A[f"уход {d}м"], "итог": A[f"итог {d}м"]}).dropna())
    L = pd.concat(L)
    bins = [-100, -3, -1, 0, 1, 2, 3, 5, 8, 100]
    lab = ["ниже −3%", "−3…−1%", "−1…0%", "0…1%", "1…2%", "2…3%", "3…5%", "5…8%", "выше +8%"]
    L["корзина"] = pd.cut(L["уход"], bins, labels=lab)
    t = L.groupby("корзина", observed=True)["итог"].agg(["count", "mean", lambda v: (v > 0).mean() * 100]).round(2)
    t.columns = ["входов", "средний итог %", "в плюсе %"]
    out += ["## 2. Опоздавшие входы (15–240 мин) по уходу цены от сигнала", "",
            "Плюс = цена уже выросла (ушла в нашу сторону) к моменту входа.", "", t.to_markdown(), ""]
    # правило «входить, если уход ≤ X» при живом распределении опозданий
    live = None
    try:
        J = pd.read_csv("l3_signals.csv")
        live = pd.to_numeric(J.loc[J["событие"] == "сигнал", "пришёл через, мин"], errors="coerce").dropna().to_numpy()
    except Exception:  # noqa: BLE001
        pass
    rows = []
    rng = np.random.default_rng(1)
    picks = None
    if live is not None and len(live):
        lat = rng.choice(live, size=(len(A), 50))
        picks = np.vectorize(lambda m: min(DELAYS, key=lambda d: abs(d - m)))(lat)
    for X in (None, 0, 1, 2, 3, 5, 8):
        if picks is None:
            break
        tot, taken, per = [], [], []
        for k in range(picks.shape[1]):
            s_tot, s_n = 0.0, 0
            for i in range(len(A)):
                d = picks[i, k]
                mv, rs = A.at[i, f"уход {d}м"], A.at[i, f"итог {d}м"]
                if np.isnan(rs):
                    continue
                if X is None or d == 0 or mv <= X:
                    s_tot += rs
                    s_n += 1
            tot.append(s_tot)
            taken.append(s_n)
        rows.append({"правило": "входить всегда" if X is None else f"входить, если уход ≤ {X}%",
                     "сделок (из сигналов)": f"{np.mean(taken):.0f} из {len(A)}",
                     "сумма итогов, %": round(np.mean(tot), 0), "в среднем на сделку %": round(np.mean(tot) / np.mean(taken), 2)})
    if rows:
        out += ["## 3. Правило «входить, только если цена ушла не больше X%» — при живых опозданиях L3", "",
                f"Опоздания берём случайно из живого журнала ({len(live)} сигналов: медиана {np.median(live):.0f} мин), "
                "50 повторов. «Сумма итогов» — сколько всего % цены заработано за все сделки (больше = лучше для депозита, "
                "если слоты не в дефиците).", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/l3_late_all.csv.gz", index=False)
    with open(f"{OUT}/l3_late_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
