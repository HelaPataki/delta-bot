"""
Шорт отскока на закрытии шортов (медвежий рынок): альта отскочила от дна, а OI за время отскока не вырос —
рост дали откупающиеся шорты, свежих лонгов нет. Январь 2022 — ноябрь 2026.

Сигнал (проверка на закрытии каждой 4h-свечи по биржевой сетке, только прошлое):
  • дно — минимум часовых свечей за последние 24 ч (до закрытия этой 4h-свечи включительно);
  • отскок = закрытие / дно − 1 ≥ +8%;
  • до дна монета падала: цена дна к закрытию за 7 дней до дна ≤ −5%;
  • биткоин ниже своей средней за 30 дней (по 4h-закрытиям до момента входа);
  • оборот монеты за 24 ч ≥ $5M; у монеты не чаще раза в сутки.
Вход — открытие следующего часа (= закрытие 4h-свечи), шорт. Записываются признаки на момент входа, а фильтр
«OI не вырос» и пороги выбираются уже в сводке (MODE=combine), чтобы было видно, что он даёт.
Признаки: отскок %, OI за отскок (от часа дна до входа) и за 24 ч, последняя выплата фандинга, толпа и топы L/S,
цена 7 и 30 дней до дна, оборот, капа (по нынешнему предложению — только признак), BTC к средней 30д, BTC 7д.
Сделки — часовые свечи, стоп / тейк по цене (если в одном часе оба — стоп), комиссия 0,1%, фандинг за время сделки:
  стоп 6/8/10/15 % и «над хаем отскока +1%» × тейк 8/10/15/20 × 24 / 72 / 168 ч.
Подбор правил — на 2022–2024, проверка — 2025–2026 (как раньше).
Ноябрь 2026: если месячного архива ещё нет, свечи берутся из дневных файлов; фандинг за ноябрь может отсутствовать.
MODE=prep → MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import json
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import spike1h as S1  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/bounce_short"
H, D = 3600 * 1000, 24 * 3600 * 1000
T0 = pd.Timestamp("2022-01-01").value // 10**6
T1 = pd.Timestamp("2026-12-01").value // 10**6
D0, D1 = dt.date(2021, 11, 1), dt.date(2026, 11, 30)
BOUNCE_MIN, DROP7_MAX, TURN_MIN = 8.0, -5.0, 5.0
STOPS, TAKES, HOLDS = (6, 8, 10, 15, "хай"), (8, 10, 15, 20), (24, 72, 168)
MAIN = "хай/10/72"
YEARS = (2022, 2023, 2024, 2025, 2026)


def kl_full(sym):
    """1h-свечи D0..D1; если месячного файла за последний месяц ещё нет — дневные файлы."""
    k = PL.klines_any("um", sym, D0, D1)
    last_m = dt.date(D1.year, D1.month, 1)
    if k is not None and len(k) and k.open_time.max() >= pd.Timestamp(last_m).value // 10**6:
        return k
    urls, d = [], last_m
    while d <= D1:
        urls.append(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
        d += dt.timedelta(days=1)
    fr = [f for f in map(PL.zip_csv, urls) if f is not None]
    if fr:
        x = pd.concat(fr)
        x = x[pd.to_numeric(x.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
        x.columns = Hst.COLS
        k = x if k is None else pd.concat([k, x])
    if k is None or not len(k):
        return None
    return k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def btc_regime():
    b = Hst.load_klines("BTCUSDT", "4h")
    bt = b.open_time.to_numpy().astype(np.int64) + 4 * H          # время ЗАКРЫТИЯ свечи
    bc = b.close.to_numpy(float)
    ma = pd.Series(bc).rolling(180).mean().to_numpy()             # 30 дней × 6 свечей
    return bt, bc, ma


def coin(sym, cap_now, spot, btc):
    k = kl_full(sym)
    if k is None or len(k) < 24 * 40:
        return []
    t = k.open_time.to_numpy().astype(np.int64)
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    bt, bc, bma = btc
    ev, last = [], -10**18
    for i in range(24 * 31, len(t) - 1):
        te = t[i] + H                                            # закрытие часа i
        if te % (4 * H) or te < T0 or te >= T1 or te - last < D:
            continue
        if t[i + 1] != te or t[i - 23] != te - 24 * H:
            continue
        w0 = i - 23
        m = w0 + int(np.argmin(l[w0:i + 1]))
        if l[m] <= 0 or m < 24 * 30:
            continue
        bounce = (c[i] / l[m] - 1) * 100
        if bounce < BOUNCE_MIN:
            continue
        drop7 = (l[m] / c[m - 168] - 1) * 100
        if drop7 > DROP7_MAX:
            continue
        turn = qv[i - 23:i + 1].sum() / 1e6
        if turn < TURN_MIN:
            continue
        q = int(np.searchsorted(bt, te, side="right")) - 1           # последняя BTC-свеча, закрытая к входу
        if q < 180 or not bc[q] < bma[q]:
            continue
        last = te
        ev.append((i, m, te, bounce, drop7, turn, q))
    if not ev:
        return []
    f = PF.funding_full(sym)
    days = set()
    for i, m, te, *_ in ev:
        for x in (t[m], te - D, te):
            d_ = dt.datetime.fromtimestamp(int(x) / 1000, dt.timezone.utc).date()
            days |= {d_, d_ - dt.timedelta(days=1)}
    met = PL.metrics(sym, days)
    OI, LS, TOP = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    capk = cap_now / c[-1] if cap_now else np.nan
    rows = []
    for i, m, te, bounce, drop7, turn, q in ev:
        j, e = i + 1, o[i + 1]
        if j + 24 > len(t):
            continue
        hi = h[m:i + 1].max()
        r = {"symbol": sym, "t": int(te), "отскок %": bounce, "часов от дна": (te - t[m]) / H,
             "цена от хая отскока %": (e / hi - 1) * 100, "цена 7д до дна %": drop7,
             "цена 30д до дна %": (l[m] / c[m - 720] - 1) * 100 if m >= 720 else np.nan,
             "оборот 24ч $M": turn, "капа $M": capk * e / 1e6 if capk == capk else np.nan,
             "спот": Hst.base_asset(sym) in spot,
             "BTC к средней 30д %": (bc[q] / bma[q] - 1) * 100,
             "BTC 7д %": (bc[q] / bc[q - 42] - 1) * 100}
        oi_e, oi_m, oi_24 = OI.at(te, 2 * H), OI.at(t[m] + H, 2 * H), OI.at(te - D, 2 * H)
        r["OI за отскок %"] = (oi_e / oi_m - 1) * 100 if oi_m == oi_m and oi_m and oi_e == oi_e else np.nan
        r["OI за 24ч %"] = (oi_e / oi_24 - 1) * 100 if oi_24 == oi_24 and oi_24 and oi_e == oi_e else np.nan
        l0, l24 = LS.at(te, 2 * H), LS.at(te - D, 2 * H)
        r["толпа L/S"], r["толпа за 24ч изм."] = l0, l0 - l24
        r["топы L/S"] = TOP.at(te, 2 * H)
        fp = f[f.t <= te] if f is not None and len(f) else None
        r["фандинг выплата %"] = float(fp.rate.iloc[-1]) * 100 if fp is not None and len(fp) else np.nan
        r["стоп над хаем %"] = (hi / e - 1) * 100 + 1
        n_left = len(t) - j
        for st in STOPS:
            sv = r["стоп над хаем %"] if st == "хай" else st
            for tk in TAKES:
                for n in HOLDS:
                    if n > n_left:
                        continue
                    v, jx = S1.sim_x(o, h, l, c, j, e, -1, sv, tk, n)
                    key = f"{st}/{tk}/{n}"
                    r[key] = round(v + S1.fund_pnl(f, te - 1, int(t[jx]) + H, -1), 3)
                    if key == MAIN:
                        r["выход"] = int(t[jx]) + H
        rows.append(r)
    return rows


def prep():
    import liq_cap as LC
    import liq_fade_feat as LF
    os.makedirs(DIR, exist_ok=True)
    json.dump(LC.caps_with_fallback(), open(f"{DIR}/caps.json", "w"))
    json.dump(sorted(LF.spot_bases()), open(f"{DIR}/spot.json", "w"))


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    caps = json.load(open(f"{DIR}/caps.json")) if os.path.exists(f"{DIR}/caps.json") else {}
    spot = set(json.load(open(f"{DIR}/spot.json"))) if os.path.exists(f"{DIR}/spot.json") else set()
    btc = btc_regime()
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI
            and not s.startswith(("BTC", "USDC", "ETHUSDT"))][k_::n_]
    rows = []
    for n, s in enumerate(syms):
        try:
            rows += coin(s, caps.get(Hst.base_asset(s), 0), spot, btc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: сигналов {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


# ---------------- сводка ----------------
def pc(v):
    return "—" if v != v else f"{v:+.2f}%"


def win(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


def cell(x, col):
    x = x[col].dropna()
    return f"{pc(x.mean())} ({win(x)}, {len(x)})" if len(x) else "—"


FEATS = ["отскок %", "часов от дна", "цена от хая отскока %", "OI за отскок %", "OI за 24ч %", "фандинг выплата %",
         "толпа L/S", "толпа за 24ч изм.", "топы L/S", "цена 7д до дна %", "цена 30д до дна %", "оборот 24ч $M",
         "капа $M", "спот", "BTC к средней 30д %", "BTC 7д %", "стоп над хаем %"]


def combine():
    fs = []
    for p in glob.glob(f"{DIR}/parts/*.csv.gz"):
        try:
            x = pd.read_csv(p)
            if len(x):
                fs.append(x)
        except pd.errors.EmptyDataError:
            pass
    d = pd.concat(fs, ignore_index=True).replace([np.inf, -np.inf], np.nan).copy()
    d["спот"] = d["спот"].map(lambda x: str(x).strip().lower() in ("true", "1", "1.0"))
    d["год"] = pd.to_datetime(d.t, unit="ms").dt.year
    d.to_csv(f"{DIR}/bounce_short_trades.csv.gz", index=False)
    grid = [c_ for c_ in d.columns if c_.count("/") == 2]
    oi = d["OI за отскок %"]
    out = ["# Шорт отскока на закрытии шортов (биткоин ниже средней 30д)", "",
           "Результат — % цены на сделку с комиссией и фандингом; в скобках — доля в плюсе и число сделок. "
           f"Основной вариант {MAIN}: стоп над хаем отскока +1%, тейк 10%, до 72 ч. 2022–2024 — подбор, 2025–2026 — проверка.", ""]
    # 1) OI за отскок × сила отскока
    rows = []
    for ol, om in (("OI ≤ −10%", oi <= -10), ("OI −10…−3%", (oi > -10) & (oi <= -3)), ("OI −3…0%", (oi > -3) & (oi <= 0)),
                   ("OI 0…+10%", (oi > 0) & (oi <= 10)), ("OI > +10%", oi > 10), ("OI ≤ 0 (всё)", oi <= 0), ("все", oi.notna() | oi.isna())):
        for bl, bm in (("8–12%", d["отскок %"] < 12), ("12–20%", (d["отскок %"] >= 12) & (d["отскок %"] < 20)),
                       ("≥ 20%", d["отскок %"] >= 20), ("все", d["отскок %"] > 0)):
            x0 = d[om & bm]
            rows.append({"OI за отскок": ol, "отскок": bl, **{str(y): cell(x0[x0["год"] == y], MAIN) for y in YEARS}})
    out += [f"## {MAIN} по OI за время отскока и силе отскока", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 2) сетка для OI ≤ 0
    g0 = d[oi <= 0]
    rk = []
    for col in grid:
        a = {y: g0[g0["год"] == y][col].dropna() for y in YEARS}
        old = g0[g0["год"] <= 2024][col].dropna()
        new = g0[g0["год"] >= 2025][col].dropna()
        rk.append({"стоп/тейк/часов": col, "2022–24": f"{pc(old.mean())} ({win(old)})", "2025–26": f"{pc(new.mean())} ({win(new)})",
                   **{str(y): f"{pc(a[y].mean())} ({win(a[y])})" for y in YEARS},
                   "_s": min(a[y].mean() for y in (2022, 2023, 2024) if len(a[y]))})
    rk = pd.DataFrame(rk).sort_values("_s", ascending=False).drop(columns="_s")
    out += ["## OI за отскок ≤ 0: все варианты стоп / тейк / срок (сверху — лучшие по худшему году 2022–24)", "",
            rk.to_markdown(index=False), ""]
    # 3) признаки по группам (OI ≤ 0)
    out += ["## OI за отскок ≤ 0: признаки по группам (границы — четверти), " + MAIN, ""]
    for f_ in FEATS:
        v = g0[f_]
        if v.dropna().nunique() < 2:
            continue
        if v.dtype == bool or v.dropna().nunique() <= 3:
            grp = [(f"{u}", v == u) for u in sorted(v.dropna().unique())]
        else:
            qs = np.unique(np.nanquantile(v.astype(float), [0, .25, .5, .75, 1]))
            qs[0], qs[-1] = -np.inf, np.inf
            grp = [(f"{a:.3g} … {b:.3g}".replace("-inf", "−∞").replace("inf", "∞"), (v > a) & (v <= b)) for a, b in zip(qs[:-1], qs[1:])]
        rows = []
        for lab, mm in grp:
            x = g0[mm]
            rows.append({f_: lab, "2022–24": cell(x[x["год"] <= 2024], MAIN), "2025–26": cell(x[x["год"] >= 2025], MAIN)})
        out += [f"### {f_}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # 4) по месяцам (OI ≤ 0) — видно, в какие периоды работает
    g0 = g0.assign(м=pd.to_datetime(g0.t, unit="ms").dt.to_period("M").astype(str))
    mo = g0.groupby("м")[MAIN].agg(["count", "mean", lambda s: (s > 0).mean() * 100]).round(1)
    mo.columns = ["сделок", "в среднем %", "в плюсе %"]
    out += ["## OI за отскок ≤ 0, по месяцам", "", mo.to_markdown(), ""]
    open(f"{DIR}/bounce_short_summary.md", "w").write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
