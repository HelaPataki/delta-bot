"""
Шорт «фандинг + OI»: проверять раз в 4 ч (как сейчас) против каждого часа и каждых 15 мин. 08.12.2026.

СИГНАЛ — как у живого бота: средний фандинг за 24 ч ≤ −0,2% (в пересчёте на 8 ч, по выплаченным ставкам),
  открытый интерес за 24 ч ≥ +60% (metrics Binance, 5 мин), цена за 24 ч упала не больше чем на 2%,
  капитализация $10–400M, оборот за 24 ч ≥ $50k; только ПЕРВЫЙ сигнал подряд (на прошлой проверке условия не было).
  Проверки: на закрытии 4h-свечи (00, 04, … UTC), каждый час, каждые 15 мин.
ВХОД — по рынку через 2 мин после проверки (сервер). ВЫХОД — стоп +4,3%, тейк −7,74%, 24 ч; по минутным свечам,
  стоп и тейк в одной минуте — стоп. Комиссия 0,1%, фандинг за время сделки учтён (шорт платит при минусовом).
  По монете одна сделка за раз. Период 2025-01 — 2026-11, архив Binance. MODE=prep → shard → combine.
"""

import datetime as dt
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import delta_tf as DT
import history as Hst
import pump_life as PL
import vp_break as VB

OUT = "results/short_tf"
DT.OUT = OUT
MIN, H = 60_000, 3_600_000
TFS = {"4 ч": 4 * H, "1 ч": H, "15 мин": 15 * MIN}
FUND, OIX, PX = -0.2, 60.0, -2.0
STOP, TAKE, HOLD, DELAY, FEE = 4.3, 7.74, 24 * H, 2 * MIN, 0.1


def funding(sym):
    fr = []
    for m in Hst.months(dt.date(2024, 12, 1), DT.D1):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]
            fr.append(f)
    if not fr:
        return None
    F = pd.concat(fr).drop_duplicates("t").sort_values("t")
    F["rate8"] = F.rate * 8 / F.hours.where(F.hours > 0, 8)
    return F


