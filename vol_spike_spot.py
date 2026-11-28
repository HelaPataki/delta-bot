"""
Спот вокруг огромных всплесков объёма (всплески из vol_spike: ×10 к 30 дням на фьючерсах, с 2022).
Вопрос: подсказывает ли спот, будет ПАМП (+50% раньше −40% за 60 дней) или ДАМП?

Идея: если движение ведёт спот (реальные покупки), рост устойчивее; если всплеск в основном на фьючерсах (плечо) —
чаще сдувается. И что спот делал ДО всплеска (тихий набор на споте?).

Признаки (спот Binance, та же монета к USDT; объёмы в $):
  есть спот на Binance;
  доля спота в объёме (спот / (спот + фьючерсы)) — в свече всплеска, за 7 и за 30 дней до, и как она изменилась;
  объём спота в свече всплеска к своему среднему за 30 дней; объём спота за 7 дней до к 30 дням до (рос ли спот заранее);
  агрессивные покупки на споте (taker buy, %) — в свече всплеска и за 7 дней до;
  премия фьючерса к споту (basis, %) — в момент всплеска и в среднем за 7 дней до;
  первые сутки после: доля спота, покупки на споте, премия.
Итог и периоды — как в vol_spike. MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os
import re

import numpy as np
import pandas as pd

os.environ["START"] = "2022-01-01"
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402

SRC = "results/vol_spike/spikes.csv.gz"
DIR = "results/vol_spike_spot"
H = 3600 * 1000
D = 24 * H


def mult_of(sym):
    m = re.match(r"^(1000000|100000|10000|1000|1M)", sym[:-4])
    if not m:
        return 1.0
    return 1e6 if m.group(1) == "1M" else float(m.group(1))


def window(k, a, b):
    return k[(k.open_time >= a) & (k.open_time < b)]


def feats(fut, spot, t0, mult):
    """t0 — открытие свечи всплеска (4h). Все окна — по 1h-свечам."""
    tc = t0 + 4 * H
    r = {}
    fs, ss = window(fut, t0, tc), window(spot, t0, tc)
    f7, s7 = window(fut, t0 - 7 * D, t0), window(spot, t0 - 7 * D, t0)
    f30, s30 = window(fut, t0 - 30 * D, t0), window(spot, t0 - 30 * D, t0)
    fd, sd = window(fut, tc, tc + D), window(spot, tc, tc + D)
    share = lambda s, f: s.quote_volume.sum() / (s.quote_volume.sum() + f.quote_volume.sum()) * 100 \
        if (s.quote_volume.sum() + f.quote_volume.sum()) > 0 else np.nan
    r["спот: доля в объёме всплеска %"] = share(ss, fs)
    r["спот: доля за 7д до %"] = share(s7, f7)
    r["спот: доля за 30д до %"] = share(s30, f30)
    r["спот: доля всплеск − 30д (п.п.)"] = r["спот: доля в объёме всплеска %"] - r["спот: доля за 30д до %"]
    per4 = s30.quote_volume.sum() / (len(s30) / 4) if len(s30) else np.nan
    r["спот: объём всплеска к 30д"] = ss.quote_volume.sum() / per4 if per4 and per4 > 0 else np.nan
    r["спот: объём 7д к 30д"] = (s7.quote_volume.sum() / 7) / (s30.quote_volume.sum() / 30) if s30.quote_volume.sum() > 0 else np.nan
    tb = lambda s: s.taker_buy_quote_volume.sum() / s.quote_volume.sum() * 100 if s.quote_volume.sum() > 0 else np.nan
    r["спот: покупки в всплеске %"] = tb(ss)
    r["спот: покупки 7д до %"] = tb(s7)
    m = fs.merge(ss, on="open_time", suffixes=("_f", "_s"))
    r["премия фьюча к споту %"] = (m.close_f.iloc[-1] / (m.close_s.iloc[-1] * mult) - 1) * 100 if len(m) else np.nan
    m7 = f7.merge(s7, on="open_time", suffixes=("_f", "_s"))
    r["премия 7д до ср %"] = ((m7.close_f / (m7.close_s * mult) - 1) * 100).mean() if len(m7) else np.nan
    md = fd.merge(sd, on="open_time", suffixes=("_f", "_s"))
    r["первые сутки: доля спота %"] = share(sd, fd)
    r["первые сутки: покупки на споте %"] = tb(sd)
    r["первые сутки: премия %"] = ((md.close_f / (md.close_s * mult) - 1) * 100).mean() if len(md) else np.nan
    return r


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    sp = pd.read_csv(SRC)
    syms = sorted(sp.symbol.unique())[k_::n_]
    rows = []
    for m_, s in enumerate(syms):
        mult = mult_of(s)
        spot_sym = Hst.base_asset(s) + "USDT"
        for r in sp[sp.symbol == s].itertuples():
            t0 = int(r.t)
            d0 = (dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc) - dt.timedelta(days=31)).date()
            d1 = (dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc) + dt.timedelta(days=2)).date()
            row = {"symbol": s, "t": t0}
            try:
                spot = PL.klines_any("spot", spot_sym, d0, d1)
                has = spot is not None and len(window(spot, t0 - 7 * D, t0 + 4 * H)) > 24
                row["есть спот"] = bool(has)
                if has:
                    fut = PL.klines_any("um", s, d0, d1)
                    if fut is not None:
                        row.update(feats(fut, spot, t0, mult))
            except Exception as e:  # noqa: BLE001
                print(s, "ошибка", repr(e), flush=True)
            rows.append(row)
        if m_ % 20 == 0:
            print(f"{m_}/{len(syms)} {s}: строк {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def outcome(g):
    return pd.Series({"n": len(g), "ПАМП": (g["итог"] == "ПАМП").mean() * 100, "ДАМП": (g["итог"] == "ДАМП").mean() * 100,
                      "60д": g["60д %"].median()})


def table(f, col):
    x = f[col]
    if x.dropna().isin([True, False]).all():
        b = x.map({True: "да", False: "нет"})
    else:
        x = pd.to_numeric(x, errors="coerce").replace([np.inf, -np.inf], np.nan)
        if x.notna().sum() < 100:
            return None
        b = pd.qcut(x, 5, duplicates="drop").map(lambda iv: f"{iv.left:.3g} … {iv.right:.3g}" if iv == iv else "нет данных")
    t = f.assign(_b=b).groupby(["_b", "период"], observed=True).apply(outcome).unstack("период")
    out = pd.DataFrame(index=t.index)
    for p in ("2022–24", "2025–26"):
        if ("n", p) in t:
            out[f"всплесков {p}"] = t[("n", p)].fillna(0).astype(int)
            out[f"ПАМП / ДАМП {p}"] = [f"{a:.0f}% / {b:.0f}%" if a == a else "—" for a, b in zip(t[("ПАМП", p)], t[("ДАМП", p)])]
            out[f"60д {p}"] = t[("60д", p)].map(lambda v: f"{v:+.1f}%" if v == v else "—")
    out.index.name = col
    return out


def combine():
    s = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    sp = pd.read_csv(SRC).merge(s, on=["symbol", "t"], how="left")
    sp.to_csv(f"{DIR}/spikes_spot.csv.gz", index=False)
    f = sp[sp["полные 60д"]].copy()
    f["период"] = np.where(f["год"] <= 2024, "2022–24", "2025–26")
    out = ["# Спот вокруг огромных всплесков объёма: подсказка к пампу или дампу?", "",
           "Всплески из vol_spike (×10 к 30 дням на фьючерсах, с 2022). ПАМП — +50% раньше −40% за 60 дней, ДАМП — наоборот. "
           "Каждый признак разбит на 5 равных групп; верим только тому, что повторяется в обоих периодах.", "",
           f"Всплесков с полными 60 днями: {len(f)}, из них со спотом на Binance: {int((f['есть спот'] == True).sum())}.", ""]  # noqa: E712
    cols = ["есть спот", "спот: доля в объёме всплеска %", "спот: доля за 7д до %", "спот: доля за 30д до %",
            "спот: доля всплеск − 30д (п.п.)", "спот: объём всплеска к 30д", "спот: объём 7д к 30д",
            "спот: покупки в всплеске %", "спот: покупки 7д до %", "премия фьюча к споту %", "премия 7д до ср %",
            "первые сутки: доля спота %", "первые сутки: покупки на споте %", "первые сутки: премия %"]
    for c in cols:
        if c in f:
            t = table(f, c)
            if t is not None:
                out += [f"### {c}", "", t.to_markdown(), ""]
    # спот + подсказки первых суток из vol_spike
    lb = (f["первые сутки: OI %"] > 12) & (f["первые сутки: L/S толпа изм."] < 0)
    sb = (f["первые сутки: OI %"] < -10) & (f["первые сутки: L/S толпа изм."] > 0.08)
    out += ["## Вместе с подсказкой первых суток (OI и толпа)", ""]
    for name, m in [("лонг-подсказка: OI > +12% и толпа ↓", lb), ("шорт-подсказка: OI < −10% и толпа ↑", sb)]:
        for c in ("спот: доля в объёме всплеска %", "спот: объём 7д к 30д", "первые сутки: покупки на споте %", "премия фьюча к споту %"):
            t = table(f[m], c)
            if t is not None:
                out += [f"### {name} × {c}", "", t.to_markdown(), ""]
    open(f"{DIR}/vol_spike_spot_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
