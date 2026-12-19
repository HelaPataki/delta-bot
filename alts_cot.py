"""Альты, когда крупные фонды сильнее всего в шорт по эфиру на CME (идея 19.12.2026).

СИГНАЛ: недели, когда чистая позиция управляющих активами (Asset Managers) в ETH на CME в % от OI ниже 20-го
  перцентиля своего отклонения за 52 недели (z ≤ ~−1,4; results/cme_cot/cot_ETHUSDT.csv). Отчёт — за вторник,
  публикация в пятницу; вход — в пятницу 22:00 UTC (сб 00:00 по Киеву). Недели идут сериями: эпизодов меньше, чем недель.
МОНЕТЫ: все USDT-фьючерсы Binance (без акций), торговались ≥ 60 дней.
ЧТО СМОТРИМ: ход монеты за 1 / 2 / 4 недели после публикации; «сверх обычного» — минус средний ход ЭТОЙ ЖЕ монеты
  за тот же срок от всех остальных публикаций COT (контроль); «сверх эфира» — минус ход ETH.
ПРИЗНАКИ на момент входа: ликвидность (место по обороту за 30 дней), бета к ETH за 90 дней, ход за 4 недели до,
  изменение OI за 7 дней до (архив metrics), экосистема/нарратив (ручная разметка: L2 эфира, DeFi эфира, Solana,
  мемы, ИИ, L1, BNB, игры/NFT, прочие).
Режимы: MODE=prep, шарды SHARD/NSHARDS, MODE=combine. Живых ботов не трогает.
"""
import datetime as dt
import json
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2021-01-01")
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import round_break as RB  # noqa: E402
import tradfi  # noqa: E402

RB.START = dt.date(2021, 6, 1)
DIR = "results/alts_cot"
D = 86_400_000
W = (1, 2, 4)

ECO = {
    "L2 эфира": "ARB OP MATIC POL STRK ZK MNT IMX METIS BLAST MANTA TAIKO SCR LRC SKL BOBA ZRC LINEA OMNI ALT",
    "DeFi эфира": "UNI AAVE LDO MKR CRV COMP SNX PENDLE ENS ETHFI EIGEN SSV RPL LQTY BAL YFI SUSHI 1INCH DYDX GMX "
                  "ENA ONDO FXS CVX PERP UMA BAND LINK GRT REZ ETHW",
    "Solana": "SOL JUP JTO PYTH RAY BONK WIF BOME ORCA DRIFT W KMNO POPCAT MEW TNSR ZEUS CLOUD IO GRASS PNUT "
              "MOODENG GOAT FARTCOIN AI16Z ACT CHILLGUY PENGU TRUMP MELANIA",
    "Мемы": "DOGE SHIB PEPE FLOKI BONK WIF BOME BRETT POPCAT MEW NEIRO TURBO PNUT MOODENG GOAT FARTCOIN PENGU "
            "TRUMP MELANIA PEOPLE MEME BABYDOGE SATS RATS ORDI CAT DOGS HMSTR",
    "ИИ": "FET AGIX OCEAN RNDR RENDER TAO WLD ARKM AI16Z VIRTUAL GRASS IO AIXBT NFP AI PHB CGPT GRIFFAIN ZEREBRO",
    "L1": "ADA AVAX DOT NEAR APT SUI SEI TIA INJ ATOM TRX XRP LTC BCH ETC ALGO HBAR ICP FIL TON XLM EOS XTZ "
          "EGLD KAS FTM S KAVA ROSE ONE CELO MINA FLOW ZIL VET THETA NEO QTUM IOTA WAVES",
    "BNB": "BNB CAKE XVS TWT BAKE ALPACA LISTA",
    "Игры/NFT": "AXS SAND MANA GALA ENJ APE ILV YGG MAGIC PIXEL PORTAL XAI BEAM RONIN PRIME BLUR GMT",
}


def eco(sym):
    b = sym.replace("USDT", "")
    for p in ("1000000", "10000", "1000"):
        if b.startswith(p):
            b = b[len(p):]
    out = [k for k, v in ECO.items() if b in v.split()]
    return out[0] if out else "прочие"


def signal_weeks():
    d = pd.read_csv("results/cme_cot/cot_ETHUSDT.csv", parse_dates=["дата"])
    d = d.dropna(subset=["управляющие z"])
    q = d["управляющие z"].quantile(0.2)
    d["сигнал"] = d["управляющие z"] <= q
    d["вход"] = (d["дата"] + pd.Timedelta(days=3, hours=22)).map(lambda x: int(x.timestamp() * 1000))
    return d[["дата", "вход", "сигнал", "управляющие z"]]


