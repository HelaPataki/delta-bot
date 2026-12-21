"""
Лонг «ротация в сильнейшие» + переключатель «альтсезон» (идея 21.12.2026: на случай туземуна, когда шорты буксуют).
ДАННЫЕ: дневные свечи всех USDT-перпов Binance из архива (включая уже делистнутые — без «выживших»), 2020-09…2026-11;
  без BTC/ETH, TradFi и стейблов. Монета допускается, если торгуется ≥ 30 дней и средний оборот за 7 дней ≥ $5M.
РЕБАЛАНС: каждый понедельник 00:00 UTC. Рейтинг по росту за L дней (L = 7 / 14 / 28), покупаем топ-N (N = 3 / 5 / 10)
  равными долями на весь депозит (×1), держим 7 дней, закрываем по цене открытия следующего понедельника.
  Комиссия 0,1% за круг; фандинг лонга — по архиву ставок за неделю владения (лонг платит плюс); стоп — без стопа / 20%.
ПЕРЕКЛЮЧАТЕЛИ (на закрытии воскресенья, без заглядывания вперёд):
  всегда   — торгуем каждую неделю;
  ширина   — у ≥ 50% допущенных альтов закрытие выше своей средней за 50 дней;
  альты>BTC — медианный альт за 30 дней вырос больше, чем BTC;
  BTC>MA50 — BTC выше средней за 50 дней;
  ширина+альты>BTC — оба сразу.
ОЦЕНКА: подбор L/N/стопа/переключателя — 2021–2023, проверка — 2024–2026. Для сравнения — равновзвешенная корзина всех
  допущенных альтов (рынок) и BTC в те же недели.
"""
import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
from spot_listing2 import funding

OUT = "results/rotation"
EXCL = {"BTCUSDT", "ETHUSDT", "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "BUSDUSDT", "BTCDOMUSDT", "USDPUSDT", "DAIUSDT"}


def daily(sym):
    parts = []
    for m in Hst.months(dt.date(2020, 9, 1), dt.date(2026, 11, 30)):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1d/{sym}-1d-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return sym, None
    f = pd.concat(parts)
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float)
    f.columns = ["t", "o", "h", "l", "c", "qv"]
    f["d"] = pd.to_datetime(f.t, unit="ms").dt.normalize()
    return sym, f.drop_duplicates("d").set_index("d").sort_index()


