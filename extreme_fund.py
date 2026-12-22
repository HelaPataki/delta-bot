"""
Шорт по новостям 2026 с ЭКСТРЕМАЛЬНЫМ фандингом: когда выгоднее всего закрывать? (вопрос 22.12, INIT: в моменте
+$10, а к концу часа перед выплатой — скромно).
СДЕЛКИ: results/news_hist/news_short_trades.csv (157, вход 00:00 UTC, стоп +40%, 5 дней). Фандинг — архив Binance
  (fundingRate, декабрь в архиве нет). «Экстремальный» — хотя бы одна выплата за срок сделки ≤ −0,3%.
А) ФИКСИРОВАННЫЙ ВЫХОД через N часов (1…120) вместо 5 дней: итог шорта % цены + фандинг (выплаты ≤ −0,3% пропускаем
   с −0,1% за перезаход, как бот) — у экстремальных и у остальных.
Б) ВНУТРИ ЧАСА выплаты: в часах, где следующая выплата ≤ −0,3%, средний путь цены по минутам от :00 до :59 и после
   выплаты (+1…+10 мин) — нет ли регулярного отскока к выплате (шорты закрываются, лонги заходят за фандингом).
   Отдельно: «закрыть на минуте m и перезайти после выплаты» против «закрыть за 8 с до выплаты» (как сейчас).
"""
import numpy as np
import pandas as pd
from concurrent.futures import ThreadPoolExecutor

import history as Hst
import levtier as LT
import pump_life as PL
from spot_listing2 import funding

D, H, M = 86400_000, 3600_000, 60_000
OUT = "results/news_hist"


def minutes(sym, t0, t1):
    parts = []
    for m in Hst.months(pd.Timestamp(t0, unit="ms").date(), pd.Timestamp(t1, unit="ms").date()):
        if m.year == 2026 and m.month == 12:
            for d in pd.date_range(pd.Timestamp(t0, unit="ms").normalize(), min(pd.Timestamp(t1, unit="ms"), pd.Timestamp("2026-12-20"))):
                if d.month == 12:
                    f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{d:%Y-%m-%d}.zip")
                    if f is not None:
                        parts.append(f)
            continue
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1m/{sym}-1m-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    f = pd.concat(parts)
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4]].astype(float)
    f.columns = ["t", "o", "h", "l", "c"]
    f = f.drop_duplicates("t").sort_values("t")
    return f[(f.t >= t0) & (f.t < t1)].reset_index(drop=True)


