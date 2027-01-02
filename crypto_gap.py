"""«Гэп выходных» в крипте (идея Анастасии 02.01.2027). ЗАДАНО ДО ЗАПУСКА.
Закрытие пятницы P и закрытие воскресенья Q. |Q/P−1| ≥ 3% → в начале понедельника сделка к P: упала — лонг, выросла — шорт. Тейк = P (по касанию), иначе выход через 7 дней. Стопа нет (отдельно считаем стопы 10/15/20/30/50, в одном часе стоп раньше тейка).
Дни по UTC (02:00 Киев, дневная свеча Binance) и отдельно по Киеву. Контроль: то же самое для остальных шести пар дней (например, закрытие вторника → четверга). Часовые свечи, фандинг, −0,2%. Все фьючерсы Binance с делистнутыми, без акций, 2021–2026."""
import datetime as dt, glob, os
from concurrent.futures import ProcessPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
import big_day as G
S, PL, B, Hst = G.S, G.PL, G.B, G.Hst; G.LAST = dt.date(2027, 1, 1) - dt.timedelta(days=1); H = 3600000; D = 24 * H; KV = ZoneInfo("Europe/Kyiv")


def one(s):
    try:
        k = G.kl(s, "1h", Hst.months(dt.date(2021, 1, 1), dt.date(2026, 12, 31)))
        if k is None or len(k) < 24 * 14: return []
        F = [PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in Hst.months(pd.to_datetime(k.t.iloc[0], unit="ms").date().replace(day=1), pd.to_datetime(k.t.iloc[-1], unit="ms").date())]; F = [f for f in F if f is not None]; ft, fr = np.array([0.]), np.array([0., 0.])
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1).sort_values("t"); ft = f.t.to_numpy(); fr = np.r_[0, f.r.cumsum().to_numpy()] * 100
        fend = ft[-1]; t0 = k.t.iloc[0]; n = int((k.t.iloc[-1] - t0) // H) + 1; ix = ((k.t - t0) // H).astype(int).to_numpy(); A = np.full((6, n), np.nan); A[:, ix] = k[["o", "h", "l", "c", "q", "bq"]].to_numpy().T; o, h, l, c, q, _ = A; cf = np.r_[0, np.nan_to_num(q).cumsum()]
        fc = lambda x: fr[np.searchsorted(ft, x + 60000, side="right")]; R = []; d = (int(t0) // D + 1) * D
        while d < t0 + n * H:
            wd = (d // D + 3) % 7                                   # день, который начинается в d: 0 = понедельник
            for z, T in ([("utc", d)] + ([("kyiv", int(dt.datetime.combine(dt.datetime.fromtimestamp(d / 1000, dt.timezone.utc).date(), dt.time(0), KV).timestamp() * 1000))] if wd == 0 else [])):
                i = int((T - t0) // H)
                if i < 24 * 7 or i >= n - 1: continue
                P, Q = c[i - 49], c[i - 1]; e = o[i]                # закрытие за 2 суток до и последнее закрытие
                if not (P > 0 and Q > 0 and e > 0): continue
                w = Q / P - 1
                if abs(w) < .03: continue
                sd = -1 if w > 0 else 1; m = min(168, n - i); hh, ll, cc = h[i:i + m], l[i:i + m], c[i:i + m]; ok = np.isfinite(cc)
                if ok.sum() < 2: continue
                last = np.flatnonzero(ok)[-1]; W = (np.fmin(ll, e) / e - 1) * 100 if sd > 0 else (1 - np.fmax(hh, e) / e) * 100; W = np.where(ok, W, 0); hit = np.flatnonzero((hh >= P) if sd > 0 else (ll <= P)); j = hit[0] if len(hit) else 10 ** 6; r = {"s": s, "t": T, "дни": z, "wd": wd, "w": w * 100, "sd": sd, "q7": (cf[i] - cf[i - 168]) / 7, "полн": m == 168, "фанд": T + 7 * D <= fend + 8 * H}
                fin = lambda p, x: (sd * (p / e - 1)) * 100 - sd * (fc(t0 + (i + x) * H) - fc(t0 + i * H)) - .2
                jj = min(j, last); r["r"] = fin(P if j <= last else cc[last], jj); r["закрыт"] = j <= last; r["ч"] = jj + 1; r["худш"] = W[:jj + 1].min(); r["r7"] = fin(cc[last], last)
                for st in (10, 15, 20, 30, 50):
                    a = np.flatnonzero(W <= -st); x = a[0] if len(a) else 10 ** 6; r[f"ст{st}"] = fin(e * (1 - sd * st / 100), x) if x <= jj else r["r"]
                g = abs(P / e - 1) * 100      # 02.01: стоп = доля расстояния до цели (1:2 → 0,5), в одном часе стоп раньше
                for k_ in (.25, .33, .5, .75, 1, 1.5, 2):
                    a = np.flatnonzero(W <= -g * k_); x = a[0] if len(a) else 10 ** 6; r[f"о{k_}"] = fin(e * (1 - sd * g * k_ / 100), x) if x <= jj else r["r"]; r[f"ос{k_}"] = x <= jj
                R.append(r)
            d += D
        return R
    except Exception as ee: print(s, repr(ee), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI]
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs("results/crypto_gap/parts", exist_ok=True); pd.DataFrame(R).to_parquet(f"results/crypto_gap/parts/p{a}.parquet"); print("готово", len(R), pd.DataFrame(R).s.nunique())
    else:
        x = pd.concat(pd.read_parquet(f) for f in sorted(glob.glob("results/crypto_gap/parts/*.parquet"))); f = x.select_dtypes("float").columns; x[f] = x[f].astype("float32"); x.to_parquet("results/crypto_gap/all.parquet", compression="zstd"); print(len(x), x.s.nunique())
