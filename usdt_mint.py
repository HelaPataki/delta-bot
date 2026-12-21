"""Минт USDT (выпуск новых Tether) и цена крипты (21.12.2026, идея из списка).

Гипотеза: крупный выпуск USDT = новые деньги заходят в крипту → BTC и альты растут в следующие часы/дни.
ДАННЫЕ (бесплатно, без ключей):
  А) DefiLlama: ежедневное предложение USDT (2021–2026) → дни с ростом ≥ +$0,5 / +$1 / +$2 млрд и сжиганием ≤ −$0,5 млрд;
  Б) Whale Alert (публичный Telegram-канал, точное время): посты «… #USDT … minted at Tether Treasury» (и burned).
ЦЕНА: BTC и «альт-индекс» (медиана 30 крупных альтов) — часовые свечи фьючерсов Binance.
ИСХОД: изменение цены через 1/4/24/72 ч после события (Б) и через 1/3/7 дней после дня (А) против всех дней/часов
(контроль) — по годам. Живых ботов не трогает.
"""
import datetime as dt
import html
import os
import re
import time

import numpy as np
import pandas as pd
import requests

import pump_life as PL

OUT = "results/usdt_mint"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
H = 3_600_000
ALTS = ["ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "TRXUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT",
        "LTCUSDT", "BCHUSDT", "NEARUSDT", "UNIUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "SUIUSDT", "FILUSDT", "ATOMUSDT",
        "INJUSDT", "TIAUSDT", "SEIUSDT", "AAVEUSDT", "ETCUSDT", "HBARUSDT", "XLMUSDT", "ICPUSDT", "RENDERUSDT", "WLDUSDT"]


def llama():
    r = requests.get("https://stablecoins.llama.fi/stablecoin/1", headers=UA, timeout=60)
    j = r.json()
    rows = []
    for x in j.get("tokens", []):
        v = x.get("circulating", {}).get("peggedUSD")
        if v:
            rows.append((pd.Timestamp(int(x["date"]), unit="s"), float(v)))
    s = pd.DataFrame(rows, columns=["d", "supply"]).drop_duplicates("d").set_index("d").sort_index()
    s["chg"] = s.supply.diff()
    return s


def whale(ch="whale_alert_io", since="2025-01-01"):
    rows, before, pages = [], None, 0
    stop = False
    while not stop and pages < 6000:
        try:
            r = requests.get(f"https://t.me/s/{ch}", params={"before": before} if before else None, headers=UA, timeout=30)
        except requests.RequestException:
            time.sleep(5); continue
        pages += 1
        if r.status_code == 429:
            time.sleep(20); continue
        if r.status_code != 200:
            break
        ids = []
        for p in re.split(r'<div class="tgme_widget_message_wrap', r.text)[1:]:
            m = re.search(r'data-post="[^/]+/(\d+)"', p); d = re.search(r'datetime="([^"]+)"', p)
            if not m or not d:
                continue
            ids.append(int(m.group(1)))
            ts = pd.Timestamp(d.group(1)).tz_convert("UTC").tz_localize(None)
            if ts < pd.Timestamp(since):
                stop = True; continue
            tx = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', p, re.S)
            if not tx:
                continue
            t = html.unescape(re.sub(r"<[^>]+>", " ", tx.group(1)))
            mm = re.search(r"([\d,]{6,})\s*#?USDT\b.*?(minted|burned) at Tether Treasury", t, re.I | re.S)
            if mm:
                rows.append({"t": ts, "сумма $": float(mm.group(1).replace(",", "")), "тип": mm.group(2).lower(),
                             "сеть": (re.search(r"#?(ETH|Ethereum|TRON|TRX|Tron|Solana|SOL)\b", t) or [None, ""])[1]})
        if not ids:
            break
        nb = min(ids)
        if before is not None and nb >= before:
            break
        before = nb
        if pages % 200 == 0:
            print("whale", pages, rows[-1]["t"] if rows else "-", len(rows), flush=True)
        time.sleep(0.4)
    return pd.DataFrame(rows)


def prices():
    d0, d1 = dt.date(2020, 12, 1), dt.date.today()
    b = PL.klines_any("um", "BTCUSDT", d0, d1).set_index("open_time").close
    al = {}
    for s in ALTS:
        k = PL.klines_any("um", s, dt.date(2022, 1, 1), d1)
        if k is not None:
            al[s] = k.set_index("open_time").close
    A = pd.DataFrame(al).sort_index()
    return b, A


def fwd(series, t_ms, hours):
    """% изменения от открытия часа t до открытия часа t+hours."""
    idx = series.index.to_numpy()
    i = np.searchsorted(idx, t_ms)
    j = np.searchsorted(idx, t_ms + hours * H)
    if i >= len(idx) or j >= len(idx):
        return np.nan
    return (series.iloc[j] / series.iloc[i] - 1) * 100


