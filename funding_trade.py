"""
«Мигающий» фандинг как сделка (лонг): сколько таких сигналов было на самом деле и какие стоп/тейк в него влезают.

Вспышка — одиночная выплата фандинга ≥ 0,02% за 8 ч (×2 к норме Binance), до и после которой фандинг нормальный
(< 0,015% за 8 ч). Узнаём о вспышке только на СЛЕДУЮЩЕЙ выплате (когда видно, что фандинг нормализовался) —
это и есть момент сигнала, вход по открытию 4h-свечи, начинающейся в этот момент или позже.

Сигнал N — когда число вспышек у монеты за последние 14 дней дошло до N (N = 1, 3, 6). После сигнала N у монеты
следующий сигнал N не раньше чем через 14 дней.

Для каждой сделки: результат без стопа через 3/7/14/30 дней, максимальный рост и максимальная просадка за 30 дней,
сетка стоп/тейк/дней (если в одной свече задеты и стоп, и тейк — считаем стоп). Комиссия 0,1%, фандинг не учтён.
Для сравнения — «обычные свечи» тех же монет (каждая 30-я 4h-свеча, тот же расчёт).
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-11-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/funding_trade"
H, D = 3600 * 1000, 24 * 3600 * 1000
FROM = pd.Timestamp("2022-01-01").value // 10**6
FEE = 0.1
NS = (1, 3, 6)
HOLD = (3, 7, 14, 30)
STOPS = (5, 10, 15, 20, 30, 0)          # 0 = без стопа
TAKES = (10, 20, 30, 50, 100)
DAYS = (7, 14, 30)
BASE_STEP = 30


def signals(f):
    x = f.copy()
    x["t"] = (x.t // H) * H
    x = x.drop_duplicates("t").reset_index(drop=True)
    hi = (x.rate8 >= PF.X2).to_numpy()
    norm = (x.rate8 < PF.NORM_HI).to_numpy()
    conf = []                                            # (время сигнала, интервал фандинга)
    for i in range(1, len(x) - 1):
        if hi[i] and norm[i - 1] and norm[i + 1]:
            conf.append((int(x.t.iloc[i]), int(x.t.iloc[i + 1]), float(x.hours.iloc[i])))
    out = []
    for n in NS:
        last = -10**18
        for j, (tf, tc, hrs) in enumerate(conf):
            k = sum(1 for a, _, _ in conf[:j + 1] if a > tc - 14 * D)
            if k >= n and tc - last >= 14 * D:
                out.append({"N": n, "t_sig": tc, "интервал ч": hrs})
                last = tc
    return out


def trade(o, h, l, c, i):
    """Вход по open[i]. Возвращает словарь результатов."""
    e = o[i]
    r = {"вход": e}
    n30 = min(len(o), i + 180)
    hh, ll = h[i:n30] / e * 100 - 100, l[i:n30] / e * 100 - 100
    if n30 - i < 180:
        return None
    for d in HOLD:
        r[f"без стопа {d}д"] = c[i + d * 6 - 1] / e * 100 - 100 - FEE
    r["макс рост 30д"] = float(hh.max())
    r["макс просадка 30д"] = float(ll.min())
    r["просадка до макс роста"] = float(ll[:int(hh.argmax()) + 1].min())
    for st in STOPS:
        for tk in TAKES:
            hit_s = np.flatnonzero(ll <= -st) if st else np.array([], int)
            hit_t = np.flatnonzero(hh >= tk)
            for d in DAYS:
                m = d * 6
                s_ = hit_s[hit_s < m]
                t_ = hit_t[hit_t < m]
                si = s_[0] if len(s_) else 10**9
                ti = t_[0] if len(t_) else 10**9
                if si <= ti and si < 10**9:
                    v = -st
                elif ti < 10**9:
                    v = tk
                else:
                    v = c[i + m - 1] / e * 100 - 100
                r[f"{st}/{tk}/{d}"] = v - FEE
    return r


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    rows, base = [], []
    for n, s in enumerate(syms):
        try:
            f = PF.funding_full(s)
            if f is None or len(f) < 50:
                continue
            df = Hst.load_klines(s, "4h")
            if df is None or len(df) < 400:
                continue
            ot = df.open_time.to_numpy().astype(np.int64)
            o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
            for sg in signals(f):
                if sg["t_sig"] < FROM:
                    continue
                i = int(np.searchsorted(ot, sg["t_sig"]))
                if i >= len(ot) or ot[i] - sg["t_sig"] > 8 * H:
                    continue
                r = trade(o, h, l, c, i)
                if r is None:
                    continue
                rows.append({"symbol": s, "t": int(ot[i]), **sg, **r})
            hrs = f.assign(t=(f.t // H) * H)[["t", "hours"]].drop_duplicates("t")
            for i in range(0, len(ot) - 180, BASE_STEP):
                if ot[i] < FROM:
                    continue
                r = trade(o, h, l, c, i)
                if r is None:
                    continue
                j = int(np.searchsorted(hrs.t.to_numpy(), ot[i], side="right")) - 1
                base.append({"symbol": s, "t": int(ot[i]), "интервал ч": float(hrs.hours.iloc[j]) if j >= 0 else np.nan, **r})
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: сделок {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/t{k_}.csv.gz", index=False)
    pd.DataFrame(base).to_csv(f"{DIR}/parts/b{k_}.csv.gz", index=False)


def pct(v, plus=True):
    return "—" if v != v else (f"{v:+.2f}%" if plus else f"{v:.0f}%")


def combine():
    def rd(p):
        fs = [pd.read_csv(x) for x in glob.glob(f"{DIR}/parts/{p}*.csv.gz") if os.path.getsize(x) > 30]
        return pd.concat(fs, ignore_index=True)
    t, b = rd("t").copy(), rd("b").copy()
    for x in (t, b):
        x["год"] = pd.to_datetime(x.t, unit="ms").dt.year
        x["период"] = np.where(x["год"] <= 2024, "2022–24", "2025–26")
        x["инт"] = np.where(x["интервал ч"] <= 4, "4ч", "8ч")
    t.drop(columns=[c for c in t.columns if "/" in c]).to_csv(f"{DIR}/trades.csv.gz", index=False)
    grid_cols = [c for c in t.columns if c.count("/") == 2]
    out = ["# «Мигающий» фандинг как лонг: сколько сигналов и какие стоп/тейк", "",
           "Сигнал N — у монеты за 14 дней набралось N одиночных вспышек фандинга ×2; узнаём на выплате после вспышки, "
           "вход по открытию следующей 4h-свечи. Один сигнал N на монету за 14 дней. Результат — % цены, комиссия 0,1%.", ""]

    # 1. сколько сигналов
    out += ["## Сколько было сигналов", ""]
    cnt = t.groupby(["N", "инт", "год"]).size().unstack("год").fillna(0).astype(int)
    out += [cnt.to_markdown(), ""]
    t["мес"] = pd.to_datetime(t.t, unit="ms").dt.to_period("M")
    for n in NS:
        for iv in ("4ч", "8ч"):
            g = t[(t.N == n) & (t["инт"] == iv) & (t["год"] >= 2025)]
            if len(g):
                pm = g.groupby("мес").size()
                ts = np.sort(g.t.to_numpy())
                conc = max(((ts >= x) & (ts < x + 14 * D)).sum() for x in ts)
                out.append(f"- N={n}, фандинг {iv}, 2025–26: в среднем {pm.mean():.1f} сигнала в месяц "
                           f"(от {pm.min()} до {pm.max()}), одновременно открыто до {conc} сделок при удержании 14 дней.")
    out.append("")

    # 2. без стопа vs обычные свечи
    out += ["## Без стопов и тейков: держать N дней (в среднем / в плюсе), рядом — обычные свечи", ""]
    rows = []
    for n in NS:
        for iv in ("4ч", "8ч"):
            for p in ("2022–24", "2025–26"):
                g = t[(t.N == n) & (t["инт"] == iv) & (t["период"] == p)]
                bb = b[(b["инт"] == iv) & (b["период"] == p)]
                if not len(g):
                    continue
                r = {"сигнал": f"N={n}, {iv}", "период": p, "сделок": len(g)}
                for d in HOLD:
                    col = f"без стопа {d}д"
                    r[f"{d}д"] = f"{pct(g[col].mean())} ({(g[col] > 0).mean() * 100:.0f}%) · обыч. {pct(bb[col].mean())}"
                rows.append(r)
    out += [pd.DataFrame(rows).to_markdown(index=False), ""]

    # 3. MFE / MAE — влезает ли в стоп/тейк
    out += ["## Насколько цена уходит за 30 дней (перцентили по сделкам)", "",
            "«Макс рост» — максимум цены за 30 дней от входа; «просадка до макс роста» — насколько цена падала, пока шла к этому максимуму.", ""]
    rows = []
    for n in NS:
        for iv in ("4ч", "8ч"):
            for p in ("2022–24", "2025–26"):
                g = t[(t.N == n) & (t["инт"] == iv) & (t["период"] == p)]
                bb = b[(b["инт"] == iv) & (b["период"] == p)]
                if len(g) < 10:
                    continue
                r = {"сигнал": f"N={n}, {iv}", "период": p, "сделок": len(g)}
                for q in (25, 50, 75):
                    r[f"рост p{q}"] = f"{np.percentile(g['макс рост 30д'], q):.0f}%"
                r["рост ≥30%"] = f"{(g['макс рост 30д'] >= 30).mean() * 100:.0f}% (обыч. {(bb['макс рост 30д'] >= 30).mean() * 100:.0f}%)"
                r["рост ≥50%"] = f"{(g['макс рост 30д'] >= 50).mean() * 100:.0f}% (обыч. {(bb['макс рост 30д'] >= 50).mean() * 100:.0f}%)"
                for q in (50, 75, 90):
                    r[f"просадка до макс p{q}"] = f"{-np.percentile(g['просадка до макс роста'], 100 - q):.0f}%"
                rows.append(r)
    out += [pd.DataFrame(rows).to_markdown(index=False), ""]

    # 4. сетка: лучшие по 2022–24, проверка 2025–26
    for n in NS:
        for iv in ("4ч", "8ч"):
            g = t[(t.N == n) & (t["инт"] == iv)]
            if len(g) < 30:
                continue
            e, l_ = g[g["период"] == "2022–24"], g[g["период"] == "2025–26"]
            bb = b[b["инт"] == iv]
            rk = []
            for col in grid_cols:
                st, tk, d = col.split("/")
                rk.append({"стоп / тейк / дней": f"{'нет' if st == '0' else st}/{tk}/{d}",
                           "сделок 22–24": len(e), "в среднем 22–24": e[col].mean(), "в плюсе 22–24": (e[col] > 0).mean() * 100,
                           "сделок 25–26": len(l_), "в среднем 25–26": l_[col].mean(), "в плюсе 25–26": (l_[col] > 0).mean() * 100,
                           "обычные свечи 25–26": bb[bb["период"] == "2025–26"][col].mean(),
                           **{str(y): g[g["год"] == y][col].mean() for y in range(2022, 2027)}})
            rk = pd.DataFrame(rk).sort_values("в среднем 22–24", ascending=False).head(10)
            for c_ in rk.columns:
                if c_.startswith("в плюсе"):
                    rk[c_] = rk[c_].map(lambda v: pct(v, False))
                elif c_.startswith(("в среднем", "обычные")) or c_.isdigit():
                    rk[c_] = rk[c_].map(pct)
            out += [f"## Сигнал N={n}, фандинг {iv}: лучшие 10 стоп/тейк по 2022–24 и как они прошли 2025–26", "",
                    rk.to_markdown(index=False), ""]
    open(f"{DIR}/funding_trade_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
