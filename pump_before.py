"""
Что было ЗА 30 ДНЕЙ ДО пампа: ищем монету, в которую «потихоньку вливают».

Памп: цена (закрытие 4h) поднялась на ≥ +50% от минимума последних 7 дней. Начало пампа — свеча этого минимума.
Один памп у монеты на 30 дней. С 2022 года (раньше нет данных о позициях), все USDT-перпетуалы с делистнутыми, без акций,
средний дневной оборот за 30 дней до начала ≥ $1M.
Для сравнения — «обычные моменты» тех же монет (раз в 90 дней), после которых за 7 дней цена НЕ выросла даже на 20%
и рядом (±14 дней) не было пампа.

Что смотрим до начала (всё — только по данным, известным к этому моменту):
  профиль по дням −30 … 0: цена, объём (к среднему за 30 дней), OI (к OI за 30 дней до), фандинг (среднее за сутки),
    L/S толпы, L/S топов (позиции), доля агрессивных покупок;
  признаки: изменение цены и OI за 30/14/7 дней, «OI растёт, цена стоит» (OI% − цена%), рост объёма (7д к 23д до),
    ширина диапазона цены, фандинг (средний, доля отрицательного), толпа и топы (уровень и изменение), покупки.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/pump_before"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
UP = 1.5
SNAP = [30, 21, 14, 10, 7, 5, 3, 2, 1, 0]          # дни до начала, когда берём OI / L/S


def find_events(df):
    o, h, l, c, v = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    qv = df.quote_volume.to_numpy()
    t = df.open_time.to_numpy().astype("int64")
    pumps, last = [], -10**9
    for i in range(222, len(df)):
        j0 = i - 42
        m = j0 + int(np.argmin(l[j0:i + 1]))
        if c[i] < l[m] * UP or m - last < 180 or t[m] < FROM or m < 180:
            continue
        if qv[m - 180:m].sum() / 30 < 1e6:
            continue
        pumps.append(m)
        last = m
    ctrl = []
    pset = np.array(pumps)
    for m in range(222, len(df) - 42, 540):
        if t[m] < FROM or qv[m - 180:m].sum() / 30 < 1e6:
            continue
        if len(pset) and np.min(np.abs(pset - m)) < 84:
            continue
        if h[m + 1:m + 43].max() >= c[m] * 1.2:
            continue
        ctrl.append(m)
    return pumps, ctrl


def features(sym, df, m, fund, met):
    o, h, l, c, v = (df[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
    qv, tb = df.quote_volume.to_numpy(), df.taker_buy_quote_volume.to_numpy()
    t0 = int(df.open_time.iloc[m])
    P = c[m - 1]                                            # цена перед началом
    vol30 = qv[m - 180:m].mean()
    r = {"symbol": sym, "t": t0, "год": pd.Timestamp(t0, unit="ms").year}
    for d in (30, 14, 7, 3):
        r[f"цена {d}д %"] = (P / c[m - 1 - d * 6] - 1) * 100
    r["ширина диапазона 30д %"] = (h[m - 180:m].max() / l[m - 180:m].min() - 1) * 100
    r["ширина диапазона 7д %"] = (h[m - 42:m].max() / l[m - 42:m].min() - 1) * 100
    r["объём 7д к 23д"] = qv[m - 42:m].mean() / qv[m - 180:m - 42].mean() if qv[m - 180:m - 42].mean() > 0 else np.nan
    r["объём 3д к 30д"] = qv[m - 18:m].mean() / vol30 if vol30 > 0 else np.nan
    r["свечей ×3 за 30д"] = int(sum(1 for k in range(m - 180, m) if qv[k] >= 3 * qv[max(0, k - 72):k].mean()))
    r["оборот в день $M"] = vol30 * 6 / 1e6
    r["покупки 7д %"] = tb[m - 42:m].sum() / qv[m - 42:m].sum() * 100 if qv[m - 42:m].sum() > 0 else np.nan
    r["покупки 30д %"] = tb[m - 180:m].sum() / qv[m - 180:m].sum() * 100 if qv[m - 180:m].sum() > 0 else np.nan
    if fund is not None and len(fund):
        f30 = fund[(fund.t > t0 - 30 * D) & (fund.t <= t0)].rate8
        f7 = fund[(fund.t > t0 - 7 * D) & (fund.t <= t0)].rate8
        r["фандинг 30д ср %"] = f30.mean() if len(f30) else np.nan
        r["фандинг 7д ср %"] = f7.mean() if len(f7) else np.nan
        r["фандинг <0 доля 30д %"] = (f30 < 0).mean() * 100 if len(f30) else np.nan
    if met is not None and len(met):
        A = {k: PL.AsOf(met, k) for k in ("oi_usd", "glob", "top_pos")}
        snap = {d: {k: A[k].at(t0 - d * D, 6 * H) for k in A} for d in SNAP}
        oi0, oi30 = snap[0]["oi_usd"], snap[30]["oi_usd"]
        for d in (30, 14, 7, 3):
            r[f"OI {d}д %"] = (oi0 / snap[d]["oi_usd"] - 1) * 100
            r[f"OI − цена {d}д (п.п.)"] = r[f"OI {d}д %"] - r[f"цена {d}д %"]
        r["OI / оборот в день"] = oi0 / (vol30 * 6) if vol30 > 0 else np.nan
        r["толпа L/S"] = snap[0]["glob"]
        r["толпа изм. 7д"] = snap[0]["glob"] - snap[7]["glob"]
        r["толпа изм. 30д"] = snap[0]["glob"] - snap[30]["glob"]
        r["топы L/S"] = snap[0]["top_pos"]
        r["топы изм. 7д"] = snap[0]["top_pos"] - snap[7]["top_pos"]
        r["топы − толпа"] = snap[0]["top_pos"] - snap[0]["glob"]
        for d in SNAP:                                      # профиль
            r[f"p_OI_{d}"] = snap[d]["oi_usd"] / oi30 if oi30 else np.nan
            r[f"p_LS_{d}"] = snap[d]["glob"]
            r[f"p_TOP_{d}"] = snap[d]["top_pos"]
    for d in SNAP:
        k = m - 1 - d * 6
        r[f"p_PX_{d}"] = c[k] / c[m - 181]
        r[f"p_VOL_{d}"] = qv[max(0, k - 5):k + 1].mean() / vol30 if vol30 > 0 else np.nan
        if fund is not None and len(fund):
            ff = fund[(fund.t > t0 - (d + 1) * D) & (fund.t <= t0 - d * D)].rate8
            r[f"p_FUND_{d}"] = ff.mean() if len(ff) else np.nan
    if m + 42 < len(df):
        r["рост за 7д после %"] = (h[m:m + 43].max() / c[m - 1] - 1) * 100
    return r


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    rows = []
    for n, s in enumerate(syms):
        try:
            df = Hst.load_klines(s, "4h")
            if df is None or len(df) < 300:
                continue
            pumps, ctrl = find_events(df)
            if not pumps and not ctrl:
                continue
            fund = PL.funding(s, dt.date(2021, 11, 1))
            for kind, ms in (("памп", pumps), ("обычный момент", ctrl)):
                for m in ms:
                    t0 = int(df.open_time.iloc[m])
                    day0 = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
                    days = {day0 - dt.timedelta(days=d) for d in SNAP}
                    met = PL.metrics(s, days)
                    r = features(s, df, m, fund, met)
                    r["тип"] = kind
                    rows.append(r)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: событий {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def combine():
    d = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d.to_csv(f"{DIR}/events.csv.gz", index=False)
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    P, C_ = d[d["тип"] == "памп"], d[d["тип"] == "обычный момент"]
    out = ["# Что было за 30 дней до пампа (+50% за ≤ 7 дней)", "",
           f"Пампов: {len(P)} (по годам: {P.groupby('год').size().to_dict()}), обычных моментов для сравнения: {len(C_)}. "
           "С 2022 года, все монеты с делистнутыми, оборот ≥ $1M в день.", "",
           "## Профиль: как менялись показатели перед началом пампа (медианы)", "",
           "Цена — к цене за 30 дней до; объём — к среднему за 30 дней (4h-свечи последних суток); OI — к OI за 30 дней до; "
           "фандинг — среднее за сутки, % за 8 ч.", ""]
    rows = []
    for name, g in (("ПАМП", P), ("обычный", C_)):
        for key, label, f_ in (("PX", "цена", "{:.2f}"), ("VOL", "объём", "{:.2f}"), ("OI", "OI", "{:.2f}"),
                               ("FUND", "фандинг %", "{:+.4f}"), ("LS", "толпа L/S", "{:.2f}"), ("TOP", "топы L/S", "{:.2f}")):
            row = {"": f"{label} — {name}"}
            for dd in SNAP:
                col = f"p_{key}_{dd}"
                row[f"−{dd}д" if dd else "старт"] = f_.format(g[col].median()) if col in g and g[col].notna().any() else "—"
            rows.append(row)
    out += [pd.DataFrame(rows).to_markdown(index=False), ""]
    feats = ["цена 30д %", "цена 14д %", "цена 7д %", "цена 3д %", "ширина диапазона 30д %", "ширина диапазона 7д %",
             "объём 7д к 23д", "объём 3д к 30д", "свечей ×3 за 30д", "оборот в день $M", "покупки 7д %", "покупки 30д %",
             "фандинг 30д ср %", "фандинг 7д ср %", "фандинг <0 доля 30д %",
             "OI 30д %", "OI 14д %", "OI 7д %", "OI 3д %", "OI − цена 30д (п.п.)", "OI − цена 14д (п.п.)", "OI − цена 7д (п.п.)",
             "OI / оборот в день", "толпа L/S", "толпа изм. 7д", "толпа изм. 30д", "топы L/S", "топы изм. 7д", "топы − толпа"]
    out += ["## Признаки: пампы против обычных моментов", "",
            "Каждый признак разбит на 5 равных групп по всем событиям. «Доля пампов» — сколько из событий в группе оказались пампами "
            "(в среднем доля указана в заголовке). Нас интересуют группы, где доля пампов заметно выше средней **в обоих периодах**.", ""]
    base = d.groupby("период")["тип"].apply(lambda s: (s == "памп").mean() * 100)
    out.append(f"Средняя доля пампов: 2022–24 — {base.get('2022–24', np.nan):.0f}%, 2025–26 — {base.get('2025–26', np.nan):.0f}%.")
    out.append("")
    for f_ in feats:
        if f_ not in d:
            continue
        x = pd.to_numeric(d[f_], errors="coerce").replace([np.inf, -np.inf], np.nan)
        if x.notna().sum() < 200:
            continue
        try:
            b = pd.qcut(x, 5, duplicates="drop")
        except ValueError:
            continue
        b = b.map(lambda iv: f"{iv.left:.3g} … {iv.right:.3g}" if iv == iv else "нет данных")
        t = d.assign(_b=b).groupby(["_b", "период"], observed=True)["тип"].agg(
            n="size", p=lambda s: (s == "памп").mean() * 100).unstack("период")
        tt = pd.DataFrame(index=t.index)
        for p in ("2022–24", "2025–26"):
            if ("n", p) in t:
                tt[f"событий {p}"] = t[("n", p)].fillna(0).astype(int)
                tt[f"доля пампов {p}"] = t[("p", p)].map(lambda v: f"{v:.0f}%" if v == v else "—")
        tt.index.name = f_
        out += [f"### {f_}", "", tt.to_markdown(), ""]
    open(f"{DIR}/pump_before_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
