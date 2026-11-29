"""
Медленное сползание: что видно у монеты ДО того, как она тихо уходит вниз, ни разу не дав роста.

Идея: искать не «что толкает вниз», а отсутствие топлива для пампа (вспышки фандинга, толпа в шортах, всплески объёма)
плюс признаки «толпа в лонгах и усредняется».

Моменты: каждая монета раз в 7 дней в 00:00 UTC (02:00 Киев зимой), с 2022 года, если оборот за 7 дней ≥ $1M в сутки.
ИСХОД за 21 день от момента (вход — открытие 4h-свечи в этот момент):
  «сползание» — цена дошла до −15% раньше, чем выросла на +10%;
  «рост» — наоборот (+10% раньше −15%); «ничего» — ни то ни другое.
  Шорт-сделки (комиссия 0,1%, фандинг не учтён, если в свече стоп и тейк — стоп): стоп 8/10/15/20 × тейк 10/15/20/30 × 14/21 дн.
ПРИЗНАКИ (только данные до момента):
  цена: за 7 / 30 / 90 дней, от хая 90 дней, к средней 30 дней, нижний максимум (хай 10 дн. к хаю 20 дн. до них),
    ширина диапазона 7 дней, дней с листинга, дней с последнего пампа (+50% от минимума 7 дней);
  объём: 7 дней к 30 дням до них, оборот в сутки, доля агрессивных покупок за 7 дней;
  фандинг: средний 7 / 30 дней (% за 8 ч), вспышек за 30 дней, отрицательных выплат за 7 дней, интервал 4 / 8 ч;
  позиции (metrics Binance): OI за 7 / 30 дней, толпа (L/S всех аккаунтов) и её изменение за 7 дней,
    топ-трейдеры (позиции) и изменение, топы − толпа;
  рынок: BTC за 7 / 30 дней.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-09-01"
import funding_entry as FE  # noqa: E402
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/slide_before"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
FEE = 0.1
DN, UPL, HZ = 0.15, 0.10, 21
STOPS, TAKES, DAYS = (8, 10, 15, 20), (10, 15, 20, 30), (14, 21)
MAIN = "10/15/21"


def short_grid(o, h, l, c, i):
    e = o[i]
    n = HZ * 6
    up, dn = h[i:i + n] / e * 100 - 100, 100 - l[i:i + n] / e * 100
    r = {}
    for st in STOPS:
        hs = np.flatnonzero(up >= st)
        for tk in TAKES:
            ht = np.flatnonzero(dn >= tk)
            for d in DAYS:
                m = d * 6
                si = hs[hs < m][0] if (hs < m).any() else 10**9
                ti = ht[ht < m][0] if (ht < m).any() else 10**9
                if si <= ti and si < 10**9:
                    v = -st
                elif ti < 10**9:
                    v = tk
                else:
                    v = (1 - c[i + m - 1] / e) * 100
                r[f"{st}/{tk}/{d}"] = v - FEE
    a = np.flatnonzero(l[i:i + n] <= e * (1 - DN))
    b = np.flatnonzero(h[i:i + n] >= e * (1 + UPL))
    ia = a[0] if len(a) else 10**9
    ib = b[0] if len(b) else 10**9
    r["исход"] = "сползание" if ia < ib else ("рост" if ib < 10**9 else "ничего")
    r["за 21д %"] = (c[i + n - 1] / e - 1) * 100
    r["макс рост 21д %"] = float(up.max())
    return r


def coin(sym, btc):
    df = Hst.load_klines(sym, "4h")
    if df is None or len(df) < 700:
        return []
    t = df.open_time.to_numpy().astype(np.int64)
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    qv = df.quote_volume.to_numpy()
    tb = df.taker_buy_quote_volume.to_numpy()
    first = int(t[0])
    # пампы: +50% от минимума 7 дней (закрытие 4h)
    pump_t = []
    lo7 = pd.Series(l).rolling(42, min_periods=1).min().to_numpy()
    last = -10**18
    for i in range(len(c)):
        if c[i] >= lo7[i] * 1.5 and t[i] - last > 30 * D:
            pump_t.append(int(t[i]))
            last = t[i]
    pump_t = np.array(pump_t, dtype=np.int64)
    idx = [i for i in range(540, len(t) - HZ * 6)
           if t[i] >= FROM and t[i] % (7 * D) == (FROM % (7 * D)) and qv[i - 42:i].sum() / 7 >= 1e6]
    if not idx:
        return []
    f = PF.funding_full(sym)
    fl = FE.flashes(f) if f is not None else np.array([], np.int64)
    days = {dt.datetime.fromtimestamp(int(t[i]) / 1000, dt.timezone.utc).date() - dt.timedelta(days=1) for i in idx}
    met = PL.metrics(sym, days)
    OI, LS, TOP = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    bt, bc = btc
    rows = []
    for i in idx:
        t0 = int(t[i])
        r = {"symbol": sym, "t": t0}
        r.update(short_grid(o, h, l, c, i))
        p = c[i - 1]
        r["цена 7д %"] = (p / c[i - 43] - 1) * 100
        r["цена 30д %"] = (p / c[i - 181] - 1) * 100
        r["цена 90д %"] = (p / c[i - 541] - 1) * 100
        r["от хая 90д %"] = (p / h[i - 540:i].max() - 1) * 100
        r["к средней 30д %"] = (p / c[i - 180:i].mean() - 1) * 100
        r["нижний максимум %"] = (h[i - 60:i].max() / h[i - 180:i - 60].max() - 1) * 100
        r["ширина 7д %"] = (h[i - 42:i].max() / l[i - 42:i].min() - 1) * 100
        r["дней с листинга"] = (t0 - first) / D
        prev = pump_t[pump_t < t0]
        r["дней с пампа"] = (t0 - prev[-1]) / D if len(prev) else (t0 - first) / D
        v7, v30 = qv[i - 42:i].sum() / 7, qv[i - 222:i - 42].sum() / 30
        r["объём 7д к 30д"] = v7 / v30 if v30 > 0 else np.nan
        r["оборот в сутки $M"] = v7 / 1e6
        r["покупки 7д %"] = tb[i - 42:i].sum() / qv[i - 42:i].sum() * 100 if qv[i - 42:i].sum() > 0 else np.nan
        if f is not None and len(f):
            x7 = f[(f.t <= t0) & (f.t > t0 - 7 * D)]
            x30 = f[(f.t <= t0) & (f.t > t0 - 30 * D)]
            r["фандинг 7д %"] = x7.rate8.mean() if len(x7) else np.nan
            r["фандинг 30д %"] = x30.rate8.mean() if len(x30) else np.nan
            r["отрицательных 7д"] = int((x7.rate8 < 0).sum())
            r["интервал ч"] = float(x7.hours.iloc[-1]) if len(x7) else np.nan
        r["вспышек 30д"] = int(((fl > t0 - 30 * D) & (fl <= t0)).sum())
        oi0, oi7, oi30 = OI.at(t0, 3 * H), OI.at(t0 - 7 * D, 3 * H), OI.at(t0 - 28 * D, 3 * H)
        r["OI 7д %"] = (oi0 / oi7 - 1) * 100 if oi7 and oi7 == oi7 and oi0 == oi0 else np.nan
        r["OI 30д %"] = (oi0 / oi30 - 1) * 100 if oi30 and oi30 == oi30 and oi0 == oi0 else np.nan
        g0, g7 = LS.at(t0, 3 * H), LS.at(t0 - 7 * D, 3 * H)
        p0, p7 = TOP.at(t0, 3 * H), TOP.at(t0 - 7 * D, 3 * H)
        r["толпа L/S"], r["толпа 7д изм."] = g0, g0 - g7
        r["топы L/S"], r["топы 7д изм."] = p0, p0 - p7
        r["топы − толпа"] = p0 - g0
        j = int(np.searchsorted(bt, t0)) - 1
        if j >= 181:
            r["BTC 7д %"] = (bc[j] / bc[j - 42] - 1) * 100
            r["BTC 30д %"] = (bc[j] / bc[j - 180] - 1) * 100
        rows.append(r)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI
            and not s.startswith(("BTCDOM", "USDC")) and s not in ("BTCUSDT",)][k_::n_]
    b = Hst.load_klines("BTCUSDT", "4h")
    btc = (b.open_time.to_numpy().astype(np.int64), b.close.to_numpy())
    rows = []
    for n, s in enumerate(syms):
        try:
            rows += coin(s, btc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: моментов {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


FEATS = ["цена 7д %", "цена 30д %", "цена 90д %", "от хая 90д %", "к средней 30д %", "нижний максимум %", "ширина 7д %",
         "дней с листинга", "дней с пампа", "объём 7д к 30д", "оборот в сутки $M", "покупки 7д %",
         "фандинг 7д %", "фандинг 30д %", "отрицательных 7д", "вспышек 30д", "OI 7д %", "OI 30д %",
         "толпа L/S", "толпа 7д изм.", "топы L/S", "топы 7д изм.", "топы − толпа", "BTC 7д %", "BTC 30д %"]
PER = ("2022–24", "2025–26")


def combine():
    d = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz") if os.path.getsize(p) > 30],
                  ignore_index=True).copy()
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d["период"] = np.where(d["год"] <= 2024, PER[0], PER[1])
    d["sl"] = d["исход"] == "сползание"
    d["up"] = d["исход"] == "рост"
    d.drop(columns=[c for c in d.columns if c.count("/") == 2 and c != MAIN]).to_csv(f"{DIR}/moments.csv.gz", index=False)
    grid = [c for c in d.columns if c.count("/") == 2]
    base = d.groupby("период")[["sl", "up", MAIN]].mean()
    out = ["# Медленное сползание: что видно до него", "",
           "«Сползание» — за 21 день цена дошла до −15% раньше, чем выросла на +10%; «рост» — наоборот. "
           f"Шорт «{MAIN}» — стоп 10% / тейк 15% / до 21 дня, % цены с комиссией.", "",
           f"Моментов: {len(d)} ({(d['период'] == PER[0]).sum()} в 2022–24, {(d['период'] == PER[1]).sum()} в 2025–26).", "",
           "| период | сползание | рост | шорт 10/15/21 в среднем |", "|:--|--:|--:|--:|"]
    for p in PER:
        if p in base.index:
            out.append(f"| {p} | {base.loc[p, 'sl'] * 100:.0f}% | {base.loc[p, 'up'] * 100:.0f}% | {base.loc[p, MAIN]:+.2f}% |")
    out += ["", "## Каждый признак по 5 группам (границы — по 2022–24)", "",
            "Признак интересен, если крайняя группа заметно выше по «сползанию» и ниже по «росту» в ОБОИХ периодах.", ""]
    early = d[d["период"] == PER[0]]
    cand = []
    for col in FEATS:
        x = early[col].dropna()
        if x.nunique() < 5 or len(x) < 500:
            continue
        qs = np.unique(np.quantile(x, [0, .2, .4, .6, .8, 1]))
        if len(qs) < 3:
            continue
        qs[0], qs[-1] = -np.inf, np.inf
        b = pd.cut(d[col], qs)
        rows = []
        for k, iv in enumerate(b.cat.categories):
            r = {col: f"{iv.left:.3g} … {iv.right:.3g}".replace("-inf", "−∞").replace("inf", "∞")}
            for p in PER:
                g = d[(b == iv) & (d["период"] == p)]
                r[f"n {p}"] = len(g)
                r[f"сполз. {p}"] = f"{g.sl.mean() * 100:.0f}%" if len(g) else "—"
                r[f"рост {p}"] = f"{g.up.mean() * 100:.0f}%" if len(g) else "—"
                r[f"шорт {p}"] = f"{g[MAIN].mean():+.2f}%" if len(g) else "—"
                if len(g) >= 100:
                    cand.append((col, k, iv, p, g.sl.mean() - base.loc[p, "sl"], g[MAIN].mean()))
            rows.append(r)
        out += [f"### {col}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # кандидаты: группы, где шорт лучше базы в обоих периодах
    cd = pd.DataFrame(cand, columns=["col", "k", "iv", "p", "lift", "short"])
    piv = cd.pivot_table(index=["col", "k"], columns="p", values=["lift", "short"], aggfunc="first")
    good = []
    if len(piv):
        for (col, k), r in piv.iterrows():
            try:
                if r[("short", PER[0])] > base.loc[PER[0], MAIN] and r[("short", PER[1])] > base.loc[PER[1], MAIN]:
                    good.append((col, k, r[("short", PER[0])], r[("short", PER[1])]))
            except KeyError:
                continue
    good.sort(key=lambda z: -min(z[2] - base.loc[PER[0], MAIN], z[3] - base.loc[PER[1], MAIN]))
    out += ["## Группы, где шорт лучше среднего в обоих периодах (лучшие 12)", "",
            "| признак | группа (№ из 5) | шорт 2022–24 | шорт 2025–26 |", "|:--|--:|--:|--:|"]
    for col, k, a, b2 in good[:12]:
        out.append(f"| {col} | {k + 1} | {a:+.2f}% | {b2:+.2f}% |")
    out.append("")
    # пары из лучших групп
    masks = {}
    for col, k, _, _ in good[:12]:
        x = early[col].dropna()
        qs = np.unique(np.quantile(x, [0, .2, .4, .6, .8, 1]))
        qs[0], qs[-1] = -np.inf, np.inf
        iv = pd.cut(d[col], qs).cat.categories[k]
        masks[f"{col}: гр.{k + 1}"] = (d[col] > iv.left) & (d[col] <= iv.right)
    pairs = []
    names = list(masks)
    for a_ in range(len(names)):
        for b_ in range(a_ + 1, len(names)):
            if names[a_].split(":")[0] == names[b_].split(":")[0]:
                continue
            m = masks[names[a_]] & masks[names[b_]]
            e, l_ = d[m & (d["период"] == PER[0])], d[m & (d["период"] == PER[1])]
            if len(e) < 80 or len(l_) < 80:
                continue
            pairs.append({"сочетание": names[a_] + " + " + names[b_], "n 22–24": len(e), "n 25–26": len(l_),
                          "сполз. 22–24": e.sl.mean() * 100, "сполз. 25–26": l_.sl.mean() * 100,
                          "рост 22–24": e.up.mean() * 100, "рост 25–26": l_.up.mean() * 100,
                          "шорт 22–24": e[MAIN].mean(), "шорт 25–26": l_[MAIN].mean()})
    if pairs:
        pt = pd.DataFrame(pairs).sort_values("шорт 22–24", ascending=False).head(15)
        for c_ in pt.columns:
            if c_.startswith(("сполз", "рост")):
                pt[c_] = pt[c_].map(lambda v: f"{v:.0f}%")
            elif c_.startswith("шорт"):
                pt[c_] = pt[c_].map(lambda v: f"{v:+.2f}%")
        out += ["## Пары признаков (отбор по 2022–24, проверка 2025–26), лучшие 15", "", pt.to_markdown(index=False), ""]
        # стоп/тейк для лучшей пары
        top = pd.DataFrame(pairs).sort_values("шорт 22–24", ascending=False).iloc[0]["сочетание"]
        a1, a2 = top.split(" + ")
        m = masks[a1] & masks[a2]
        rows = []
        for col in grid:
            st, tk, dd = col.split("/")
            r = {"стоп / тейк / дней": col}
            for p in PER:
                x = d[m & (d["период"] == p)][col]
                r[f"{p} в среднем"], r[f"{p} в плюсе"] = f"{x.mean():+.2f}%", f"{(x > 0).mean() * 100:.0f}%"
            for y in range(2022, 2027):
                x = d[m & (d["год"] == y)][col]
                r[str(y)] = f"{x.mean():+.2f}% ({len(x)})" if len(x) else "—"
            r["_s"] = d[m & (d["период"] == PER[0])][col].mean()
            rows.append(r)
        gt = pd.DataFrame(rows).sort_values("_s", ascending=False).drop(columns="_s").head(12)
        out += [f"## Стоп/тейк для лучшей пары: {top}", "", gt.to_markdown(index=False), ""]
    open(f"{DIR}/slide_before_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
