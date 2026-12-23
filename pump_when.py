"""Памп: «кто» (список модели на день, pump_ml.py) + «когда» (начало движения на 5-минутках). 23.12.2026. ПРАВИЛА ЗАФИКСИРОВАНЫ ДО ЗАПУСКА.
Список: топ-30 дня модели на 41 признаке (base, 2022–26) и на 59 (rich, 07.2025–26); контроль — 20 случайных монет дня вне топ-60. Список известен в 00:00 UTC и действует сутки.
Сигнал (первый за сутки, закрытие 5-минутки): Рx — цена ≥ x% от открытия дня (3/5/8/12); РxО — то же и оборот последнего часа ≥ 3× (или 5×) медианного часа за 7 дней; ПРО — закрытие выше максимума прошлых 24 ч и оборот часа ≥ 3×.
Вход — открытие следующей 5-минутки. Издержки 0,3%, фандинг. Выходы: стоп / подвижный (после +a% откат b% от максимума) / тейк / срок. Подвижный стоп считается от максимума ПРОШЛЫХ свечей, исполнение не лучше открытия свечи."""
import os, glob
from concurrent.futures import ProcessPoolExecutor
import datetime as dt, numpy as np, pandas as pd
import history as Hst, pump_life as PL
from spot_listing2 import funding
OUT = "results/pump_when"; D, B = 86_400_000, 300_000
EX = {"с5 п10/10 3д": (.05, .10, .10, None, 3), "с8 п10/10 3д": (.08, .10, .10, None, 3), "с8 п15/15 7д": (.08, .15, .15, None, 7), "с12 п15/12 7д": (.12, .15, .12, None, 7), "с5 т15 1д": (.05, None, None, .15, 1), "с5 т30 3д": (.05, None, None, .30, 3), "с8 т25 3д": (.08, None, None, .25, 3), "с10 3д": (.10, None, None, None, 3)}


def load(s, days):
    b = f"{Hst.ARCHIVE}/data/futures/um"; M = sorted({(pd.Timestamp(x + k * D, unit="ms").year, pd.Timestamp(x + k * D, unit="ms").month) for x in days for k in (-8, 0, 8)}); P = []
    for y, m in M:
        if (y, m) > (2026, 12): continue
        if (y, m) == (2026, 12): P += [PL.zip_csv(f"{b}/daily/klines/{s}/5m/{s}-5m-2026-12-{d:02d}.zip") for d in range(1, 23)]
        else: P.append(PL.zip_csv(f"{b}/monthly/klines/{s}/5m/{s}-5m-{y}-{m:02d}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float); a = k.to_numpy(); a = a[np.unique(a[:, 0], return_index=True)[1]]; return a


def out(k, i, st, act, tr, tp, days):
    z = min(i + days * 288, len(k)); e = k[i, 1]; o, h, l, c = k[i:z, 1], k[i:z, 2], k[i:z, 3], k[i:z, 4]
    pk = np.maximum.accumulate(np.r_[e, h[:-1]]); S = np.full(len(o), e * (1 - st))
    if act: S = np.where(pk >= e * (1 + act), np.maximum(S, pk * (1 - tr)), S)
    a = np.flatnonzero(l <= S); ja = a[0] if len(a) else 10 ** 9; jb = 10 ** 9
    if tp: b = np.flatnonzero(h >= e * (1 + tp)); jb = b[0] if len(b) else jb
    if ja <= jb and ja < 10 ** 9: return (min(S[ja], max(o[ja], l[ja])) / e - 1) * 100, i + ja
    if jb < 10 ** 9: return tp * 100, i + jb
    return (c[-1] / e - 1) * 100, z - 1


def one(a):
    s, g = a
    try:
        k = load(s, g.day.unique())
        if k is None: return []
        t = k[:, 0].astype("int64"); q = pd.Series(k[:, 5]); qh = q.rolling(12).sum(); med = qh.rolling(2016, min_periods=600).median().shift(12).to_numpy(); v = qh.to_numpy() / med; hi = pd.Series(k[:, 2]).rolling(288, min_periods=200).max().shift(1).to_numpy(); c = k[:, 4]
        f = funding(s, int(t[0]), int(t[-1])); fc = np.zeros(len(t))
        if f is not None: f = f.sort_values("t"); cs = np.r_[0, f.r.cumsum().to_numpy()] * 100; fc = cs[np.searchsorted(f.t.to_numpy(), t + B, side="left")]
        R = []
        for day, x in g.groupby("day"):
            a, b = np.searchsorted(t, [day, day + D])
            if b - a < 200 or t[a] != day: continue
            op = k[a, 1]; mv = c[a:b] / op - 1; vv = np.nan_to_num(v[a:b]); T = {}
            for p in (3, 5, 8, 12): m = mv >= p / 100; T[f"Р{p}"] = m; T[f"Р{p}О3"] = m & (vv >= 3); T[f"Р{p}О5"] = m & (vv >= 5)
            T["ПРО"] = (c[a:b] > hi[a:b]) & (vv >= 3); T["в начале дня"] = np.r_[True, np.zeros(b - a - 1, bool)]
            for nm, m in T.items():
                w = np.flatnonzero(m)
                if not len(w): continue
                i = a + w[0] + (0 if nm == "в начале дня" else 1)
                if i + 300 >= len(t): continue
                r = {"s": s, "day": day, "сигнал": nm, "t": int(t[i]), "ход": (k[i, 1] / op - 1) * 100, "объём x": vv[w[0]], "мин до": w[0] * 5}
                for en, p in EX.items(): y, j = out(k, i, *p); r[en] = y - (fc[j] - fc[i]) - .3; r[en + " до"] = int(t[j])
                z = min(i + 864, len(t)); r["макс3д"] = (k[i:z, 2].max() / k[i, 1] - 1) * 100
                for y in x.itertuples(): R.append({**r, "l": y.l, "rk": y.rk})
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); L = pd.read_csv("results/pump_ml/lists.csv.gz"); w = L.groupby("s").size().sort_values(ascending=False).index[a::n]; J = [(s, g) for s, g in L[L.s.isin(w)].groupby("s")]; R = []
        with ProcessPoolExecutor(4) as ex:
            for r in ex.map(one, J): R += r
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv.gz", index=False, float_format="%.3f"); print(len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv.gz")]); print(len(A))
        for nm, g in (("base", A[A.l == "base"]), ("rich", A[A.l == "rich"]), ("rand", A[A.l == "rand"])): g.drop(columns="l").to_csv(f"{OUT}/{nm}.csv.gz", index=False, float_format="%.3f")
