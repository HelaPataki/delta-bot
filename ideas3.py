"""Три новые идеи (21.12.2026, Анастасия выбрала 1, 2, 5):

1) ЭИРДРОП: пост в новостных Telegram-каналах (собраны в results/news_hist, 2026) об эирдропе Binance (Alpha / HODLer /
   «空投» + «币安/Binance») с упоминанием монеты, у которой есть фьючерс → шорт с открытия следующего часа.
   Исход: ход цены через 4 ч / 1 / 3 / 7 дней и шорт со стопом 25 / 40% на 3 / 5 / 7 дней. Контроль — все часы тех же монет.
2) ИНТЕРВАЛ ФАНДИНГА: Binance переводит монету на более частые выплаты (8 → 4 → 1 ч), когда ставка упирается в предел.
   По архиву fundingRate (2024-01 – 2026-11) находим момент перехода; вход — момент, когда бот увидел бы новый интервал
   (первая выплата по новому интервалу минус этот интервал). Ход цены через 1 ч / 1 / 3 / 7 дней, отдельно по знаку ставки.
5) ЛОНГ «ШОРТИСТЫ СДАЮТСЯ» — отдельным скриптом capit.py (шардами).
MODE=airdrop | interval.
"""
import datetime as dt
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/ideas3"
H, D = 3_600_000, 86_400_000
os.makedirs(OUT, exist_ok=True)


def k1h(sym, d0, d1):
    k = PL.klines_any("um", sym, d0, d1)
    return None if k is None or len(k) < 48 else k[["open_time", "open", "high", "low", "close"]].reset_index(drop=True)


def path_stats(k, t0, side=-1):
    """Ход цены (для шорта side=−1 — плюс, если цена упала) и шорт/лонг со стопом. t0 — открытие часа входа (мс)."""
    i = int(np.searchsorted(k.open_time.to_numpy(), t0))
    if i >= len(k) or abs(k.open_time.iloc[i] - t0) > H:
        return None
    e = k.open.iloc[i]
    out = {}
    for name, hh in (("4ч", 4), ("1д", 24), ("3д", 72), ("7д", 168)):
        j = i + hh
        out[f"цена {name} %"] = (k.close.iloc[j - 1] / e - 1) * 100 if j <= len(k) else np.nan
    h, l, c = k.high.to_numpy(), k.low.to_numpy(), k.close.to_numpy()
    for sl in (25, 40):
        for days in (3, 5, 7):
            seg = slice(i, min(i + days * 24, len(k)))
            if side < 0:
                hit = np.nonzero(h[seg] >= e * (1 + sl / 100))[0]
                r = -sl if len(hit) else (1 - c[seg][-1] / e) * 100
            else:
                hit = np.nonzero(l[seg] <= e * (1 - sl / 100))[0]
                r = -sl if len(hit) else (c[seg][-1] / e - 1) * 100
            out[f"стоп {sl} · {days}д"] = r - 0.1
    return out


# ---------------------------------------------------------------- 1) эирдроп
AIR = re.compile(r"airdrop|空投|hodler", re.I)
BIN = re.compile(r"binance|币安|alpha", re.I)


