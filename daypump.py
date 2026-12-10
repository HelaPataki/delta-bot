"""
Условный ордер на +27% от открытия дня на тихих монетах (10.12.2026, идея Анастасии).

Каждый день (сутки UTC = с 02:00 по Киеву зимой) на монету ставится стоп-ордер на покупку по цене открытия дня × 1,27.
Сработал — держим: тейк +10% от входа; стоп 5 / 10 / 15% или без стопа; не дольше 24 ч (и 48 ч). Не сработал до конца
дня — ордер снимается. Порядок внутри — по минутным свечам; стоп и тейк в одной минуте — считаем стоп; комиссия 0,1%,
проскальзывание входа: если минута открылась выше уровня — вход по открытию минуты.

Группы монет (по данным ДО дня, капа $10M–$400M, оборот дня ≥ $1M в среднем за 7 дней — чтобы ордер вообще исполнялся):
  все      — все такие монеты;
  тихие    — оборот 7 дней ≤ медианы дневного оборота за 90 дней И цена ≤ 60% от максимума 90 дней;
  мёртвые  — тихие + размах цены за 7 дней ≤ 15%.
Периоды 2022–2024 и 2025–2026 отдельно.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import delta_tf as DT
import history as Hst

OUT = "results/daypump"
SIG_START = pd.Timestamp(os.environ.get("SIG_FROM", "2022-01-01"), tz="UTC").timestamp() * 1000
SHARD, NSHARDS = int(os.environ.get("SHARD", "0")), int(os.environ.get("NSHARDS", "1"))
TRIG, TAKE, FEE = 1.27, 10.0, 0.1
STOPS = [5, 10, 15, None]
HOLDS = [24, 48]
D = 86_400_000


def sim(m, trig):
    """m — минутки дня входа и следующих 2 суток. → {(стоп, часов): %} или None (не сработал)."""
    t, o, h, l, c = (m[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    day_end = t[0] + D
    hit = np.nonzero((h >= trig) & (t < day_end))[0]
    if not len(hit):
        return None
    j = hit[0]
    e = max(trig, o[j])
    res = {}
    for st in STOPS:
        for hold in HOLDS:
            end = t[j] + hold * 3_600_000
            stop, tp = (e * (1 - st / 100) if st else -1), e * (1 + TAKE / 100)
            r = None
            for k in range(j, len(t)):
                if t[k] >= end:
                    r = (o[k] / e - 1) * 100
                    break
                if l[k] <= stop and (k > j or c[k] < e):
                    r = -st
                    break
                if h[k] >= tp and k > j:
                    r = TAKE
                    break
            if r is None:
                r = (c[-1] / e - 1) * 100
            res[(st, hold)] = r - FEE
    res["entry_min"] = int((t[j] - t[0]) / 60000)
    return res


def coin(sym, mcap_now):
    k = Hst.load_klines(sym, "1d")
    if k is None or len(k) < 100:
        return None
    t, o, h, l, c, qv = (k[x].to_numpy() for x in ("open_time", "open", "high", "low", "close", "quote_volume"))
    mcap = mcap_now * c / c[-1]
    rows = []
    for i in range(90, len(c)):
        if t[i] < SIG_START:
            continue
        p = slice(i - 90, i)
        if not (Hst.MCAP_MIN <= mcap[i - 1] <= Hst.MCAP_MAX) or qv[i - 7:i].mean() < 1e6:
            continue
        quiet = qv[i - 7:i].sum() / 7 <= np.median(qv[p]) and c[i - 1] <= 0.6 * h[p].max()
        dead = quiet and h[i - 7:i].max() / l[i - 7:i].min() - 1 <= 0.15
        trig = o[i] * TRIG
        r = {"symbol": sym, "t": int(t[i]), "год": pd.Timestamp(int(t[i]), unit="ms").year,
             "тихая": bool(quiet), "мёртвая": bool(dead), "сработал": bool(h[i] >= trig),
             "макс дня %": round((h[i] / o[i] - 1) * 100, 1)}
        if r["сработал"]:
            m = DT.mins(sym, int(t[i]), int(t[i]) + 3 * D)
            s = sim(m, trig) if m is not None and len(m) > 100 else None
            if s:
                r["минута входа"] = s.pop("entry_min")
                for (st, hold), v in s.items():
                    r[f"стоп {st or 'нет'} / {hold}ч"] = round(v, 2)
        rows.append(r)
    return pd.DataFrame(rows) if rows else None


def run_shard():
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    uni = json.load(open(f"{OUT}/universe.json"))
    mine = [s for i, s in enumerate(sorted(uni)) if i % NSHARDS == SHARD]

    def work(s):
        try:
            return coin(s, uni[s])
        except Exception as e:                       # noqa: BLE001
            print(s, e, file=sys.stderr)
            return None
    parts = [p for p in ThreadPoolExecutor(3).map(work, mine) if p is not None]
    pd.concat(parts).to_csv(f"{OUT}/parts/part{SHARD}.csv.gz", index=False)


def prep():
    os.makedirs(OUT, exist_ok=True)
    caps = Hst.coingecko_mcaps()
    uni = {s: caps[Hst.base_asset(s)] for s in Hst.list_symbols() if Hst.base_asset(s) in caps}
    json.dump(uni, open(f"{OUT}/universe.json", "w"))


def combine():
    import glob
    a = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/*.csv.gz")])
    a["период"] = np.where(a["год"] <= 2024, "2022–2024", "2025–2026")
    L = ["# Стоп-ордер +27% от открытия дня, тейк +10%", "", open(__file__).read().split('"""')[1].strip(), ""]
    rows = []
    for grp, mask in (("все", a["год"] > 0), ("тихие", a["тихая"]), ("мёртвые", a["мёртвая"])):
        for per in ("2022–2024", "2025–2026"):
            x = a[mask & (a["период"] == per)]
            tr = x[x["сработал"] & x["стоп 10 / 24ч"].notna()]
            r = {"группа": grp, "период": per, "монето-дней": len(x), "срабатываний": len(tr),
                 "раз в N дней на монету": round(len(x) / max(len(tr), 1))}
            for st in STOPS:
                col = f"стоп {st or 'нет'} / 24ч"
                r[f"стоп {st or 'нет'}: ср %"] = round(tr[col].mean(), 2) if len(tr) else None
                r[f"стоп {st or 'нет'}: в плюсе"] = f"{(tr[col] > 0).mean():.0%}" if len(tr) else None
            r["тейк +10% взят (без стопа, 24ч)"] = f"{(tr['стоп нет / 24ч'] >= TAKE - FEE - 0.01).mean():.0%}" if len(tr) else None
            rows.append(r)
    L += ["## Итог (держим до 24 ч)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    tr = a[a["сработал"] & a["стоп 10 / 48ч"].notna()]
    g = tr.groupby(["год"])[[f"стоп {s or 'нет'} / 48ч" for s in STOPS]].mean().round(2)
    L += ["## Все монеты по годам, держим до 48 ч (средний % на сделку)", "", g.to_markdown(), ""]
    open(f"{OUT}/daypump_summary.md", "w").write("\n".join(L) + "\n")
    a[a["сработал"]].to_csv(f"{OUT}/daypump_trades.csv.gz", index=False)
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), run_shard)()