def main():
    os.makedirs(OUT, exist_ok=True)
    try:
        import tradfi
        tf = set(tradfi.TRADFI)
    except Exception:  # noqa: BLE001
        tf = set()
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in EXCL and s not in tf] + ["BTCUSDT"]
    with ThreadPoolExecutor(16) as ex:
        data = {s: k for s, k in ex.map(daily, syms) if k is not None and len(k) > 40}
    print("монет", len(data), flush=True)
    O = pd.DataFrame({s: k.o for s, k in data.items()}).sort_index()
    H_ = pd.DataFrame({s: k.h for s, k in data.items()}).reindex(O.index)
    L_ = pd.DataFrame({s: k.l for s, k in data.items()}).reindex(O.index)
    C = pd.DataFrame({s: k.c for s, k in data.items()}).reindex(O.index)
    V = pd.DataFrame({s: k.qv for s, k in data.items()}).reindex(O.index)
    alts = [s for s in C.columns if s != "BTCUSDT"]
    age = C[alts].notna().cumsum()
    ok = (age >= 30) & (V[alts].rolling(7, min_periods=5).mean() >= 5e6)
    ma50 = C[alts].rolling(50, min_periods=40).mean()
    mondays = [d for d in O.index if d.weekday() == 0 and d >= pd.Timestamp("2021-01-04") and d + pd.Timedelta(days=7) in O.index]
    rows, fund_need = [], {}
    for d in mondays:
        prev = d - pd.Timedelta(days=1)
        if prev not in C.index:
            continue
        el = [s for s in alts if ok.at[prev, s] and pd.notna(O.at[d, s]) and pd.notna(O.at[d + pd.Timedelta(days=7), s])]
        if len(el) < 20:
            continue
        nxt = d + pd.Timedelta(days=7)
        breadth = (C.loc[prev, el] > ma50.loc[prev, el]).mean()
        alt30 = (C.loc[prev, el] / C.shift(30).loc[prev, el] - 1).median()
        btc30 = C.at[prev, "BTCUSDT"] / C["BTCUSDT"].shift(30).at[prev] - 1
        btc_ma = C.at[prev, "BTCUSDT"] > C["BTCUSDT"].rolling(50).mean().at[prev]
        wk = O.loc[nxt, el] / O.loc[d, el] - 1
        lowwk = L_.loc[d:nxt - pd.Timedelta(days=1), el].min() / O.loc[d, el] - 1
        r = {"неделя": d, "монет": len(el), "ширина": breadth, "альты30": alt30, "btc30": btc30, "BTC>MA50": bool(btc_ma),
             "рынок %": wk.mean() * 100 - 0.1, "BTC %": (O.at[nxt, "BTCUSDT"] / O.at[d, "BTCUSDT"] - 1) * 100}
        for Lb in (7, 14, 28):
            mom = (C.loc[prev, el] / C.shift(Lb).loc[prev, el] - 1).dropna().sort_values(ascending=False)
            for N in (3, 5, 10):
                top = list(mom.index[:N])
                r[f"top L{Lb} N{N}"] = ",".join(top)
                g = wk[top]
                r[f"L{Lb} N{N} без стопа"] = g.mean() * 100 - 0.1
                r[f"L{Lb} N{N} стоп20"] = np.where(lowwk[top] <= -0.2, -0.2, g).mean() * 100 - 0.1
                for s in top:
                    fund_need.setdefault(s, set()).add(d)
        rows.append(r)
    W = pd.DataFrame(rows)
    print("недель", len(W), flush=True)

    # фандинг за неделю владения (лонг платит положительную ставку)
    def fsym(s):
        ds = sorted(fund_need[s])
        f = funding(s, int(ds[0].timestamp() * 1000), int((ds[-1] + pd.Timedelta(days=7)).timestamp() * 1000))
        out = {}
        if f is not None:
            for d in ds:
                a = int(d.timestamp() * 1000); b = a + 7 * 86400_000
                out[d] = f[(f.t >= a) & (f.t < b)].r.sum() * 100
        return s, out
    with ThreadPoolExecutor(16) as ex:
        FUND = dict(ex.map(fsym, list(fund_need)))
    for Lb in (7, 14, 28):
        for N in (3, 5, 10):
            fw = [np.mean([FUND.get(s, {}).get(d, 0.0) for s in str(t).split(",")]) for d, t in zip(W["неделя"], W[f"top L{Lb} N{N}"])]
            W[f"фанд L{Lb} N{N}"] = fw
            for st in ("без стопа", "стоп20"):
                W[f"L{Lb} N{N} {st}"] = W[f"L{Lb} N{N} {st}"] - W[f"фанд L{Lb} N{N}"]
    W.to_csv(f"{OUT}/weeks.csv.gz", index=False)

    W["год"] = W["неделя"].dt.year
    SW = {"всегда": W["ширина"] >= 0, "ширина": W["ширина"] >= 0.5, "альты>BTC": W["альты30"] > W["btc30"],
          "BTC>MA50": W["BTC>MA50"], "ширина+альты>BTC": (W["ширина"] >= 0.5) & (W["альты30"] > W["btc30"])}

    def stats(ret, on, years):
        m = W["год"].isin(years)
        r = np.where(on[m], ret[m], 0.0) / 100
        eq = np.cumprod(1 + r); dd = (1 - eq / np.maximum.accumulate(eq)).max() * 100
        wk_on = ret[m][on[m]]
        return eq[-1], dd, int(on[m].sum()), wk_on.mean() if len(wk_on) else np.nan, (wk_on > 0).mean() * 100 if len(wk_on) else np.nan
    strat = [c for c in W.columns if c.startswith("L") and ("без стопа" in c or "стоп20" in c)]
    res = []
    for c in strat + ["рынок %", "BTC %"]:
        for sn, on in SW.items():
            e1, d1, n1, m1, w1 = stats(W[c], on, [2021, 2022, 2023])
            e2, d2, n2, m2, w2 = stats(W[c], on, [2024, 2025, 2026])
            yr = {y: stats(W[c], on, [y])[0] for y in range(2021, 2027)}
            res.append({"стратегия": c, "переключатель": sn, "подбор 2021–23 ×": e1, "просадка 21–23 %": d1, "недель в рынке 21–23": n1,
                        "средняя неделя 21–23 %": m1, "проверка 2024–26 ×": e2, "просадка 24–26 %": d2, "недель 24–26": n2,
                        "средняя неделя 24–26 %": m2, **{f"{y} ×": v for y, v in yr.items()}})
    R = pd.DataFrame(res)
    R.to_csv(f"{OUT}/results.csv", index=False)
    best = R[~R["стратегия"].isin(["рынок %", "BTC %"])].sort_values("подбор 2021–23 ×", ascending=False)
    L = ["# Ротация в сильнейшие + переключатель альтсезона", "", __doc__.strip(), "", f"Недель: {len(W)}", "",
         "## Топ-15 по подбору 2021–23 (депозит ×, без плеча)", "", best.head(15).round(2).to_markdown(index=False), "",
         "## Сравнение: рынок (все альты поровну) и BTC", "", R[R["стратегия"].isin(["рынок %", "BTC %"])].round(2).to_markdown(index=False), "",
         "## Все варианты с переключателем «ширина+альты>BTC»", "",
         R[R["переключатель"] == "ширина+альты>BTC"].round(2).to_markdown(index=False)]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:40]))


if __name__ == "__main__":
    main()