def main():
    n = pd.read_csv(f"{OUT}/news_short_trades.csv")

    def load(r):
        e, end = int(r["вход"]), int(r["выход_день"] + D)
        return minutes(r["монета"], e - 2 * H, end + H), funding(r["монета"], e - H, end + H)
    with ThreadPoolExecutor(10) as ex:
        data = list(ex.map(load, n.to_dict("records")))
    A, prof, alt = [], [], []
    for r, (k, f) in zip(n.to_dict("records"), data):
        if k is None or f is None or len(k) < 100:
            continue
        e, end = int(r["вход"]), int(r["выход_день"] + D)
        kt = k.t.to_numpy(); kc = k.c.to_numpy(); kh = k.h.to_numpy(); ko = k.o.to_numpy()
        i0 = int(np.searchsorted(kt, e))
        if i0 >= len(k):
            continue
        en = ko[i0]; stop = en * 1.4
        ff = f[(f.t > e) & (f.t < end)]
        extreme = bool((ff.r * 100 <= -0.3).any())
        hit = np.nonzero(kh[i0:] >= stop)[0]
        stop_t = kt[i0 + hit[0]] if len(hit) else 10**15
        for N in list(range(1, 25)) + [30, 36, 48, 60, 72, 96, 120]:
            tN = min(e + N * H, end)
            if stop_t < tN:
                res = -40.0; tx = stop_t
            else:
                j = min(len(k) - 1, int(np.searchsorted(kt, tN)) - 1)
                res = (1 - kc[j] / en) * 100; tx = tN
            fr = ff[ff.t < tx].r.to_numpy() * 100
            fund = fr[fr > -0.3].sum() - 0.1 * (fr <= -0.3).sum()
            A.append({"монета": r["монета"], "экстрим": extreme, "N ч": N, "итог %": res - 0.1 + fund})
        # Б: часы, где следующая выплата ≤ −0,3%
        for ft, fr_ in zip(ff.t.to_numpy(), ff.r.to_numpy() * 100):
            if fr_ > -0.3 or ft >= stop_t:
                continue
            a = int(np.searchsorted(kt, ft - 60 * M)); b = int(np.searchsorted(kt, ft + 11 * M))
            if b - a < 70 or kt[a] != ft - 60 * M:
                continue
            base = ko[a]
            path = (kc[a:b] / base - 1) * 100          # минуты −60…+10 относительно выплаты
            prof.append(path[:71])
            # закрыть на минуте m часа (цена закрытия минуты), перезайти через 1 мин после выплаты (открытие минуты +1)
            reopen = ko[int(np.searchsorted(kt, ft + M))]
            row = {"ставка %": fr_}
            for m_ in (0, 10, 20, 30, 40, 50, 55, 59):
                px = kc[a + m_]
                row[f"выйти в :{m_:02d}"] = (reopen / px - 1) * 100 * -1 * -1 - 0.1   # шорт: выгода = (reopen − px)/px? см. ниже
                row[f"выйти в :{m_:02d}"] = (reopen - px) / px * 100 - 0.1            # >0 — перезашли выше, чем вышли: потеря
            alt.append(row)
    R = pd.DataFrame(A)
    g = R.groupby(["экстрим", "N ч"])["итог %"].agg(["size", "mean", "median"]).round(2).reset_index()
    L = ["# Экстремальный фандинг у шорта по новостям: когда закрывать", "", __doc__.strip(), "",
         f"Сделок: {R.монета.nunique() if len(R) else 0}; с экстремальным фандингом: {R[R.экстрим].groupby('N ч').size().max() if len(R) else 0}", "",
         "## А) Выход через N часов (итог % цены с фандингом и пропусками)", "",
         g.pivot(index="N ч", columns="экстрим", values="mean").rename(columns={True: "экстрим: средняя", False: "остальные: средняя"})
         .join(g.pivot(index="N ч", columns="экстрим", values="median").rename(columns={True: "экстрим: медиана", False: "остальные: медиана"}))
         .round(2).to_markdown(), ""]
    if prof:
        P = np.nanmean(np.array([p for p in prof if len(p) == 71]), axis=0)
        L += [f"## Б) Путь цены в часы перед выплатой ≤ −0,3% ({len(prof)} часов), % от цены в начале часа", "",
              "| минута | " + " | ".join(str(m) for m in (-60, -50, -40, -30, -20, -10, -5, -1, 0, 1, 2, 5, 10)) + " |",
              "|---" * 14 + "|",
              "| цена % | " + " | ".join(f"{P[m + 60]:+.2f}" for m in (-60, -50, -40, -30, -20, -10, -5, -1, 0, 1, 2, 5, 10)) + " |", ""]
        X = pd.DataFrame(alt)
        L += ["Выйти на минуте m часа выплаты и перезайти на 1-й минуте после выплаты: средняя цена перезахода против выхода, % "
              "(меньше — лучше; к этому добавляется сэкономленная выплата, она одинакова для всех вариантов):", "",
              X.drop(columns=["ставка %"]).agg(["mean", "median"]).round(3).to_markdown(), ""]
    open(f"{OUT}/extreme_fund.md", "w").write("\n".join(L))
    R.to_csv(f"{OUT}/extreme_fund_hold.csv", index=False)
    print("\n".join(L))


if __name__ == "__main__":
    main()
