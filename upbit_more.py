"""Upbit: три новые проверки (23.12.2026). ПРАВИЛА ЗАФИКСИРОВАНЫ ДО ЗАПУСКА. Шорт фьючерса Binance, фандинг из архива, −0,1% комиссия.
ПЕРЕЗАХОД: листинг KRW, шорт T+1 ч, стоп 30%; если выбило в течение 7 дней — второй шорт (стоп 30%): сразу / +4 ч / +24 ч / когда закрытие часа на 10% или 20% ниже пика после входа /
  когда цена вернулась ниже первого входа (ждём до 7 дней). Держать 3 / 7 дней.
ПАРЫ BTC и USDT: первый час рынка BTC-X или USDT-X на Upbit, когда рынка KRW-X ещё нет (появился ≥ 1 суток позже или не появился), фьючерс старше суток; шорт T, T+1, T+4, T+24 ч; 1/3/7 дней.
ОБЪЁМ: оборот Upbit KRW за 24 ч ≥ m × своей медианы за 30 дней (m = 3, 5, 10), доля Upbit в (Upbit + фьючерс Binance) ≥ d (30, 50, 70%), оборот Upbit ≥ $5M/сутки; первое пересечение, пауза 7 дней на монету.
  Час: оборот часа ≥ 10 × медианы часа за 30 дней, доля часа ≥ 50%, ≥ $1M. Контроль 1: случайные часы тех же монет. Контроль 2 «без Кореи»: фьючерс Binance 24 ч ≥ 5× медианы, доля Upbit < 15%.
  Курс вона — KRW-BTC к BTCUSDT. Вход — открытие следующего часа. Листинги (первые 30 дней рынка) не попадают."""
import os, glob, zlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import upbit_listing as UL, kimchi as KM
from round_break import klines
from spot_listing2 import funding
from spot_listing import load_window
import history as Hst
H, D = 3600_000, 86_400_000; OUT = "results/upbit_more"; up = UL.up


def sim(k, fc, i, hold, stop, sd=-1):
    """k: t,o,h,l,c массивы; вход открытие i; возвращает (r, j) j — индекс выхода"""
    t, o, h, l, c = k; z = i + hold
    if z >= len(o): return None, None
    e = o[i]; S = e * (1 - sd * stop / 100) if stop else None; j = z; px = o[z]
    if stop:
        w = np.flatnonzero(h[i:z] >= S if sd < 0 else l[i:z] <= S)
        if len(w): j = i + w[0]; px = (max(S, o[j]) if sd < 0 else min(S, o[j])) if w[0] else S; j += 1
    return sd * (px / e - 1) * 100 - sd * (fc[j] - fc[i]) - .1, j


def pack(s, a=None, b=None):
    k = klines(s, "1h") if a is None else load_window(s, a, b)
    if k is None or k.empty: return None
    k = k.reset_index(drop=True); f = funding(s, int(k.open_time.min()), int(k.open_time.max())); t = k.open_time.astype("int64").to_numpy(); fc = np.zeros(len(t))
    if f is not None: f = f.sort_values("t"); cs = np.r_[0, f.r.cumsum().to_numpy()] * 100; fc = cs[np.searchsorted(f.t.to_numpy(), t + 60000 - H * 0, side="left")]
    return k, (t, *(k[x].astype(float).to_numpy() for x in ("open", "high", "low", "close"))), fc


def cands(q):
    per = set(Hst.list_symbols()); mk = [m["market"] for m in up("/market/all") or []]; o = []
    for m in sorted(mk):
        if m.startswith(q + "-"):
            b = m[len(q) + 1:]; s = next((x for x in (b + "USDT", "1000" + b + "USDT") if x in per), None)
            if s: o.append((m, s, 1000 if s.startswith("1000") and not b.startswith("1000") else 1))
    return o


def reentry(e):
    x = pack(e["монета"], e["T"] - 2 * D, e["T"] + 24 * D)
    if x is None: return None
    _, k, fc = x; t, o, h, l, c = k; i = int(np.searchsorted(t, e["T"] + H))
    if i < 24 or i >= len(t) or t[i] != e["T"] + H: return None
    r1, j = sim(k, fc, i, 168, 30); r = {"монета": e["монета"], "T": e["T"], "первый": r1, "без стопа 7д": sim(k, fc, i, 168, 0)[0]}
    if r1 is None or not (h[i:i + 168] >= o[i] * 1.3).any(): return {**r, "выбило": False}
    r["выбило"] = True; r["часов до стопа"] = j - i; W = {"сразу": j, "+4ч": j + 4, "+24ч": j + 24}
    for nm, d in (("−10% от пика", .9), ("−20% от пика", .8)):
        for x_ in range(j, min(j + 168, len(t) - 1)):
            if c[x_] <= h[i:x_ + 1].max() * d: W[nm] = x_ + 1; break
    for x_ in range(j, min(j + 168, len(t) - 1)):
        if c[x_] < o[i]: W["ниже первого входа"] = x_ + 1; break
    for nm, y in W.items():
        for hd in (72, 168):
            if y < len(t): r[f"{nm} {hd // 24}д"] = sim(k, fc, y, hd, 30)[0]
        r[nm + " t"] = int(t[y]) if y < len(t) else None
    return r


