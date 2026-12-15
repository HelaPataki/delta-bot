"""Беглый взгляд 15.12.2026 (Анастасия): что дают наши собственные данные — журнал пампов и ликвидации.
1) ПАМПЫ (server_data/pumps.csv, ≥30% от минимума 24 ч): первое появление монеты. Шорт по цене следующей минуты,
   ход через 1 / 4 / 24 ч и худший ход вверх за 24 ч. Отдельно — «ещё у вершины» (цена ≥ 90% максимума) и «уже откатила».
2) КАСКАДЫ ЛИКВИДАЦИЙ (server_data/book/*_liq.csv.gz): минута, где по монете принудительно закрыто ≥ $X.
   Цена после этой минуты через 5 / 15 / 60 мин: отскок (против ликвидаций) или продолжение.
Цены: 1-минутные свечи архива data.binance.vision. Комиссия не учтена (это разведка, не стратегия)."""
import glob, io, os, zipfile, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import pandas as pd, requests

OUT = "results/peek_dec"; os.makedirs(OUT, exist_ok=True)
KYIV = dt.timezone(dt.timedelta(hours=2))
_cache = {}


def day_klines(sym, day):
    k = (sym, day)
    if k in _cache:
        return _cache[k]
    url = f"https://data.binance.vision/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{day}.zip"
    df = None
    try:
        r = requests.get(url, timeout=60)
        if r.status_code != 200:
            print("нет свечей", sym, day, r.status_code)
        if r.status_code == 200:
            z = zipfile.ZipFile(io.BytesIO(r.content))
            raw = z.read(z.namelist()[0]).decode()
            df = pd.read_csv(io.StringIO(raw), header=None)
            if not str(df.iloc[0, 0]).isdigit():
                df = df.iloc[1:]
            df = df.iloc[:, :6].astype(float)
            df.columns = ["t", "o", "h", "l", "c", "v"]
    except Exception as e:
        print("klines", sym, day, e)
    _cache[k] = df
    return df


def klines(sym, t0_ms, t1_ms):
    days = pd.date_range(pd.to_datetime(t0_ms, unit="ms").normalize(), pd.to_datetime(t1_ms, unit="ms").normalize())
    parts = [day_klines(sym, d.strftime("%Y-%m-%d")) for d in days]
    parts = [p for p in parts if p is not None]
    return pd.concat(parts).sort_values("t").reset_index(drop=True) if parts else None


def prefetch(pairs):
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(lambda a: day_klines(*a), pairs))


# ---------- 1. пампы
p = pd.read_csv("server_data/pumps.csv")
p["ts"] = pd.to_datetime(p["замечен (Киев)"], format="%d.%m.%Y %H:%M").dt.tz_localize(KYIV)
p = p[p["монета"].str.endswith("USDT")]
p = p.sort_values("ts").groupby("монета").first().reset_index()
p["t"] = p.ts.map(lambda x: int(x.timestamp() * 1000))
last_day = (dt.datetime.utcnow() - dt.timedelta(days=1)).date()
recs = p.to_dict("records")
prefetch([(r["монета"], d.strftime("%Y-%m-%d")) for r in recs
          for d in pd.date_range(pd.to_datetime(r["t"], unit="ms").normalize(), periods=2) if d.date() <= last_day])
rows = []
for r in recs:
    k = klines(r["монета"], r["t"], r["t"] + 25 * 3600_000)
    if k is None:
        continue
    k = k[k.t >= r["t"] + 60_000]
    if k.empty:
        continue
    e = k.o.iloc[0]
    res = {"монета": r["монета"], "замечен": r["замечен (Киев)"], "у вершины": r["цена"] >= 0.9 * r["макс 24ч"],
           "рост от мин %": r["от мин до макс %"], "оборот к обычному": r["оборот к обычному дню"]}
    for name, h in (("1ч", 1), ("4ч", 4), ("24ч", 24)):
        w = k[k.t <= k.t.iloc[0] + h * 3600_000]
        res[f"шорт {name} %"] = round((e / w.c.iloc[-1] - 1) * 100, 2) if (w.t.iloc[-1] - w.t.iloc[0]) >= h * 3600_000 * 0.95 else None
    w24 = k[k.t <= k.t.iloc[0] + 24 * 3600_000]
    res["худший ход вверх 24ч %"] = round((w24.h.max() / e - 1) * 100, 2)
    rows.append(res)
pumps = pd.DataFrame(rows)
print("пампов с ценами:", len(pumps), "из", len(recs))
pumps.to_csv(f"{OUT}/pumps_after.csv", index=False)

