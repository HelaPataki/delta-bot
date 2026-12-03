"""
Парный трейдинг на фьючерсах Binance (идея Анастасии 03.12.2026): две монеты обычно ходят вместе,
разошлись → лонг отставшей + шорт убежавшей, ждём, когда соотношение вернётся. Только теория и параметры.

ДАННЫЕ: 4h-свечи всех USDT-перпетуалов (без TradFi и стейблов) с 2023-09; секторы — категории CoinGecko.
ВЫБОР ПАР (без заглядывания вперёд): в начале каждого месяца 2024-01…2026-11 по прошлым 90 дням:
  монеты с оборотом ≥ $5M в сутки; дневные доходности за вычетом движения BTC (бета) → корреляция «остатков»;
  спред = log(A) − h·log(B), h — по МНК на тех же 90 днях; тест «возвращается ли спред»:
  AR(1) по дням, t-статистика наклона (как ADF; чем ниже, тем сильнее возврат) и полупериод возврата, дней.
  Кандидаты: корреляция остатков ≥ 0,4, t ≤ −2,5, полупериод 1–30 дней; в месяц до 80 лучших по t,
  одна монета — не больше чем в 3 парах. Пары фиксируются на месяц (открытые сделки доживают до выхода).
СДЕЛКА (по закрытию 4h-свечи): z = (спред − среднее) / ст.откл.
  Среднее и ст.откл.: «фикс» — с 90 дней выбора; «скользящее» — за последние 30 дней (180 свечей), только прошлое.
  Вход |z| ≥ Zвход; выход, когда z вернулся к Zвыход (0 или 0,5 в сторону нуля); стоп |z| ≥ Zстоп; или N дней.
  Деньги делятся между ногами по h: A — 1/(1+|h|), B — |h|/(1+|h|) от общего объёма. Результат — % от общего
  объёма обеих ног (при плече x2 на маржу — вдвое больше). Комиссия 0,1% от объёма за круг. Фандинг не учтён
  (у лонга и шорта он частично гасится; оценим отдельно, если найдём рабочие параметры).
  Одна сделка в паре одновременно.
ОТБОР ПАР (проверяем, что важно): корреляция ≥ 0,4 / 0,6 / 0,8; t ≤ −2,5 / −3,5; один сектор / любой.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import io
import itertools
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

import numpy as np
import pandas as pd
import requests

import history as Hst
import tradfi

OUT = "results/pairs"
START = dt.date(2023, 9, 1)
H4 = 4 * 3600 * 1000
DAY = 24 * 3600 * 1000
FEE = 0.1
STABLE = ("USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "BTCDOM", "USDE", "XUSD", "RLUSD")
CG_WANT = ["Layer 1", "Layer 2", "Meme", "Artificial Intelligence", "AI Agents", "Decentralized Finance", "Gaming",
           "Real World Assets", "Decentralized Exchange", "Oracle", "Privacy", "Storage", "DePIN", "Liquid Staking",
           "Zero Knowledge", "Metaverse", "NFT", "Exchange-based Tokens", "Infrastructure", "Lending/Borrowing",
           "Perpetuals", "Restaking", "Bitcoin Ecosystem", "Solana Ecosystem", "Interoperability", "Social"]


# ---------------- данные ----------------
def get_zip(url):
    r = Hst.get(url)
    if r is None or r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z, z.open(z.namelist()[0]) as f:
        df = pd.read_csv(f, header=None)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 4, 7]].astype(float)
    df.columns = ["t", "c", "qv"]
    return df


def k4h(sym):
    today = dt.datetime.now(dt.timezone.utc).date()
    this_month = dt.date(today.year, today.month, 1)
    frames = []
    for m in Hst.months(START, this_month):
        f = None
        if m < this_month:
            f = get_zip(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/4h/{sym}-4h-{m:%Y-%m}.zip")
        if f is None and m >= dt.date(today.year, today.month, 1) - dt.timedelta(days=40):
            d, end = m, min(today, (m + dt.timedelta(days=32)).replace(day=1))
            while d < end:
                g = get_zip(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/4h/{sym}-4h-{d:%Y-%m-%d}.zip")
                if g is not None:
                    frames.append(g)
                d += dt.timedelta(days=1)
        elif f is not None:
            frames.append(f)
    if not frames:
        return None
    return pd.concat(frames).drop_duplicates("t").sort_values("t").assign(symbol=sym)


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(STABLE)][k_::n_]
    out = []
    with ThreadPoolExecutor(4) as ex:
        for n, f in enumerate(ex.map(k4h, syms)):
            if f is not None:
                out.append(f)
            if n % 20 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.concat(out).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)
    if k_ == 0:
        sectors()


def sectors():
    """Категории CoinGecko: символ → набор секторов. Ошибки сети не останавливают исследование."""
    res = {}
    try:
        cats = requests.get("https://api.coingecko.com/api/v3/coins/categories/list", timeout=30).json()
        pick = {}
        for w in CG_WANT:
            m = [c for c in cats if w.lower() in c["name"].lower()]
            if m:
                best = min(m, key=lambda c: len(c["name"]))
                pick[best["category_id"]] = w
        for cid, w in pick.items():
            for page in (1, 2):
                for _ in range(4):
                    r = requests.get("https://api.coingecko.com/api/v3/coins/markets",
                                     params={"vs_currency": "usd", "category": cid, "per_page": 250, "page": page},
                                     timeout=30)
                    if r.status_code == 200:
                        break
                    time.sleep(30)
                time.sleep(7)
                if r.status_code != 200:
                    break
                rows = r.json()
                for c in rows:
                    res.setdefault(c["symbol"].upper(), set()).add(w)
                if len(rows) < 250:
                    break
            print("сектор", w, cid, flush=True)
    except Exception as e:  # noqa: BLE001
        print("CoinGecko ошибка", repr(e), flush=True)
    json.dump({k: sorted(v) for k, v in res.items()}, open(f"{OUT}/parts/sectors.json", "w"), ensure_ascii=False)


# ---------------- выбор пар ----------------
def base(sym):
    s = sym[:-4]
    for p in ("1000000", "10000", "1000", "1M"):
        if s.startswith(p) and len(s) > len(p):
            return s[len(p):]
    return s


def ar1(s):
    ds, lag = np.diff(s), s[:-1]
    X = np.column_stack([np.ones(len(lag)), lag])
    beta, *_ = np.linalg.lstsq(X, ds, rcond=None)
    res = ds - X @ beta
    se = np.sqrt(res @ res / (len(ds) - 2) / ((lag - lag.mean()) @ (lag - lag.mean())))
    b = beta[1]
    hl = -np.log(2) / np.log(1 + b) if -1 < b < 0 else np.inf
    return b / se, hl


def form_pairs(C, Q, month_t, sect):
    """C, Q — дневные цены закрытия и оборот (index = день, columns = монеты)."""
    w = C[(C.index >= month_t - 90 * DAY) & (C.index < month_t)]
    q = Q.loc[w.index]
    ok = [s for s in w.columns if w[s].notna().all() and q[s].mean() >= 5e6]
    if "BTCUSDT" not in ok or len(ok) < 10:
        return []
    lw = np.log(w[ok])
    r = lw.diff().iloc[1:]
    rb = r["BTCUSDT"].to_numpy()
    beta = (r.apply(lambda x: np.cov(x, rb)[0, 1]) / rb.var())
    res = r - np.outer(rb, beta.to_numpy())
    alts = [s for s in ok if s != "BTCUSDT"]
    cor = np.corrcoef(res[alts].to_numpy().T)
    cand = []
    for i, j in zip(*np.where(np.triu(cor, 1) >= 0.4)):
        a, b = alts[i], alts[j]
        if base(a) == base(b):
            continue
        y, x = lw[a].to_numpy(), lw[b].to_numpy()
        h = np.polyfit(x, y, 1)[0]
        if not (0.2 <= h <= 5):
            continue
        sp = y - h * x
        t, hl = ar1(sp)
        if t > -2.5 or not (1 <= hl <= 30):
            continue
        sa, sb = set(sect.get(base(a), [])), set(sect.get(base(b), []))
        cand.append({"A": a, "B": b, "h": h, "корр": cor[i, j], "t": t, "полупериод": hl,
                     "ср": sp.mean(), "откл": sp.std(), "сектор": "один" if sa & sb else ("разные" if sa and sb else "нет данных"),
                     "общий сектор": ", ".join(sorted(sa & sb))})
    cand.sort(key=lambda c: c["t"])
    used, out = {}, []
    for c in cand:
        if used.get(c["A"], 0) >= 3 or used.get(c["B"], 0) >= 3:
            continue
        used[c["A"]] = used.get(c["A"], 0) + 1
        used[c["B"]] = used.get(c["B"], 0) + 1
        out.append(c)
        if len(out) >= 80:
            break
    return out


# ---------------- сделки ----------------
ZIN, ZOUT, ZSTOP, DAYS, ZWIN = (1.5, 2.0, 2.5), (0.0, 0.5), (3.0, 4.0, 99.0), (7, 14, 30), ("фикс", "скользящее")
VARIANTS = list(itertools.product(ZIN, ZOUT, ZSTOP, DAYS, ZWIN))
_P = {}


def _init(path):
    _P["px"] = pd.read_pickle(path)


def sim_pair(job):
    """job: пара + начало/конец месяца. Возвращает список сделок по всем вариантам."""
    px = _P["px"]
    a, b, h, m0, m1 = job["A"], job["B"], job["h"], job["m0"], job["m1"]
    sub = px[[a, b]].loc[m0 - 30 * DAY: m1 + 31 * DAY].dropna()
    if len(sub) < 200:
        return []
    t = sub.index.to_numpy()
    pa, pb = sub[a].to_numpy(), sub[b].to_numpy()
    sp = np.log(pa) - h * np.log(pb)
    roll_m = pd.Series(sp).rolling(180, min_periods=120).mean().shift(1).to_numpy()
    roll_s = pd.Series(sp).rolling(180, min_periods=120).std().shift(1).to_numpy()
    wa, wb = 1 / (1 + h), h / (1 + h)
    start = int(np.searchsorted(t, m0))
    stop_open = int(np.searchsorted(t, m1))
    trades = []
    for zin, zout, zst, days, zw in VARIANTS:
        if zst <= zin:
            continue
        mu = np.full(len(sp), job["ср"]) if zw == "фикс" else roll_m
        sd = np.full(len(sp), job["откл"]) if zw == "фикс" else roll_s
        z = (sp - mu) / sd
        az = np.where(np.isfinite(z), np.abs(z), 0.0)
        ent = np.where(az >= zin)[0]
        ent = ent[(ent >= start) & (ent < stop_open)]
        free = -1
        for i in ent:
            if i <= free:
                continue
            zi = z[i]
            side = -1 if zi > 0 else 1          # z>0: A дорогая → шорт A, лонг B
            lim = min(len(t) - 1, i + days * 6)
            seg = z[i + 1:lim + 1]
            sgn = np.sign(zi)
            st_m = np.isfinite(seg) & (np.abs(seg) >= zst) & (np.sign(seg) == sgn)
            ex_m = np.isfinite(seg) & ((seg <= zout) if zi > 0 else (seg >= -zout))
            js = int(np.argmax(st_m)) if st_m.any() else 10**9
            je = int(np.argmax(ex_m)) if ex_m.any() else 10**9
            if js == je == 10**9:
                how, k = "время", lim
            elif js <= je:
                how, k = "стоп", i + 1 + js
            else:
                how, k = "выход", i + 1 + je
            ra = pa[k] / pa[i] - 1
            rb = pb[k] / pb[i] - 1
            pnl = (side * wa * ra - side * wb * rb) * 100 - FEE
            trades.append({"вариант": f"{zin}/{zout}/{zst}/{days}/{zw}", "A": a, "B": b, "t": int(t[i]),
                           "часов": int(k - i) * 4, "итог %": pnl, "как": how, "z": zi,
                           "корр": job["корр"], "t-стат": job["t"], "полупериод": job["полупериод"],
                           "сектор": job["сектор"]})
            free = k
    return trades


def streak(v):
    m = c = 0
    for p in v:
        c = c + 1 if p < 0 else 0
        m = max(m, c)
    return m


def combine():
    P = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    try:
        sect = json.load(open(f"{OUT}/parts/sectors.json"))
    except Exception:  # noqa: BLE001
        sect = {}
    px = P.pivot_table(index="t", columns="symbol", values="c")
    qv = P.pivot_table(index="t", columns="symbol", values="qv")
    day = (px.index // DAY) * DAY
    C = px.groupby(day).last()
    Q = qv.groupby(day).sum()
    os.makedirs(OUT, exist_ok=True)
    px.to_pickle("/tmp/px.pkl")
    months = pd.date_range("2024-01-01", "2026-12-01", freq="MS")
    jobs, plist = [], []
    for m0, m1 in zip(months[:-1], months[1:]):
        m0i, m1i = m0.value // 10**6, m1.value // 10**6
        ps = form_pairs(C, Q, m0i, sect)
        for p in ps:
            p.update({"m0": m0i, "m1": m1i, "месяц": f"{m0:%Y-%m}"})
            jobs.append(p)
            plist.append(p)
        print(f"{m0:%Y-%m}: пар {len(ps)}", flush=True)
    pd.DataFrame(plist).to_csv(f"{OUT}/pairs_by_month.csv.gz", index=False)
    with Pool(4, initializer=_init, initargs=("/tmp/px.pkl",)) as pool:
        T = [x for r in pool.imap_unordered(sim_pair, jobs, chunksize=4) for x in r]
    T = pd.DataFrame(T)
    T["год"] = pd.to_datetime(T["t"], unit="ms").dt.year

    out = ["# Парный трейдинг: проверка теории", "", __doc__.strip(), "",
           f"Пар за всё время (пара × месяц): {len(plist)}; сделок по всем вариантам: {len(T)}.", ""]
    # 1) варианты сделки на всех парах
    rows = []
    for v, g in T.groupby("вариант"):
        r = {"вариант (Zвход/Zвыход/Zстоп/дней/среднее)": v, "сделок": len(g), "средний %": round(g["итог %"].mean(), 3),
             "в плюсе %": round((g["итог %"] > 0).mean() * 100), "держим ч": round(g["часов"].mean()),
             "стопов %": round((g["как"] == "стоп").mean() * 100)}
        for y in (2024, 2025, 2026):
            r[str(y)] = round(g[g["год"] == y]["итог %"].mean(), 3)
        r["худший год"] = min(r["2024"], r["2025"], r["2026"])
        rows.append(r)
    V = pd.DataFrame(rows).sort_values("худший год", ascending=False)
    out += ["## 1. Параметры сделки (все отобранные пары; % от объёма обеих ног)", "", V.head(25).to_markdown(index=False),
            "", "Худшие:", "", V.tail(5).to_markdown(index=False), ""]
    bestv = V.iloc[0]["вариант (Zвход/Zвыход/Zстоп/дней/среднее)"]
    B = T[T["вариант"] == bestv]
    B.to_csv(f"{OUT}/pairs_trades_best.csv.gz", index=False)
    V.to_csv(f"{OUT}/pairs_variants.csv", index=False)
    # 2) отбор пар
    rows = []
    for cmin in (0.4, 0.6, 0.8):
        for tmax in (-2.5, -3.5):
            for sec in ("любой", "один", "разные"):
                g = B[(B["корр"] >= cmin) & (B["t-стат"] <= tmax)]
                if sec != "любой":
                    g = g[g["сектор"] == sec]
                if len(g) < 20:
                    continue
                r = {"корр ≥": cmin, "t ≤": tmax, "сектор": sec, "сделок": len(g), "средний %": round(g["итог %"].mean(), 3),
                     "в плюсе %": round((g["итог %"] > 0).mean() * 100)}
                for y in (2024, 2025, 2026):
                    r[str(y)] = round(g[g["год"] == y]["итог %"].mean(), 3)
                rows.append(r)
    out += [f"## 2. Какие пары лучше (вариант сделки {bestv})", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 3) по годам и месяцам, серии
    Bs = B.sort_values("t")
    Bs["м"] = pd.to_datetime(Bs["t"], unit="ms").dt.to_period("M")
    mon = Bs.groupby("м")["итог %"].agg(сделок="size", сумма="sum", средний="mean", в_плюсе=lambda v: (v > 0).mean() * 100)
    out += [f"## 3. Лучший вариант по месяцам ({bestv})", "", f"Серия минусов подряд: {streak(Bs['итог %'])}.", "",
            mon.round(2).to_markdown(), ""]
    # 4) полупериод и z на входе
    for col, bins in (("полупериод", [0, 3, 7, 14, 30]), ("z", [-99, -3, -2.5, -2, 0, 2, 2.5, 3, 99])):
        g = B.assign(к=pd.cut(B[col], bins)).groupby("к", observed=True)["итог %"].agg(["size", "mean"]).round(3)
        out += [f"## {col} (лучший вариант)", "", g.to_markdown(), ""]
    # 5) примеры пар
    top = B.groupby(["A", "B"])["итог %"].agg(сделок="size", сумма="sum").sort_values("сумма")
    out += ["## Лучшие пары", "", top.tail(15).round(1).to_markdown(), "", "## Худшие пары", "",
            top.head(10).round(1).to_markdown(), ""]
    sec_known = sum(1 for p in plist if p["сектор"] != "нет данных")
    out += [f"Секторы CoinGecko найдены для {sec_known} из {len(plist)} пар (обе монеты с категорией).", ""]
    with open(f"{OUT}/pairs_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:50]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
