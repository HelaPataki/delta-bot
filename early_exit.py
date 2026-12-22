"""
Ранний выход из шорта перед экстремальной выплатой — по ПРОГНОЗНОЙ ставке, которую бот видит за 30/20/10 мин (22.12.2026).
ПРОГНОЗ: как у Binance — взвешенное по времени среднее премии (premiumIndexKlines 1m) с начала интервала до момента решения,
  плюс clamp(0,01% − P, ±0,05%), делим на 8/интервал. Сверка: прогноз на конец интервала против фактической ставки.
НАБОРЫ: «все» — все перпы, у которых в 2026 (янв–ноя) была выплата ≤ −1%; «новости» — выплаты внутри новостных шортов до стопа.
  Отбор — только по прогнозу (сюда входят и выплаты, которые к концу часа ослабли).
СРАВНЕНИЕ с «просто держать», % цены, комиссия 0,1% за перезаход, перезаход через 2 с после выплаты (тики aggTrades):
  сейчас — выход за 8 с, только если итоговая ставка ≤ −0,3%; рано — выход в момент решения.
  разница = рано − сейчас.
"""
import io, os, zipfile
import numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
import history as Hst, pump_life as PL, extreme_fund as X
from spot_listing2 import funding
D, H, M = 86400_000, 3600_000, 60_000
YR = int(os.environ.get("NEWS_YEAR", 2026))
OUT = "results/news_hist" if YR == 2026 else f"results/news_{YR}"
Y0, Y1 = int(pd.Timestamp(f"{YR}-01-01").timestamp() * 1000), int(pd.Timestamp("2026-12-01" if YR == 2026 else f"{YR + 1}-01-10").timestamp() * 1000)
LEADS = (30, 20, 10)


def fsym(s):
    try:
        f = funding(s, Y0 - D, Y1)
    except Exception:  # noqa: BLE001
        return s, None
    if f is None or len(f) < 5: return s, None
    f = f.copy(); f["t"] = (f.t / M).round().astype("int64") * M
    return s, f.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def prem(s, months):
    out = []
    for m in months:
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/premiumIndexKlines/{s}/1m/{s}-1m-{m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 4]].astype(float); f.columns = ["t", "p"]; out.append(f)
    return pd.concat(out).drop_duplicates("t").sort_values("t") if out else None


def est(p, h):
    if len(p) == 0: return np.nan
    w = np.arange(1, len(p) + 1); P = (p * w).sum() / w.sum() * 100
    return (P + np.clip(0.01 - P, -0.05, 0.05)) / (8 / h)


def day(t): return pd.Timestamp(t, unit="ms").strftime("%Y-%m-%d")


def ticks(s, d):
    for _ in range(3):
        try:
            r = requests.get(f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip", timeout=120)
            if r.status_code == 404: return None
            if r.status_code == 200:
                z = zipfile.ZipFile(io.BytesIO(r.content))
                f = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[1, 5], low_memory=False).apply(pd.to_numeric, errors="coerce").dropna()
                return f[5].to_numpy(), f[1].to_numpy()
        except Exception as e:  # noqa: BLE001
            print(s, d, repr(e), flush=True)
    return None


def one(a):
    s, f, wins = a
    try:
        f["h"] = (f.t.diff() / H).round()
        low = f[(f.r * 100 <= -0.3)]
        if not len(low): return []
        months = sorted({pd.Timestamp(t - D, unit="ms").strftime("%Y-%m") for t in low.t} | {pd.Timestamp(t, unit="ms").strftime("%Y-%m") for t in low.t})
        months = [m for m in months if m >= f"{YR}-01"]
        q = prem(s, months)
        if q is None: return []
        qt, qp = q.t.to_numpy(), q.p.to_numpy(); ev = []
        for t, r, h in zip(f.t, f.r * 100, f.h):
            if t < Y0 or not (1 <= h <= 8): continue
            a0 = np.searchsorted(qt, t - h * H); full = qp[a0:np.searchsorted(qt, t)]
            if len(full) < h * 60 * 0.9: continue
            row = {"монета": s, "t": int(t), "ставка": r, "h": h, "прогноз полн": est(full, h), "новости": any(x <= t < y for x, y in wins)}
            for L in LEADS: row[f"прогноз {L}"] = est(qp[a0:np.searchsorted(qt, t - L * M)], h)
            if min(row[f"прогноз {L}"] for L in LEADS) <= -0.5: ev.append(row)
        cache = {}
        for e in ev:
            t = e["t"]; T = []
            for d in sorted({day(t - 31 * M), day(t + M)}):
                if d not in cache:
                    if len(cache) > 1: cache.pop(next(iter(cache)))
                    cache[d] = ticks(s, d)
                if cache[d] is not None: T.append(cache[d])
            if not T: continue
            tt = np.concatenate([x for x, _ in T]); pp = np.concatenate([x for _, x in T])
            def at(x):
                i = np.searchsorted(tt, x, side="right") - 1
                return pp[i] if i >= 0 and x - tt[i] < 120_000 else np.nan
            re2 = at(t + 2000); r = e["ставка"]
            e["сейчас"] = (-r + (re2 / at(t - 8000) - 1) * 100 - 0.1) if r <= -0.3 else 0.0
            for L in LEADS: e[f"рано {L}"] = -r + (re2 / at(t - L * M) - 1) * 100 - 0.1
        print(s, len(ev), flush=True)
        return ev
    except Exception as e:  # noqa: BLE001
        print(s, repr(e), flush=True); return []


