"""
Тейк по Фибоначчи для наших ботов (идея 07.12.2026): что если вместо родного тейка брать уровень Фибо?

СИГНАЛЫ — те же, что в oos2 (2023–2026): шорт фандинг/OI, дельта-лонг, L3, листинг-шорт; родные итоги и выходы.
СЕТКА на момент входа (4h-свечи): последний подтверждённый фрактал-максимум (1) и фрактал-минимум (0),
  фрактал — 5 свечей слева и справа, подтверждение через 5 свечей. Размах R = 1 − 0.
ЦЕЛИ (в сторону сделки): шорт — 1 − f × R, лонг — 0 + f × R,
  f = 0,382 / 0,5 / 0,618 / 1 (до противоположного края свинга) / 1,272 / 1,618 (расширения).
  Цель считаем, только если она дальше цены входа хотя бы на 0,5% в нашу сторону; иначе сделка остаётся родной.
ПРАВИЛО: стоп и время удержания — родные. Если до родного выхода цена дошла до цели (по 1h-свечам) — закрываемся
  по цели (комиссия 0,1%); если нет — родной итог. Свеча родного выхода не считается (порядок неизвестен).
  То есть цель может только забрать прибыль раньше; дальше родного тейка она не «дотянется» — для этого нужен
  родной стоп, а его в архивах сигналов нет. Это честный ответ на вопрос «не забирать ли раньше».
Депозит: $100, 4 слота, x2, сложный процент. Один запуск, без шардов. Живых ботов не трогает.
"""

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import oos2 as O2
import quick2 as Q2
import vp_break as VB

OUT = "results/fib_take"
H, H4 = 3_600_000, 14_400_000
N = 5
FS = (0.382, 0.5, 0.618, 1.0, 1.272, 1.618)
FEE, MIN_DIST = 0.1, 0.5


