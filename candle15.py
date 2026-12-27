"""15-минутная свеча с огромным объёмом (пример MAGMA 27.12.2026 04:45: ×255, тело +24%) и что ПОСЛЕ неё. ЗАФИКСИРОВАНО ДО ЗАПУСКА 27.12.2026.
Событие: 15м-свеча, объём ≥ ×30 медианы 7 дней, ≥ $200k, |тело| ≥ 4%, монете ≥ 14 дней; не чаще раза в сутки у монеты. Все USDT-перпетуалы с делистнутыми, без акций, 2022–2026.
Входы: сразу (открытие следующей 15м), через 1 ч, 4 ч, 24 ч. Признаки только на момент входа (снимки OI/толпы — не позже чем за 5 мин до входа).
Сделки: лонг и шорт, стоп 5/10/15, тейк 10/20/нет, 1/3/7 дней; −0,3%, фандинг. Стоп и тейк в одной свече — стоп; проскок через стоп — по открытию.
Контроль: та же монета, случайная свеча в ±10–30 днях (kind=к). Подбор 2022–24, проверка 2025–26."""
import os, glob
os.environ.setdefault("START", "2021-12-01")
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL, tradfi
from spot_listing2 import funding
OUT = "results/candle15"; M = 900_000; FROM = pd.Timestamp("2022-01-01").value // 10**6
DL = {"0": 0, "1ч": 4, "4ч": 16, "24ч": 96}; ST = (5, 10, 15); TK = (10, 20, 0); HD = {"1д": 96, "3д": 288, "7д": 672}


def trade(k, i, side, st, tk, n):
    o, h, l, c = k; e = o[i]; O, H, L = o[i:i + n], h[i:i + n], l[i:i + n]
    if side > 0: a = np.flatnonzero(L <= e * (1 - st / 100)); b = np.flatnonzero(H >= e * (1 + tk / 100)) if tk else []
    else: a = np.flatnonzero(H >= e * (1 + st / 100)); b = np.flatnonzero(L <= e * (1 - tk / 100)) if tk else []
    ja = a[0] if len(a) else 10**9; jb = b[0] if len(b) else 10**9
    if ja == jb == 10**9: return side * (c[i + n - 1] / e - 1) * 100, i + n - 1
    if jb < ja: return float(tk), i + jb
    p = e * (1 - side * st / 100); p = min(p, O[ja]) if side > 0 else max(p, O[ja]); p = p if ja else e * (1 - side * st / 100)
    return side * (p / e - 1) * 100, i + ja


