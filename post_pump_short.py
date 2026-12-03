"""
Шорт «крупные ещё в лонгах» после пампа — проверка как у живого бота (идея Анастасии по SKY / FLOCK, 03.12.2026).

ПАМП (как в post_pump): дневной хай на 80%+ выше минимума последних 30 дней, оборот 7 дней ≥ $2M в сутки.
  Вершина T переносится, пока цена её перебивает. Памп «умер» — закрытие ≤ старт × 1,1 или 150 дней без нового хая.
ПРОВЕРКА КАЖДЫЙ ДЕНЬ на закрытии дня UTC (02:00 Киев зимой), начиная с 14-го дня после вершины, с 2024 года
  (данные по топ-трейдерам у Binance — примерно с этого времени). Признаки — только данные до закрытия дня:
  дней от вершины, цена от вершины, топ-трейдеры L/S (позиции), толпа L/S (аккаунты), OI от дня вершины, OI за 7 дней,
  фандинг 7 дней, оборот за сутки.
ГЛАВНОЕ ПРАВИЛО (задано заранее, по прошлой проверке post_pump): ≥21 дня от вершины, цена −20…−50% от вершины,
  топы L/S ≥ 2, OI ушёл от вершины меньше чем на 50%.
СДЕЛКА: шорт по открытию первого часа следующего дня (02:00 Киев зимой). Стоп 10/15/20 × тейк 15/25/35 × держим 14/30 дней.
  Комиссия 0,1% и фандинг учтены; если в одной часовой свече стоп и тейк — стоп.
  Одна сделка на монету: пока открыта, новые сигналы по ней пропускаются.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys

import numpy as np
import pandas as pd

import history as Hst
import post_pump as PP
import pump_life as PL
import short_struct as SS
import tradfi

OUT = "results/post_pump_short"
H, DMS = 3600 * 1000, 24 * 3600 * 1000
D0 = dt.date(2023, 7, 1)
SIG_FROM = pd.Timestamp("2024-01-01").value // 10**6
RISE, MIN_TURN = 0.80, 2e6
STOPS, TAKES, HOLDS = (10, 15, 20), (15, 25, 35), (14, 30)
MAIN = (15, 25, 30)


def coin(sym):
    today = dt.datetime.now(dt.timezone.utc).date()
    k = PL.klines_any("um", sym, D0, today)
    if k is None or len(k) < 24 * 60:
        return []
    hr, d = PP.grid(k)
    t, h, l, c, qv = d["t"], d["h"], d["l"], d["c"], d["qv"]
    nd = len(t)
    last_ok = int(np.where(d["ok"])[0][-1])
    rows, ev = [], None
    for i in range(30, nd):
        if not d["ok"][i]:
            continue
        if ev is None:
            w = slice(i - 30, i + 1)
            lo = np.nanmin(l[w])
            if np.isfinite(lo) and lo > 0 and h[i] >= lo * (1 + RISE) and np.nansum(qv[i - 6:i + 1]) / 7 >= MIN_TURN:
                ev = {"L0": lo, "T": h[i], "P": i}
            continue
        if h[i] > ev["T"]:
            ev["T"], ev["P"] = h[i], i
            continue
        if c[i] <= ev["L0"] * 1.1 or i - ev["P"] > 150:
            ev = None
            continue
        kd = i - ev["P"]
        dd = (c[i] / ev["T"] - 1) * 100
        if kd < 14 or t[i] < SIG_FROM or not (-60 <= dd <= -10) or qv[i] < MIN_TURN * 0.5:
            continue
        rows.append({"symbol": sym, "t": int(t[i]), "день": PL.kyiv(int(t[i]))[:10], "дней от вершины": kd,
                     "от вершины, %": dd, "рост пампа, %": (ev["T"] / ev["L0"] - 1) * 100, "оборот 24ч $": qv[i],
                     "_P": int(t[ev["P"]]), "_i": i, "сейчас": int(i == last_ok)})
    if not rows:
        return []
    days = set()
    for r in rows:
        dd_ = pd.Timestamp(r["t"], unit="ms").date()
        days |= {dd_, dd_ - dt.timedelta(days=7), pd.Timestamp(r["_P"], unit="ms").date()}
    met = PL.metrics(sym, days)
    if met is None:
        return []
    oi, glob_, top = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    fund = SS.Fund(*SS.funding_raw(sym))
    out = []
    for r in rows:
        q = r["t"] + DMS - 1
        o_now, o_7, o_p = oi.at(q, 6 * H), oi.at(q - 7 * DMS, 6 * H), oi.at(r["_P"] + DMS - 1, 6 * H)
        r["OI от вершины, %"] = (o_now / o_p - 1) * 100 if o_p else np.nan
        r["OI 7д, %"] = (o_now / o_7 - 1) * 100 if o_7 else np.nan
        r["топы L/S"] = top.at(q, 6 * H)
        r["толпа L/S"] = glob_.at(q, 6 * H)
        r["фандинг 7д, %"] = fund.short_gain(q - 7 * DMS, q)
        j = (r["_i"] + 1) * 24
        r["вход"] = int(hr["t"][j]) if j < len(hr["t"]) else np.nan
        for hold in HOLDS:
            for st in STOPS:
                for tk in TAKES:
                    res, hrs = SS.short_trade(hr["open"], hr["high"], hr["low"], hr["close"], hr["t"], j,
                                              hold * 24, st, tk, fund) if j < len(hr["t"]) else (np.nan, np.nan)
                    r[f"{st}/{tk}/{hold}д"] = res
                    r[f"{st}/{tk}/{hold}д ч"] = hrs
        for key in ("_P", "_i"):
            r.pop(key)
        out.append(r)
    return out


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s.endswith("USDT")
            and not s.startswith(("BTCDOM", "USDC")) and s != "BTCUSDT"][k_::n_]
    R = []
    for n, s in enumerate(syms):
        try:
            R += coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), file=sys.stderr, flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: строк {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def live_like(x, col):
    """Одна сделка на монету: после входа следующие сигналы монеты — только после выхода."""
    keep = []
    for s, g in x.sort_values("t").groupby("symbol"):
        free = -1
        for idx, r in g.iterrows():
            if r["t"] < free or not np.isfinite(r[col]):
                continue
            keep.append(idx)
            free = r["вход"] + r[col + " ч"] * H
    return x.loc[keep]


def streak(v):
    m = c_ = 0
    for p in v:
        c_ = c_ + 1 if p < 0 else 0
        m = max(m, c_)
    return m


def rules(A):
    T, C, D, O, K = A["топы L/S"], A["толпа L/S"], A["от вершины, %"], A["OI от вершины, %"], A["дней от вершины"]
    return {
        "ГЛАВНОЕ: ≥21д, −20…−50%, топы ≥2, OI > −50%": (K >= 21) & D.between(-50, -20) & (T >= 2) & (O > -50),
        "без условия OI": (K >= 21) & D.between(-50, -20) & (T >= 2),
        "топы ≥1,5": (K >= 21) & D.between(-50, -20) & (T >= 1.5) & (O > -50),
        "топы ≥2,5": (K >= 21) & D.between(-50, -20) & (T >= 2.5) & (O > -50),
        "с 14-го дня": (K >= 14) & D.between(-50, -20) & (T >= 2) & (O > -50),
        "цена −15…−55%": (K >= 21) & D.between(-55, -15) & (T >= 2) & (O > -50),
        "+ толпа ≥2": (K >= 21) & D.between(-50, -20) & (T >= 2) & (O > -50) & (C >= 2),
        "все дни после пампа (база)": (K >= 21) & D.between(-50, -20),
    }


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    A = A.reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    hist = A[A["сейчас"] == 0]
    out = ["# Шорт «крупные ещё в лонгах» после пампа", "", __doc__.strip(), "",
           f"Дней-кандидатов: {len(hist)}, монет: {hist.symbol.nunique()}.", ""]
    st, tk, hd = MAIN
    col = f"{st}/{tk}/{hd}д"
    tab = []
    for name, m in rules(hist).items():
        x = live_like(hist[m], col)
        v = x[col]
        row = {"правило": name, "сделок": len(x), "средний %": round(v.mean(), 2), "в плюсе %": round((v > 0).mean() * 100),
               "серия стопов": streak(x.sort_values("вход")[col]), "в месяц": round(len(x) / 35, 1)}
        for y in (2024, 2025, 2026):
            row[f"{y} ср %"] = round(x[x["год"] == y][col].mean(), 1)
            row[f"{y} n"] = int((x["год"] == y).sum())
        tab.append(row)
    out += [f"## Правила (стоп {st} / тейк {tk} / до {hd} дней)", "", pd.DataFrame(tab).to_markdown(index=False), ""]

    m = rules(hist)["ГЛАВНОЕ: ≥21д, −20…−50%, топы ≥2, OI > −50%"]
    grid = []
    for hold in HOLDS:
        for s_ in STOPS:
            for t_ in TAKES:
                cc = f"{s_}/{t_}/{hold}д"
                x = live_like(hist[m], cc)
                v = x[cc]
                g = {"стоп": s_, "тейк": t_, "дней": hold, "сделок": len(x), "средний %": round(v.mean(), 2),
                     "в плюсе %": round((v > 0).mean() * 100), "серия минусов": streak(x.sort_values("вход")[cc]),
                     "держим ср, дн": round(x[cc + " ч"].mean() / 24, 1)}
                for y in (2024, 2025, 2026):
                    g[f"{y}"] = round(x[x["год"] == y][cc].mean(), 1)
                g["худший год"] = min(g["2024"], g["2025"], g["2026"])
                grid.append(g)
    out += ["## Главное правило: стоп × тейк × срок", "",
            pd.DataFrame(grid).sort_values("худший год", ascending=False).to_markdown(index=False), ""]

    x = live_like(hist[m], col).sort_values("вход")
    x["выход"] = x["вход"] + x[col + " ч"] * H
    x[["symbol", "день", "вход", "выход", col, "дней от вершины", "от вершины, %", "топы L/S", "толпа L/S",
       "OI от вершины, %", "фандинг 7д, %"]].rename(columns={col: "итог %"}).to_csv(f"{OUT}/trades_main.csv", index=False)
    x["м"] = pd.to_datetime(x["вход"], unit="ms").dt.to_period("M")
    mon = x.groupby("м")[col].agg(сделок="size", сумма="sum", средний="mean").round(1)
    out += ["## Главное правило по месяцам", "", mon.to_markdown(), ""]
    ex = x[["symbol", "день", col, "дней от вершины", "от вершины, %", "топы L/S", "OI от вершины, %"]].tail(25).round(2)
    out += ["## Последние сделки главного правила", "", ex.to_markdown(index=False), ""]

    now = A[A["сейчас"] == 1]
    nm = rules(now)["ГЛАВНОЕ: ≥21д, −20…−50%, топы ≥2, OI > −50%"]
    out += ["## Сейчас (последний закрытый день) подходят под главное правило", "",
            now[nm][["symbol", "день", "дней от вершины", "от вершины, %", "топы L/S", "толпа L/S", "OI от вершины, %"]]
            .round(2).to_markdown(index=False) if nm.any() else "никто", ""]
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/post_pump_short_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
