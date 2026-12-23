"""L3 на ВСЕХ монетах (в т.ч. делистнутых и упавших ниже $10M): капа $10M–2B проверяется на момент сигнала. 22.12.2026. Остальное — см. l3_stale.py."""
"""
L3: капа «на начало суток» (как у живого бота) против капы, пересчитанной по текущей цене (как в истории и сверке). 22.12.2026.
Бот берёт капу с CoinGecko раз в сутки (00:00 UTC) и до конца суток считает её неизменной. Монета за день выросла в 1,4 раза —
капа занижена, «сверху % капы» завышено в 1,4 раза, сигнал приходит раньше; упала — сигнал теряется.
ПО ВСЕМ МОНЕТАМ с капой $10M–2B, янв 2025 — 20.12.2026, часовые свечи + metrics. Условие L3 одно и то же, отличается только капа.
СДЕЛКА: вход по открытию следующего часа, тейк 20 / стоп 10 / 7 дней (без ⚡), стоп раньше тейка, комиссия 0,1%.
Фильтр крупных счетов: L/S топ-счетов < 0,7 или taker > 1,4. MODE=prep → shard → combine.
"""
import glob, json, os, sys
import numpy as np, pandas as pd
import cg_supply as CG, history as Hst, levtier as LT, liq_cap as LC, pump_life as PL, live_l3 as L3
OUT = "results/l3_pit"; H, D = 3600_000, 86400_000
T0, T1 = pd.Timestamp(os.environ.get("L3_T0", "2024-11-25")), pd.Timestamp(os.environ.get("L3_T1", "2026-12-20"))
FROM_, OUTNAME = os.environ.get("L3_FROM", "2025-01-01"), os.environ.get("L3_OUT", "all.csv.gz")


def prep():
    os.makedirs(OUT, exist_ok=True); c = CG.fetch()
    c = {s: c.get(Hst.base_asset(s)) for s in Hst.list_symbols() if s not in LC.STOCKS and s not in L3.TRADFI and s != "SNDKUSDT"}
    c = {s: v for s, v in c.items() if v}; json.dump(c, open(f"{OUT}/u.json", "w")); print("монет", len(c))


def coin(s, rec):
    sup, stat = CG.unit_supply(s, rec)
    if not sup: print(s, stat); return []
    k = LT.hours(s, T0, T1)
    if k is None or len(k) < 24 * 25: return []
    cap = sup * k.c.iloc[-1]                                     # condition_series считает капу как cap × цена / последняя цена
    met = PL.metrics(s, [x.date() for x in pd.date_range(max(T0, pd.Timestamp(k.t.iloc[0], unit="ms").normalize()), T1)])
    if met is None: return []
    q = k.rename(columns={"t": "open_time", "o": "open", "h": "high", "l": "low", "c": "close", "qv": "quote_volume"}).copy()
    q["volume"] = q.quote_volume / q[["open", "close"]].mean(axis=1)
    ser = L3.condition_series(q, met, cap, hours=len(q))
    if not ser: return []
    S = pd.DataFrame(ser); t = S.t.to_numpy(); up, dn, ls, px = (S[x].to_numpy() for x in ("up", "dn", "ls", "px"))
    pos = {x: i for i, x in enumerate(t)}; kt = k.t.to_numpy(); o, h, l, c = (k[x].to_numpy() for x in "ohlc")
    p0 = np.array([px[pos[x // D * D]] if x // D * D in pos else np.nan for x in t]); f = px / p0          # во сколько раз завышен % капы у бота
    top, tk = PL.AsOf(met, "top_acc" if "top_acc" in met else met.columns[3]), PL.AsOf(met, "taker" if "taker" in met else met.columns[-1])
    out = []
    for mode in ("капа по цене", "как бот"):
        last = -1e18
        for i in range(24, len(S)):
            if t[i] < pd.Timestamp(FROM_).timestamp() * 1000 or not np.isfinite(f[i]): continue
            m = 1.0 if mode == "капа по цене" else f[i]
            on = lambda j: up[j] * m >= 3 and up[j] > dn[j] and ls[j] < L3.LS_MAX
            if not on(i) or any(on(j) for j in range(i - 24, i)) or t[i] - last < 24 * H: continue
            if not L3.CAP_MIN <= S.mcap.iloc[i] / (f[i] if mode == "как бот" else 1) <= L3.CAP_MAX: continue          # капа НА МОМЕНТ сигнала, а не сегодняшняя
            last = t[i]; a = int(np.searchsorted(kt, t[i]))
            if a >= len(k): continue
            en = o[a]; r = None; ex = None
            for j in range(a, min(len(k), a + 168)):
                ex = kt[j] + H
                if l[j] <= en * .9: r = -10; break
                if h[j] >= en * 1.2: r = 20; break
            done = r is not None or a + 168 <= len(k)
            if r is None: r = (c[min(len(k), a + 168) - 1] / en - 1) * 100
            A, B = top.at(t[i], 2 * H), tk.at(t[i], 2 * H)
            out.append({"режим": mode, "монета": s, "t": int(t[i]), "f": f[i], "up": up[i], "капа $M": S.mcap.iloc[i] / 1e6, "капа сейчас $M": rec["cap"] / 1e6, "статус": stat, "r": r - .1, "выход": int(ex or 0), "готова": done, "фильтр": bool(A < .7 or B > 1.4), "24ч до %": (px[i] / px[i - 24] - 1) * 100})
    return out


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); u = json.load(open(os.environ["UNI"])); R = []
    for s in sorted(u)[k::n]:
        try: x = coin(s, u[s]); R += x; print(s, len(x), flush=True)
        except Exception as e: print(s, repr(e), file=sys.stderr, flush=True)  # noqa: BLE001
    os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k}.csv", index=False)


def combine():
    A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv") if os.path.getsize(f) > 5]); A.to_csv(f"{OUT}/{OUTNAME}", index=False); print(A.groupby(["режим", "фильтр"]).r.agg(["size", "mean"]))


{"prep": prep, "shard": shard, "combine": combine}[os.environ.get("MODE", "shard")]()