def coin(args):
    sym, g = args
    out = []
    try:
        ts = pd.to_datetime(pd.concat([g["вход"], g["родной выход"]]), unit="ms")
        a = (ts.min() - pd.Timedelta(days=40)).date().replace(day=1)
        months = list(Hst.months(a, (ts.max() + pd.Timedelta(days=1)).date()))
        k4 = VB.monthly(sym, "4h", months)
        k1 = VB.monthly(sym, "1h", months)
        if k4 is None or k1 is None or len(k4) < 30:
            return []
        t4 = k4.open_time.to_numpy().astype("int64")
        h4, l4 = k4.high.to_numpy(float), k4.low.to_numpy(float)
        t1 = k1.open_time.to_numpy().astype("int64")
        o1, h1, l1, c1 = (k1[x].to_numpy(float) for x in ("open", "high", "low", "close"))
        fh, fl = [], []
        for j in range(N, len(t4) - N):
            w = slice(j - N, j + N + 1)
            if h4[j] == h4[w].max() and (h4[j - N:j] < h4[j]).all():
                fh.append(j)
            if l4[j] == l4[w].min() and (l4[j - N:j] > l4[j]).all():
                fl.append(j)
        fh, fl = np.array(fh, dtype=int), np.array(fl, dtype=int)
        conf_h = t4[np.minimum(fh + N, len(t4) - 1)] + H4 if len(fh) else np.array([])
        conf_l = t4[np.minimum(fl + N, len(t4) - 1)] + H4 if len(fl) else np.array([])
        for idx, r in g.iterrows():
            tin, side, tex = int(r["вход"]), int(r["сторона"]), int(r["родной выход"])
            ah, al = fh[conf_h <= tin], fl[conf_l <= tin]
            if not len(ah) or not len(al):
                continue
            hi, lo = h4[ah[-1]], l4[al[-1]]
            if not hi > lo:
                continue
            i = int(np.searchsorted(t1, tin, side="right")) - 1
            if i < 0 or i >= len(t1):
                continue
            at_open = t1[i] == tin
            e = o1[i] if at_open else c1[i]
            px = r["цена входа"]
            if px == px and px > 0 and abs(px / e - 1) < 0.2:
                e = px
            i0 = i if at_open else i + 1
            ix = int(np.searchsorted(t1, tex, side="right")) - 1     # свеча родного выхода — не считаем
            res = {"idx": idx, "вход по": e, "1": hi, "0": lo, "размах %": (hi / lo - 1) * 100,
                   "цена в сетке": (e - lo) / (hi - lo)}
            for f in FS:
                tgt = hi - f * (hi - lo) if side < 0 else lo + f * (hi - lo)
                dist = side * (tgt / e - 1) * 100
                col = f"цель {f}"
                res[col + " дистанция %"] = dist
                if dist < MIN_DIST:
                    res[col] = r["родной итог %"]
                    res[col + " выход"] = tex
                    res[col + " сработала"] = np.nan
                    continue
                seg = (l1[i0:ix] <= tgt) if side < 0 else (h1[i0:ix] >= tgt)
                if at_open and len(seg):
                    seg[0] = False                                  # в свече входа тейк не засчитываем
                hit = int(np.argmax(seg)) if len(seg) and seg.any() else -1
                if hit >= 0:
                    res[col] = dist - FEE
                    res[col + " выход"] = int(t1[i0 + hit]) + H
                    res[col + " сработала"] = 1.0
                else:
                    res[col] = r["родной итог %"]
                    res[col + " выход"] = tex
                    res[col + " сработала"] = 0.0
            out.append(res)
    except Exception as ex:  # noqa: BLE001
        print(sym, "ошибка", repr(ex), flush=True)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    d = O2.signals()
    print("сигналов:", d.groupby(["период", "стратегия"]).size().to_dict(), flush=True)
    with ThreadPoolExecutor(10) as ex:
        res = [r for part in ex.map(coin, d.groupby("монета")) for r in part]
    p = pd.DataFrame(res).drop_duplicates("idx").set_index("idx")
    d = d.join(p, how="left")
    d.to_csv(f"{OUT}/fib_take_signals.csv.gz", index=False)
    d = d[d["1"].notna()]

    L = ["# Тейк по уровням Фибоначчи для наших 4 стратегий (2023–2026)", "", __doc__.strip(), "",
         f"Сигналов с сеткой: {len(d)}.", ""]
    rows = []
    for (s, per), g in d.groupby(["стратегия", "период"]):
        r = {"стратегия": s, "период": per, "сигналов": len(g), "родной: ср. %": round(g["родной итог %"].mean(), 2)}
        for f in FS:
            c = f"цель {f}"
            ok = g[c + " сработала"].notna()
            r[f"{f}: ср. % (цель есть / дошла)"] = (f"{g[c].mean():+.2f} ({ok.mean() * 100:.0f}% / "
                                                    f"{g.loc[ok, c + ' сработала'].mean() * 100:.0f}%)" if ok.any()
                                                    else f"{g[c].mean():+.2f} (—)")
        rows.append(r)
    L += ["## Средний итог сделки, % цены после комиссии", "",
          "В скобках: у какой доли сигналов цель вообще была (дальше входа на 0,5%+) / какая доля из них до неё дошла.", "",
          pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s, g in d.groupby("стратегия"):
        r = {"стратегия": s, "медиана размаха свинга %": round(g["размах %"].median(), 1)}
        for f in FS:
            r[f"дистанция до {f}, медиана %"] = round(g[f"цель {f} дистанция %"].median(), 1)
        rows.append(r)
    L += ["## Как далеко цели от входа (медиана, % цены; минус — цель уже позади)", "",
          pd.DataFrame(rows).to_markdown(index=False), ""]
    Q2.SLOTS = 4
    rows = []
    for per, a, b in O2.PERIODS:
        x = d[d["период"] == per]
        rows.append({"период": per, "тейк": "родной", **O2.deposit(x, "родной итог %", "родной выход", a)})
        for f in FS:
            c = f"цель {f}"
            rows.append({"период": per, "тейк": f"Фибо {f}", **O2.deposit(x, c, c + " выход", a)})
    L += ["## Депозит $100: 4 слота, x2, сложный процент (все 4 стратегии вместе)", "",
          "В 2023–2024 из сигналов есть только L3 и листинг.", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    with open(f"{OUT}/fib_take_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
