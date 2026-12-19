"""Сложный процент за 2026 по всем боевым стратегиям вместе + шорт по новостям (19.12.2026, по просьбе Анастасии).

Сделки 2026 (итог % без плеча, комиссии внутри):
  лонг, L3, листинг, разблокировка — как в бою (trail_test + родные выходы, см. main_trades);
  шорт по фандингу — ВЫКЛЮЧЕН (бумага с 19.12), показан отдельной строкой «если бы был включён»;
  Upbit-шорт «с30 т0 7д» + пропуск выплат фандинга ≤ −0,3% (закрыть перед выплатой и открыть после: +|ставка| −0,1% − ход);
  делистинг-шорт: вход через 1 ч после объявления, только если за 1-й час −3% и больше, стоп 25%, выход за 1 ч до делистинга;
  ФРС: топ-10 по обороту, первый час ≥2%, по своему направлению, тейк 5%, 72 ч, без стопа, не больше 2 монет;
  шорт по новостям: падение ≥20% за день + упоминание в новостях к закрытию дня, вход 00:00 UTC, стоп 40%, 5 дней.
Депозит $100, плечо ×2, резерв $10, слот = (депозит − 10)/4, одна монета — одна сделка.
Размер: делистинг и новости — 0,5 слота; не больше 2 делистингов одновременно.
Слоты: «по весу» (половинная сделка = 0,5 слота) и «по штукам» (как бот сейчас). 500 случайных порядков одновременных сигналов.
"""
import numpy as np
import pandas as pd

MIN, H, D = 60_000, 3_600_000, 86_400_000
exec(open("combo_base.py").read())  # main_trades
PR = {"L3": 0, "листинг": 1, "разблокировка": 2, "upbit": 2.5, "ФРС": 2.6, "делистинг": 2.7, "новости": 2.8, "лонг": 3, "шорт": 5}
K = {"делистинг": 0.5, "новости": 0.5}
MAXS = {"делистинг": 2}


def load():
    M = main_trades(2026)
    g = pd.read_csv("results/upbit_listing/upbit_grid.csv.gz"); g = g[g["год"] == 2026]
    U = pd.DataFrame({"стратегия": "upbit", "монета": g["монета"], "вход": g["вход"], "выход": g["с30 т0 7д выход"], "r": g["с30 т0 7д"]})
    f = pd.read_csv("results/upbit_listing/upbit_funding_payments.csv.gz")
    f = f[f["ставка %"] <= -0.3]
    f["adj"] = -f["ставка %"] - 0.1 + f["ход через выплату %"].fillna(0)
    U = U.merge(f.groupby(["монета", "вход"]).adj.sum().reset_index(), on=["монета", "вход"], how="left")
    U["r"] = U["r"] + U["adj"].fillna(0); U = U.drop(columns="adj")
    t = pd.read_csv("results/delist_short/trades.csv").merge(pd.read_csv("results/delist_short/profile.csv"), on=["монета", "тип", "год"])
    t = t[(t["год"] == 2026) & (t["падение 1-й час %"] <= -3)]
    ann = pd.to_datetime(t["объявление (UTC)"], utc=True).map(lambda x: int(x.timestamp() * 1000))
    DL = pd.DataFrame({"стратегия": "делистинг", "монета": t["монета"], "вход": ann + H,
                       "выход": ann + (t["дней до делиста"] * D).astype("int64") - H, "r": t["+1ч до делиста стоп 25"]})
    DL = DL[DL["выход"] > DL["вход"]]
    fo = pd.read_csv("results/fomc_follow/rows.csv.gz"); fo = fo[(fo["год"] == 2026) & (fo["место"] <= 10)]
    fo = fo[fo["первый час %"].abs() >= 2].copy(); fo["a"] = fo["первый час %"].abs()
    fo = fo.sort_values("a", ascending=False).groupby("T").head(2)
    FO = pd.DataFrame({"стратегия": "ФРС", "монета": fo["монета"], "вход": fo["T"] + H, "выход": fo["T"] + 73 * H, "r": fo["своё с0 т5 72ч"]})
    n = pd.read_csv("results/news_hist/news_short_trades.csv")
    NW = pd.DataFrame({"стратегия": "новости", "монета": n["монета"], "вход": n["вход"], "выход": n["выход_день"] + D, "r": n["r"]})
    A = pd.concat([M, U, DL, FO, NW]).dropna(subset=["вход", "выход", "r"])
    A["вход"] = A["вход"].astype("int64"); A["выход"] = A["выход"].astype("int64")
    return A