# ---------- 2. каскады ликвидаций
files = sorted(glob.glob("server_data/book/*_liq.csv.gz"))
L = []
for f in files:
    d = pd.read_csv(f, header=None)
    if not str(d.iloc[0, 0]).isdigit():
        d = d.iloc[1:]
    d = d.iloc[:, :7]
    d.columns = ["t", "sym", "side", "p", "ap", "q", "usd"]
    L.append(d)
liq = pd.concat(L)
liq["t"] = liq.t.astype("int64"); liq["usd"] = liq.usd.astype(float)
liq = liq[~liq.sym.isin(["BTCUSDT", "ETHUSDT"])]                   # крупняк — отдельная история
liq["m"] = liq.t // 60_000 * 60_000
agg = liq.groupby(["sym", "m", "side"]).usd.sum().reset_index()
casc = agg[agg.usd >= 50_000].copy()
casc = casc[casc.m < (pd.Timestamp(last_day) + pd.Timedelta(days=1)).value // 10**6 - 3600_000]
# одна монета — не чаще раза в 30 мин (иначе один каскад считается много раз)
casc = casc.sort_values("m")
keep, lastm = [], {}
for r in casc.itertuples():
    if r.m - lastm.get(r.sym, -10**15) >= 30 * 60_000:
        keep.append(r.Index); lastm[r.sym] = r.m
casc = casc.loc[keep]
prefetch({(r.sym, pd.to_datetime(r.m, unit="ms").strftime("%Y-%m-%d")) for r in casc.itertuples()} |
         {(r.sym, (pd.to_datetime(r.m, unit="ms") + pd.Timedelta(hours=1)).strftime("%Y-%m-%d")) for r in casc.itertuples()})
rows = []
for r in casc.itertuples():
    k = klines(r.sym, r.m, r.m + 2 * 3600_000)
    if k is None:
        continue
    k = k.set_index("t")
    if r.m not in k.index or r.m + 60 * 60_000 not in k.index:
        continue
    c0 = k.c[r.m]
    before = (c0 / k.o[r.m] - 1) * 100
    # SELL = выбило лонги (цена падала) → «отскок» = рост. BUY = выбило шорты → «отскок» = падение.
    sg = 1 if r.side == "SELL" else -1
    res = {"монета": r.sym, "время (Киев)": pd.to_datetime(r.m, unit="ms").tz_localize("UTC").tz_convert(KYIV).strftime("%d.%m %H:%M"),
           "выбило": "лонги" if r.side == "SELL" else "шорты", "ликвидаций $": round(r.usd), "ход минуты %": round(before, 2)}
    for mins in (5, 15, 60):
        res[f"отскок {mins}м %"] = round(sg * (k.c[r.m + mins * 60_000] / c0 - 1) * 100, 2)
    rows.append(res)
cas = pd.DataFrame(rows)
cas.to_csv(f"{OUT}/liq_cascades.csv", index=False)

# ---------- сводка
def tbl(g, cols):
    out = g[cols].agg(["mean", "median", "count"]).round(2)
    return out.to_markdown()

md = [__doc__, f"\nДанные: пампы {len(pumps)} монет; ликвидаций {len(liq)} строк за {len(files)} дн., каскадов ≥$50k/мин: {len(cas)}.\n"]
md.append("## 1. Шорт после пампа (по цене следующей минуты), % — плюс = цена упала\n")
for lab, g in (("все", pumps), ("ещё у вершины", pumps[pumps["у вершины"]]), ("уже откатила", pumps[~pumps["у вершины"]])):
    md.append(f"### {lab} ({len(g)})\n")
    md.append(tbl(g, ["шорт 1ч %", "шорт 4ч %", "шорт 24ч %", "худший ход вверх 24ч %"]) + "\n")
    md.append(f"в плюсе через 24 ч: {(g['шорт 24ч %'] > 0).mean():.0%}\n")
md.append("## 2. После каскада ликвидаций, % — плюс = отскок (против ликвидаций)\n")
for lab, g in cas.groupby("выбило"):
    md.append(f"### выбило {lab} ({len(g)})\n")
    md.append(tbl(g, ["ход минуты %", "отскок 5м %", "отскок 15м %", "отскок 60м %"]) + "\n")
for thr in (100_000, 250_000, 500_000):
    g = cas[cas["ликвидаций $"] >= thr]
    if len(g):
        md.append(f"\nКаскады ≥ ${thr:,}: {len(g)}; отскок 5/15/60 м средний: "
                  f"{g['отскок 5м %'].mean():.2f} / {g['отскок 15м %'].mean():.2f} / {g['отскок 60м %'].mean():.2f}; "
                  f"в плюсе через 15 м: {(g['отскок 15м %'] > 0).mean():.0%}")
open(f"{OUT}/peek_summary.md", "w").write("\n".join(md))
print("\n".join(md))
