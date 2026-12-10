"""
«Поджатие» перед пампом (10.12.2026, идея Анастасии): минимумы растут, сверху ровное сопротивление, в которое цена
упирается раз за разом, размах сжимается. Тянет ли это именно ВВЕРХ — или просто к сильному движению, как сужение диапазона?

Окно: 4h-свечи — 7 дней (42 свечи), 1h — 3 дня (72 свечи). Поджатие на закрытии свечи, если ВСЁ сразу:
  1) ровный верх: R = максимум хаёв окна; хаи касались полосы [R − 2%, R] хотя бы 3 раза (касания разделены ≥ 3 свечами);
  2) растущие низы: окно делим на 4 части — минимум каждой части выше минимума предыдущей;
  3) сжатие: размах последней четверти ≤ 60% размаха первой;
  4) цена прижата: закрытие в пределах 3% под R и не выше R; размах всего окна ≤ 30%.
Сигнал — первая свеча, когда условие стало верным (у монеты не чаще раза в 24 ч).

Что дальше (72 ч от закрытия сигнала): первым ли цена прошла +10% или −10% (кто раньше); дошла ли до +30% / −20%.
Контроль — все подходящие свечи тех же монет. «Перекос» = (шанс +10% раньше −10%) / (то же у контроля).
Сделка: стоп-ордер на покупку чуть выше R (+0,2%), ждём пробоя до 72 ч; стоп под минимумом последней четверти
(не дальше −12%); тейк 2× риска или +20%; держим до 72 ч от входа. Стоп и тейк в одной свече — считаем стоп. Комиссия 0,1%.
Капа $10M–$400M (оценка), оборот свечи ≥ $50K. Периоды: 2022–2024 и 2025–2026 отдельно — чтобы не подогнать.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst

INTERVAL = os.environ.get("INTERVAL", "4h")
IH = {"4h": 4, "1h": 1}[INTERVAL]
OUT = f"results/squeeze_{INTERVAL}"
SIG_START = pd.Timestamp(os.environ.get("SIG_FROM", "2022-01-01"), tz="UTC").timestamp() * 1000
SHARD, NSHARDS = int(os.environ.get("SHARD", "0")), int(os.environ.get("NSHARDS", "1"))
W = {"4h": 42, "1h": 72}[INTERVAL]
FWD = 72 // IH
BAND, TOUCH_GAP, TOUCHES = 0.02, 3, 3
NEAR, MAX_RANGE, SQUEEZE = 0.03, 0.30, 0.6
FEE = 0.1


def outcomes(h, l, c, i, ref):
    """(+10 раньше −10 / −10 раньше / ни то ни другое, дошло +30, дошло −20) за FWD свечей после i."""
    first = 0
    up30 = dn20 = False
    for j in range(i + 1, min(i + 1 + FWD, len(c))):
        u, d = h[j] >= ref * 1.10, l[j] <= ref * 0.90
        if not first:
            first = -1 if d else (1 if u else 0)            # обе в одной свече — считаем вниз
        up30 |= h[j] >= ref * 1.30
        dn20 |= l[j] <= ref * 0.80
    return first, up30, dn20


def trade(h, l, c, i, R, lo_last):
    """Стоп-ордер выше R; % после комиссии или None (пробоя не было)."""
    trig = R * 1.002
    for j in range(i + 1, min(i + 1 + FWD, len(c))):
        if h[j] >= trig:
            e = max(trig, l[j])                          # открылись выше — вход по низу свечи (оценка)
            stop = max(lo_last, e * 0.88)
            if stop >= e:
                return None
            tp = min(e + 2 * (e - stop), e * 1.20)
            end = min(j + 1 + FWD, len(c))
            for k in range(j, end):
                if l[k] <= stop:                         # в свече входа тоже считаем стоп (осторожно)
                    return (stop / e - 1) * 100 - FEE
                if k > j and h[k] >= tp:
                    return (tp / e - 1) * 100 - FEE
            return (c[end - 1] / e - 1) * 100 - FEE
    return None


def coin(sym, mcap_now):
    k = Hst.load_klines(sym, INTERVAL)
    if k is None or len(k) < W + FWD + 10:
        return None
    h, l, c = (k[x].to_numpy() for x in ("high", "low", "close"))
    t, qv = k.open_time.to_numpy(), k.quote_volume.to_numpy()
    mcap = mcap_now * c / c[-1]
    elig = (t >= SIG_START) & (qv >= Hst.MIN_TURNOVER) & (mcap >= Hst.MCAP_MIN) & (mcap <= Hst.MCAP_MAX)
    rows, last_sig, prev_on = [], -10**9, False
    q = W // 4
    rng = np.random.default_rng(abs(hash(sym)) % 2**32)
    for i in range(W, len(c) - 1):
        if not elig[i]:
            prev_on = False
            continue
        hw, lw = h[i - W + 1:i + 1], l[i - W + 1:i + 1]
        R, L = hw.max(), lw.min()
        on = False
        if R / L - 1 <= MAX_RANGE and R * (1 - NEAR) <= c[i] <= R:
            near = np.nonzero(hw >= R * (1 - BAND))[0]
            touches, last = 0, -99
            for x in near:
                if x - last >= TOUCH_GAP:
                    touches += 1
                last = x
            if touches >= TOUCHES:
                segs = [lw[s * q:(s + 1) * q].min() for s in range(4)]
                r_first = hw[:q].max() - lw[:q].min()
                r_last = hw[3 * q:].max() - lw[3 * q:].min()
                on = all(segs[s + 1] > segs[s] for s in range(3)) and r_last <= SQUEEZE * r_first
        is_sig = on and not prev_on and i - last_sig >= 24 // IH
        prev_on = on
        ctrl = rng.random() < 0.05          # контроль — 5% случайных подходящих свечей
        if not (is_sig or ctrl):
            continue
        first, up30, dn20 = outcomes(h, l, c, i, c[i])
        r = {"symbol": sym, "t": int(t[i]), "год": pd.Timestamp(int(t[i]), unit="ms").year, "сигнал": bool(is_sig),
             "первым": first, "+30%": up30, "−20%": dn20}
        if is_sig:
            r["сделка %"] = trade(h, l, c, i, R, lw[3 * q:].min())
            r["касаний"] = touches
        rows.append(r)
        if is_sig:
            last_sig = i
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
    parts = []
    with ThreadPoolExecutor(3) as ex:
        for i, p in enumerate(ex.map(work, mine), 1):
            if p is not None:
                parts.append(p)
            if i % 20 == 0:
                print(f"{i}/{len(mine)}", flush=True)
    pd.concat(parts).to_csv(f"{OUT}/parts/part{SHARD}.csv.gz", index=False)


def prep():
    os.makedirs(OUT, exist_ok=True)
    caps = Hst.coingecko_mcaps()
    uni = {s: caps[Hst.base_asset(s)] for s in Hst.list_symbols() if Hst.base_asset(s) in caps}
    json.dump(uni, open(f"{OUT}/universe.json", "w"))
    print("монет:", len(uni))


def stats(x):
    n = len(x)
    if not n:
        return {}
    up, dn = (x["первым"] == 1).mean(), (x["первым"] == -1).mean()
    return {"n": n, "+10 раньше −10": up, "−10 раньше +10": dn, "+30% за 72ч": x["+30%"].mean(), "−20% за 72ч": x["−20%"].mean()}


def combine():
    import glob
    a = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/*.csv.gz")])
    a["период"] = np.where(a["год"] <= 2024, "2022–2024", "2025–2026")
    L = [f"# Поджатие перед пампом — {INTERVAL}-свечи", "", open(__file__).read().split('"""')[1].strip(), ""]
    rows = []
    for per in ("2022–2024", "2025–2026"):
        s, b = stats(a[(a["период"] == per) & a["сигнал"]]), stats(a[(a["период"] == per) & ~a["сигнал"]])
        if not s or not b:
            continue
        for k in ("+10 раньше −10", "−10 раньше +10", "+30% за 72ч", "−20% за 72ч"):
            rows.append({"период": per, "что": k, "поджатие": f"{s[k]:.1%}", "контроль": f"{b[k]:.1%}",
                         "во сколько раз": round(s[k] / b[k], 2) if b[k] else None})
        rows.append({"период": per, "что": "случаев", "поджатие": s["n"], "контроль": b["n"], "во сколько раз": None})
    L += ["## Что было за 72 ч после поджатия против обычных свечей", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    tr = a[a["сигнал"] & a["сделка %"].notna()]
    g = tr.groupby("год")["сделка %"].agg(["size", "mean", "median", lambda x: (x > 0).mean()])
    g.columns = ["сделок", "средний %", "медиана %", "в плюсе"]
    L += ["## Сделка на пробое верха (стоп под последним низом, тейк 2× риска / +20%)", "",
          f"Пробой случился в {len(tr) / max(a['сигнал'].sum(), 1):.0%} сигналов.", "",
          g.round(2).to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/squeeze_summary.md", "w").write("\n".join(L) + "\n")
    a[a["сигнал"]].to_csv(f"{OUT}/squeeze_signals.csv.gz", index=False)
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), run_shard)()
