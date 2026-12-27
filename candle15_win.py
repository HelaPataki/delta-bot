"""Что общего у удачных: 15м-свеча ×20/30/50/100+ → ордер лонг на тик выше верха, сутки. Первая свеча выше порога за сутки. Признаки только до момента входа. 27.12.2026. ЗАФИКСИРОВАНО ДО ЗАПУСКА."""
import os, glob
os.environ.setdefault("START", "2021-12-01")
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL, tradfi
from spot_listing2 import funding
OUT = "results/candle15_win"; M = 900_000; FROM = pd.Timestamp("2022-01-01").value // 10**6; HD = {"1д": 96, "3д": 288}
STS = ("5", "10", "15", "край"); TKS = ("20", "30", "0"); NC = set(open("results/candle15_brk/noncoin.txt").read().split()); BT = {}


def run(k, j, e, sd, sp, tp, n):
    """вход в свече j по цене e; sp/tp — цены стопа/тейка"""
    o, h, l, c = k; O, H, L = o[j:j + n], h[j:j + n], l[j:j + n]
    a = np.flatnonzero(L <= sp if sd > 0 else H >= sp); b = np.flatnonzero(H >= tp if sd > 0 else L <= tp) if tp else []
    ja = a[0] if len(a) else 10**9; jb = b[0] if len(b) else 10**9
    if ja == jb == 10**9: p, z = c[j + n - 1], j + n - 1
    elif jb < ja: p, z = tp, j + jb
    else: p, z = (sp if not ja else (min(sp, O[ja]) if sd > 0 else max(sp, O[ja]))), j + ja
    return sd * (p / e - 1) * 100, z


