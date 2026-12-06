"""
L3: какой порог короткого списка ловит сигналы сразу (через 3–5 мин), а не через полную проверку (~30 мин).
Живой бот: после каждой полной проверки берёт в короткий список монеты, у которых на последней закрытой свече
сверху ≥ SHORT_UP % капы и L/S все < SHORT_LS (сейчас 1,5% и 1,0, не больше 15 монет, по убыванию «сверху»).
Следующую свечу эти монеты проверяются быстро, остальные — только полной проверкой.

Здесь по архиву (как l3_hourly, 2025–2026): для каждого свежего сигнала L3 смотрим значения на предыдущей часовой
свече — попал бы он в короткий список при разных порогах; и сколько монет в списке было бы каждый час
(лимит 15 — если монет больше, часть сигналов всё равно уйдёт в полную проверку). Плюс итог сделки 20/10, 7 дней.
Живого бота не трогает.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("START", "2024-12-01")
os.environ.setdefault("OBS_H", "1")

import numpy as np
import pandas as pd

import history as Hst
import liq_cap as LC
import liq_trade as LT

OUT = os.environ.get("OUT_DIR", "results/l3_shortlist")
SHARD, NSHARDS = int(os.environ.get("SHARD", "0")), int(os.environ.get("NSHARDS", "1"))
H = 3600
UPS = (1.0, 1.5, 2.0, 2.5)
LSS = (0.9, 1.0, 1.1)
CAPS = (15, 25)


def coin(sym, cap):
    if sym in LC.STOCKS:
        return [], {}
    o = LC.coin(sym, cap)
    if o is None or not len(o):
        return [], {}
    if "снимок" in o:
        o = o[o["снимок"].isna()]
    o = o.sort_values("t").drop_duplicates("t").reset_index(drop=True)
    t = o.t.to_numpy().astype(np.int64)
    up, dn, ls = (o[x].to_numpy(float) for x in ("14д вверх10 %капы", "14д вниз10 %капы", "L/S все"))
    pos = {int(x): j for j, x in enumerate(t)}
    # почасовые кандидаты в список: (час, up) для каждой пары порогов
    hours = {}
    for j in range(len(t)):
        if not (np.isfinite(up[j]) and np.isfinite(ls[j])):
            continue
        for u in UPS:
            for s in LSS:
                if up[j] >= u and ls[j] < s:
                    hours.setdefault((u, s), []).append((int(t[j]), float(up[j])))
    # сигналы
    cond = (up >= 3) & (up > dn) & (ls < 0.8)
    k = LT.cached_load(sym, "1h")
    kt = k.open_time.to_numpy()
    kh, kl, kc = k.high.to_numpy(), k.low.to_numpy(), k.close.to_numpy()
    kidx = {int(x): j for j, x in enumerate(kt)}
    rows, prev = [], -10 ** 18
    for j in np.nonzero(np.nan_to_num(cond, nan=0).astype(bool))[0]:
        tt = int(t[j])
        fresh = tt - prev > 24 * H
        prev = tt
        if not fresh:
            continue
        p = pos.get(tt - H)
        row = {"монета": sym, "t": tt, "сверху": up[j], "L/S": ls[j],
               "сверху пред": up[p] if p is not None else np.nan, "L/S пред": ls[p] if p is not None else np.nan}
        i = kidx.get(tt * 1000 - H * 1000)
        if i is not None and i + LT.HOR < len(k):
            pnl, res, hrs = LT.simulate(+1, kc[i], kh[i + 1:i + 1 + LT.HOR], kl[i + 1:i + 1 + LT.HOR],
                                        kc[i + 1:i + 1 + LT.HOR], 20, 10, None, None)
            row["pnl %"], row["итог"] = pnl - LT.FEE, res
        rows.append(row)
    return rows, hours


def run_shard():
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    uni = json.load(open(f"{OUT}/universe.json"))
    mine = [s for i, s in enumerate(sorted(uni)) if i % NSHARDS == SHARD]

    def work(s):
        try:
            return s, coin(s, uni[s])
        except Exception as e:  # noqa: BLE001
            print(f"{s}: {e!r}", file=sys.stderr)
            return s, ([], {})
        finally:
            for key in [x for x in LT._cache if x[0] == s]:
                LT._cache.pop(key, None)

    rows, hrs = [], []
    with ThreadPoolExecutor(2) as ex:
        for s, (r, h) in ex.map(work, mine):
            rows += r
            for (u, l), lst in h.items():
                hrs += [(s, u, l, tt, v) for tt, v in lst]
    pd.DataFrame(rows).to_csv(f"{OUT}/parts/sig{SHARD}.csv.gz", index=False)
    pd.DataFrame(hrs, columns=["монета", "up_thr", "ls_thr", "t", "up"]).to_csv(f"{OUT}/parts/hrs{SHARD}.csv.gz", index=False)
    print(f"часть {SHARD}: монет {len(mine)}, сигналов {len(rows)}, строк-часов {len(hrs)}")


def combine():
    P = f"{OUT}/parts"
    sig = pd.concat([pd.read_csv(f"{P}/{f}") for f in sorted(os.listdir(P)) if f.startswith("sig")], ignore_index=True)
    hrs = pd.concat([pd.read_csv(f"{P}/{f}") for f in sorted(os.listdir(P)) if f.startswith("hrs")], ignore_index=True)
    sig = sig[sig.t >= pd.Timestamp("2025-01-01", tz="UTC").timestamp()].reset_index(drop=True)
    hrs = hrs[hrs.t >= pd.Timestamp("2025-01-01", tz="UTC").timestamp() - H]
    n = len(sig)
    out = ["# L3: порог короткого списка (быстрая проверка через 3–5 мин вместо ~30 мин)", "",
           "Архив Binance, сигналы L3 с 01.01.2025, свежие (24 ч без условия), часовая проверка. "
           "«В списке» = на предыдущей часовой свече монета проходила порог (и попала в топ по «сверху», если монет больше лимита).",
           f"Сейчас в боте: сверху ≥ 1,5% и L/S < 1,0, до 15 монет. Сигналов всего: **{n}**.", ""]
    tab = []
    for u in UPS:
        for l in LSS:
            h = hrs[(hrs.up_thr == u) & (hrs.ls_thr == l)]
            cnt = h.groupby("t").size()
            all_h = pd.Series(0, index=np.arange(int(hrs.t.min()), int(hrs.t.max()) + H, H))
            cnt = cnt.reindex(all_h.index, fill_value=0)
            row = {"сверху ≥": u, "L/S <": l,
                   "монет в списке, медиана": int(cnt.median()), "90% часов не больше": int(cnt.quantile(0.9)),
                   "макс": int(cnt.max())}
            rank = h.sort_values(["t", "up"], ascending=[True, False]).groupby("t").cumcount() + 1
            h = h.assign(rank=rank.values)
            for cap in CAPS:
                ok = set(zip(h[h["rank"] <= cap].монета, h[h["rank"] <= cap].t + H))
                hit = np.array([(m, int(t)) in ok for m, t in zip(sig.монета, sig.t)])
                row[f"сигналов быстро (лимит {cap})"] = f"{hit.mean() * 100:.0f}%"
                if cap == 15:
                    row["ср. pnl быстрых / остальных"] = (f"{sig['pnl %'][hit].mean():+.2f} / {sig['pnl %'][~hit].mean():+.2f}"
                                                         if hit.any() and (~hit).any() else "—")
            tab.append(row)
    out.append(pd.DataFrame(tab).to_markdown(index=False))
    out += ["", "## Где были сигналы на предыдущей свече",
            "Сколько сигналов имели на прошлой свече «сверху» в диапазоне (при любом L/S) и сколько из них с L/S < 1,0.", ""]
    bins = [-1, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 99]
    lab = ["<0,5", "0,5–1", "1–1,5", "1,5–2", "2–2,5", "2,5–3", "≥3"]
    sig["диапазон"] = pd.cut(sig["сверху пред"], bins, labels=lab)
    g = sig.groupby("диапазон", observed=False).agg(сигналов=("t", "size"),
                                                    **{"из них L/S<1,0": ("L/S пред", lambda x: int((x < 1.0).sum()))},
                                                    **{"ср. pnl %": ("pnl %", "mean")}).round(2)
    g["доля"] = (g["сигналов"] / n * 100).round(0).astype(int).astype(str) + "%"
    out.append(g.reset_index().to_markdown(index=False))
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/l3_shortlist_summary.md", "w").write("\n".join(out) + "\n")
    sig.to_csv(f"{OUT}/signals.csv.gz", index=False)
    print("\n".join(out))


if __name__ == "__main__":
    mode = os.environ.get("MODE", "")
    if mode == "prep":
        os.makedirs(OUT, exist_ok=True)
        LC.OUT = OUT
        LC.prep()
    elif mode == "combine":
        combine()
    else:
        run_shard()