def prep():
    os.makedirs(DIR, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s != "BTCDOMUSDT"]
    json.dump(syms, open(f"{DIR}/universe.json", "w"))
    signal_weeks().to_csv(f"{DIR}/weeks.csv", index=False)
    e = RB.klines("ETHUSDT", "1d")[["open_time", "close"]]
    e.to_csv(f"{DIR}/eth.csv.gz", index=False)
    print("монет", len(syms))


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"])
    syms = json.load(open(f"{DIR}/universe.json"))[k::n]
    wk = pd.read_csv(f"{DIR}/weeks.csv")
    eth = pd.read_csv(f"{DIR}/eth.csv.gz").set_index("open_time").close
    rows = []
    for s in syms:
        try:
            rows += coin(s, wk, eth)
        except Exception as x:  # noqa: BLE001
            print(s, "ошибка", x, flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/rows{k}.csv.gz", index=False)


def coin(sym, wk, eth):
    k = RB.klines(sym, "1d")
    if k is None or len(k) < 90:
        return []
    k = k.set_index("open_time")
    first = k.index.min()
    out, sig_days = [], set()
    er = eth.pct_change()
    for w in wk.itertuples():
        t0 = int(w.вход // D * D + D)               # открытие ближайшего дня после публикации (сб 00:00 UTC)
        if t0 - first < 60 * D or t0 not in k.index:
            continue
        p0 = k.open[t0]
        r = {"монета": sym, "дата": w.дата, "сигнал": w.сигнал, "экосистема": eco(sym)}
        for ww in W:
            t1 = t0 + ww * 7 * D
            if t1 in k.index:
                r[f"{ww} нед %"] = (k.open[t1] / p0 - 1) * 100
                if t1 in eth.index and t0 in eth.index:
                    r[f"ETH {ww} нед %"] = (eth[t1] / eth[t0] - 1) * 100
        if w.сигнал:
            h = k.loc[t0 - 90 * D:t0 - D]
            r["оборот 30д, $млн"] = h.quote_volume.tail(30).sum() / 1e6
            r["ход 4 нед до %"] = (p0 / k.open.get(t0 - 28 * D, np.nan) - 1) * 100
            cr = h.close.pct_change()
            x = pd.concat([cr, er.reindex(h.index)], axis=1).dropna()
            if len(x) > 30:
                r["бета к ETH"] = np.cov(x.iloc[:, 0], x.iloc[:, 1])[0, 1] / np.var(x.iloc[:, 1])
            sig_days |= {dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date(),
                         dt.datetime.fromtimestamp((t0 - 7 * D) / 1000, dt.timezone.utc).date()}
        out.append(r)
    if sig_days:
        m = PL.metrics(sym, sig_days)
        if m is not None and len(m):
            for r in out:
                if r["сигнал"]:
                    t0 = int(pd.Timestamp(r["дата"]).value // 10**6 + 3 * D + 22 * 3600_000) // D * D + D
                    a, b = m[m.t <= t0 - 7 * D], m[m.t <= t0]
                    if len(a) and len(b) and t0 - b.t.iloc[-1] < D and t0 - 7 * D - a.t.iloc[-1] < D:
                        r["OI 7д до %"] = (b.oi.iloc[-1] / a.oi.iloc[-1] - 1) * 100
    return out


def combine():
    d = pd.concat([pd.read_csv(os.path.join(f"{DIR}/parts", f)) for f in os.listdir(f"{DIR}/parts")], ignore_index=True)
    for ww in W:
        c = f"{ww} нед %"
        base = d[~d["сигнал"]].groupby("монета")[c].mean()
        d[f"сверх обычного {ww} нед"] = d[c] - d["монета"].map(base)
        d[f"сверх ETH {ww} нед"] = d[c] - d[f"ETH {ww} нед %"]
    d.to_csv(f"{DIR}/rows.csv.gz", index=False)
    s = d[d["сигнал"]].copy()
    s["эпизод"] = (pd.to_datetime(s["дата"]).dt.to_period("M")).astype(str)

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    ks = ["1 нед %", "2 нед %", "4 нед %", "сверх обычного 2 нед", "сверх обычного 4 нед", "сверх ETH 4 нед"]
    L = ["# Альты при сильном шорте фондов по эфиру на CME", "", __doc__.strip(), "",
         f"Сигнальных недель: {s['дата'].nunique()} (месяцев-эпизодов: {s['эпизод'].nunique()}); строк монета×неделя: {len(s)}", "",
         "Ячейки: среднее / медиана (доля > 0, n), %.", "",
         "## Все альты: сигнальные недели против остальных", "",
         pd.DataFrame({"сигнал": {c: cell(s[c]) for c in ks[:3]}, "остальные недели": {c: cell(d[~d["сигнал"]][c]) for c in ks[:3]}}).to_markdown(), "",
         "## Сверх обычного по экосистемам", "",
         pd.DataFrame({e: {c: cell(g[c]) for c in ks[3:]} for e, g in s.groupby("экосистема")}).T.to_markdown(), ""]
    s["место"] = s.groupby("дата")["оборот 30д, $млн"].rank(ascending=False)
    s = s.replace([np.inf, -np.inf], np.nan)

    def q4(c):
        x = s[c].dropna()
        if len(x) < 40:
            return None
        return pd.qcut(s[c], 4, duplicates="drop", precision=1)
    for name, b in (("Ликвидность (место по обороту)", pd.cut(s["место"], [0, 20, 50, 150, 10000])),
                    ("Бета к ETH", q4("бета к ETH")), ("Ход за 4 недели до", q4("ход 4 нед до %")),
                    ("OI за 7 дней до", q4("OI 7д до %"))):
        if b is None:
            L += [f"## {name}: мало данных", ""]
            continue
        L += [f"## {name}", "", pd.DataFrame({str(k_): {c: cell(g[c]) for c in ks[3:]} for k_, g in s.groupby(b, observed=True)}).T.to_markdown(), ""]
    ep = s.groupby("эпизод")[["сверх обычного 4 нед", "сверх ETH 4 нед", "4 нед %", "ETH 4 нед %"]].mean().round(1)
    L += ["## По эпизодам (среднее по всем альтам)", "", ep.to_markdown(), ""]
    top = s.groupby("монета").agg(раз=("сверх обычного 4 нед", "count"), среднее=("сверх обычного 4 нед", "mean"),
                                  экосистема=("экосистема", "first")).query("раз >= 8").sort_values("среднее")
    L += ["## Монеты (≥ 8 сигнальных недель): лучшие и худшие сверх обычного за 4 недели", "",
          pd.concat([top.tail(15)[::-1], top.head(10)]).round(1).to_markdown(), ""]
    open(f"{DIR}/alts_cot_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:12000])


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), shard)()
