"""Корейский памп → шорт: проверка находки на прочность (23.12.2026). Все условия вместе на закрытии часа: доля Upbit за 24 ч ≥ d, рост за 24 ч ≥ p%, оборот Upbit 24 ч ≥ v; первое выполнение, пауза 72 ч.
Сетка: d 30/40/50/60%, p 10/15/20/30, v $5M/$20M. Контроль — такой же рост при доле < 15% и обороте фьючерса ≥ $5M. Выходы: стоп 15/20/30/40/нет × 1/2/3/5/7 дней (со стопом — с фандингом).
Плюс перезаход после стопа Upbit-шорта: +6/12/18/24/36/48/72 ч."""
import os, glob
import numpy as np, pandas as pd
import upbit_more as M
from upbit_more import H, D, sim, pack, cands, KM, klines
OUT = "results/upbit_pump"; ST = (15, 20, 30, 40, 0); HD = (24, 48, 72, 120, 168)


def one(m, s, fx):
    u = KM.upbit_hours(m); x = pack(s)
    if u is None or x is None: return []
    b, k, fc = x; t, o, h, l, c = k; bq = b.quote_volume.astype(float); uv = (pd.Series(u.upv.to_numpy(), index=u.t.to_numpy()).reindex(t).fillna(0) / pd.Series(fx).reindex(t).ffill()).reset_index(drop=True); t0 = u.t.min()
    u24, b24 = uv.rolling(24).sum().to_numpy(), bq.rolling(24).sum().to_numpy(); sh = u24 / (u24 + b24); um = pd.Series(u24).rolling(720, min_periods=400).median().shift(24).to_numpy(); mv = np.r_[np.full(24, np.nan), (c[24:] / c[:-24] - 1) * 100]; ok = t > t0 + 8 * D; R = []
    G = [(f"d{int(d*100)} p{p} v{v}", (sh >= d) & (mv >= p) & (u24 >= v * 1e6) & ok) for d in (.3, .4, .5, .6) for p in (10, 15, 20, 30) for v in (5, 20)] + [(f"контроль p{p}", (sh < .15) & (mv >= p) & (b24 >= 5e6) & ok) for p in (10, 15, 20, 30)]
    for nm, z in G:
        last = -10 ** 9
        for i in np.flatnonzero(z):
            if i - last < 72 or i + 2 >= len(t) or i < 48 or t[i + 1] - t[i] != H: continue
            last = i; r = {"монета": s, "t": int(t[i + 1]), "сигнал": nm, "доля": sh[i], "u24": u24[i], "крат": u24[i] / um[i] if um[i] else np.nan, "ход24": mv[i], "ход72": (c[i] / c[max(i - 72, 0)] - 1) * 100, "от пика": (c[i] / h[i - 23:i + 1].max() - 1) * 100, "дней на Upbit": (t[i] - t0) / D}
            for s_ in ST:
                for hd in HD:
                    a, j = sim(k, fc, i + 1, hd, s_)
                    r[f"с{s_} {hd // 24}д"] = a; r[f"с{s_} {hd // 24}д выход"] = int(t[j]) if j is not None and j < len(t) else None
            R.append(r)
    return R


def re2(e):
    x = pack(e["монета"], e["T"] - 2 * D, e["T"] + 28 * D)
    if x is None: return None
    _, k, fc = x; t, o, h, l, c = k; i = int(np.searchsorted(t, e["T"] + H))
    if i < 24 or i >= len(t) or t[i] != e["T"] + H: return None
    r1, j = sim(k, fc, i, 168, 30)
    if r1 is None or not (h[i:i + 168] >= o[i] * 1.3).any(): return None
    r = {"монета": e["монета"], "T": e["T"], "стоп в": int(t[j])}
    for w in (6, 12, 18, 24, 36, 48, 72):
        for hd in (72, 120, 168): a, z = sim(k, fc, j + w, hd, 30); r[f"+{w}ч {hd//24}д"] = a; r[f"+{w}ч {hd//24}д выход"] = int(t[z]) if z is not None else None
    r["от входа +24ч"] = (o[j + 24] / o[i] - 1) * 100 if j + 24 < len(t) else None
    return r


if __name__ == "__main__":
    os.makedirs(f"{OUT}/parts", exist_ok=True); md = os.environ["MODE"]
    if md == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); kb = KM.upbit_hours("KRW-BTC"); bb = klines("BTCUSDT", "1h"); fx = (pd.Series(kb.up.to_numpy(), index=kb.t.to_numpy()) / pd.Series(bb.close.astype(float).to_numpy(), index=bb.open_time.astype("int64").to_numpy())).dropna().sort_index(); R = []
        for m, s, _ in cands("KRW")[a::n]:
            if s in ("BTCUSDT", "ETHUSDT"): continue
            try: R += one(m, s, fx); print(m, len(R), flush=True)
            except Exception as e: print(m, repr(e), flush=True)  # noqa: BLE001
        pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv", index=False, float_format=None)
        if a == 0: pd.DataFrame([r for r in map(re2, pd.read_csv("results/upbit_listing/upbit_starts.csv").to_dict("records")) if r]).to_csv(f"{OUT}/parts/re.csv", index=False)
    else:
        pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv")]).to_csv(f"{OUT}/events.csv.gz", index=False); pd.read_csv(f"{OUT}/parts/re.csv").to_csv(f"{OUT}/reentry.csv", index=False)
