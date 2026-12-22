"""
Сколько НА САМОМ ДЕЛЕ стоит пропуск выплаты фандинга у шорта (22.12.2026). Раньше считали перезаход по 0,1% (только комиссия),
но минутки показали: перед выплатой цена подрастает, а сразу после — падает, и шорт перезаходит НИЖЕ, чем вышел.
СОБЫТИЯ: выплаты ≤ −0,3% внутри новостных шортов 2026 (news_short_trades.csv, до стопа). ЦЕНЫ: тиковые сделки Binance (aggTrades).
Выгода пропуска против «держать», % цены (>0 — пропуск выгоден):
  |ставка| + (перезаход / выход − 1) × 100 − 0,1 (комиссия). Перезаход ниже выхода для шорта — потеря.
Выход: за 8 с (как бот), за 1/5/10/15/20/30 мин. Перезаход: через 2 с и 60 с после выплаты.
"""
import io, zipfile
import numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
import history as Hst
import extreme_fund as X
from spot_listing2 import funding
D, H = 86400_000, 3600_000
OUT = "results/news_hist"
n = pd.read_csv(f"{OUT}/news_short_trades.csv").to_dict("records")


def evs(r):
    e, end = int(r["вход"]), int(r["выход_день"] + D)
    f = funding(r["монета"], e - H, end + H)
    if f is None: return []
    f = f[(f.t > e) & (f.t < end) & (f.r * 100 <= -0.3)]
    if not len(f): return []
    k = X.minutes(r["монета"], e, end)
    if k is None or not len(k): return []
    hit = np.nonzero(k.h.to_numpy() >= k.o.iloc[0] * 1.4)[0]
    st = k.t.iloc[hit[0]] if len(hit) else 10**15
    return [(r["монета"], int(t), float(x) * 100) for t, x in zip(f.t, f.r) if t < st]


def ticks(key):
    s, d = key
    u = f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip"
    for _ in range(3):
        try:
            r = requests.get(u, timeout=120)
            if r.status_code == 404: return key, None
            if r.status_code == 200:
                z = zipfile.ZipFile(io.BytesIO(r.content))
                f = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[1, 5], low_memory=False)
                f = f.apply(pd.to_numeric, errors="coerce").dropna()
                return key, (f[5].to_numpy(), f[1].to_numpy())
        except Exception as e:  # noqa: BLE001
            print(key, repr(e))
    return key, None


with ThreadPoolExecutor(8) as ex:
    E = sorted({x for l in ex.map(evs, n) for x in l})
day = lambda t: pd.Timestamp(t, unit="ms").strftime("%Y-%m-%d")
need = {}
for s, t, r in E:
    t = round(t / 60000) * 60000
    need.setdefault((s, day(t - 31 * 60000)), []); need.setdefault((s, day(t + 61000)), [])
print("событий", len(E), "файлов", len(need), flush=True)
rows = []
bysym = {}
for k in need: bysym.setdefault(k[0], []).append(k)
def one(s):
    T = [v for _, v in map(ticks, sorted(bysym[s])) if v is not None]
    if not T: return []
    tt = np.concatenate([a for a, _ in T]); pp = np.concatenate([b for _, b in T]); o = np.argsort(tt, kind="stable"); tt, pp = tt[o], pp[o]
    out = []
    for s_, t0, r in E:
        if s_ != s: continue
        t = round(t0 / 60000) * 60000
        def at(x):
            i = np.searchsorted(tt, x, side="right") - 1
            return pp[i] if i >= 0 and x - tt[i] < 120_000 else np.nan
        row = {"монета": s, "t": t, "ставка": r}
        for nm, sec in (("8с", 8), ("1м", 60), ("5м", 300), ("10м", 600), ("15м", 900), ("20м", 1200), ("30м", 1800)):
            for re_ in (2, 60):
                row[f"{nm}/+{re_}с"] = -r + (at(t + re_ * 1000) / at(t - sec * 1000) - 1) * 100 - 0.1
        out.append(row)
    return out
with ThreadPoolExecutor(3) as ex:
    for l in ex.map(one, list(bysym)): rows += l
R = pd.DataFrame(rows); R.to_csv(f"{OUT}/skip_cost.csv", index=False)
R["группа"] = pd.cut(-R["ставка"], [0.29, 0.5, 1.0, 9], labels=["0,3–0,5%", "0,5–1%", "≥1%"])
c = [x for x in R.columns if "/+" in x]
L = ["# Пропуск выплаты: реальная выгода по тикам", "", __doc__.strip(), "", f"Событий {len(R)}, монет {R['монета'].nunique()}", ""]
def tab(g):
    return pd.DataFrame({"средняя": g[c].mean(), "медиана": g[c].median(), "выгодно %": (g[c] > 0).mean() * 100, "средняя по монетам": g.groupby("монета")[c].mean().mean()}).round(2).to_markdown()
L += ["## Все", "", tab(R), ""]
for g, x in R.groupby("группа", observed=True):
    L += [f"## Ставка {g}: событий {len(x)}, монет {x['монета'].nunique()}", "", tab(x), ""]
open(f"{OUT}/skip_cost.md", "w").write("\n".join(L)); print("\n".join(L))