def pairs_():
    KR = {m[4:]: s for m, s, _ in cands("KRW")}; T = {}; R = []
    allk = {m["market"] for m in up("/market/all") or []}
    for q in ("BTC", "USDT"):
        for m, s, _ in cands(q): T[q, m[len(q) + 1:]] = (s, UL.first_hour(m))
    kt = {b: UL.first_hour("KRW-" + b) for b in {b for (_, b), v in T.items() if v[1]} if "KRW-" + b in allk}
    seen = set()
    for (q, b), (s, t0) in sorted(T.items(), key=lambda x: x[1][1] or 0):
        if not t0 or b in seen: continue
        if "KRW-" + b in allk and (kt[b] is None or kt[b] < t0 + D): continue
        seen.add(b); x = pack(s, t0 - 3 * D, t0 + 12 * D)
        if x is None: continue
        _, k, fc = x; t, o, h, l, c = k; i = int(np.searchsorted(t, t0))
        if i < 24 or i >= len(t) or t[i] != t0: continue
        r = {"монета": s, "рынок": q, "T": t0, "позже KRW": kt.get(b), "памп": (h[i - 6:i + 3].max() / o[i - 6] - 1) * 100}
        for lag in (0, 1, 4, 24):
            for hd in (24, 72, 168): r[f"+{lag}ч {hd // 24}д"] = sim(k, fc, i + lag, hd, 30)[0]
        R.append(r)
    return R


def volume(m, s, mult, fx):
    u = KM.upbit_hours(m); x = pack(s)
    if u is None or x is None: return []
    b, k, fc = x; t = k[0]; o, h, l, c = k[1:]; qc = next(z for z in b.columns if "quote" in z and "taker" not in z); bq = b[qc].astype(float)
    uv = (pd.Series(u.upv.to_numpy(), index=u.t.to_numpy()).reindex(t).fillna(0) / pd.Series(fx).reindex(t).ffill()).reset_index(drop=True); t0 = u.t.min()
    u24, b24 = uv.rolling(24).sum(), bq.rolling(24).sum(); um, bm = u24.rolling(720).median().shift(24), b24.rolling(720).median().shift(24); sh = (u24 / (u24 + b24)); h1m = uv.rolling(720).median().shift(1); s1 = uv / (uv + bq); ok = (t > t0 + 31 * D)
    E = {}
    for mm in (3, 5, 10):
        for d in (.3, .5, .7): E[f"сутки ×{mm}, доля ≥{d:.0%}"] = ok & (u24 >= mm * um) & (sh >= d) & (u24 >= 5e6)
    E["час ×10, доля ≥50%"] = ok & (uv >= 10 * h1m) & (s1 >= .5) & (uv >= 1e6); E["контроль: Binance ×5, доля <15%"] = ok & (b24 >= 5 * bm) & (sh < .15) & (b24 >= 5e6)
    R = []; g = np.random.default_rng(zlib.crc32(s.encode())); idx = np.flatnonzero(ok[:-200]); L = [("случайно", int(i)) for i in (g.choice(idx, min(60, len(idx)), replace=False) if len(idx) else [])]
    for nm, z in E.items():
        z = np.asarray(z); last = -10 ** 9
        for i in np.flatnonzero(z & ~np.r_[False, z[:-1]]):
            if i - last >= 168: L.append((nm, int(i))); last = i
    for nm, i in L:
        if i < 25 or i + 2 >= len(t) or t[i + 1] - t[i] != H: continue
        r = {"монета": s, "t": int(t[i + 1]), "сигнал": nm, "доля": sh[i], "u24": u24[i], "b24": b24[i], "крат": u24[i] / um[i] if um[i] else np.nan, "ход24": (c[i] / c[i - 24] - 1) * 100, "ход1": (c[i] / o[i] - 1) * 100}
        for hd in (4, 24, 72, 168): r[f"шорт {hd}ч"] = sim(k, fc, i + 1, hd, 30)[0]
        for hd in (4, 24, 72): r[f"лонг {hd}ч"] = sim(k, fc, i + 1, hd, 15, 1)[0]
        R.append(r)
    return R


if __name__ == "__main__":
    M = os.environ["MODE"]; os.makedirs(f"{OUT}/parts", exist_ok=True)
    if M == "list":
        with ThreadPoolExecutor(6) as ex: R = [r for r in ex.map(reentry, pd.read_csv("results/upbit_listing/upbit_starts.csv").to_dict("records")) if r]
        pd.DataFrame(R).to_csv(f"{OUT}/reentry.csv", index=False); print("перезаход", len(R)); R = pairs_(); pd.DataFrame(R).to_csv(f"{OUT}/pairs.csv", index=False); print("пары", len(R))
    elif M == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); kb = KM.upbit_hours("KRW-BTC"); bb = klines("BTCUSDT", "1h"); fx = (pd.Series(kb.up.to_numpy(), index=kb.t.to_numpy()) / pd.Series(bb.close.astype(float).to_numpy(), index=bb.open_time.astype("int64").to_numpy())).dropna(); fx = fx[~fx.index.duplicated()].sort_index(); R = []; print("курс", fx.iloc[[0, -1]].to_dict(), flush=True)
        for m, s, mu in cands("KRW")[a::n]:
            if s in ("BTCUSDT", "ETHUSDT"): continue
            try: R += volume(m, s, mu, fx); print(m, len(R), flush=True)
            except Exception as e: print(m, repr(e), flush=True)  # noqa: BLE001
        pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv", index=False, float_format="%.4f")
    else: pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv")]).to_csv(f"{OUT}/volume.csv.gz", index=False)
