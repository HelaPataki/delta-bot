"""
Шорт пампа по слому структуры, шаг 2 (после pump_bos, 05.12.2026). Сигнал тот же: после пампа +80% 4h-свеча
закрылась ниже последнего минимума перед последним хаем пампа. Добавлено (идеи Анастасии и мои):

1) ПОНИЖАЮЩИЕСЯ МАКСИМУМЫ: сколько подтверждённых хаёв (фрактал 2+2 свечи) было после хая пампа до сигнала,
   каждый ниже предыдущего: 0 / 1 / 2+. Проверяем, лучше ли сигнал, если перед сломом уже были понижающиеся хаи.
2) СТОП ПО СТРУКТУРЕ: над последним подтверждённым хаем перед сигналом (+0,5%); если хаёв после пампа нет — над
   хаем пампа. Риск = расстояние до стопа. Сделки с риском больше 15 / 25% можно отсечь (слишком далеко).
   ТЕЙК в рисках: 1R / 1,5R / 2R / 3R. Для сравнения — фиксированные стоп 20% / тейк 20%.
3) ВХОД: «сразу» — открытие следующей 4h-свечи; «ретест» — лимитка на сломанном минимуме, если цена вернётся к нему
   снизу за 6 или 12 свечей (1 / 2 дня); не вернулась — сделки нет.
4) БЕЗ «БЕШЕНЫХ»: памп не больше +400% и цена не дальше −50% от хая пампа (по примерам Q, JCT, BULLA).
Держим до 14 дней. Если стоп и тейк в одной свече — стоп. Комиссия 0,1%, фандинг учтён.
ФОН: те же правила стопа и тейка на случайных моментах после хая пампа (раз в сутки, без сигнала).
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import glob
import itertools
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import premium_spot as PS
import pump_bos as B
import short_struct as SS
import tradfi

OUT = "results/pump_bos2"
SS.D0 = B.D0
K, PER_DAY, BAR, H = B.K, B.PER_DAY, B.BAR, 3600 * 1000
HOLD = 14 * PER_DAY
_TL = threading.local()                                 # время выхода последней sim() в этом потоке
RS = (1.0, 1.5, 2.0, 3.0)
FEE = 0.1


def sim(o, h, l, t, j, e, stop, take, fund, check_from):
    """Шорт с входом e; свечи с check_from до j+HOLD. Возвращает итог % (с комиссией и фандингом)."""
    n = len(o)
    end = min(n, j + HOLD)
    if end - j < HOLD * 0.9:
        return np.nan
    k_end, res = end - 1, None
    for k in range(check_from, end):
        if h[k] >= stop:
            res, k_end = -(stop / e - 1) * 100, k
            break
        if k > j and l[k] <= take:
            res, k_end = (1 - take / e) * 100, k
            break
    if res is None:
        res = (1 - o[min(end, n - 1)] / e) * 100
    _TL.exit = int(t[k_end] + BAR)                        # время выхода (для симуляции депозита)
    return res + fund.short_gain(t[j], t[k_end] + BAR) - FEE


def trades(o, h, l, t, j, e, stop, fund, check_from, row, pref):
    risk = (stop / e - 1) * 100
    row[f"{pref} риск %"] = risk
    row[f"{pref} вход t"], row[f"{pref} вход"], row[f"{pref} стоп"] = int(t[j]), e, stop
    for R in RS:
        row[f"{pref} {R:g}R"] = sim(o, h, l, t, j, e, stop, e * (1 - R * risk / 100), fund, check_from) if risk > 0 else np.nan
    row[f"{pref} 20/20"] = sim(o, h, l, t, j, e, e * 1.2, e * 0.8, fund, check_from)


def coin(sym):
    k = B.k4(sym)
    if k is None or len(k) < 30 * PER_DAY * 2:
        return []
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "qv"))
    n = len(t)
    lo30 = pd.Series(l).rolling(30 * PER_DAY, min_periods=20 * PER_DAY).min().to_numpy()
    turn = pd.Series(qv).rolling(7 * PER_DAY, min_periods=3 * PER_DAY).sum().to_numpy() / 7
    swl, swh = np.zeros(n, bool), np.zeros(n, bool)
    for i in range(K, n - K):
        swl[i] = l[i] < l[i - K:i].min() and l[i] <= l[i + 1:i + K + 1].min()
        swh[i] = h[i] > h[i - K:i].max() and h[i] >= h[i + 1:i + K + 1].max()
    fund = SS.Fund(*SS.funding_raw(sym))
    rows, ev = [], None

    def struct(i, ev):
        hs = [j for j in range(ev["peak"] + 1, i - K + 1) if swh[j]]
        lh = 0
        for a, b in zip([ev["peak"]] + hs, hs):
            lh = lh + 1 if h[b] < h[a] else 0
        last = hs[-1] if hs else ev["peak"]
        return lh, h[last] * 1.005

    for i in range(30 * PER_DAY, n - 1):
        if ev is None:
            if t[i] >= B.T0 and np.isfinite(lo30[i]) and h[i] >= lo30[i] * (1 + B.RISE) and turn[i] >= B.MIN_TURN:
                ev = {"L0": lo30[i], "start": i, "peak": i, "P": h[i], "ref": None, "armed": True, "n": 0}
            continue
        if h[i] > ev["P"]:
            ev["P"], ev["peak"], ev["armed"] = h[i], i, True
            cand = [j for j in range(ev["start"], i - K + 1) if swl[j]]
            ev["ref"] = l[cand[-1]] if cand else None
        if c[i] <= ev["L0"] * 1.1 or i - ev["peak"] > 60 * PER_DAY:
            ev = None
            continue
        sig = ev["armed"] and ev["ref"] is not None and c[i] < ev["ref"]
        bg = (not sig) and i > ev["peak"] and (i - ev["peak"]) % PER_DAY == 0
        if not (sig or bg):
            continue
        lh, stop = struct(i, ev)
        row = {"symbol": sym, "t": int(t[i]), "вид": "сигнал" if sig else "фон",
               "рост пампа %": (ev["P"] / ev["L0"] - 1) * 100, "от хая пампа %": (c[i] / ev["P"] - 1) * 100,
               "понижающихся хаёв": lh}
        j = i + 1
        trades(o, h, l, t, j, o[j], stop, fund, j, row, "сразу")
        if sig:
            ev["n"] += 1
            ev["armed"] = False
            row["сигнал №"] = ev["n"]
            ref = ev["ref"]
            for N in (6, 12):
                jr = next((m for m in range(j, min(n, j + N)) if h[m] >= ref), None)
                if jr is None:
                    continue                                   # к сломанному минимуму не вернулась — сделки нет
                e = o[jr] if o[jr] > ref else ref              # лимитка на уровне; открылись выше — исполнится по open
                trades(o, h, l, t, jr, e, max(stop, e * 1.005), fund, jr, row, f"ретест {N}")
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(PS.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: строк {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    A["спокойный"] = (A["рост пампа %"] <= 400) & (A["от хая пампа %"] >= -50)
    S, F = A[A["вид"] == "сигнал"], A[A["вид"] == "фон"]
    out = ["# Слом структуры после пампа: стоп по структуре, ретест, понижающиеся хаи", "", __doc__.strip(), "",
           f"Сигналов: {len(S)}, фоновых точек: {len(F)}.", ""]
    rows = []
    for entry in ("сразу", "ретест 6", "ретест 12"):
        for tk in [f"{R:g}R" for R in RS] + ["20/20"]:
            col = f"{entry} {tk}"
            if col not in A.columns:
                continue
            for lh, calm, cap in itertools.product(("любые", "≥1", "≥2"), (False, True), (999, 25, 15)):
                for kind, X in (("сигнал", S), ("фон", F)):
                    if kind == "фон" and entry != "сразу":
                        continue
                    x = X
                    if lh == "≥1":
                        x = x[x["понижающихся хаёв"] >= 1]
                    elif lh == "≥2":
                        x = x[x["понижающихся хаёв"] >= 2]
                    if calm:
                        x = x[x["спокойный"]]
                    if tk != "20/20":
                        x = x[x[f"{entry} риск %"] <= cap]
                    elif cap != 999:
                        continue
                    v = x[col].dropna()
                    if len(v) < 40:
                        continue
                    r = {"что": kind, "вход": entry, "тейк": tk, "пониж. хаи": lh, "без бешеных": "да" if calm else "",
                         "риск ≤ %": "" if cap == 999 else cap, "сделок": len(v), "средний %": round(v.mean(), 2),
                         "в плюсе %": round((v > 0).mean() * 100), "риск медиана %":
                         round(x[f"{entry} риск %"].median(), 1) if tk != "20/20" else 20}
                    for y in (2023, 2024, 2025, 2026):
                        r[str(y)] = round(x[x["год"] == y][col].mean(), 2)
                    r["худший год"] = min(r["2023"], r["2024"], r["2025"], r["2026"])
                    rows.append(r)
    T = pd.DataFrame(rows)
    T.to_csv(f"{OUT}/pump_bos2_variants.csv", index=False)
    sig = T[T["что"] == "сигнал"].sort_values("худший год", ascending=False)
    out += ["## Лучшие 30 вариантов сигнала (по худшему году)", "", sig.head(30).to_markdown(index=False), ""]
    fon = T[T["что"] == "фон"].sort_values("худший год", ascending=False)
    out += ["## Для сравнения: фон (случайный вход после пампа) — лучшие 10", "", fon.head(10).to_markdown(index=False), ""]
    for lh in ("любые", "≥1", "≥2"):
        x = T[(T["что"] == "сигнал") & (T["вход"] == "сразу") & (T["тейк"] == "2R") & (T["пониж. хаи"] == lh)
              & (T["без бешеных"] == "") & (T["риск ≤ %"] == "")]
        if len(x):
            out += [f"Сигнал, сразу, 2R, понижающиеся хаи {lh}: {x.iloc[0]['сделок']} сделок, "
                    f"средний {x.iloc[0]['средний %']}%, худший год {x.iloc[0]['худший год']}%.", ""]
    # примеры для просмотра на графике: ретест 6, 1R, ≥1 понижающийся хай, без бешеных, риск ≤ 25%
    x = S[(S["понижающихся хаёв"] >= 1) & S["спокойный"] & (S["ретест 6 риск %"] <= 25)].dropna(subset=["ретест 6 1R"]).copy()
    x["сигнал (закрытие 4h, Киев)"] = pd.to_datetime(x["t"] + BAR, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m.%Y %H:%M")
    x["свеча входа (как в TradingView, Киев)"] = pd.to_datetime(x["ретест 6 вход t"], unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m.%Y %H:%M")
    x["тейк 1R"] = x["ретест 6 вход"] * (1 - x["ретест 6 риск %"] / 100)
    cols = ["symbol", "сигнал (закрытие 4h, Киев)", "свеча входа (как в TradingView, Киев)", "ретест 6 вход", "ретест 6 стоп", "тейк 1R",
            "ретест 6 риск %", "понижающихся хаёв", "рост пампа %", "ретест 6 1R"]
    x[cols].to_csv(f"{OUT}/examples_retest6_1R.csv", index=False)
    y = x[x["год"] == 2026].sort_values("t")
    out += ["## Примеры 2026: ретест (6 свечей), тейк 1R, ≥1 понижающийся хай, без бешеных, риск ≤ 25%", "",
            "Удачные:", "", y[y["ретест 6 1R"] > 0].tail(10)[cols].round(6).to_markdown(index=False), "",
            "Неудачные:", "", y[y["ретест 6 1R"] < 0].tail(10)[cols].round(6).to_markdown(index=False), ""]
    with open(f"{OUT}/pump_bos2_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:45]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