def one(s):
    try:
        d = Hst.load_klines(s, "15m")
        if d is None or len(d) < 2500: return []
        d = d.drop_duplicates("open_time").sort_values("open_time"); t = d.open_time.to_numpy().astype("int64"); full = np.arange(t[0], t[-1] + 1, M)
        if len(full) != len(t): d = d.set_index("open_time").reindex(full); d["close"] = d.close.ffill(); [d.__setitem__(x, d[x].fillna(d.close)) for x in ("open", "high", "low")]; d = d.fillna(0).rename_axis("open_time").reset_index(); t = full
        o, h, l, c, q, tb = (d[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume", "taker_buy_quote_volume")); k = (o, h, l, c); N = len(t)
        med = pd.Series(q).rolling(672, min_periods=600).median().shift(1).to_numpy(); x = q / np.where(med > 0, med, np.nan); body = c / o - 1
        ev = np.flatnonzero((t >= FROM) & (x >= 30) & (q >= 2e5) & (np.abs(body) >= .04)); E = []; last = -999
        for i in ev:
            if i < 1344 or i + 99 >= N or i - last < 96: continue
            last = i; E.append((i, "с"))
        if not E: return []
        rg = np.random.default_rng(len(s) * 1000 + N); C = []
        for i, _ in E:
            j = i + int(rg.integers(960, 2880)) * int(rg.choice([-1, 1]))
            if 1344 <= j < N - 99 and t[j] >= FROM and np.abs(ev - j).min() > 96 and q[j] > 0: C.append((j, "к"))
        f = funding(s, int(t[0]), int(t[-1])); cs = np.zeros(1); ft = np.zeros(0)
        if f is not None: f = f.sort_values("t"); ft = f.t.to_numpy(); cs = np.r_[0, np.cumsum(f.r.to_numpy() * 100)]
        fa = lambda z: cs[np.searchsorted(ft, z, side="left")]
        days = sorted({pd.Timestamp(int(t[i]) + a * 86_400_000, unit="ms").date() for i, _ in E for a in (-1, 0, 1)}); me = PL.metrics(s, days); mt = me.t.to_numpy() if me is not None else None; mv = me.iloc[:, 1:7].to_numpy(float) if me is not None else None

        def snap(z):
            if mt is None: return None
            j = np.searchsorted(mt, z, side="right") - 1
            return mv[j] if j >= 0 and z - mt[j] <= 1_800_000 else None
        R = []
        for i, kd in E + C:
            w = slice(i - 2880 if i >= 2880 else 0, i); r = {"s": s, "t": str(int(t[i])), "kind": kd, "x": x[i], "q": q[i], "тело": body[i] * 100, "покупки": tb[i] / max(q[i], 1), "хвост": (h[i] / max(o[i], c[i]) - 1) * 100,
                 "ход24": (o[i] / o[i - 96] - 1) * 100, "ход7д": (o[i] / o[i - 672] - 1) * 100, "к макс30": (c[i] / h[w].max() - 1) * 100, "медиана $": med[i], "сут $": q[i - 96:i].sum(), "возраст": (t[i] - t[0]) / 864e5,
                 "фандинг": (cs[np.searchsorted(ft, t[i])] - cs[np.searchsorted(ft, t[i]) - 1]) if len(ft) and np.searchsorted(ft, t[i]) else np.nan}
            a = snap(t[i]) if kd == "с" else None; mid = (o[i] + c[i]) / 2
            for nm, dl in DL.items():
                if kd == "к" and nm != "0": continue
                j = i + 1 + dl; te = t[i] + M * (1 + dl)
                if j + 96 > N: continue
                p = c[j - 1]; r[f"{nm} ход"] = (p / c[i] - 1) * 100; r[f"{nm} доля"] = (p - o[i]) / (c[i] - o[i]); r[f"{nm} верх"] = (p / h[i] - 1) * 100; r[f"{nm} низ"] = (p / l[i] - 1) * 100
                if dl: r[f"{nm} мин доля"] = ((l[i + 1:j].min() if c[i] > o[i] else h[i + 1:j].max()) - o[i]) / (c[i] - o[i]); r[f"{nm} объём"] = q[i + 1:j].mean() / q[i]
                b = snap(te - 300_000) if a is not None else None
                if b is not None:
                    r[f"{nm} OI"] = (b[0] / a[0] - 1) * 100 if a[0] else np.nan
                    for z, y in ((2, "топакк"), (3, "топ"), (4, "толпа")): r[f"{nm} {y}"] = b[z]; r[f"{nm} {y}Δ"] = (b[z] / a[z] - 1) * 100 if a[z] else np.nan
                    r[f"{nm} OI$/сут"] = b[1] / max(q[i - 96:i].sum(), 1)
                for hn, n in HD.items():
                    if j + n > N: continue
                    r[f"{nm} макс {hn}"] = (h[j:j + n].max() / o[j] - 1) * 100; r[f"{nm} мин {hn}"] = (l[j:j + n].min() / o[j] - 1) * 100
                    for sd, sn in ((1, "л"), (-1, "ш")):
                        for st in ST:
                            for tk in TK: y, z = trade(k, j, sd, st, tk, n); r[f"{nm} {sn} с{st} т{tk} {hn}"] = y - .3 - sd * (fa(t[z]) - fa(t[j]))
            R.append(r)
        return R
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    if os.environ["MODE"] == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); S = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI][a::n]; R = []
        if os.environ.get("ONLY"): S = os.environ["ONLY"].split(",")
        with ProcessPoolExecutor(4) as ex:
            for m, r in enumerate(ex.map(one, S)): R += r; print(m, len(S), len(R), flush=True) if m % 10 == 0 else None
        pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv.gz", index=False, float_format="%.5g"); print("ИТОГО", len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv.gz")]); A["t"] = A.t.astype("int64"); print(A.groupby(["kind", pd.to_datetime(A.t, unit="ms").dt.year]).size())
        for y, g in A.groupby(pd.to_datetime(A.t, unit="ms").dt.year): g.to_csv(f"{OUT}/y{y}.csv.gz", index=False, float_format="%.5g")