def coin(sym, cap):
    k = VB.monthly(sym, "15m", Hst.months(dt.date(2024, 12, 1), DT.D1))
    F = funding(sym)
    if k is None or F is None or len(k) < 500:
        return []
    T = k.open_time.to_numpy().astype("int64") + 15 * MIN               # моменты проверок (закрытие 15m)
    c, qv = k.close.to_numpy(), k.quote_volume.to_numpy()
    c_now = c[-1]
    ft, f8, fr = F.t.to_numpy(), F.rate8.to_numpy(), F.rate.to_numpy()
    cs = np.concatenate([[0], np.cumsum(f8)])
    i1, i0 = np.searchsorted(ft, T, side="right"), np.searchsorted(ft, T - 24 * H, side="right")
    cnt = i1 - i0
    fund24 = np.where(cnt > 0, (cs[i1] - cs[i0]) / np.maximum(cnt, 1), np.nan) * 100
    j24 = np.searchsorted(T, T - 24 * H)
    ok24 = (j24 < len(T)) & (T[np.clip(j24, 0, len(T) - 1)] == T - 24 * H)
    px24 = np.where(ok24, (c / c[np.clip(j24, 0, len(T) - 1)] - 1) * 100, np.nan)
    turn24 = pd.Series(qv).rolling(96).sum().to_numpy()
    mcap = cap * c / c_now
    pre = (fund24 <= FUND) & (px24 >= PX) & (turn24 >= 50_000) & (mcap >= 10e6) & (mcap <= 400e6) & \
          (T >= pd.Timestamp(DT.D0).value // 10**6)
    if not pre.any():
        return []
    days = set()
    for t in T[pre]:
        d = dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date()
        days |= {d, d - dt.timedelta(days=1), d - dt.timedelta(days=2)}
    met = PL.metrics(sym, days)
    if met is None or met.empty:
        return []
    ot, ov = met.t.to_numpy(), met.oi.to_numpy()

    def asof(q):
        idx = np.searchsorted(ot, q, side="right") - 1
        val = np.where(idx >= 0, ov[np.clip(idx, 0, None)], np.nan)
        age = q - np.where(idx >= 0, ot[np.clip(idx, 0, None)], -1e18)
        return np.where(age <= 30 * MIN, val, np.nan)

    oi_chg = np.full(len(T), np.nan)
    oi_chg[pre] = (asof(T[pre]) / asof(T[pre] - 24 * H) - 1) * 100
    cond = pre & (oi_chg >= OIX)
    rows = []
    for name, tf in TFS.items():
        on = (T % tf == 0)
        idx = np.nonzero(on)[0]
        prev_ok = False
        busy_until = 0
        for i in idx:
            now_ok = bool(cond[i])
            first = now_ok and not prev_ok
            prev_ok = now_ok
            if not first or T[i] < busy_until:
                continue
            res = trade(sym, int(T[i]), ft, fr)
            if res is None:
                continue
            busy_until = res["выход"]
            rows.append({"tf": name, "symbol": sym, "T": int(T[i]), "год": pd.Timestamp(int(T[i]), unit="ms").year,
                         "фандинг24": round(fund24[i], 3), "OI24 %": round(oi_chg[i], 0), "цена24 %": round(px24[i], 1),
                         "капа $M": round(mcap[i] / 1e6), **res})
    return rows


def trade(sym, T, ft, fr):
    m = DT.mins(sym, T + DELAY, T + DELAY + HOLD + MIN)
    if m is None or len(m) < 10:
        return None
    t, o, h, l, cl = (m[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    e = o[0]
    sl, tp = e * (1 + STOP / 100), e * (1 - TAKE / 100)
    hs, ht = np.nonzero(h >= sl)[0], np.nonzero(l <= tp)[0]
    a_, b_ = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if a_ <= b_ and a_ < 10**9:
        r, k = -STOP, a_
    elif b_ < 10**9:
        r, k = TAKE, b_
    else:
        r, k = (1 - cl[-1] / e) * 100, len(cl) - 1
    t_in, t_out = int(t[0]), int(t[k] + MIN)
    fund = fr[(ft > t_in) & (ft <= t_out)].sum() * 100            # шорт получает плюсовой, платит минусовой
    return {"вход": t_in, "выход": t_out, "итог %": r + fund - FEE, "фандинг %": fund}


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    uni = json.load(open(f"{OUT}/universe.json"))
    mine = sorted(uni)[k_::n_]
    R = []

    def work(s):
        try:
            return coin(s, uni[s])
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, mine)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(mine)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    out = ["# Шорт «фандинг + OI»: как часто проверять", "", __doc__.strip(), ""]
    rows = []
    for tf, g in A.groupby("tf", sort=False):
        r = {"проверка": tf, "сделок": len(g), "в месяц": round(len(g) / 23, 1), "средний %": round(g["итог %"].mean(), 2),
             "в плюсе": f"{(g['итог %'] > 0).mean() * 100:.0f}%", "сумма %": round(g["итог %"].sum())}
        for y in (2025, 2026):
            v = g[g["год"] == y]["итог %"]
            r[f"{y}: сделок / средний"] = f"{len(v)} / {v.mean():+.2f}" if len(v) else "—"
        rows.append(r)
    out += ["## Итог", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # насколько раньше часовая проверка ловит те же монеты
    a4 = A[A.tf == "4 ч"][["symbol", "T"]]
    a1 = A[A.tf == "1 ч"][["symbol", "T"]]
    m = pd.merge_asof(a4.sort_values("T"), a1.sort_values("T").rename(columns={"T": "T1"}), left_on="T", right_on="T1",
                      by="symbol", direction="backward", tolerance=4 * H)
    if len(m):
        lead = (m["T"] - m["T1"]).dropna() / 60000
        out += [f"Часовая проверка ловит тот же сигнал раньше 4-часовой в среднем на {lead.mean():.0f} мин "
                f"(совпало {len(lead)} из {len(m)}).", ""]
    A.to_csv(f"{OUT}/short_tf_all.csv.gz", index=False)
    with open(f"{OUT}/short_tf_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": DT.prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
