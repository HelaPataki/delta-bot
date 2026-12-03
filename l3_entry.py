"""
L3: можно ли войти лучше по младшему таймфрейму (идея Анастасии 03.12.2026 после трёх стопов разом).

Сигналы: все сделки L3 из прогонов l3_hourly (2023–2026, тейк 20 / стоп 10, капа $10M–2B) + живые из l3_signals.csv.
Свечи 15m из архива Binance (дневные файлы) от входа до +7 дней; 1h собираем из 15m.

БАЗА (как сейчас): вход по рынку в момент сигнала, стоп −10%, тейк +20%, держим 7 дней.
  Группы базы: «тейк»; «стоп, потом дошло до тейка» (после стопа цена за 7 дней от входа всё же дошла до +20%);
  «стоп и не дошло»; «по времени».
ВАРИАНТЫ: ждём разворот на ТФ 15m или 1h — первая свеча, закрывшаяся выше хая предыдущей свечи, — не дольше W часов
  (4 / 12 / 24). Не дождались — сигнал не берём. Вход по закрытию свечи разворота.
  Стоп: «−10%» от нового входа или «под минимумом» (самый низкий лой от сигнала до разворота −0,5%, не больше 10%).
  Тейк: «+20%» от нового входа, «цена тейка сигнала» (сигнал × 1,2) или «2R» (для стопа под минимумом).
  Держим до конца тех же 7 дней от сигнала. Если стоп и тейк в одной свече — стоп. Комиссия 0,1%.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/l3_entry"
M15 = 15 * 60 * 1000
HOLD = 7 * 24 * 4
FEE = 0.1


def signals():
    fr = []
    for f in ("results/l3_hourly/trades.csv.gz", "results/l3_hourly_2023/trades.csv.gz"):
        q = pd.read_csv(f)
        q = q[(q["тейк/стоп"] == "20/10") & q["капа $M"].between(10, 2000)]
        fr.append(q[["монета", "вход"]].assign(источник="история"))
    q = pd.concat(fr).drop_duplicates(["монета", "вход"])
    s = pd.read_csv("l3_signals.csv")
    s = s[s["событие"] == "сигнал"].drop_duplicates(["монета", "время (Киев)"])
    ts = pd.to_datetime("2026." + s["время (Киев)"].str.replace(", ", " "), format="%Y.%d.%m %H:%M") \
        .dt.tz_localize("Europe/Kyiv").dt.tz_convert("UTC")
    live = pd.DataFrame({"монета": s["монета"].values, "вход": ts.dt.tz_convert(None).values.astype("datetime64[ms]").astype("int64"),
                         "источник": "вживую"})            # вход — в момент сигнала (цена сигнала = цена входа)
    return pd.concat([q, live], ignore_index=True).sort_values("вход").reset_index(drop=True)


def k15(sym, t0):
    d0 = pd.Timestamp(t0, unit="ms").date()
    days = [d0 + dt.timedelta(days=i) for i in range(9)]
    today = dt.datetime.now(dt.timezone.utc).date()
    urls = [f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip" for d in days if d < today]
    frames = [f for f in map(PL.zip_csv, urls) if f is not None]
    if not frames:
        return None
    df = pd.concat(frames)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :6].astype(float)
    df.columns = ["t", "o", "h", "l", "c", "v"]
    return df.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def walk(h, l, c, j, e, stop_px, take_px, end):
    """Лонг с входом e после свечи j (проверка со свечи j+1) до end. Возвращает (итог %, исход)."""
    for i in range(j + 1, end):
        if l[i] <= stop_px:
            return (stop_px / e - 1) * 100 - FEE, "стоп"
        if h[i] >= take_px:
            return (take_px / e - 1) * 100 - FEE, "тейк"
    return (c[end - 1] / e - 1) * 100 - FEE, "время"


def one(row):
    sym, t0 = row["монета"], int(row["вход"])
    k = k15(sym, t0)
    if k is None:
        return None
    j0 = int(np.searchsorted(k.t.to_numpy(), t0))
    if j0 >= len(k) or k.t.iloc[j0] - t0 > M15:
        return None
    end = j0 + HOLD
    if end > len(k):
        return None
    o, h, l, c = (k[x].to_numpy() for x in ("o", "h", "l", "c"))
    e0 = o[j0]
    out = {"монета": sym, "вход": t0, "источник": row["источник"]}
    # база: вход по открытию j0 → проверка с самой j0
    r, how = walk(h, l, c, j0 - 1, e0, e0 * 0.9, e0 * 1.2, end)
    out["база %"], out["база исход"] = r, how
    if how == "стоп":
        out["группа"] = "стоп, потом дошло до тейка" if h[j0:end].max() >= e0 * 1.2 else "стоп и не дошло"
    else:
        out["группа"] = how
    out["макс за 7д %"] = (h[j0:end].max() / e0 - 1) * 100
    out["мин за 7д %"] = (l[j0:end].min() / e0 - 1) * 100
    for tf, step in (("15m", 1), ("1h", 4)):
        n = (end - j0) // step
        H = h[j0:j0 + n * step].reshape(n, step).max(1)
        L = l[j0:j0 + n * step].reshape(n, step).min(1)
        C = c[j0:j0 + n * step].reshape(n, step)[:, -1]
        for W in (4, 12, 24):
            lim = W * 4 // step
            jr = None
            for i in range(1, min(lim + 1, n)):
                if C[i] > H[i - 1]:
                    jr = i
                    break
            key = f"{tf} ждём {W}ч"
            if jr is None:
                out[f"{key} вошли"] = 0
                continue
            e = C[jr]
            lo = L[:jr + 1].min() * 0.995
            out[f"{key} вошли"] = 1
            out[f"{key} вход к сигналу %"] = (e / e0 - 1) * 100
            st_struct = max(lo, e * 0.9)
            for sname, spx in (("−10%", e * 0.9), ("под минимумом", st_struct)):
                for tname, tpx in (("+20%", e * 1.2), ("тейк сигнала", e0 * 1.2), ("2R", e + 2 * (e - spx))):
                    if sname == "−10%" and tname == "2R":
                        continue
                    if tpx <= e:
                        r_, how_ = 0.0 - FEE, "тейк"
                    else:
                        r_, how_ = walk(H, L, C, jr, e, spx, tpx, n)
                    out[f"{key} | {sname} | {tname}"] = r_
                    out[f"{key} | {sname} | {tname} исход"] = how_
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    S = signals().iloc[k_::n_]
    R = []
    with ThreadPoolExecutor(6) as ex:
        for n, r in enumerate(ex.map(lambda x: one(x[1]), S.iterrows())):
            if r:
                R.append(r)
            if n % 25 == 0:
                print(f"{n}/{len(S)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["вход"], unit="ms").dt.year
    hist = A[A["источник"] == "история"]
    out = ["# L3: вход по младшему таймфрейму", "", __doc__.strip(), "",
           f"Сигналов: история {len(hist)}, вживую {(A['источник'] == 'вживую').sum()}.", "",
           "## База (как сейчас)", "",
           hist.groupby("группа").agg(сигналов=("база %", "size"), средний=("база %", "mean")).round(2).to_markdown(),
           "", f"Всего: в среднем {hist['база %'].mean():.2f}% на сигнал, в плюсе {(hist['база %'] > 0).mean() * 100:.0f}%.", ""]
    rows = []
    variants = [c for c in A.columns if " | " in c and not c.endswith("исход")]
    for v in variants:
        key = v.split(" | ")[0]
        ent = hist[f"{key} вошли"] == 1
        r = hist[v].where(ent, 0.0)                         # не вошли = 0
        how = hist[v + " исход"]
        row = {"вариант": v, "вошли %": round(ent.mean() * 100), "на сигнал %": round(r.mean(), 2),
               "на сделку %": round(hist.loc[ent, v].mean(), 2), "в плюсе (из сделок) %": round((hist.loc[ent, v] > 0).mean() * 100)}
        for y in (2023, 2024, 2025, 2026):
            row[f"{y}"] = round(r[hist["год"] == y].mean(), 2)
        for g, short in (("тейк", "тейки базы"), ("стоп, потом дошло до тейка", "стоп→потом тейк"),
                         ("стоп и не дошло", "стоп и не дошло")):
            m = hist["группа"] == g
            row[f"{short}: вошли %"] = round((ent & m).sum() / max(m.sum(), 1) * 100)
            row[f"{short}: тейк %"] = round(((how == "тейк") & ent & m).sum() / max(m.sum(), 1) * 100)
            row[f"{short}: ср %"] = round(r[m].mean(), 1)
        rows.append(row)
    base = {"вариант": "БАЗА: по рынку, −10% / +20%", "вошли %": 100, "на сигнал %": round(hist["база %"].mean(), 2),
            "на сделку %": round(hist["база %"].mean(), 2), "в плюсе (из сделок) %": round((hist["база %"] > 0).mean() * 100)}
    for y in (2023, 2024, 2025, 2026):
        base[f"{y}"] = round(hist[hist["год"] == y]["база %"].mean(), 2)
    T = pd.DataFrame([base] + rows).sort_values("на сигнал %", ascending=False)
    out += ["## Варианты входа (история; «на сигнал» — не вошли = 0)", "", T.to_markdown(index=False), ""]
    best = T.iloc[0]["вариант"] if T.iloc[0]["вариант"] != base["вариант"] else T.iloc[1]["вариант"]
    lv = A[A["источник"] == "вживую"].copy()
    lv["дата"] = pd.to_datetime(lv["вход"], unit="ms").dt.tz_localize("UTC").dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m %H:%M")
    cols = ["монета", "дата", "группа", "база %", f"{best.split(' | ')[0]} вошли", best]
    out += [f"## Живые сигналы: база и лучший вариант ({best})", "",
            lv[[c for c in cols if c in lv.columns]].round(1).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/l3_entry_all.csv.gz", index=False)
    with open(f"{OUT}/l3_entry_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:30]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
