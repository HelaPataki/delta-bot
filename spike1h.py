"""
Два вопроса про пампы и отрицательный фандинг.

ЧАСТЬ А. «Перевёрнутый» шорт: сигналы нашего шорта (фандинг за 24 ч ≤ −0,2% + OI за 24 ч ≥ +60%, 2025–2026)
  проверяем и как ЛОНГ. Вход — по открытию первого часа после сигнала (сигнал — 15 мин после закрытия 4h-свечи),
  часовые свечи архива, если в одном часе стоп и тейк — стоп, комиссия 0,1%; «+фандинг» — с выплатами фандинга за время сделки.
  Лонг: тейк 4,3 / 7,74 / 15 / 30% × стоп 4,3 / 8 / 15% × 24 / 72 ч; шорт — как у бота (стоп 4,3 / тейк 7,74 / 24 ч), посчитан так же.
  Признаки на момент входа: фандинг за 24 ч, последняя выплата (% за выплату и за 8 ч), интервал фандинга
  и сменился ли он за 3 дня, OI за 24 ч, капа (CoinGecko сейчас × цена тогда / цена сейчас), спот, оборот за 24 ч,
  цена за 24 / 72 ч до входа, толпа и топы L/S.
  Вопрос: при каких условиях лонг выгоднее шорта.

ЧАСТЬ Б. Все часовые и 4-часовые свечи 2026 года (январь–октябрь; ноябрь без фандинга — выкинут), где от открытия до максимума (кончика фитиля) ≥ +30%.
  У монеты не чаще раза в 24 ч. Что дальше:
    закрытие свечи относительно всплеска, пошла ли цена выше кончика (через 1 / 3 / 7 дней, насколько),
    как глубоко и как быстро упала (минимум от кончика за 1 / 3 / 7 дней, часов до возврата к цене открытия всплеска),
    итог: «продолжил» — +10% выше кончика раньше, чем возврат к открытию; «сдулся» — наоборот.
  Фандинг (архив Binance, только полные месяцы — ноября 2026 ещё нет): выплаты за 2 дня до и 7 дней после,
    первая выплата после всплеска (известна в момент выплаты), минимум и максимум, интервал и смена на 1 ч.
  Сделки от первой выплаты после всплеска (это момент, когда фандинг уже виден):
    лонг и шорт, стоп/тейк 10/10, 10/20, 15/30, 20/20, 30/30 × 1 / 3 дня, по группам фандинга этой выплаты.
MODE=prep → MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import json
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2025-12-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/spike1h"
H, D = 3600 * 1000, 24 * 3600 * 1000
FEE = 0.1
Y0 = dt.date(2026, 1, 1)
Y1 = pd.Timestamp("2026-11-01").value // 10**6        # ноябрь выкидываем: фандинга за него в архиве ещё нет
SPIKE = 30.0
PROFILE = (0, 4, 8, 12, 24, 48, 72, 120, 168)   # часов после всплеска


def fund_pnl(f, t0, t1, side):
    """Фандинг за время сделки, % от позиции: лонг получает при отрицательном, платит при положительном."""
    if f is None or not len(f):
        return 0.0
    x = f[(f.t > t0) & (f.t <= t1)]
    return float(-side * x.rate.sum() * 100)


def sim_x(o, h, l, c, i, e, side, st, tk, n):
    """То же, что sim, но ещё и номер свечи выхода."""
    hh, ll = h[i:i + n] / e * 100 - 100, l[i:i + n] / e * 100 - 100
    if side > 0:
        hs, ht = np.flatnonzero(ll <= -st), np.flatnonzero(hh >= tk)
    else:
        hs, ht = np.flatnonzero(hh >= st), np.flatnonzero(ll <= -tk)
    si, ti = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if si <= ti and si < 10**9:
        return -st - FEE, i + si
    if ti < 10**9:
        return tk - FEE, i + ti
    j = min(i + n, len(c)) - 1
    return side * (c[j] / e - 1) * 100 - FEE, j


def sim(o, h, l, c, i, e, side, st, tk, n):
    """Вход по цене e с начала свечи i; n часов."""
    hh, ll = h[i:i + n] / e * 100 - 100, l[i:i + n] / e * 100 - 100
    if side > 0:
        hs, ht = np.flatnonzero(ll <= -st), np.flatnonzero(hh >= tk)
    else:
        hs, ht = np.flatnonzero(hh >= st), np.flatnonzero(ll <= -tk)
    si, ti = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if si <= ti and si < 10**9:
        return -st - FEE
    if ti < 10**9:
        return tk - FEE
    j = min(i + n, len(c)) - 1
    return side * (c[j] / e - 1) * 100 - FEE


def kl(sym, d0, d1):
    k = PL.klines_any("um", sym, d0, d1)
    if k is None or not len(k):
        return None
    return k.sort_values("open_time").drop_duplicates("open_time").reset_index(drop=True)


# ---------------- часть А ----------------
def part_a(sym, g, caps, spot, f):
    out = []
    d0 = dt.datetime.fromtimestamp(int(g.entry_time.min()) / 1000, dt.timezone.utc).date() - dt.timedelta(days=4)
    d1 = dt.datetime.fromtimestamp(int(g.entry_time.max()) / 1000, dt.timezone.utc).date() + dt.timedelta(days=4)
    k = kl(sym, d0, d1)
    if k is None:
        return out
    t = k.open_time.to_numpy().astype(np.int64)
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    days = set()
    for te in g.entry_time:
        x = dt.datetime.fromtimestamp(int(te) / 1000, dt.timezone.utc).date()
        days |= {x, x - dt.timedelta(days=1)}
    met = PL.metrics(sym, days)
    LS, TOP = PL.AsOf(met, "glob"), PL.AsOf(met, "top_pos")
    cap_now = caps.get(Hst.base_asset(sym), 0)
    px_now = None
    if cap_now:
        try:
            kd = Hst.load_klines(sym, "1d")
            px_now = float(kd.close.iloc[-1]) if kd is not None and len(kd) else None
        except Exception:  # noqa: BLE001
            px_now = None
    for r in g.itertuples():
        te = int(r.entry_time)
        i = int(np.searchsorted(t, te))                      # первый полный час после момента сигнала
        if i >= len(t) or i < 72 or i + 72 > len(t) or t[i] - te > 2 * H:
            continue
        e = o[i]
        row = {"symbol": sym, "t": te, "фандинг 24ч %": r.fund24, "OI 24ч %": r.oi_chg24, }
        for side, nm in ((1, "лонг"), (-1, "шорт")):
            for tk in (4.3, 7.74, 15, 30):
                for st in (4.3, 8, 15):
                    for n in (24, 72):
                        row[f"{nm} {tk:g}/{st:g}/{n}"] = sim(o, h, l, c, i, e, side, st, tk, n)
        for side, nm, tk, st, n in ((1, "лонг", 7.74, 4.3, 24), (1, "лонг", 15, 8, 72), (-1, "шорт", 7.74, 4.3, 24)):
            v, j = sim_x(o, h, l, c, i, e, side, st, tk, n)
            row[f"{nm} {tk:g}/{st:g}/{n} +фандинг"] = v + fund_pnl(f, int(t[i]), int(t[j]) + H, side)
        row["цена 24ч до %"] = (e / c[i - 24] - 1) * 100
        row["цена 72ч до %"] = (e / c[i - 72] - 1) * 100
        row["оборот 24ч $M"] = qv[i - 24:i].sum() / 1e6
        row["капа $M"] = cap_now * e / px_now / 1e6 if cap_now and px_now else np.nan
        row["спот"] = Hst.base_asset(sym) in spot
        row["толпа L/S"], row["топы L/S"] = LS.at(te, 3 * H), TOP.at(te, 3 * H)
        if f is not None and len(f):
            x = f[f.t <= te]
            if len(x):
                row["последняя выплата %"] = float(x.rate.iloc[-1]) * 100
                row["последняя за 8ч %"] = float(x.rate8.iloc[-1])
                row["интервал ч"] = float(x.hours.iloc[-1])
                y = x[x.t > te - 3 * D]
                row["интервал сменился за 3д"] = bool(y.hours.nunique() > 1) if len(y) else False
        out.append(row)
    return out


# ---------------- часть Б ----------------
def part_b(sym, f):
    k = kl(sym, Y0 - dt.timedelta(days=3), dt.datetime.now(dt.timezone.utc).date())
    if k is None or len(k) < 100:
        return []
    t = k.open_time.to_numpy().astype(np.int64)
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    y0 = pd.Timestamp(Y0).value // 10**6
    rows = []
    # свечи: 1ч — каждая часовая; 4ч — блоки по 4 часа от 00/04/08/12/16/20 UTC (как на бирже)
    cands = {"1ч": [(i, i) for i in range(48, len(t))],
             "4ч": [(b, b + 3) for b in range(48, len(t) - 3) if t[b] % (4 * H) == 0 and t[b + 3] == t[b] + 3 * H]}
    for tf, lst in cands.items():
        last = -10**18
        for b, i in lst:
            if t[b] < y0 or t[b] >= Y1 or o[b] <= 0 or t[b] - last < D:
                continue
            tip, op = h[b:i + 1].max(), o[b]
            if (tip / op - 1) * 100 < SPIKE:
                continue
            last = t[b]
            rows.append(spike_row(sym, f, tf, t, o, h, l, c, qv, b, i, tip, op))
    return rows


def spike_row(sym, f, tf, t, o, h, l, c, qv, b, i, tip, op):
    if True:
        r = {"symbol": sym, "свеча": tf, "t": int(t[b]), "всплеск %": (tip / op - 1) * 100,
             "закрытие от открытия %": (c[i] / op - 1) * 100, "закрытие от кончика %": (c[i] / tip - 1) * 100,
             "оборот свечи $M": qv[b:i + 1].sum() / 1e6, "оборот 24ч до $M": qv[max(0, b - 24):b].sum() / 1e6,
             "цена 24ч до %": (op / c[b - 24] - 1) * 100 if b >= 24 else np.nan,
             "часов данных после": len(t) - i - 1}
        for dd in (1, 3, 7):
            j = min(len(t), i + 1 + dd * 24)
            if j <= i + 1:
                continue
            r[f"выше кончика за {dd}д %"] = (h[i + 1:j].max() / tip - 1) * 100
            r[f"минимум от кончика за {dd}д %"] = (l[i + 1:j].min() / tip - 1) * 100
            r[f"закрытие через {dd}д от кончика %"] = (c[j - 1] / tip - 1) * 100
        for hh in PROFILE:
            j = i + hh
            if j < len(t):
                r[f"цена +{hh}ч от кончика %"] = (c[j] / tip - 1) * 100
                if f is not None and len(f):
                    x = f[f.t <= t[j] + H]
                    r[f"фандинг +{hh}ч за 8ч %"] = float(x.rate8.iloc[-1]) if len(x) else np.nan
        back = np.flatnonzero(l[i + 1:] <= op)
        r["часов до возврата к открытию"] = int(back[0]) + 1 if len(back) else np.nan
        up = np.flatnonzero(h[i + 1:] >= tip * 1.10)
        ib, iu = (back[0] if len(back) else 10**9), (up[0] if len(up) else 10**9)
        r["итог"] = "продолжил" if iu < ib else ("сдулся" if ib < 10**9 else "ни то ни другое")
        if f is not None and len(f):
            x = f[(f.t > t[i] - 2 * D) & (f.t <= t[i] + 7 * D)]
            before = x[x.t <= t[i]]
            after = x[x.t > t[i]]
            r["фандинг до всплеска %"] = float(before.rate.iloc[-1]) * 100 if len(before) else np.nan
            r["интервал до ч"] = float(before.hours.iloc[-1]) if len(before) else np.nan
            if len(after):
                fp = after.iloc[0]
                r["первая выплата после %"] = float(fp.rate) * 100
                r["первая выплата за 8ч %"] = float(fp.rate8)
                r["часов до первой выплаты"] = (fp.t - t[i]) / H
                r["мин. фандинг 7д %"] = float(after.rate.min()) * 100
                r["мин. фандинг 7д за 8ч %"] = float(after.rate8.min())
                r["дней до мин. фандинга"] = (after.t.iloc[int(after.rate8.argmin())] - t[i]) / D
                r["макс. фандинг 7д %"] = float(after.rate.max()) * 100
                r["интервал стал 1ч"] = bool((after.hours == 1).any())
                r["отрицательных выплат 7д"] = int((after.rate < 0).sum())
                r["выплат 7д"] = len(after)
                r["фандинг по выплатам"] = " ".join(f"{v * 100:+.3f}" for v in after.rate.iloc[:30])
                # сделки от первой выплаты после всплеска
                j = int(np.searchsorted(t, int(fp.t)))
                if j < len(t) and j + 72 <= len(t):
                    e = o[j]
                    r["цена на первой выплате от кончика %"] = (e / tip - 1) * 100
                    for side, nm in ((1, "лонг"), (-1, "шорт")):
                        for st, tk in ((10, 10), (10, 20), (15, 30), (20, 20), (30, 30)):
                            for n in (24, 72):
                                r[f"{nm} {st}/{tk}/{n}"] = sim(o, h, l, c, j, e, side, st, tk, n)
                    for side, nm, st, tk, n in ((1, "лонг", 15, 30, 72), (-1, "шорт", 15, 30, 72), (-1, "шорт", 10, 20, 72)):
                        v, jx = sim_x(o, h, l, c, j, e, side, st, tk, n)
                        r[f"{nm} {st}/{tk}/{n} +фандинг"] = v + fund_pnl(f, int(t[j]) - 1, int(t[jx]) + H, side)
    return r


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
    s = pd.read_csv("results/oi_sim2/oi_sim_trades.csv.gz")
    s = s[s.G1 & (s.fund24 <= -0.2) & (s.oi_chg24 >= 60) & (s.rr == 1.8) & (s.hold_h == 24)].drop_duplicates(["symbol", "open_time"])
    syms = sorted(set(Hst.list_symbols()) - tradfi.TRADFI)
    syms = [x for x in syms if not x.startswith(("BTCDOM", "USDC"))][k_::n_]
    a, b = [], []
    for n, sym in enumerate(syms):
        try:
            f = PF.funding_full(sym)
        except Exception:  # noqa: BLE001
            f = None
        try:
            g = s[s.symbol == sym]
            if len(g):
                a += part_a(sym, g, caps, spot, f)
            b += part_b(sym, f)
        except Exception as e:  # noqa: BLE001
            print(sym, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {sym}: А {len(a)}, Б {len(b)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(a).to_csv(f"{DIR}/parts/a{k_}.csv.gz", index=False)
    pd.DataFrame(b).to_csv(f"{DIR}/parts/b{k_}.csv.gz", index=False)


def _read(x):
    try:
        return pd.read_csv(x)
    except pd.errors.EmptyDataError:
        return None


def rd(p):
    fs = [d for d in (_read(x) for x in glob.glob(f"{DIR}/parts/{p}*.csv.gz")) if d is not None and len(d)]
    return pd.concat(fs, ignore_index=True).replace([np.inf, -np.inf], np.nan).copy() if fs else pd.DataFrame()


def pc(v):
    return "—" if v != v else f"{v:+.2f}%"


def win(s):
    return "—" if not len(s) else f"{(s > 0).mean() * 100:.0f}%"


def qgroups(x, col):
    v = x[col]
    if v.dropna().isin([True, False]).all():
        return [("да", v == True), ("нет", v == False)]  # noqa: E712
    if v.dropna().nunique() <= 5:
        return [(f"{u:g}", v == u) for u in sorted(v.dropna().unique())]
    qs = np.unique(np.nanquantile(v, [0, .25, .5, .75, 1]))
    qs[0], qs[-1] = -np.inf, np.inf
    return [(f"{a:.3g} … {b:.3g}".replace("-inf", "−∞").replace("inf", "∞"), (v > a) & (v <= b)) for a, b in zip(qs[:-1], qs[1:])]


def summary_b(b, tf, tf_name, out):
    b = b.copy()
    b["мес"] = pd.to_datetime(b.t, unit="ms").dt.to_period("M").astype(str)
    out += [f"# Часть Б ({tf}). Всплески +30% за {tf_name} свечу (от открытия до кончика), январь–октябрь 2026", "",
            f"Всплесков: {len(b)} у {b.symbol.nunique()} монет. Фандинг — по {int(b['первая выплата после %'].notna().sum())} "
            "всплескам.", ""]
    tot = b["итог"].value_counts(normalize=True) * 100
    out += ["| что дальше | доля |", "|:--|--:|"] + [f"| {k} | {v:.0f}% |" for k, v in tot.items()] + [""]
    desc = {}
    for col in ["всплеск %", "закрытие от кончика %", "выше кончика за 1д %", "выше кончика за 3д %", "выше кончика за 7д %",
                "минимум от кончика за 1д %", "минимум от кончика за 3д %", "минимум от кончика за 7д %",
                "закрытие через 7д от кончика %", "часов до возврата к открытию"]:
        if col in b:
            v = b[col].dropna()
            desc[col] = f"медиана {v.median():.1f} · четверть {v.quantile(.25):.1f} … {v.quantile(.75):.1f}"
    for th in (0, 10, 30, 50):
        if "выше кончика за 7д %" in b:
            desc[f"обновили кончик на +{th}% за 7 дней"] = f"{(b['выше кончика за 7д %'] > th).mean() * 100:.0f}%"
    if "часов до возврата к открытию" in b:
        v = b["часов до возврата к открытию"]
        for hh in (1, 4, 24, 72, 168):
            desc[f"вернулись к открытию всплеска за {hh} ч"] = f"{(v <= hh).mean() * 100:.0f}%"
    out += ["| показатель | значение |", "|:--|--:|"] + [f"| {k} | {v} |" for k, v in desc.items()] + [""]
    rows = []
    for hh in PROFILE:
        r = {"часов после всплеска": hh}
        for it in ("продолжил", "сдулся", "ни то ни другое"):
            x = b[b["итог"] == it]
            if f"цена +{hh}ч от кончика %" in x and len(x):
                r[f"{it}: цена от кончика"] = f"{x[f'цена +{hh}ч от кончика %'].median():+.1f}%"
                r[f"{it}: фандинг за 8ч"] = f"{x[f'фандинг +{hh}ч за 8ч %'].median():+.3f}%" if f"фандинг +{hh}ч за 8ч %" in x else "—"
        rows.append(r)
    out += ["## Как вели себя цена и фандинг после всплеска (медианы)", "",
            "Цена — от кончика всплеска; фандинг — последняя выплата на тот момент, в пересчёте на 8 ч (норма +0,01%).", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    fb = b[b["первая выплата за 8ч %"].notna()].copy()
    if len(fb):
        out += ["## Фандинг и что дальше", "",
                "Первая выплата после всплеска — её видно в момент выплаты (обычно в пределах 1–8 часов). Сделки — от этого момента.", ""]
        for col, bins, labs in (
                ("первая выплата за 8ч %", [-99, -0.5, -0.1, -0.02, 0.005, 0.02, 99],
                 ["≤ −0,5%", "−0,5…−0,1%", "−0,1…−0,02%", "около нуля", "норма 0,005…0,02%", "> 0,02%"]),
                ("фандинг до всплеска %", [-99, -0.05, 0, 0.005, 0.0101, 99], ["≤ −0,05%", "−0,05…0", "0…0,005%", "норма", "выше нормы"]),
                ("мин. фандинг 7д за 8ч %", [-99, -1, -0.3, -0.1, 0, 99], ["≤ −1%", "−1…−0,3%", "−0,3…−0,1%", "−0,1…0", "не уходил в минус"])):
            g = pd.cut(fb[col], bins, labels=labs)
            rows = []
            for lab in labs:
                x = fb[g == lab]
                if not len(x):
                    continue
                r = {col: lab, "всплесков": len(x), "продолжил": f"{(x['итог'] == 'продолжил').mean() * 100:.0f}%",
                     "сдулся": f"{(x['итог'] == 'сдулся').mean() * 100:.0f}%",
                     "выше кончика за 3д (мед.)": f"{x['выше кончика за 3д %'].median():+.1f}%",
                     "мин. от кончика за 3д (мед.)": f"{x['минимум от кончика за 3д %'].median():+.1f}%"}
                if col == "первая выплата за 8ч %":
                    for cc in ("лонг 10/20/72", "лонг 15/30/72", "лонг 15/30/72 +фандинг", "шорт 10/20/72", "шорт 10/20/72 +фандинг",
                               "шорт 15/30/72", "шорт 15/30/72 +фандинг", "шорт 20/20/72"):
                        if cc in x:
                            r[cc] = f"{pc(x[cc].mean())} ({win(x[cc])})"
                rows.append(r)
            note = " (это видно только задним числом — для понимания, не для входа)" if col.startswith("мин.") else ""
            out += [f"### {col}{note}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        v = fb["интервал стал 1ч"].map(lambda x: str(x).strip().lower() in ("true", "1", "1.0")).astype(bool)
        out += [f"Интервал фандинга стал 1 ч в течение 7 дней: {v.mean() * 100:.0f}% всплесков; у них «продолжил» "
                f"{(fb[v]['итог'] == 'продолжил').mean() * 100:.0f}% против {(fb[~v]['итог'] == 'продолжил').mean() * 100:.0f}%.", ""]
        ex = fb.sort_values("t", ascending=False).head(15)
        ex = ex.assign(время=pd.to_datetime(ex.t, unit="ms").dt.tz_localize("UTC").dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m %H:%M"))
        out += ["## Последние 15 всплесков с фандингом (по выплатам после всплеска, % за выплату)", "",
                ex[["symbol", "время", "всплеск %", "итог", "фандинг по выплатам"]].round(1).to_markdown(index=False), ""]

    return out


def combine():
    out = []
    a = rd("a")
    if len(a):
        a["год"] = pd.to_datetime(a.t, unit="ms").dt.year
        a.to_csv(f"{DIR}/flip_trades.csv.gz", index=False)
        L = "лонг 7.74/4.3/24"
        a["шорт бота %"] = a["шорт 7.74/4.3/24"]
        out += ["# Часть А. Сигналы нашего шорта — а если в лонг?", "",
                f"Сигналов: {len(a)} (2025–2026). Лонг «как у тебя» — тейк 7,74 / стоп 4,3 / 24 ч; шорт бота — стоп 4,3 / тейк 7,74 / 24 ч. "
                "В ячейке: средний % на сделку (доля в плюсе).", ""]
        rows = []
        for col in [c for c in a.columns if c.startswith("лонг ") and not c.endswith("фандинг")]:
            rows.append({"лонг тейк/стоп/часов": col[5:], "все": f"{pc(a[col].mean())} ({win(a[col])})",
                         **{str(y): pc(a[a['год'] == y][col].mean()) for y in (2025, 2026)}})
        rows.sort(key=lambda r: -float(r["все"].split("%")[0]))
        out += [f"Шорт бота для сравнения: {pc(a['шорт бота %'].mean())} ({win(a['шорт бота %'])}); "
                f"с фандингом: шорт {pc(a['шорт 7.74/4.3/24 +фандинг'].mean())}, лонг 7,74/4,3/24 {pc(a['лонг 7.74/4.3/24 +фандинг'].mean())}, "
                f"лонг 15/8/72 {pc(a['лонг 15/8/72 +фандинг'].mean())}.", "",
                "## Лонг: все варианты", "", pd.DataFrame(rows).head(12).to_markdown(index=False), ""]
        feats = ["фандинг 24ч %", "последняя за 8ч %", "последняя выплата %", "интервал ч", "интервал сменился за 3д", "OI 24ч %",
                 "капа $M", "спот", "оборот 24ч $M", "цена 24ч до %", "цена 72ч до %", "толпа L/S", "топы L/S"]
        out += ["## Когда лонг лучше шорта — по признакам", "",
                f"Лонг = {L}; шорт = шорт бота. Группы — четверти по всем сигналам.", ""]
        for col in feats:
            if col not in a or a[col].notna().sum() < 40:
                continue
            rows = []
            for lab, m in qgroups(a, col):
                x = a[m]
                if not len(x):
                    continue
                LF, SF = L + " +фандинг", "шорт 7.74/4.3/24 +фандинг"
                rows.append({col: lab, "сигналов": len(x), "лонг": f"{pc(x[L].mean())} ({win(x[L])})",
                             "лонг +фандинг": pc(x[LF].mean()), "шорт +фандинг": pc(x[SF].mean()),
                             "лонг 15/8/72": f"{pc(x['лонг 15/8/72'].mean())} ({win(x['лонг 15/8/72'])})",
                             "шорт бота": f"{pc(x['шорт бота %'].mean())} ({win(x['шорт бота %'])})",
                             "лонг 2025": pc(x[x['год'] == 2025][L].mean()), "лонг 2026": pc(x[x['год'] == 2026][L].mean())})
            out += [f"### {col}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    b = rd("b")
    if len(b):
        b.to_csv(f"{DIR}/spikes_1h.csv.gz", index=False)
        for tf, nm in (("1ч", "одну часовую"), ("4ч", "одну 4-часовую")):
            if (b["свеча"] == tf).any():
                out = summary_b(b[b["свеча"] == tf], tf, nm, out)
    open(f"{DIR}/spike1h_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
