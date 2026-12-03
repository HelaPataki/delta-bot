"""
Парный трейдинг, шаг 2: режем «хвост» сломанных пар (после первой проверки pairs.py, 03.12.2026).

Пары выбираются так же, как в pairs.py (каждый месяц 2024-01…2026-11 по прошлым 90 дням, без заглядывания вперёд).
Сделка как у лучшего варианта первой проверки: вход |z| ≥ Zвход, выход при возврате к среднему (z = 0),
среднее и ст.откл. — с 90 дней выбора («фикс»), держим до 30 дней.
НОВОЕ:
  1) СТОП В ДЕНЬГАХ: закрываем пару, если по закрытию 4h-свечи она потеряла S% объёма (10 / 15 / 20 / 30 / без стопа).
  2) ЗАЩИТА ОТ СЛОМАННЫХ ПАР (только данные до входа):
     «без всплесков» — у обеих монет оборот последних 24 ч ≤ 3× среднего за 30 дней и |цена за 7 дней| ≤ 30%;
     «оборот ≥ $20M» — у обеих монет средний оборот за 30 дней ≥ $20M в сутки;
     «оба» — оба условия.
  3) ФАНДИНГ обеих ног учтён (шорт-нога получает/платит фандинг, лонг-нога — наоборот), по весам ног.
  Корреляция остатков при выборе пар: ≥ 0,4 или ≥ 0,6. Zвход: 2,0 или 2,5.
Результат — % от объёма обеих ног (при x2 на маржу — вдвое больше). Комиссия 0,1% за круг.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import itertools
import json
import os
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

import numpy as np
import pandas as pd

import history as Hst
import pairs as P
import short_struct as SS
import tradfi

OUT = "results/pairs2"
DAY, H4, H = P.DAY, P.H4, 3600 * 1000
SS.D0 = dt.date(2023, 12, 1)
STOPS = (10, 15, 20, 30, 999)
FILTERS = ("нет", "без всплесков", "оборот ≥ $20M", "оба")
ZINS = (2.0, 2.5)
CORRS = (0.4, 0.6)
_G = {}


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(P.STABLE)][k_::n_]
    out, fund = [], []

    def one(s):
        k = P.k4h(s)
        ft, fr = SS.funding_raw(s) if k is not None else (np.array([]), np.array([]))
        return k, pd.DataFrame({"symbol": s, "t": ft, "rate": fr})

    with ThreadPoolExecutor(4) as ex:
        for n, (k, f) in enumerate(ex.map(one, syms)):
            if k is not None:
                out.append(k)
                fund.append(f)
            if n % 20 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.concat(out).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)
    pd.concat(fund).to_csv(f"{OUT}/parts/f{k_}.csv.gz", index=False)


def _init(px_path, qv_path, fund_path):
    _G["px"] = pd.read_pickle(px_path)
    _G["qv"] = pd.read_pickle(qv_path)
    F = pd.read_pickle(fund_path)
    _G["fund"] = {s: SS.Fund(g.t.to_numpy(), g.rate.to_numpy()) for s, g in F.groupby("symbol")}


def sim(job):
    px, qv, fund = _G["px"], _G["qv"], _G["fund"]
    a, b, h, m0, m1 = job["A"], job["B"], job["h"], job["m0"], job["m1"]
    sub = px[[a, b]].loc[m0 - 31 * DAY: m1 + 31 * DAY].dropna()
    if len(sub) < 250:
        return []
    vq = qv[[a, b]].reindex(sub.index).fillna(0.0)
    t = sub.index.to_numpy()
    pa, pb = sub[a].to_numpy(), sub[b].to_numpy()
    va, vb = vq[a].to_numpy(), vq[b].to_numpy()
    sp = np.log(pa) - h * np.log(pb)
    z = (sp - job["ср"]) / job["откл"]
    wa, wb = 1 / (1 + h), h / (1 + h)
    start, stop_open = int(np.searchsorted(t, m0)), int(np.searchsorted(t, m1))
    fa, fb = fund.get(a), fund.get(b)
    out = []
    for zin, stop in itertools.product(ZINS, STOPS):
        ent = np.where(np.isfinite(z) & (np.abs(z) >= zin))[0]
        ent = ent[(ent >= max(start, 180)) & (ent < stop_open)]
        free = -1
        for i in ent:
            if i <= free:
                continue
            zi = z[i]
            side = -1 if zi > 0 else 1                     # +1: лонг A, шорт B
            # признаки на входе (только прошлое)
            v24a, v24b = va[i - 5:i + 1].sum(), vb[i - 5:i + 1].sum()
            v30a, v30b = va[i - 180:i].sum() / 30, vb[i - 180:i].sum() / 30
            r7a, r7b = pa[i] / pa[i - 42] - 1, pb[i] / pb[i - 42] - 1
            spike = not (v24a <= 3 * v30a and v24b <= 3 * v30b and abs(r7a) <= 0.3 and abs(r7b) <= 0.3)
            low_turn = min(v30a, v30b) < 20e6
            lim = min(len(t) - 1, i + 30 * 6)
            pp = (side * wa * (pa[i + 1:lim + 1] / pa[i] - 1) - side * wb * (pb[i + 1:lim + 1] / pb[i] - 1)) * 100
            zz = z[i + 1:lim + 1]
            st_m = pp <= -stop
            ex_m = np.isfinite(zz) & ((zz <= 0) if zi > 0 else (zz >= 0))
            js = int(np.argmax(st_m)) if st_m.any() else 10**9
            je = int(np.argmax(ex_m)) if ex_m.any() else 10**9
            if js == je == 10**9:
                how, k = "время", lim
            elif js <= je:
                how, k = "стоп", i + 1 + js
            else:
                how, k = "выход", i + 1 + je
            pnl = (side * wa * (pa[k] / pa[i] - 1) - side * wb * (pb[k] / pb[i] - 1)) * 100 - P.FEE
            # фандинг: шорт-нога получает short_gain, лонг-нога платит его же
            ga = fa.short_gain(t[i], t[k]) if fa else 0.0
            gb = fb.short_gain(t[i], t[k]) if fb else 0.0
            fpnl = (-side) * wa * ga + side * wb * gb
            out.append({"Zвход": zin, "стоп": stop, "A": a, "B": b, "t": int(t[i]), "часов": int(k - i) * 4,
                        "без фандинга %": pnl, "фандинг %": fpnl, "итог %": pnl + fpnl, "как": how,
                        "всплеск": spike, "мелкий оборот": low_turn, "корр": job["корр"]})
            free = k
    return out


def streak(v):
    m = c = 0
    for p in v:
        c = c + 1 if p < 0 else 0
        m = max(m, c)
    return m


def flt(T, name):
    if name == "без всплесков":
        return T[~T["всплеск"]]
    if name == "оборот ≥ $20M":
        return T[~T["мелкий оборот"]]
    if name == "оба":
        return T[~T["всплеск"] & ~T["мелкий оборот"]]
    return T


def combine():
    Pk = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    F = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/f*.csv.gz"))
    px = Pk.pivot_table(index="t", columns="symbol", values="c")
    qv = Pk.pivot_table(index="t", columns="symbol", values="qv")
    day = (px.index // DAY) * DAY
    C, Q = px.groupby(day).last(), qv.groupby(day).sum()
    px.to_pickle("/tmp/px.pkl")
    qv.to_pickle("/tmp/qv.pkl")
    F.to_pickle("/tmp/f.pkl")
    try:
        sect = json.load(open("results/pairs/sectors.json"))
    except Exception:  # noqa: BLE001
        sect = {}
    months = pd.date_range("2024-01-01", "2026-12-01", freq="MS")
    jobs = []
    for m0, m1 in zip(months[:-1], months[1:]):
        for p in P.form_pairs(C, Q, m0.value // 10**6, sect):
            p.update({"m0": m0.value // 10**6, "m1": m1.value // 10**6})
            jobs.append(p)
        print(f"{m0:%Y-%m}", flush=True)
    with Pool(4, initializer=_init, initargs=("/tmp/px.pkl", "/tmp/qv.pkl", "/tmp/f.pkl")) as pool:
        T = pd.DataFrame([x for r in pool.imap_unordered(sim, jobs, chunksize=4) for x in r])
    T["год"] = pd.to_datetime(T["t"], unit="ms").dt.year
    os.makedirs(OUT, exist_ok=True)

    rows = []
    for corr, zin, stop, fl in itertools.product(CORRS, ZINS, STOPS, FILTERS):
        g = flt(T[(T["корр"] >= corr) & (T["Zвход"] == zin) & (T["стоп"] == stop)], fl)
        if len(g) < 30:
            continue
        v = g["итог %"]
        r = {"корр ≥": corr, "Zвход": zin, "стоп %": "нет" if stop == 999 else stop, "фильтр": fl, "сделок": len(g),
             "средний %": round(v.mean(), 2), "медиана %": round(v.median(), 2), "в плюсе %": round((v > 0).mean() * 100),
             "худшая %": round(v.min(), 1), "≤ −30%": int((v <= -30).sum()), "фандинг ср %": round(g["фандинг %"].mean(), 2),
             "держим дн": round(g["часов"].mean() / 24, 1)}
        for y in (2024, 2025, 2026):
            r[str(y)] = round(g[g["год"] == y]["итог %"].mean(), 2)
        r["худший год"] = min(r["2024"], r["2025"], r["2026"])
        r["серия минусов"] = streak(g.sort_values("t")["итог %"])
        rows.append(r)
    V = pd.DataFrame(rows).sort_values("худший год", ascending=False)
    V.to_csv(f"{OUT}/pairs2_variants.csv", index=False)
    best = V.iloc[0]
    out = ["# Парный трейдинг, шаг 2: стоп в деньгах, защита от сломанных пар, фандинг", "", __doc__.strip(), "",
           f"Сделок по всем вариантам: {len(T)}.", "",
           "## Лучшие варианты (по худшему году)", "", V.head(30).to_markdown(index=False), "",
           "## Для сравнения: как в первой проверке (корр ≥ 0,4, Zвход 2,5, без стопа, без фильтра) и тот же с фильтрами", "",
           V[(V["корр ≥"] == 0.4) & (V["Zвход"] == 2.5) & (V["стоп %"] == "нет")].to_markdown(index=False), "",
           "## Влияние стопа (корр ≥ 0,6, Zвход 2,5, фильтр «оба»)", "",
           V[(V["корр ≥"] == 0.6) & (V["Zвход"] == 2.5) & (V["фильтр"] == "оба")].sort_values("стоп %", key=lambda s: s.astype(str)).to_markdown(index=False), ""]
    g = flt(T[(T["корр"] >= best["корр ≥"]) & (T["Zвход"] == best["Zвход"]) &
              (T["стоп"] == (999 if best["стоп %"] == "нет" else best["стоп %"]))], best["фильтр"]).sort_values("t")
    g.to_csv(f"{OUT}/pairs2_trades_best.csv.gz", index=False)
    g["м"] = pd.to_datetime(g["t"], unit="ms").dt.to_period("M")
    mon = g.groupby("м")["итог %"].agg(сделок="size", сумма="sum", средний="mean", в_плюсе=lambda v: (v > 0).mean() * 100)
    out += [f"## Лучший вариант по месяцам (корр ≥ {best['корр ≥']}, Zвход {best['Zвход']}, стоп {best['стоп %']}, "
            f"фильтр «{best['фильтр']}»)", "", mon.round(2).to_markdown(), "",
            "Худшие сделки лучшего варианта:", "",
            g.nsmallest(10, "итог %")[["A", "B", "t", "итог %", "как", "часов"]].assign(
                t=lambda d: pd.to_datetime(d["t"], unit="ms").dt.date).round(1).to_markdown(index=False), ""]
    with open(f"{OUT}/pairs2_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