def one(s):
    try:
        d = Hst.load_klines(s, "15m")
        if d is None or len(d) < 2500: return []
        d = d.drop_duplicates("open_time").sort_values("open_time"); t = d.open_time.to_numpy().astype("int64"); full = np.arange(t[0], t[-1] + 1, M)
        if len(full) != len(t): d = d.set_index("open_time").reindex(full); d["close"] = d.close.ffill(); [d.__setitem__(x, d[x].fillna(d.close)) for x in ("open", "high", "low")]; d = d.fillna(0).rename_axis("open_time").reset_index(); t = full
        o, h, l, c, q, tb = (d[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume", "taker_buy_quote_volume")); k = (o, h, l, c); N = len(t)
        med = pd.Series(q).rolling(672, min_periods=600).median().shift(1).to_numpy(); x = q / np.where(med > 0, med, np.nan); E = []
        for thr in (20, 30, 50, 100):
            last = -999
            for i in np.flatnonzero((t >= FROM) & (x >= thr) & (q >= 1e5)):
                if i < 1344 or i + 98 + 96 >= N or i - last < 96: continue
                last = i; E.append((thr, i))
        if "b" not in BT: b = Hst.load_klines("BTCUSDT", "15m").drop_duplicates("open_time").sort_values("open_time"); BT["b"] = (b.open_time.to_numpy().astype("int64"), b.close.to_numpy(float))
        bt, bc = BT["b"]; big = np.flatnonzero(x >= 20); vw = pd.Series(c * q).rolling(50).sum().to_numpy() / np.maximum(pd.Series(q).rolling(50).sum().to_numpy(), 1); lr = np.r_[0, np.diff(np.log(c))]
        if not E: return []
        f = funding(s, int(t[0]), int(t[-1])); cs = np.zeros(1); ft = np.zeros(0)
        if f is not None: f = f.sort_values("t"); ft = f.t.to_numpy(); cs = np.r_[0, np.cumsum(f.r.to_numpy() * 100)]
        fa = lambda z: cs[np.searchsorted(ft, z, side="left")]
        me = PL.metrics(s, sorted({pd.Timestamp(int(t[i]) + a * 86_400_000, unit="ms").date() for _, i in E for a in (-1, 0, 1)})); mt = me.t.to_numpy() if me is not None else None; mv = me.iloc[:, 1:7].to_numpy(float) if me is not None else None

        def snap(z):
            if mt is None: return None
            j = np.searchsorted(mt, z, side="right") - 1
            return mv[j] if j >= 0 and z - mt[j] <= 1_800_000 else None
        R = []
        for thr, i in E:
            w = slice(max(0, i - 2880), i); r = {"s": s, "t": str(int(t[i])), "порог": thr, "x": x[i], "q": q[i], "тело": (c[i] / o[i] - 1) * 100, "размах": (h[i] / l[i] - 1) * 100, "до верха": (h[i] / c[i] - 1) * 100, "покупки": tb[i] / q[i], "ход24": (o[i] / o[i - 96] - 1) * 100, "ход7д": (o[i] / o[i - 672] - 1) * 100, "к макс30": (h[i] / h[w].max() - 1) * 100, "сут $": q[i - 96:i].sum()}
            jb = min(np.searchsorted(bt, t[i]), len(bt) - 1); p = i - 1
            r.update({"размах24": (h[i - 96:i].max() / l[i - 96:i].min() - 1) * 100, "волат7д": lr[i - 672:i].std() * 100, "к макс7д": (h[i] / h[i - 672:i].max() - 1) * 100, "к макс24ч": (h[i] / h[i - 96:i].max() - 1) * 100, "от мин30": (o[i] / l[w].min() - 1) * 100, "ход30д": (o[i] / o[i - 2880] - 1) * 100 if i >= 2880 else np.nan, "ход1ч до": (o[i] / o[i - 4] - 1) * 100, "к VWMA50": (o[i] / vw[p] - 1) * 100, "объём 1ч до ×": q[i - 4:i].mean() / med[i], "объём 24ч до ×": q[i - 96:i].mean() / med[i], "медиана $": med[i], "возраст": (t[i] - t[0]) / 864e5,
                      "всплесков 30д": int(((big >= i - 2880) & (big < i - 4)).sum()), "дней с всплеска": min([(i - z) / 96 for z in big[big < i - 4][-1:]] or [99]), "час": int((t[i] // 3600000 + 2) % 24), "btc1ч": (bc[jb] / bc[jb - 4] - 1) * 100, "btc24ч": (bc[jb] / bc[jb - 96] - 1) * 100, "btc7д": (bc[jb] / bc[jb - 672] - 1) * 100 if jb >= 672 else np.nan, "фандинг": (cs[np.searchsorted(ft, t[i])] - cs[np.searchsorted(ft, t[i]) - 1]) if len(ft) and np.searchsorted(ft, t[i]) else np.nan})
            a, b = snap(t[i]), snap(t[i] + M - 300_000)
            if a is not None and b is not None: r.update({"OI": (b[0] / a[0] - 1) * 100 if a[0] else np.nan, "толпа": b[4], "толпаΔ": (b[4] / a[4] - 1) * 100 if a[4] else np.nan, "топ": b[3], "топΔ": (b[3] / a[3] - 1) * 100 if a[3] else np.nan, "OI$/сут": b[1] / max(q[i - 96:i].sum(), 1), "OI$": b[1]}); pr = snap(t[i] - 23 * 3600000); r["OI 24ч до"] = (a[0] / pr[0] - 1) * 100 if pr is not None and pr[0] else np.nan
            for sd, sn in ((1, "л"),):
                lv = h[i] * 1.0001 if sd > 0 else l[i] * .9999; H = h[i + 1:i + 97] if sd > 0 else l[i + 1:i + 97]; z = np.flatnonzero(H >= lv if sd > 0 else H <= lv)
                if not len(z): continue
                j = i + 1 + z[0]; e = max(lv, o[j]) if sd > 0 else min(lv, o[j]); r[f"{sn} мин"] = (z[0] + 1) * 15; r["вход к верху"] = (e / lv - 1) * 100; r["объём до входа ×"] = q[i + 1:j].mean() / q[i] if j > i + 1 else np.nan; r["откат до входа"] = (l[i + 1:j].min() / h[i] - 1) * 100 if j > i + 1 else 0; n3 = min(288, N - j); r["макс3д"] = (h[j:j + n3].max() / e - 1) * 100; r[f"{sn} t"] = str(int(t[j])); m = snap(t[j] - 300_000)
                if m is not None: r[f"{sn} толпа"] = m[4]; r[f"{sn} OI"] = (m[0] / a[0] - 1) * 100 if a is not None and a[0] else np.nan
                far = l[i] if sd > 0 else h[i]; mid = (h[i] + l[i]) / 2
                for st in STS:
                    sp = {"край": far, "сер": mid}.get(st) or e * (1 - sd * int(st) / 100); rk = abs(e - sp)
                    r[f"{sn} спор {st}"] = int(l[j] <= sp if sd > 0 else h[j] >= sp)
                    for tk in TKS:
                        tp = None if tk == "0" else e + sd * rk * int(tk[0]) if tk[-1] == "R" else e * (1 + sd * int(tk) / 100)
                        if tp is not None and tp <= 0: tp = None
                        for hn, n in HD.items():
                            if j + n > N: continue
                            y, u = run(k, j, e, sd, sp, tp, n); r[f"{sn} с{st} т{tk} {hn}"] = y - .3 - sd * (fa(t[u]) - fa(t[j])); 
                            if hn == "3д": r[f"{sn} ч с{st} т{tk} {hn}"] = (u - j + 1) / 4
            R.append(r)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    if os.environ["MODE"] == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); S = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s not in NC][a::n]; R = []
        with ProcessPoolExecutor(4) as ex:
            for r in ex.map(one, S): R += r
        pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv.gz", index=False, float_format="%.5g"); print("ИТОГО", len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv.gz")]); print(len(A))
        for y, g in A.groupby(pd.to_datetime(A.t.astype("int64"), unit="ms").dt.year): g.to_csv(f"{OUT}/y{y}.csv.gz", index=False, float_format="%.5g")