def main():
    os.makedirs(OUT, exist_ok=True)
    L = [__doc__.strip(), ""]
    btc, alts = prices()
    altidx = np.exp(np.log(alts / alts.shift(1)).median(axis=1, skipna=True).fillna(0).cumsum())   # медианный индекс альтов
    # ---------- А: дневное предложение
    try:
        S = llama()
        S.to_csv(f"{OUT}/supply.csv")
        S = S[S.index >= "2021-01-01"].copy()
        S["t"] = [int((x + pd.Timedelta(days=1)).timestamp() * 1000) for x in S.index]   # от закрытия дня (00:00 следующего)
        for h, name in ((24, "+1д"), (72, "+3д"), (168, "+7д")):
            S[f"BTC {name}"] = [fwd(btc, t, h) for t in S.t]
            S[f"альты {name}"] = [fwd(altidx, t, h) for t in S.t]
        S["год"] = S.index.year
        grp = pd.cut(S.chg / 1e9, [-1e9, -0.5, 0.5, 1, 2, 1e9], labels=["сжигание ≤ −0,5 млрд", "обычный день", "+0,5…1 млрд", "+1…2 млрд", "≥ +2 млрд"])
        cols = [c for c in S.columns if c.startswith(("BTC +", "альты +"))]
        t = S.groupby(grp, observed=True)[cols].agg(["mean"]).round(2)
        t.columns = [a for a, _ in t.columns]
        t.insert(0, "дней", S.groupby(grp, observed=True).size())
        L += ["## А. Дни по изменению предложения USDT (DefiLlama), 2021–2026", "", t.to_markdown(), ""]
        big = S[S.chg >= 1e9]
        ty = big.groupby("год")[["BTC +1д", "BTC +3д", "BTC +7д", "альты +7д"]].mean().round(2)
        ty.insert(0, "дней ≥ +1 млрд", big.groupby("год").size())
        ctl = S.groupby("год")[["BTC +1д", "BTC +3д", "BTC +7д", "альты +7д"]].mean().round(2)
        L += ["### Дни с выпуском ≥ +$1 млрд по годам", "", ty.to_markdown(), "", "Все дни года (контроль):", "", ctl.to_markdown(), ""]
        S.to_csv(f"{OUT}/days.csv.gz")
    except Exception as e:  # noqa: BLE001
        L += [f"DefiLlama недоступен: {e}", ""]
    # ---------- Б: Whale Alert, точное время
    W = pd.read_csv(f"{OUT}/whale_events.csv", parse_dates=["t"]) if os.path.exists(f"{OUT}/whale_events.csv") else whale()
    W.to_csv(f"{OUT}/whale_events.csv", index=False)
    if len(W):
        W["t_ms"] = [int((x.floor("h") + pd.Timedelta(hours=1)).timestamp() * 1000) for x in W.t]   # с открытия следующего часа
        for hh in (1, 4, 24, 72):
            W[f"BTC +{hh}ч"] = [fwd(btc, x, hh) for x in W.t_ms]
            W[f"альты +{hh}ч"] = [fwd(altidx, x, hh) for x in W.t_ms]
        W["размер"] = pd.cut(W["сумма $"] / 1e6, [0, 250, 600, 1100, 1e9], labels=["до 250 млн", "250–600 млн", "600 млн–1,1 млрд", "больше 1,1 млрд"])
        cols = [c for c in W.columns if c.startswith(("BTC +", "альты +"))]
        g = W.groupby(["тип", "размер"], observed=True)
        t = g[cols].mean().round(2); t.insert(0, "событий", g.size())
        # контроль: все часы того же периода
        b2 = btc[btc.index >= W.t_ms.min()]
        ctl = {f"BTC +{hh}ч": round(((b2.shift(-hh) / b2 - 1) * 100).mean(), 3) for hh in (1, 4, 24, 72)}
        up = {f"BTC +{hh}ч": round((((b2.shift(-hh) / b2 - 1) * 100) > 0).mean() * 100) for hh in (1, 4, 24, 72)}
        L += [f"## Б. Whale Alert: минты/сжигания в Tether Treasury с {W.t.min():%Y-%m-%d} ({len(W)} событий)", "",
              t.to_markdown(), "", f"Контроль — любой час того же периода, BTC в среднем: {ctl}; доля роста %: {up}", ""]
        mm = W[W["тип"] == "minted"]
        upm = {c: round((mm[c] > 0).mean() * 100) for c in cols if c.startswith("BTC")}
        L += [f"Доля минтов, после которых BTC вырос, %: {upm}", ""]
        W["год"] = W.t.dt.year
        L += ["По годам (минты ≥ 600 млн):", "", W[(W["тип"] == "minted") & (W["сумма $"] >= 6e8)].groupby("год")[cols].mean().round(2).to_markdown(), ""]
    else:
        L += ["Whale Alert: событий не найдено (канал недоступен или формат другой).", ""]
    open(f"{OUT}/usdt_mint_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
