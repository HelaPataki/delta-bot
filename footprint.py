"""
Кластеры (footprint): бид/аск на каждом уровне цены внутри свечи. Проверка трёх классических паттернов (05.12.2026).

ДАННЫЕ: все сделки (aggTrades) из архива Binance, фьючерсы USDT, 2025-01-01 … 2026-11-30, 16 ликвидных альтов.
  Аск = купили по рынку, бид = продали по рынку (в $). Свечи 1h (шаг уровня 0,1% цены открытия) и 4h (шаг 0,2%).
ПАТТЕРНЫ (по закрытой свече; «вход» — цена закрытия):
  1) ПОГЛОЩЕНИЕ у экстремума. Внизу свечи (нижние 25% диапазона) рыночных продаж ≥ 2× покупок и это ≥ 25% объёма
     свечи, а свеча закрылась в верхней половине → ЛОНГ (продавцов «съели»). Зеркально наверху → ШОРТ.
  2) ЛЕСЕНКА ИМБАЛАНСОВ (диагональ, как в ATAS): ≥ 3 уровня подряд, где аск уровня ≥ 3× бида уровнем ниже → ЛОНГ
     (продолжение); бид ≥ 3× аска уровнем выше → ШОРТ. Вариант: и объём свечи ≥ 1,5× медианы 24 свечей.
  3) НЕЗАВЕРШЁННЫЙ АУКЦИОН: ровно по цене хая (лоя) свечи были сделки с обеих сторон. Вопрос: возвращается ли цена к этому хаю
     (лою) чаще, чем к «завершённому» (на крайнем уровне торговала одна сторона)? Окно 24 ч.
ИТОГ для 1) и 2): что цена сделала сначала — +X% или −X% в сторону сделки (X = 1 / 2 / 3%, окно 24 ч),
  в сравнении с ФОНОМ (все свечи этой монеты в ту же сторону), и сделка 1:1 с комиссией 0,1%.
  Перевес засчитываем, только если он держится в 2025 и 2026 и у большинства монет.
MODE=coin (SYMBOL) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import io
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst

OUT = "results/footprint"
SYMBOLS = ["LINKUSDT", "AVAXUSDT", "DOTUSDT", "LTCUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
           "INJUSDT", "TIAUSDT", "SEIUSDT", "WIFUSDT", "FETUSDT", "ONDOUSDT", "ENAUSDT", "AAVEUSDT"]
D0 = dt.date.fromisoformat(os.environ.get("FROM", "2025-01-01"))
D1 = dt.date.fromisoformat(os.environ.get("TO", "2026-11-30"))
TFS = {"1h": (3_600_000, 0.001), "4h": (14_400_000, 0.002)}
XS = (1, 2, 3)
FEE = 0.1


def day_trades(sym, d):
    url = f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{sym}/{sym}-aggTrades-{d:%Y-%m-%d}.zip"
    r = Hst.get(url)
    if r is None or r.status_code != 200:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        with z.open(z.namelist()[0]) as f:
            df = pd.read_csv(f, header=None, usecols=[1, 2, 5, 6], names=["p", "q", "t", "m"], dtype=str)
    df = df[pd.to_numeric(df.p, errors="coerce").notna()]
    p = df.p.astype(float).to_numpy()
    q = df.q.astype(float).to_numpy()
    t = df.t.astype("int64").to_numpy()
    if t.max() > 10**14:                       # микросекунды
        t = t // 1000
    m = df.m.str.lower().eq("true").to_numpy()  # True: покупатель — мейкер → агрессор продавец (бид)
    return p, p * q, t, m


def candle_feats(p, usd, m, step_pct):
    o, c, hi, lo = p[0], p[-1], p.max(), p.min()
    step = o * step_pct
    lv = np.floor(p / step).astype(np.int64)
    base = lv.min()
    n = int(lv.max() - base + 1)
    bid = np.bincount(lv - base, weights=usd * m, minlength=n)
    ask = np.bincount(lv - base, weights=usd * ~m, minlength=n)
    vol = bid.sum() + ask.sum()
    rng = hi - lo
    r = {"o": o, "h": hi, "l": lo, "c": c, "vol": vol, "delta": ask.sum() - bid.sum(), "уровней": n}
    if rng <= 0 or vol <= 0 or n < 4:
        r.update(abs_low=False, abs_high=False, stack_up=0, stack_dn=0, unf_high=False, unf_low=False)
        return r
    k = max(1, int(round(n * 0.25)))
    bl, al = bid[:k].sum(), ask[:k].sum()
    bh, ah = bid[-k:].sum(), ask[-k:].sum()
    pos = (c - lo) / rng
    r["abs_low"] = bool(bl >= 2 * al and bl >= 0.25 * vol and pos >= 0.5)
    r["abs_high"] = bool(ah >= 2 * bh and ah >= 0.25 * vol and pos <= 0.5)
    up = (ask[1:] >= 3 * bid[:-1]) & (ask[1:] > 0)        # диагональ: аск уровня vs бид уровнем ниже
    dn = (bid[:-1] >= 3 * ask[1:]) & (bid[:-1] > 0)       # бид уровня vs аск уровнем выше

    def run(x):
        best = cur = 0
        for v in x:
            cur = cur + 1 if v else 0
            best = max(best, cur)
        return best

    r["stack_up"], r["stack_dn"] = run(up), run(dn)
    mh, ml = p == hi, p == lo                              # сделки ровно по цене хая / лоя (тиковый уровень)
    r["unf_high"] = bool(m[mh].any() and (~m[mh]).any())
    r["unf_low"] = bool(m[ml].any() and (~m[ml]).any())
    return r


def day_rows(sym, d):
    x = day_trades(sym, d)
    if x is None:
        return []
    p, usd, t, m = x
    rows = []
    for tf, (ms, sp) in TFS.items():
        key = t // ms
        cut = np.flatnonzero(np.diff(key)) + 1
        for a, b in zip(np.r_[0, cut], np.r_[cut, len(t)]):
            if b - a < 20:
                continue
            r = candle_feats(p[a:b], usd[a:b], m[a:b], sp)
            r.update(symbol=sym, tf=tf, t=int(key[a] * ms))
            rows.append(r)
    return rows


def run_coin():
    sym = os.environ["SYMBOL"]
    days = [D0 + dt.timedelta(days=i) for i in range((D1 - D0).days + 1)]
    R = []
    with ThreadPoolExecutor(4) as ex:
        for n, rows in enumerate(ex.map(lambda d: day_rows(sym, d), days)):
            R += rows
            if n % 50 == 0:
                print(sym, n, "/", len(days), flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/{sym}.csv.gz", index=False)


def outcomes(g, hz):
    """Для каждой свечи: что сначала — +X% или −X% от close за hz свечей (в сторону лонга); возврат к хаю/лою."""
    g = g.sort_values("t").reset_index(drop=True)
    h, l, c = g.h.to_numpy(), g.l.to_numpy(), g.c.to_numpy()
    n = len(g)
    res = {f"first{X}": np.full(n, np.nan) for X in XS}     # +1 = сначала вверх, −1 = сначала вниз, 0 = никуда
    back_h, back_l = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n - 1):
        hh, ll = h[i + 1:i + 1 + hz], l[i + 1:i + 1 + hz]
        if len(hh) < hz:
            continue
        for X in XS:
            iu = np.flatnonzero(hh >= c[i] * (1 + X / 100))
            idn = np.flatnonzero(ll <= c[i] * (1 - X / 100))
            a = iu[0] if len(iu) else 10**6
            b = idn[0] if len(idn) else 10**6
            res[f"first{X}"][i] = 0 if a == b == 10**6 else (1 if a < b else (-1 if b < a else np.nan))
        back_h[i] = float(hh.max() >= h[i])
        back_l[i] = float(ll.min() <= l[i])
    for k, v in res.items():
        g[k] = v
    g["back_h"], g["back_l"] = back_h, back_l
    g["vol_med24"] = g.vol.rolling(24, min_periods=12).median().shift(1)
    return g


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/*.csv.gz"))
    parts = []
    for (sym, tf), g in A.groupby(["symbol", "tf"]):
        parts.append(outcomes(g, 24 if tf == "1h" else 6))
    A = pd.concat(parts, ignore_index=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    A["объём ≥1,5×"] = A.vol >= 1.5 * A.vol_med24

    events = {
        "поглощение внизу → лонг": (A.abs_low, 1),
        "поглощение вверху → шорт": (A.abs_high, -1),
        "лесенка ≥3 вверх → лонг": (A.stack_up >= 3, 1),
        "лесенка ≥3 вниз → шорт": (A.stack_dn >= 3, -1),
        "лесенка ≥3 вверх + объём → лонг": ((A.stack_up >= 3) & A["объём ≥1,5×"], 1),
        "лесенка ≥3 вниз + объём → шорт": ((A.stack_dn >= 3) & A["объём ≥1,5×"], -1),
        "лесенка ≥5 вверх → лонг": (A.stack_up >= 5, 1),
        "лесенка ≥5 вниз → шорт": (A.stack_dn >= 5, -1),
    }
    out = ["# Кластеры (footprint): поглощение, лесенка имбалансов, незавершённый аукцион", "", __doc__.strip(), "",
           f"Свечей: 1h {int((A.tf == '1h').sum())}, 4h {int((A.tf == '4h').sum())}; монет: {A.symbol.nunique()}.", "",
           "«в нашу сторону» — доля случаев, когда цена сначала прошла +X% в сторону сделки (из тех, где дошла куда-то);",
           "«фон» — то же для всех свечей этих монет в ту же сторону; «перевес» — разница, п.п.;",
           "«1:1 ср. %» — средний итог сделки тейк X / стоп X с комиссией 0,1%; «монет с перевесом» — у скольких из 16 перевес > 0.", ""]
    for tf in ("1h", "4h"):
        rows = []
        for name, (mask, side) in events.items():
            for yr in ("все", "2025", "2026"):
                base = A[(A.tf == tf) & ((A["год"] == yr) if yr != "все" else True)]
                ev = base[mask.loc[base.index]]
                r = {"паттерн": name, "год": yr, "n": len(ev)}
                for X in XS:
                    f_ev = ev[f"first{X}"].dropna()
                    f_ev = f_ev[f_ev != 0]
                    f_bs = base[f"first{X}"].dropna()
                    f_bs = f_bs[f_bs != 0]
                    w = (f_ev == side).mean() if len(f_ev) else np.nan
                    wb = (f_bs == side).mean() if len(f_bs) else np.nan
                    r[f"±{X}%: в нашу сторону"] = f"{w * 100:.0f}%" if w == w else ""
                    r[f"±{X}%: перевес п.п."] = round((w - wb) * 100, 1) if w == w else np.nan
                    tr = ev[f"first{X}"].dropna()
                    r[f"±{X}%: 1:1 ср. %"] = round(((tr == side) * X - (tr == -side) * X - FEE).mean(), 3) if len(tr) else np.nan
                if yr == "все":
                    cnt = 0
                    for s_, gs in base.groupby("symbol"):
                        e_ = gs[mask.loc[gs.index]]["first2"].dropna()
                        e_ = e_[e_ != 0]
                        b_ = gs["first2"].dropna()
                        b_ = b_[b_ != 0]
                        if len(e_) >= 10 and ((e_ == side).mean() - (b_ == side).mean()) > 0:
                            cnt += 1
                    r["монет с перевесом (±2%)"] = cnt
                rows.append(r)
        out += [f"## {tf}: поглощение и лесенка имбалансов", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for yr in ("все", "2025", "2026"):
            b = A[(A.tf == tf) & ((A["год"] == yr) if yr != "все" else True)]
            for side, col, back in (("хай", "unf_high", "back_h"), ("лой", "unf_low", "back_l")):
                u = b[b[col] == True][back].dropna()   # noqa: E712
                f = b[b[col] == False][back].dropna()  # noqa: E712
                rows.append({"год": yr, "экстремум": side, "незавершённых": len(u),
                             "вернулась (незаверш.)": f"{u.mean() * 100:.0f}%" if len(u) else "",
                             "завершённых": len(f), "вернулась (заверш.)": f"{f.mean() * 100:.0f}%" if len(f) else "",
                             "разница п.п.": round((u.mean() - f.mean()) * 100, 1) if len(u) and len(f) else np.nan})
        out += [f"## {tf}: незавершённый аукцион — возврат к хаю / лою за 24 ч", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        cnt = A[A.tf == tf].groupby("symbol").size()
        out += [f"Свечей {tf} по монетам: " + ", ".join(f"{k.replace('USDT', '')} {v}" for k, v in cnt.items()), ""]
    os.makedirs(OUT, exist_ok=True)
    A.drop(columns=[c for c in A.columns if c.startswith("first")] + ["back_h", "back_l"]).to_csv(
        f"{OUT}/footprint_candles.csv.gz", index=False)
    with open(f"{OUT}/footprint_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), run_coin)()
