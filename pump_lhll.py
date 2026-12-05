"""
Шорт после пампа: ПОНИЖАЮЩИЙСЯ ХАЙ + ПОНИЖАЮЩИЙСЯ МИНИМУМ одновременно (правило Анастасии, 05.12.2026, пример ALCH).

ПАМП: как в pump_bos — хай ≥ минимум 30 дней × 1,8, оборот 7 дней ≥ $2M в сутки, 2023-01 … 2026-12, 4h-свечи.
ХАИ И МИНИМУМЫ (с фитилями): хай — свеча, чей максимум выше K свечей слева и не ниже K свечей справа;
  минимум — зеркально. Подтверждается только через K свечей (без заглядывания вперёд).
  Масштаб K = 3 / 6 / 9 свечей (12 / 24 / 36 ч) — заметные хаи и минимумы с промежутком в дни, не мелкие колебания.
СИГНАЛ (закрытие 4h-свечи), оба условия вместе:
  1) последний подтверждённый хай после старта пампа НИЖЕ предыдущего хая (максимумы перестали повышаться);
  2) свеча закрылась НИЖЕ последнего подтверждённого минимума (минимум обновился вниз).
  Один сигнал на волну: следующий — только если цена снова сделает хай выше предыдущего хая и структура опять сломается.
СДЕЛКИ (как в pump_bos2): вход «сразу» (открытие следующей свечи) или «ретест» (лимитка на пробитом минимуме, если
  цена вернётся к нему за 6 / 12 свечей); стоп над последним понижающимся хаем (+0,5%); тейк 1R / 1,5R / 2R / 3R,
  для сравнения стоп 20% / тейк 20%; держим до 14 дней; комиссия 0,1%, фандинг учтён.
  «Без бешеных»: памп ≤ +400% и цена не дальше −50% от хая пампа. ФОН: случайные моменты после хая пампа.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import glob
import itertools
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import premium_spot as PS
import pump_bos as B
import pump_bos2 as B2
import short_struct as SS
import tradfi

OUT = "results/pump_lhll"
PER_DAY, BAR = B.PER_DAY, B.BAR
KS = (3, 6, 9)
SS.D0 = B.D0


FIXED = ((30, 20), (30, 15), (30, 30), (30, 10))          # тейк / стоп в % (просьба Анастасии 05.12)


def fixed(o, h, l, t, j, e, fund, row, pref):
    for hold_d in (14, 30):
        B2.HOLD = hold_d * PER_DAY
        for tk, st in FIXED:
            row[f"{pref} т{tk}/с{st} {hold_d}д"] = B2.sim(o, h, l, t, j, e, e * (1 + st / 100), e * (1 - tk / 100), fund, j)
            row[f"{pref} т{tk}/с{st} {hold_d}д выход t"] = getattr(B2._TL, "exit", 0)
    B2.HOLD = 14 * PER_DAY


def swings(h, l, K):
    n = len(h)
    sh, sl = np.zeros(n, bool), np.zeros(n, bool)
    for i in range(K, n - K):
        sh[i] = h[i] > h[i - K:i].max() and h[i] >= h[i + 1:i + K + 1].max()
        sl[i] = l[i] < l[i - K:i].min() and l[i] <= l[i + 1:i + K + 1].min()
    return sh, sl


def coin(sym):
    k = B.k4(sym)
    if k is None or len(k) < 30 * PER_DAY * 2:
        return []
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "qv"))
    n = len(t)
    lo30 = pd.Series(l).rolling(30 * PER_DAY, min_periods=20 * PER_DAY).min().to_numpy()
    turn = pd.Series(qv).rolling(7 * PER_DAY, min_periods=3 * PER_DAY).sum().to_numpy() / 7
    fund = SS.Fund(*SS.funding_raw(sym))
    rows = []
    for K in KS:
        sh, sl = swings(h, l, K)
        ev = None
        for i in range(30 * PER_DAY, n - 1):
            if ev is None:
                if t[i] >= B.T0 and np.isfinite(lo30[i]) and h[i] >= lo30[i] * (1 + B.RISE) and turn[i] >= B.MIN_TURN:
                    ev = {"L0": lo30[i], "start": i, "peak": i, "P": h[i], "armed": True, "n": 0, "last_hh": None}
                continue
            if h[i] > ev["P"]:
                ev["P"], ev["peak"] = h[i], i
            if c[i] <= ev["L0"] * 1.1 or i - ev["peak"] > 60 * PER_DAY:
                ev = None
                continue
            # подтверждённые к моменту i точки после старта пампа (с запасом K свечей до старта — сам взлёт)
            lo_b = max(0, ev["start"] - K)
            H_ = [j for j in range(lo_b, i - K + 1) if sh[j]]
            L_ = [j for j in range(lo_b, i - K + 1) if sl[j]]
            if len(H_) >= 2 and h[H_[-1]] > h[H_[-2]]:
                ev["armed"] = True                       # хаи снова повышаются — структура вверх, ждём нового слома
            lower_high = len(H_) >= 2 and h[H_[-1]] < h[H_[-2]]
            sig = bool(ev["armed"] and lower_high and L_ and c[i] < l[L_[-1]])
            bg = (not sig) and K == 6 and i > ev["peak"] and (i - ev["peak"]) % PER_DAY == 0
            if not (sig or bg):
                continue
            stop = (h[H_[-1]] if H_ else ev["P"]) * 1.005
            row = {"symbol": sym, "t": int(t[i]), "K": K, "вид": "сигнал" if sig else "фон",
                   "рост пампа %": (ev["P"] / ev["L0"] - 1) * 100, "от хая пампа %": (c[i] / ev["P"] - 1) * 100,
                   "пробитый минимум": l[L_[-1]] if L_ else np.nan,
                   "понижающийся хай": h[H_[-1]] if H_ else np.nan, "предыдущий хай": h[H_[-2]] if len(H_) >= 2 else np.nan}
            j = i + 1
            B2.trades(o, h, l, t, j, o[j], stop, fund, j, row, "сразу")
            fixed(o, h, l, t, j, o[j], fund, row, "сразу")
            if sig:
                ev["armed"] = False
                ev["n"] += 1
                row["сигнал №"] = ev["n"]
                ref = l[L_[-1]]
                for N in (6, 12):
                    jr = next((m for m in range(j, min(n, j + N)) if h[m] >= ref), None)
                    if jr is None:
                        continue
                    e = o[jr] if o[jr] > ref else ref
                    B2.trades(o, h, l, t, jr, e, max(stop, e * 1.005), fund, jr, row, f"ретест {N}")
                    fixed(o, h, l, t, jr, e, fund, row, f"ретест {N}")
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


def kyiv(ms):
    return pd.to_datetime(ms, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m.%Y %H:%M")


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    A["спокойный"] = (A["рост пампа %"] <= 400) & (A["от хая пампа %"] >= -50)
    S, F = A[A["вид"] == "сигнал"], A[A["вид"] == "фон"]
    out = ["# Шорт после пампа: понижающийся хай + понижающийся минимум", "", __doc__.strip(), "",
           f"Сигналов: {len(S)} (K=3: {(S.K == 3).sum()}, K=6: {(S.K == 6).sum()}, K=9: {(S.K == 9).sum()}), "
           f"фоновых точек: {len(F)}.", ""]
    rows = []
    for K, entry, tk, calm, cap in itertools.product((3, 6, 9, "фон"), ("сразу", "ретест 6", "ретест 12"),
                                                    ("1R", "1.5R", "2R", "3R", "20/20") + tuple(f"т{a}/с{b} {d}д" for d in (14, 30) for a, b in FIXED),
                                                    (False, True), (999, 25)):
        X = F if K == "фон" else S[S.K == K]
        if K == "фон" and entry != "сразу":
            continue
        col = f"{entry} {tk}"
        if col not in X.columns:
            continue
        x = X[X["спокойный"]] if calm else X
        fixed_tk = tk == "20/20" or tk.startswith("т")
        if not fixed_tk:
            x = x[x[f"{entry} риск %"] <= cap]
        elif cap != 999:
            continue
        v = x[col].dropna()
        if len(v) < 40:
            continue
        r = {"масштаб K": K, "вход": entry, "тейк": tk, "без бешеных": "да" if calm else "",
             "риск ≤ %": "" if cap == 999 else cap, "сделок": len(v), "средний %": round(v.mean(), 2),
             "в плюсе %": round((v > 0).mean() * 100),
             "риск медиана %": round(x[f"{entry} риск %"].median(), 1) if not fixed_tk else
             (20 if tk == "20/20" else int(tk.split("/с")[1].split()[0]))}
        for y in (2023, 2024, 2025, 2026):
            r[str(y)] = round(x[x["год"] == y][col].mean(), 2)
        r["худший год"] = min(r["2023"], r["2024"], r["2025"], r["2026"])
        rows.append(r)
    T = pd.DataFrame(rows)
    T.to_csv(f"{OUT}/pump_lhll_variants.csv", index=False)
    sig = T[T["масштаб K"] != "фон"].sort_values("худший год", ascending=False)
    fx = T[T["тейк"].astype(str).str.startswith("т")].sort_values(["масштаб K", "вход", "тейк"], key=lambda s: s.astype(str))
    out += ["## Тейк / стоп 30/20, 30/15, 30/30, 30/10 (держим 14 или 30 дней) — все масштабы и фон", "",
            fx.to_markdown(index=False), ""]
    out += ["## Лучшие 30 вариантов (по худшему году)", "", sig.head(30).to_markdown(index=False), "",
            "## Фон (случайный вход после пампа) — лучшие 8", "",
            T[T["масштаб K"] == "фон"].sort_values("худший год", ascending=False).head(8).to_markdown(index=False), ""]
    for K in KS:
        x = T[(T["масштаб K"] == K) & (T["вход"] == "сразу") & (T["тейк"] == "1.5R") & (T["без бешеных"] == "")
              & (T["риск ≤ %"] == "")]
        if len(x):
            out += [f"K={K}, вход сразу, 1,5R, все сигналы: {x.iloc[0]['сделок']} сделок, средний {x.iloc[0]['средний %']}%, "
                    f"по годам {x.iloc[0]['2023']} / {x.iloc[0]['2024']} / {x.iloc[0]['2025']} / {x.iloc[0]['2026']}.", ""]
    cols = ["symbol", "K", "сигнал (закрытие 4h, Киев)", "предыдущий хай", "понижающийся хай", "пробитый минимум",
            "сразу 1.5R", "ретест 6 1.5R"]
    S = S.assign(**{"сигнал (закрытие 4h, Киев)": kyiv(S["t"] + BAR)})
    al = S[(S.symbol == "ALCHUSDT") & (S["t"] >= pd.Timestamp("2026-09-01").value // 10**6)].sort_values(["K", "t"])
    out += ["## Проверка на ALCH с сентября 2026 (все масштабы)", "",
            al[[c for c in cols if c in al.columns]].round(5).to_markdown(index=False) if len(al) else "нет сигналов", ""]
    y = S[(S["год"] == 2026) & (S.K == 6)].sort_values("t")
    out += ["## Последние 20 сигналов 2026 (K=6) — для проверки на графике", "",
            y.tail(20)[[c for c in cols if c in y.columns]].round(6).to_markdown(index=False), ""]
    S[[c for c in cols if c in S.columns] + ["рост пампа %", "от хая пампа %"]].to_csv(f"{OUT}/signals.csv.gz", index=False)
    # сделки 2026 для симуляции депозита: фон (K=6) и сигналы K=6, фиксированные тейк/стоп, вход сразу и ретест 6
    keep = ["symbol", "t", "K", "вид", "спокойный", "сразу вход t", "ретест 6 вход t"] + \
        [c for c in A.columns if (c.startswith("сразу т") or c.startswith("ретест 6 т"))]
    A[(A["год"] == 2026) & (A["K"] == 6)][[c for c in keep if c in A.columns]].to_csv(f"{OUT}/trades_2026.csv.gz", index=False)
    with open(f"{OUT}/pump_lhll_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:45]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