def airdrop():
    import glob
    import news_hist as NH
    tg = pd.concat(pd.read_csv(f) for f in glob.glob("results/news_hist/tg_*.csv.gz"))
    tg["ts"] = pd.to_datetime(tg.ts, utc=True, format="mixed")
    tg["title"] = tg.title.fillna("").astype(str)
    tg = tg[tg.title.str.contains(AIR) & tg.title.str.contains(BIN)]
    print("постов об эирдропах Binance:", len(tg), flush=True)
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT")]
    nm = NH.names()
    pats = {}
    for s in syms:
        b = NH_base(s)
        ps = [rf"\({re.escape(b)}\)", rf"（{re.escape(b)}）", rf"\b{re.escape(b)}USDT\b"]
        if not b.isdigit():
            ps.append(rf"\${re.escape(b)}\b")
        if len(b) >= 3 and b not in NH.COMMON:
            ps.append(rf"(?<![A-Za-z0-9$]){re.escape(b)}(?![A-Za-z0-9])")
        n = nm.get(b)
        if n and len(n) >= 5 and n.lower() not in NH.WORDS and n.upper() not in NH.COMMON:
            ps.append(rf"(?i:\b{re.escape(n)}\b)")
        pats[s] = re.compile("|".join(ps))
    ev = []
    for _, p in tg.sort_values("ts").iterrows():
        for s, rx in pats.items():
            if rx.search(p.title):
                ev.append({"symbol": s, "ts": p.ts, "src": p.src, "title": p.title[:160]})
    E = pd.DataFrame(ev)
    if E.empty:
        open(f"{OUT}/airdrop_summary.md", "w").write("событий нет"); return
    E = E.sort_values("ts")
    E["day"] = E.ts.dt.floor("D")
    keep, last = [], {}
    for r in E.itertuples():
        if r.symbol in last and (r.ts - last[r.symbol]).total_seconds() < 3 * 86400:
            continue
        last[r.symbol] = r.ts; keep.append(r.Index)
    E = E.loc[keep].copy()
    E["t0"] = [int((x.floor("h") + pd.Timedelta(hours=1)).timestamp() * 1000) for x in E.ts]
    print("событий (монета, ≥3 дня между):", len(E), flush=True)
    d0, d1 = dt.date(2025, 12, 1), dt.date.today()
    K = {}
    with ThreadPoolExecutor(8) as ex:
        for s, k in zip(E.symbol.unique(), ex.map(lambda s: k1h(s, d0, d1), E.symbol.unique())):
            K[s] = k
    rows = []
    for r in E.itertuples():
        k = K.get(r.symbol)
        if k is None:
            continue
        st = path_stats(k, r.t0, -1)
        if st:
            rows.append({"symbol": r.symbol, "время": r.ts, "пост": r.title, **st})
    R = pd.DataFrame(rows)
    R.to_csv(f"{OUT}/airdrop_events.csv", index=False)
    # контроль: все часы тех же монет в 2026
    ctl = {}
    for name, hh in (("4ч", 4), ("1д", 24), ("3д", 72), ("7д", 168)):
        v = []
        for s in R.symbol.unique():
            k = K[s]; k = k[k.open_time >= pd.Timestamp("2026-01-01").value // 10**6]
            v.append(((k.close.shift(-hh) / k.open - 1) * 100).dropna())
        ctl[name] = pd.concat(v).mean() if v else np.nan
    cols = [c for c in R.columns if c.startswith(("цена", "стоп"))]
    L = ["# 1) Шорт после новостей об эирдропе Binance", "", __doc__.strip().split("\n2)")[0], "",
         f"Событий с ценой: {len(R)} (монет {R.symbol.nunique()}).", "",
         "Средний ход цены после поста (минус = падала):", "",
         pd.DataFrame({"после эирдропа": R[[f"цена {n} %" for n in ('4ч', '1д', '3д', '7д')]].mean().values,
                       "контроль (любой час тех же монет)": list(ctl.values()),
                       "доля, где цена ниже %": [(R[f"цена {n} %"] < 0).mean() * 100 for n in ('4ч', '1д', '3д', '7д')]},
                      index=["4 ч", "1 д", "3 д", "7 д"]).round(2).to_markdown(), "",
         "Шорт со стопом (итог % цены, комиссия 0,1%):", "",
         R[[c for c in cols if c.startswith("стоп")]].agg(["mean", "median", lambda x: (x > 0).mean() * 100]).round(2)
         .rename(index={"<lambda>": "в плюсе %"}).to_markdown(), "",
         "Примеры:", "", R.head(25)[["symbol", "время", "цена 1д %", "цена 7д %", "пост"]].to_markdown(index=False)]
    open(f"{OUT}/airdrop_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


def NH_base(sym):
    b = sym[:-4]
    for p in ("1000000", "10000", "1000"):
        if b.startswith(p) and len(b) > len(p):
            return b[len(p):]
    return b


# ---------------------------------------------------------------- 2) интервал фандинга
def fund_hist(sym):
    fr = []
    for m in Hst.months(dt.date(2024, 1, 1), dt.date(2026, 11, 30)):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float)
            f.columns = ["t", "hours", "rate"]; fr.append(f)
    return pd.concat(fr).drop_duplicates("t").sort_values("t").reset_index(drop=True) if fr else None


def interval_events(sym):
    F = fund_hist(sym)
    if F is None or len(F) < 10:
        return []
    ev = []
    hrs = F.hours.to_numpy(); t = F.t.to_numpy(); r = F.rate.to_numpy()
    for i in range(1, len(F)):
        if hrs[i] != hrs[i - 1] and hrs[i] > 0 and hrs[i - 1] > 0:
            seen = int(t[i] - hrs[i] * H)                                  # когда новый интервал стал виден
            ev.append({"symbol": sym, "t_seen": seen, "было ч": hrs[i - 1], "стало ч": hrs[i],
                       "ставка до %": r[i - 1] * 100, "ставка %/8ч": r[i] * 100 * 8 / hrs[i]})
    return ev


def interval():
    if os.path.exists(f"{OUT}/interval_raw.csv"):
        E = pd.read_csv(f"{OUT}/interval_raw.csv")
    else:
        syms = [s for s in Hst.list_symbols() if s.endswith("USDT")]
        with ThreadPoolExecutor(12) as ex:
            ev = [e for part in ex.map(lambda s: _safe(interval_events, s), syms) for e in part]
        E = pd.DataFrame(ev)
    print("переходов интервала:", len(E), flush=True)
    E.to_csv(f"{OUT}/interval_raw.csv", index=False)
    d0, d1 = dt.date(2023, 12, 1), dt.date(2026, 12, 20)
    rows = []

    def one(s):
        k = k1h(s, d0, d1)
        out = []
        if k is None:
            return out
        for r in E[E.symbol == s].to_dict("records"):
            t0 = (int(r["t_seen"]) // H + 1) * H
            st = path_stats(k, t0, -1)
            if st:
                out.append({**r, **{x: y for x, y in st.items() if x.startswith("цена")}})
        return out
    with ThreadPoolExecutor(8) as ex:
        for part in ex.map(lambda s: _safe(one, s), E.symbol.unique()):
            rows += part
    R = pd.DataFrame(rows)
    R["переход"] = R["было ч"].astype(int).astype(str) + " → " + R["стало ч"].astype(int).astype(str) + " ч"
    R["знак"] = np.where(R["ставка %/8ч"] < 0, "ставка минус (шорты платят)", "ставка плюс (лонги платят)")
    R["год"] = pd.to_datetime(R.t_seen, unit="ms").dt.year
    R.to_csv(f"{OUT}/interval_events.csv", index=False)
    cols = [f"цена {n} %" for n in ("4ч", "1д", "3д", "7д")]
    g = R.groupby(["переход", "знак"])
    t = g[cols].mean().round(2); t.insert(0, "событий", g.size())
    t2 = R[R["стало ч"] < R["было ч"]].groupby(["знак", "год"])[cols].agg(["mean"]).round(2)
    t2.columns = [a for a, _ in t2.columns]
    t2.insert(0, "событий", R[R["стало ч"] < R["было ч"]].groupby(["знак", "год"]).size())
    up = R[R["стало ч"] < R["было ч"]].groupby("знак")[cols].apply(lambda x: (x > 0).mean() * 100).round(0)
    L = ["# 2) Перевод на более частые выплаты фандинга", "", f"Переходов с ценой: {len(R)}.", "",
         "Средний ход цены после того, как новый интервал стал виден:", "", t.to_markdown(), "",
         "Только учащение (8→4, 8→1, 4→1), по годам:", "", t2.to_markdown(), "", "Доля, где цена выше, %:", "", up.to_markdown()]
    open(f"{OUT}/interval_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


def interval_short():
    """Шорт после учащения выплат при минусовой ставке: стоп 25/40%, 3/5/7 дней, С ФАНДИНГОМ (шорт платит минусовой)
    и с пропуском выплат ≤ −0,3% (как в боте: +|ставка| − 0,1%). Только события до 2026-11 (архив фандинга)."""
    E = pd.read_csv(f"{OUT}/interval_raw.csv")
    E = E[(E["стало ч"] < E["было ч"]) & (E["ставка %/8ч"] < 0)].copy()
    d0, d1 = dt.date(2023, 12, 1), dt.date(2026, 12, 20)
    rows = []

    def one(s):
        k = k1h(s, d0, d1); F = fund_hist(s)
        out = []
        if k is None or F is None:
            return out
        ot = k.open_time.to_numpy(); h, l, c, o = k.high.to_numpy(), k.low.to_numpy(), k.close.to_numpy(), k.open.to_numpy()
        for r in E[E.symbol == s].to_dict("records"):
            t0 = (int(r["t_seen"]) // H + 1) * H
            i = int(np.searchsorted(ot, t0))
            if i >= len(k) or ot[i] != t0:
                continue
            e = o[i]
            res = {"symbol": s, "t0": t0, "год": pd.Timestamp(t0, unit="ms").year}
            for sl in (25, 40):
                for days in (3, 5, 7):
                    seg = slice(i, min(i + days * 24, len(k)))
                    hit = np.nonzero(h[seg] >= e * (1 + sl / 100))[0]
                    if len(hit):
                        r_, j = -sl, i + hit[0]
                    else:
                        r_, j = (1 - c[seg][-1] / e) * 100, min(i + days * 24, len(k)) - 1
                    t_out = ot[j] + H
                    fr = F[(F.t > t0) & (F.t <= t_out)].rate.to_numpy() * 100
                    res[f"стоп {sl} · {days}д"] = r_ - 0.1 + fr.sum()
                    bad = fr[fr <= -0.3]
                    res[f"стоп {sl} · {days}д + пропуск"] = r_ - 0.1 + fr.sum() - bad.sum() - 0.1 * len(bad)
            out.append(res)
        return out
    with ThreadPoolExecutor(8) as ex:
        for part in ex.map(lambda s: _safe(one, s), E.symbol.unique()):
            rows += part
    R = pd.DataFrame(rows)
    R.to_csv(f"{OUT}/interval_short.csv", index=False)
    cols = [c for c in R.columns if c.startswith("стоп")]
    g = R.groupby("год")[cols]
    t = pd.concat({"средн": g.mean(), "медиана": g.median(), "в плюсе %": g.apply(lambda x: (x > 0).mean() * 100)}).round(2)
    L = ["# 2б) Шорт после учащения выплат при минусовой ставке — с фандингом", "", interval_short.__doc__.strip(), "",
         f"Событий: {len(R)}", "", t.T.to_markdown(), ""]
    open(f"{OUT}/interval_short_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


def airdrop_long():
    """Лонг после новости об эирдропе Binance: только посты, где монета указана в скобках «(TICKER)» и есть слово
    airdrop/空投. Вход — открытие следующего часа (+ варианты: через 4 ч, через 1 день). Стоп 10/15/20%, тейк 15/25/нет,
    срок 1/3/5/7 дней; стоп и тейк в одном часе — стоп; комиссия 0,1%; фандинг не учтён (лонг на хайпе обычно платит
    плюсовой — оценим отдельно, если идея выживет). Контроль — лонг в случайный час тех же монет (те же правила)."""
    R = pd.read_csv(f"{OUT}/airdrop_events.csv", parse_dates=["время"])
    R = R[R.apply(lambda r: bool(re.search(r"[\(（]" + re.escape(NH_base(r.symbol)) + r"[\)）]", str(r["пост"])))
                  and bool(re.search(r"空投|airdrop", str(r["пост"]), re.I)), axis=1)].copy()
    R["волна"] = np.where(R["пост"].str.contains("第二|second|第三|third", case=False), "2-я/3-я волна", "1-я/прочее")
    d0, d1 = dt.date(2025, 11, 1), dt.date.today()
    K = {}
    with ThreadPoolExecutor(8) as ex:
        for s_, k in zip(R.symbol.unique(), ex.map(lambda s_: k1h(s_, d0, d1), R.symbol.unique())):
            K[s_] = k
    VAR = [(sl, tp, d) for sl in (10, 15, 20) for tp in (15, 25, None) for d in (1, 3, 5, 7)]

    def sim(k, i):
        o, h, l, c = k.open.to_numpy(), k.high.to_numpy(), k.low.to_numpy(), k.close.to_numpy()
        e = o[i]; out = {}
        for sl, tp, d in VAR:
            end = min(i + d * 24, len(k))
            if end - i < d * 24 * 0.9:
                out[(sl, tp, d)] = np.nan; continue
            r = None
            for j in range(i, end):
                if l[j] <= e * (1 - sl / 100):
                    r = -sl; break
                if tp and h[j] >= e * (1 + tp / 100):
                    r = tp; break
            out[(sl, tp, d)] = (r if r is not None else (c[end - 1] / e - 1) * 100) - 0.1
        return out
    rows, ctl = [], []
    rng = np.random.default_rng(1)
    for r in R.itertuples():
        k = K.get(r.symbol)
        if k is None:
            continue
        ot = k.open_time.to_numpy()
        for lag_name, lag in (("через 1 ч", 1), ("через 4 ч", 4), ("через 1 д", 24)):
            t0 = int((r.время.floor("h") + pd.Timedelta(hours=lag)).timestamp() * 1000)
            i = int(np.searchsorted(ot, t0))
            if i < len(k) and ot[i] == t0:
                rows.append({"symbol": r.symbol, "время": r.время, "волна": r.волна, "вход": lag_name, **sim(k, i)})
        for _ in range(5):                                         # контроль: случайные часы той же монеты
            i = int(rng.integers(0, max(1, len(k) - 24 * 8)))
            ctl.append(sim(k, i))
    X = pd.DataFrame(rows); C = pd.DataFrame(ctl)
    L = ["# Лонг после новости об эирдропе Binance", "", airdrop_long.__doc__.strip(), "",
         f"Событий: {R.shape[0]}, с ценой (вход через 1 ч): {(X['вход'] == 'через 1 ч').sum()}. Данные — только 12.2025–12.2026.", ""]
    tab = []
    for v in VAR:
        a = X[X["вход"] == "через 1 ч"][v].dropna()
        row = {"стоп": v[0], "тейк": v[1] or "нет", "дней": v[2], "сделок": len(a), "средняя %": round(a.mean(), 2),
               "медиана %": round(a.median(), 2), "в плюсе %": round((a > 0).mean() * 100), "контроль средняя %": round(C[v].mean(), 2)}
        for w in ("1-я/прочее", "2-я/3-я волна"):
            b = X[(X["вход"] == "через 1 ч") & (X["волна"] == w)][v].dropna()
            row[f"{w}: n / средн"] = f"{len(b)} / {b.mean():+.1f}"
        dd = X[X["вход"] == "через 1 ч"].copy(); dd["пол"] = np.where(dd["время"] < pd.Timestamp("2026-06-15", tz="UTC"), "1-е полугодие", "2-е полугодие")
        for hlf in ("1-е полугодие", "2-е полугодие"):
            b = dd[dd["пол"] == hlf][v].dropna()
            row[f"{hlf}: n / средн"] = f"{len(b)} / {b.mean():+.1f}"
        tab.append(row)
    T = pd.DataFrame(tab).sort_values("средняя %", ascending=False)
    L += ["## Вход через 1 ч после поста (сортировка по средней)", "", T.to_markdown(index=False), ""]
    best = T.iloc[0]; v = (int(best["стоп"]), None if best["тейк"] == "нет" else int(best["тейк"]), int(best["дней"]))
    lag = X[v].groupby(X["вход"]).agg(["size", "mean", "median"]).round(2)
    L += [f"## Задержка входа для лучшего варианта {v}", "", lag.to_markdown(), ""]
    X.to_csv(f"{OUT}/airdrop_long.csv", index=False)
    open(f"{OUT}/airdrop_long_summary.md", "w").write("\n".join(L))
    print("\n".join(L[:40]))


def _safe(f, s):
    try:
        return f(s)
    except Exception as e:  # noqa: BLE001
        print(s, repr(e), file=sys.stderr, flush=True)
        return []


if __name__ == "__main__":
    {"airdrop": airdrop, "interval": interval, "interval_short": interval_short, "airdrop_long": airdrop_long}[os.environ.get("MODE", "airdrop")]()