def sim(A, seed, weighted=True, excl=("шорт",), size=None):
    size = size or K
    rng = np.random.default_rng(seed)
    X = A[~A["стратегия"].isin(excl)].copy()
    X["z"] = rng.random(len(X)); X["p"] = X["стратегия"].map(PR)
    X = X.sort_values(["вход", "p", "z"])
    eq, peak, mdd, op, contrib, skipped = 100.0, 100.0, 0.0, [], {}, 0

    def close(t):
        nonlocal eq, peak, mdd
        for o in sorted([o for o in op if o[0] <= t]):
            d = o[2] * 2 * o[1] / 100; eq += d; contrib[o[4]] = contrib.get(o[4], 0) + d
            op.remove(o); peak = max(peak, eq); mdd = max(mdd, 1 - eq / peak)
    for v in X.itertuples(index=False):
        close(v.вход)
        k = size.get(v.стратегия, 1.0)
        used = sum(o[5] for o in op) if weighted else len(op)
        need = k if weighted else 1
        if used + need > 4 + 1e-9 or v.монета in [o[3] for o in op] or \
                (v.стратегия in MAXS and sum(o[4] == v.стратегия for o in op) >= MAXS[v.стратегия]):
            skipped += 1; continue
        free = eq - sum(o[2] for o in op)
        m = min((eq - 10) / 4 * k, free - 10.3)
        if m < 2:
            skipped += 1; continue
        op.append((v.выход, v.r, m, v.монета, v.стратегия, k))
    close(10 ** 16)
    return eq, mdd * 100, contrib, skipped


def run(A, label, N=500, **kw):
    R = [sim(A, s, **kw) for s in range(N)]
    e = np.array([r[0] for r in R]); d = np.array([r[1] for r in R])
    i = int(np.argsort(e)[N // 2])
    c = {k: round(v) for k, v in sorted(R[i][2].items(), key=lambda x: -x[1])}
    return (f"| {label} | ${e.min():,.0f} | ${np.percentile(e, 5):,.0f} | **${np.median(e):,.0f}** | ${np.percentile(e, 95):,.0f} | "
            f"${e.max():,.0f} | {np.median(d):.0f}% | {d.max():.0f}% |"), c


if __name__ == "__main__":
    A = load()
    L = [__doc__.strip(), "", "## Сделки 2026 по стратегиям (итог % без плеча)", "",
         A.groupby("стратегия").r.agg(["size", "mean", "median"]).round(2).to_markdown(), "",
         "## $100 с 1 января 2026 (500 порядков)", "",
         "| вариант | худший | 5% | медиана | 95% | лучший | просадка медиана | просадка худшая |", "|---|---|---|---|---|---|---|---|"]
    rows = [("всё + новости, слоты по весу", dict(weighted=True)),
            ("всё + новости, слоты по штукам (как бот сейчас)", dict(weighted=False)),
            ("всё БЕЗ новостей, слоты по весу", dict(weighted=True, excl=("шорт", "новости"))),
            ("всё БЕЗ новостей, по штукам", dict(weighted=False, excl=("шорт", "новости"))),
            ("всё + новости на целый слот, по весу", dict(weighted=True, size={"делистинг": 0.5})),
            ("без делистинга, ФРС и новостей (старый набор)", dict(weighted=True, excl=("шорт", "новости", "делистинг", "ФРС"))),
            ("всё + новости + шорт по фандингу (если включить)", dict(weighted=True, excl=()))]
    cs = []
    for lab, kw in rows:
        line, c = run(A, lab, **kw); L.append(line); cs.append((lab, c)); print(line, flush=True)
    L += ["", "## Вклад стратегий в медианном порядке, $", ""] + [f"- {lab}: {c}" for lab, c in cs[:3]]
    L += ["", "Оговорки: оптимистично (нет проскальзывания сверх 0,1%, фандинг учтён не везде — у новостей и делистинга нет), "
          "данные основных стратегий в основном до 10.11, Upbit 2026 был исключительным годом."]
    open("results/combo2026_all_summary.md", "w").write("\n".join(L))
