"""Вторая модель: настоящий старт пампа или ложный. 23.12.2026. ЗАФИКСИРОВАНО ДО ЗАПУСКА.
Старты: монета из топ-30 списка первой модели (2022–26), первое за сутки закрытие 5-минутки ≥ +5 / +8 / +12% от открытия дня. Признаки — только к закрытию этой свечи.
Лонг: выходы из pump_when.EX. Шорт (если старт ложный): стоп 8/тейк 8/1 день, стоп 12/тейк 12/3 дня, стоп 15/без тейка/3 дня. −0,3%, фандинг."""
import os, glob
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL, pump_when as PW
from spot_listing2 import funding
OUT = "results/pump_start2"; D, B = 86_400_000, 300_000; BASE = f"{Hst.ARCHIVE}/data"
SH = {"ш с8 т8 1д": (.08, .08, 1), "ш с12 т12 3д": (.12, .12, 3), "ш с15 3д": (.15, None, 3)}


def kl(s, M, mk):
    P = []
    for y, m in M:
        if (y, m) > (2026, 12): continue
        if (y, m) == (2026, 12): P += [PL.zip_csv(f"{BASE}/{mk}/daily/klines/{s}/5m/{s}-5m-2026-12-{d:02d}.zip") for d in range(1, 23)]
        else: P.append(PL.zip_csv(f"{BASE}/{mk}/monthly/klines/{s}/5m/{s}-5m-{y}-{m:02d}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7, 8, 10]].astype(float).to_numpy(); k[:, 0] = np.where(k[:, 0] > 1e14, k[:, 0] // 1000, k[:, 0]); return k[np.unique(k[:, 0], return_index=True)[1]]


def months(days): return sorted({(z.year, z.month) for x in days for z in (pd.Timestamp(x + j * D, unit="ms") for j in (-8, 0, 8))})


def metr(s, day):
    P = [PL.zip_csv(f"{BASE}/futures/um/daily/metrics/{s}/{s}-metrics-{pd.Timestamp(day + j * D, unit='ms'):%Y-%m-%d}.zip") for j in (-1, 0)]; P = [p for p in P if p is not None]
    if not P: return None
    m = pd.concat(P); m = m[m.iloc[:, 0].astype(str).str.startswith("20")]; m["t"] = pd.to_datetime(m.iloc[:, 0]).astype("datetime64[ms]").astype("int64"); v = m.iloc[:, [2, 3, 4, 5, 6, 7]].apply(pd.to_numeric, errors="coerce"); v.columns = ["oi", "oiv", "ta", "tp", "ls", "tk"]; v["t"] = m["t"]; return v.sort_values("t").drop_duplicates("t")


def shrt(k, i, st, tp, days):
    z = min(i + days * 288, len(k)); e = k[i, 1]; o, h, l, c = (k[i:z, x] for x in (1, 2, 3, 4)); a = np.flatnonzero(h >= e * (1 + st)); ja = a[0] if len(a) else 10 ** 9; jb = 10 ** 9
    if tp: b = np.flatnonzero(l <= e * (1 - tp)); jb = b[0] if len(b) else jb
    if ja <= jb and ja < 10 ** 9: return -(max(e * (1 + st), o[ja]) / e - 1) * 100, i + ja
    if jb < 10 ** 9: return tp * 100, i + jb
    return -(c[-1] / e - 1) * 100, z - 1


def feats(k, i, op, t0, sp, btc, me):
    """i — индекс закрывшейся свечи сигнала"""
    c, h, l, q, n, tb = k[:, 4], k[:, 2], k[:, 3], k[:, 5], k[:, 6], k[:, 7]; x = c[i]; r = {"ход дня": x / op - 1, "минут": (k[i, 0] - t0) / 60000}
    for nm, w in (("5м", 1), ("15м", 3), ("1ч", 12), ("4ч", 48), ("24ч", 288), ("3д", 864)):
        if i - w < 0: continue
        r["ход " + nm] = x / c[i - w] - 1; Q = q[i - w + 1:i + 1].sum(); r["покупки " + nm] = tb[i - w + 1:i + 1].sum() / max(Q, 1); r["лг оборот " + nm] = np.log10(Q + 1); r["сделка $ " + nm] = np.log10(Q / max(n[i - w + 1:i + 1].sum(), 1) + 1)
    w7 = slice(max(0, i - 2016 - 12), max(1, i - 12)); base = q[w7].mean() + 1; r["x5м"] = q[i] / base; r["x15м"] = q[i - 2:i + 1].mean() / base; r["x1ч"] = q[i - 11:i + 1].mean() / base; r["x4ч"] = q[i - 47:i + 1].mean() / base; r["сделка к норме"] = (q[i - 11:i + 1].sum() / max(n[i - 11:i + 1].sum(), 1)) / (q[w7].sum() / max(n[w7].sum(), 1) + 1e-9)
    for nm, w in (("24ч", 288), ("7д", 2016)): a = slice(max(0, i - w), i); r["к макс " + nm] = x / h[a].max() - 1; r["к мин " + nm] = x / l[a].min() - 1
    d0 = int(i - (k[i, 0] - t0) / B); r["мин дня"] = l[d0:i + 1].min() / op - 1; r["макс дня"] = x / h[d0:i + 1].max() - 1; r["свеч зелёных 1ч"] = (c[i - 11:i + 1] > k[i - 11:i + 1, 1]).mean(); r["рывок"] = (c[i - 11:i + 1] / c[i - 12:i] - 1).max(); r["волат 24ч"] = np.std(np.diff(np.log(c[i - 288:i - 11])))
    if sp is not None:
        j = np.searchsorted(sp[:, 0], k[i, 0])
        if j < len(sp) and sp[j, 0] == k[i, 0] and j > 300:
            for nm, w in (("15м", 3), ("1ч", 12), ("24ч", 288)): Q = sp[j - w + 1:j + 1, 5].sum(); r["спот доля " + nm] = Q / max(q[i - w + 1:i + 1].sum(), 1); r["спот покупки " + nm] = sp[j - w + 1:j + 1, 7].sum() / max(Q, 1)
            r["премия"] = x / sp[j, 4] - 1; r["премия рост"] = r["премия"] - (c[i - 12] / sp[j - 12, 4] - 1); r["спот x1ч"] = sp[j - 11:j + 1, 5].mean() / (sp[max(0, j - 2028):j - 12, 5].mean() + 1)
        r["есть спот"] = 1
    else: r["есть спот"] = 0
    j = np.searchsorted(btc[:, 0], k[i, 0])
    if j > 300 and j < len(btc): r.update({f"btc {nm}": btc[j, 4] / btc[j - w, 4] - 1 for nm, w in (("1ч", 12), ("4ч", 48), ("24ч", 288))})
    if me is not None:
        v = me[me.t <= k[i, 0]]                                                       # снимок не позже открытия последней свечи
        if len(v) > 12:
            a = v.iloc[-1]; tm = v.t.to_numpy()
            for nm, w in (("15м", 3), ("1ч", 12), ("4ч", 48), ("24ч", 288)):
                y = v.iloc[max(0, np.searchsorted(tm, a.t - w * B, side="right") - 1)]; r["OI " + nm] = a.oi / y.oi - 1 if y.oi else np.nan
                if nm in ("1ч", "24ч"): r["толпа " + nm] = a.ls / y.ls - 1 if y.ls else np.nan; r["топы " + nm] = a.tp / y.tp - 1 if y.tp else np.nan
            r.update({"толпа": a.ls, "топы": a.tp, "топ счета": a.ta, "тейкеры": a.tk, "OI/оборот24": a.oiv / max(q[i - 287:i + 1].sum(), 1), "ΔOI$/оборот 1ч": (r["OI 1ч"] * a.oiv) / max(q[i - 11:i + 1].sum(), 1)})
    return r


BT = {}
def one(a):
    s, g = a
    try:
        M = months(g.day.unique()); k = kl(s, M, "futures/um")
        if k is None: return []
        sp = kl(s, M, "spot"); t = k[:, 0].astype("int64"); f = funding(s, int(t[0]), int(t[-1])); fc = np.zeros(len(t)); fr = None
        if f is not None: f = f.sort_values("t"); fr = f.r.to_numpy() * 100; ft = f.t.to_numpy(); cs = np.r_[0, np.cumsum(fr)]; fc = cs[np.searchsorted(ft, t + B, side="left")]
        if "b" not in BT: BT["b"] = kl("BTCUSDT", [(y, m) for y in range(2021, 2027) for m in range(1, 13)], "futures/um")
        R = []
        for x in g.itertuples():
            a, b = np.searchsorted(t, [x.day, x.day + D])
            if b - a < 200 or t[a] != x.day or a < 900: continue
            op = k[a, 1]; mv = k[a:b, 4] / op - 1; me = 0
            for p in (5, 8, 12):
                w = np.flatnonzero(mv >= p / 100)
                if not len(w): break
                i = a + w[0]
                if i + 301 >= len(t): break
                if isinstance(me, int): me = metr(s, x.day)
                r = {"s": s, "day": x.day, "rk": x.rk, "p1": x.p, "l": x.l, "порог": p, "t": int(t[i + 1]), **feats(k, i, op, x.day, sp, BT["b"], me)}
                if fr is not None: j = np.searchsorted(ft, t[i]); r["фандинг посл"] = fr[j - 1] if j else np.nan; r["фандинг 24ч"] = cs[j] - cs[np.searchsorted(ft, t[i] - D)]
                for en, e in PW.EX.items(): y, j = PW.out(k, i + 1, *e); r["Y " + en] = y - (fc[j] - fc[i + 1]) - .3; r["Y " + en + " до"] = int(t[j])
                for en, e in SH.items(): y, j = shrt(k, i + 1, *e); r["Y " + en] = y + (fc[j] - fc[i + 1]) - .3; r["Y " + en + " до"] = int(t[j])
                e = k[i + 1, 1]; z = min(i + 865, len(t)); u = np.flatnonzero(k[i + 1:z, 2] >= e * 1.25); d_ = np.flatnonzero(k[i + 1:z, 3] <= e * .92); r["Y hit"] = int(len(u) > 0 and (not len(d_) or u[0] < d_[0])); R.append(r)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); L = pd.read_csv("results/pump_ml/lists.csv.gz"); L = L[L.l == "base"]; w = L.groupby("s").size().sort_values(ascending=False).index[a::n]; J = [(s, g) for s, g in L[L.s.isin(w)].groupby("s")]; R = []
        BT["b"] = kl("BTCUSDT", [(y, m) for y in range(2021, 2027) for m in range(1, 13)], "futures/um")
        with ProcessPoolExecutor(4) as ex:
            for r in ex.map(one, J): R += r
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv.gz", index=False, float_format="%.6g"); print(len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv.gz")]); print(len(A))
        for y, g in A.groupby(pd.to_datetime(A.day, unit="ms").dt.year): g.to_csv(f"{OUT}/y{y}.csv.gz", index=False, float_format="%.6g")
