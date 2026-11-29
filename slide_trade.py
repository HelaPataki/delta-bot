"""
Шорт на сползание как сделки живого бота: проверка каждый день, одна сделка на монету, пока она не закрыта.

Проверка — раз в сутки по открытию 4h-свечи 04:00 UTC (06:00 Киев зимой / 07:00 летом), вход по её открытию.
Условия (границы — из slide_before):
  А  — фандинг за 30 дней в среднем 0,0085–0,013% за 8 ч (у 4-часовых монет — 0,0043–0,0065% за выплату)
       и цена за 30 дней −8,25…−20,6%;
  А+ — А и толпа (L/S всех аккаунтов) ≥ 3,08;
  Б  — толпа ≥ 3,08 и цена за 30 дней −8,25…−20,6%.
Везде: оборот за 7 дней ≥ $1M в сутки, без акций.
Сетка: стоп 8/10/15 × тейк 10/15/20/30 × держать до 3/5/7/10/14/21 дней. Для каждого варианта отдельно: новая
сделка по монете — только после закрытия прошлой. Если в одной свече стоп и тейк — стоп. Комиссия 0,1%, фандинг не учтён.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-09-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/slide_trade"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
FEE = 0.1
F_LO, F_HI, P_LO, P_HI, LS_MIN = 0.00848, 0.013, -20.6, -8.25, 3.08
STOPS, TAKES, DAYS = (8, 10, 15), (10, 15, 20, 30), (3, 5, 7, 10, 14, 21)


def exit_of(o, h, l, c, i, st, tk, d):
    e = o[i]
    m = min(d * 6, len(o) - i)
    up, dn = h[i:i + m] / e * 100 - 100, 100 - l[i:i + m] / e * 100
    hs, ht = np.flatnonzero(up >= st), np.flatnonzero(dn >= tk)
    si = hs[0] if len(hs) else 10**9
    ti = ht[0] if len(ht) else 10**9
    if si <= ti and si < 10**9:
        return -st - FEE, i + si, "стоп"
    if ti < 10**9:
        return tk - FEE, i + ti, "тейк"
    return (1 - c[i + m - 1] / e) * 100 - FEE, i + m - 1, "время"


def coin(sym):
    df = Hst.load_klines(sym, "4h")
    if df is None or len(df) < 400:
        return []
    t = df.open_time.to_numpy().astype(np.int64)
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    qv = df.quote_volume.to_numpy()
    f = PF.funding_full(sym)
    if f is None or len(f) < 30:
        return []
    ft, fr = f.t.to_numpy().astype(np.int64), f.rate8.to_numpy()
    cs = np.r_[0, np.cumsum(fr)]
    cand = []
    for i in range(190, len(t) - 6 * 21):
        if t[i] < FROM or (t[i] // H) % 24 != 4:
            continue
        if qv[i - 42:i].sum() / 7 < 1e6:
            continue
        p30 = (c[i - 1] / c[i - 181] - 1) * 100
        if not (P_LO <= p30 <= P_HI):
            continue
        a, b = np.searchsorted(ft, t[i] - 30 * D, side="right"), np.searchsorted(ft, t[i], side="right")
        fm = (cs[b] - cs[a]) / (b - a) if b - a >= 10 else np.nan
        cand.append((i, fm, p30))
    if not cand:
        return []
    days = {dt.datetime.fromtimestamp(int(t[i]) / 1000, dt.timezone.utc).date() for i, _, _ in cand}
    days |= {x - dt.timedelta(days=1) for x in days}
    LS = PL.AsOf(PL.metrics(sym, days), "glob")
    sig = {"А": [], "А+": [], "Б": []}
    for i, fm, p30 in cand:
        ls = LS.at(int(t[i]), 3 * H)
        fa = fm == fm and F_LO <= fm <= F_HI
        if fa:
            sig["А"].append((i, fm, p30, ls))
        if fa and ls == ls and ls >= LS_MIN:
            sig["А+"].append((i, fm, p30, ls))
        if ls == ls and ls >= LS_MIN:
            sig["Б"].append((i, fm, p30, ls))
    rows = []
    for rule, lst in sig.items():
        for st in STOPS:
            for tk in TAKES:
                for d in DAYS:
                    busy = -1
                    for i, fm, p30, ls in lst:
                        if i <= busy:
                            continue
                        v, j, why = exit_of(o, h, l, c, i, st, tk, d)
                        busy = j
                        rows.append({"symbol": sym, "правило": rule, "вариант": f"{st}/{tk}/{d}", "вход": int(t[i]),
                                     "выход": int(t[j]) + 4 * H, "pnl": round(v, 3), "итог": why,
                                     "фандинг 30д": fm, "цена 30д": p30, "толпа": ls})
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))
            and s != "BTCUSDT"][k_::n_]
    rows = []
    for n, s in enumerate(syms):
        try:
            rows += coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def streak(x):
    mx = cur = 0
    for v in x:
        cur = cur + 1 if v < 0 else 0
        mx = max(mx, cur)
    return mx


def combine():
    d = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30],
                  ignore_index=True).copy()
    d["год"] = pd.to_datetime(d["вход"], unit="ms").dt.year
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    d["мес"] = pd.to_datetime(d["вход"], unit="ms").dt.to_period("M")
    d.to_csv(f"{DIR}/slide_trades.csv.gz", index=False)
    out = ["# Шорт на сползание: сделки как у живого бота", "",
           "Проверка раз в сутки (06:00 Киев зимой), одна сделка на монету до закрытия. Стоп / тейк / дней — % цены; "
           "«дней» — сколько максимум держим, потом закрываем по рынку. Комиссия 0,1%, фандинг не учтён.", "",
           "А — фандинг 30д около нормы + цена за 30д −8…−21%; А+ — то же и толпа L/S ≥ 3,08; Б — толпа ≥ 3,08 + цена −8…−21%.", ""]
    for rule in ("А", "А+", "Б"):
        g0 = d[d["правило"] == rule]
        if not len(g0):
            continue
        rows = []
        for var, g in g0.groupby("вариант"):
            st, tk, dd = var.split("/")
            r = {"стоп": int(st), "тейк": int(tk), "дней": int(dd)}
            for p in ("2022–24", "2025–26"):
                x = g[g["период"] == p].sort_values("вход")
                r[f"сделок {p}"] = len(x)
                r[f"в среднем {p}"] = x.pnl.mean()
                r[f"в плюсе {p}"] = (x.pnl > 0).mean() * 100 if len(x) else np.nan
                r[f"серия стопов {p}"] = streak(x.pnl.to_numpy())
            for y in range(2022, 2027):
                r[str(y)] = g[g["год"] == y].pnl.mean()
            late = g[g["период"] == "2025–26"]
            r["сделок в месяц 25–26"] = late.groupby("мес").size().mean() if len(late) else np.nan
            r["держим в среднем, дн."] = ((g["выход"] - g["вход"]) / D).mean()
            r["худший год"] = min(r[str(y)] for y in range(2022, 2027) if r[str(y)] == r[str(y)])
            rows.append(r)
        t = pd.DataFrame(rows)
        fm = lambda v: "—" if v != v else f"{v:+.2f}%"  # noqa: E731
        show = t.copy()
        for c_ in show.columns:
            if c_.startswith("в среднем") or c_.isdigit() or c_ == "худший год":
                show[c_] = show[c_].map(fm)
            elif c_.startswith("в плюсе"):
                show[c_] = show[c_].map(lambda v: "—" if v != v else f"{v:.0f}%")
            elif c_.startswith(("сделок в месяц", "держим")):
                show[c_] = show[c_].map(lambda v: "—" if v != v else f"{v:.1f}")
        # 1) по длительности: лучший стоп/тейк для каждой длительности (по худшему году)
        best = t.loc[t.groupby("дней")["худший год"].idxmax()].sort_values("дней")
        out += [f"## Правило {rule}: лучший вариант для каждой длительности (выбран по худшему году)", "",
                show.loc[best.index].to_markdown(index=False), ""]
        # 2) стоп 10, тейк 20 и 30 — по всем длительностям
        sub = t[(t["стоп"] == 10) & (t["тейк"].isin([15, 20, 30]))].sort_values(["тейк", "дней"])
        out += [f"### Правило {rule}: стоп 10, тейки 15 / 20 / 30 — как меняется с длительностью", "",
                show.loc[sub.index].to_markdown(index=False), ""]
        # 3) топ-10 по худшему году
        top = t.sort_values("худший год", ascending=False).head(10)
        out += [f"### Правило {rule}: 10 лучших вариантов по худшему году", "", show.loc[top.index].to_markdown(index=False), ""]
    open(f"{DIR}/slide_trade_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
