"""Памп от Кореи по часу (идея после MOVE 26.12.2026). ПРАВИЛА ДО ЗАПУСКА. Час Upbit KRW: оборот ≥ m× медианы часа за 30 дней и ≥ $v, фьючерс Binance за час ≥ +p%. Пауза 72 ч, рынок Upbit старше 31 дня.
Отдельно: час открытия корейского дня (00:00 UTC) и остальные часы. Контроль — такой же рост и ×-оборот самого фьючерса без Upbit (час Upbit < 3× медианы).
ЛОНГ с открытия следующего часа: стоп 10/15, 1/2/4/8/24/72 ч; подвижный 15 + (после +20 откат 10) 14 дней. ШОРТ через 0/8/24/48 ч: стоп 30, 3/7 дней. Фандинг и −0,1%."""
import os, glob
import numpy as np, pandas as pd
import upbit_more as M
from upbit_more import H, D, sim, pack, cands, KM, klines
OUT = "results/upbit_open"


def trail(k, fc, i, st=15, act=20, cb=10, mx=336):
    t, o, h, l, c = k; e = o[i]; z = min(i + mx, len(o) - 1); pk = e; S = e * (1 - st / 100)
    for j in range(i, z):
        if l[j] <= S: return (min(S, o[j]) / e - 1) * 100 - (fc[j] - fc[i]) - .1
        pk = max(pk, h[j])
        if pk >= e * (1 + act / 100): S = max(S, pk * (1 - cb / 100))
    return (o[z] / e - 1) * 100 - (fc[z] - fc[i]) - .1 if z == i + mx else None


def one(m, s, fx):
    u = KM.upbit_hours(m); x = pack(s)
    if u is None or x is None: return []
    b, k, fc = x; t, o, h, l, c = k; bq = b.quote_volume.astype(float); uv = (pd.Series(u.upv.to_numpy(), index=u.t.to_numpy()).reindex(t).fillna(0) / pd.Series(fx).reindex(t).ffill()).reset_index(drop=True); t0 = u.t.min()
    um = uv.rolling(720, min_periods=400).median().shift(1).to_numpy(); bm = bq.rolling(720, min_periods=400).median().shift(1).to_numpy(); uv, bq = uv.to_numpy(), bq.to_numpy(); mv = (c / o - 1) * 100; ok = t > t0 + 31 * D; hr = (t // H) % 24; R = []
    ur, br = uv / np.maximum(um, 100), bq / np.maximum(bm, 100); G = []
    for nm, w in (("открытие", hr == 0), ("другой час", hr != 0)):
        for mm in (20, 100):
            for p in (3, 6, 10):
                for v in (.3, 1): G.append((f"{nm} ×{mm} p{p} v{v}", ok & w & (ur >= mm) & (uv >= v * 1e6) & (mv >= p)))
        for p in (3, 6, 10): G.append((f"контроль {nm} p{p}", ok & w & (br >= 20) & (bq >= 3e5) & (ur < 3) & (mv >= p)))
    for nm, z in G:
        last = -10 ** 9
        for i in np.flatnonzero(z):
            if i - last < 72 or i + 2 >= len(t) or i < 48 or t[i + 1] - t[i] != H: continue
            last = i; r = {"монета": s, "t": int(t[i + 1]), "сигнал": nm, "ход1": mv[i], "ход24": (c[i] / c[i - 24] - 1) * 100, "uv": uv[i], "ur": ur[i], "доля": uv[i] / (uv[i] + bq[i])}
            for st in (10, 15):
                for hd in (1, 2, 4, 8, 24, 72): r[f"Л с{st} {hd}ч"] = sim(k, fc, i + 1, hd, st, 1)[0]
            r["Л подв"] = trail(k, fc, i + 1)
            for lag in (0, 8, 24, 48):
                for hd in (72, 168): r[f"Ш +{lag}ч {hd // 24}д"] = sim(k, fc, i + 1 + lag, hd, 30)[0] if i + 1 + lag < len(t) else None
            r["макс 24ч"] = (h[i + 1:i + 25].max() / o[i + 1] - 1) * 100; R.append(r)
    return R


if __name__ == "__main__":
    M_ = os.environ["MODE"]; os.makedirs(f"{OUT}/parts", exist_ok=True)
    if M_ == "shard":
        a, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); kb = KM.upbit_hours("KRW-BTC"); bb = klines("BTCUSDT", "1h"); fx = (pd.Series(kb.up.to_numpy(), index=kb.t.to_numpy()) / pd.Series(bb.close.astype(float).to_numpy(), index=bb.open_time.astype("int64").to_numpy())).dropna(); fx = fx[~fx.index.duplicated()].sort_index(); R = []
        for m, s, mu in cands("KRW")[a::n]:
            if s in ("BTCUSDT", "ETHUSDT"): continue
            try: R += one(m, s, fx); print(m, len(R), flush=True)
            except Exception as e: print(m, repr(e), flush=True)  # noqa: BLE001
        pd.DataFrame(R).to_csv(f"{OUT}/parts/v{a}.csv", index=False, float_format="%.4f")
    else: pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/v*.csv")]).to_csv(f"{OUT}/events.csv.gz", index=False)