def main():
    n = pd.read_csv(f"{OUT}/news_short_trades.csv").to_dict("records")
    with ThreadPoolExecutor(16) as ex: F = dict(ex.map(fsym, [s for s in Hst.list_symbols() if s.endswith("USDT")]))
    F = {s: f for s, f in F.items() if f is not None}
    print("монет с фандингом", len(F), flush=True)
    W = {}
    for r in n:
        e, end = int(r["вход"]), int(r["выход_день"] + D); s = r["монета"]
        if s not in F or not ((F[s].t > e) & (F[s].t < end) & (F[s].r * 100 <= -0.3)).any(): continue
        k = X.minutes(s, e, end)
        if k is None or not len(k): continue
        hit = np.nonzero(k.h.to_numpy() >= k.o.iloc[0] * 1.4)[0]
        W.setdefault(s, []).append((e + 1, int(k.t.iloc[hit[0]]) if len(hit) else end))
    job = [(s, f, W.get(s, [])) for s, f in F.items() if s in W or (YR == 2026 and (f[f.t >= Y0].r * 100 <= -1).any())]
    print("монет в работе", len(job), flush=True)
    with ThreadPoolExecutor(4) as ex: R = pd.DataFrame([x for l in ex.map(one, job) for x in l])
    R.to_csv(f"{OUT}/early_exit.csv.gz", index=False)
    R["мес"] = pd.to_datetime(R.t, unit="ms").dt.month
    L_ = ["# Ранний выход перед выплатой по прогнозной ставке", "", __doc__.strip(), "", f"Выплат {len(R)}, монет {R['монета'].nunique()}",
          f"Сверка прогноза: корреляция с фактом {R['прогноз полн'].corr(R['ставка']):.3f}, медиана |ошибки| {(R['прогноз полн'] - R['ставка']).abs().median():.3f}%", ""]
    for nm, S in (("все", R), ("новости", R[R["новости"]])):
        rows = []
        for L in LEADS:
            for lo, hi in ((-0.5, -1), (-1, -99), (-1.5, -99)):
                x = S[(S[f"прогноз {L}"] <= lo) & (S[f"прогноз {L}"] > hi)].dropna(subset=["сейчас", f"рано {L}"])
                if not len(x): continue
                d = x[f"рано {L}"] - x["сейчас"]; bm = d.groupby(x["монета"]).mean()
                rows.append({"за мин": L, "прогноз": f"{lo}…{hi if hi > -99 else ''}", "выплат": len(x), "монет": x["монета"].nunique(), "ставка итог": x["ставка"].median(),
                             "сейчас": x["сейчас"].mean(), "рано": x[f"рано {L}"].mean(), "разница": d.mean(), "медиана разн": d.median(), "лучше %": (d > 0).mean() * 100,
                             "по монетам": bm.mean(), "монет в плюсе %": (bm > 0).mean() * 100, "янв–июн": d[x["мес"] <= 6].mean(), "июл–ноя": d[x["мес"] > 6].mean(),
                             "без топ-1% ": d[d < d.quantile(.99)].mean(), "95% худш": d.quantile(.05)})
        L_ += [f"## {nm}", "", pd.DataFrame(rows).round(2).to_markdown(index=False), ""]
    open(f"{OUT}/early_exit.md", "w").write("\n".join(L_)); print("\n".join(L_))


if __name__ == "__main__": main()
