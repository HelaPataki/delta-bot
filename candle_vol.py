"""Всплеск объёма + форма свечи + VWMA50 на 4h (идея Анастасии 15.12.2026, пример 2Z 26.11 и 05.12).

ИДЕЯ А (шорт): сильный всплеск объёма, свеча «слабая» — закрылась ниже середины своего диапазона (лонги отдавили,
  верхний фитиль), при этом свеча выше VWMA50 (скользящая, взвешенная по объёму, 50 свечей) → дальше вниз.
ИДЕЯ Б (лонг): огромный объём на красной свече глубоко под VWMA50 (капитуляция) → отскок вверх.

СОБЫТИЯ: все USDT-перпетуалы Binance (с делистнутыми, без акций), 4h, с 2022 года. Объём свечи ≥ 3× среднего
  за 30 дней (180 свечей до неё), оборот свечи ≥ $1M, монете ≥ 30 дней. У монеты не чаще раза в сутки.
ПРИЗНАКИ к закрытию свечи: всплеск (×), цвет, где закрылась в диапазоне (0 = у минимума, 1 = у максимума),
  фитили, тело, размер свечи, расстояние close до VWMA50, ход за 7 дней до.
ИСХОД: вход по открытию СЛЕДУЮЩЕЙ свечи. Ход цены через 1 / 3 / 7 дней. Сделки шорт и лонг: стоп 5/10/15 ×
  тейк 5/10/20, до 7 дней, если стоп и тейк в одной свече — стоп, комиссия 0,1%, фандинг не учтён.
Подбираем на 2022–24, проверяем на 2025–26 (и смотрим 2026 отдельно — не выжали ли).
MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-09-01"
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/candle_vol"
X_MIN, MIN_TURN, MIN_AGE, COOL = 3.0, 1_000_000, 180, 6
FROM = pd.Timestamp("2022-01-01").value // 10**6
HMAX = 42                     # 7 дней по 4 ч
STOPS, TAKES, FEE = (5, 10, 15), (5, 10, 20), 0.1


def trade(e, hi, lo, cl, side, stop, take):
    """side=+1 лонг, −1 шорт. Возврат % с комиссией."""
    for i in range(len(hi)):
        if side > 0:
            if lo[i] <= e * (1 - stop / 100):
                return -stop - FEE
            if hi[i] >= e * (1 + take / 100):
                return take - FEE
        else:
            if hi[i] >= e * (1 + stop / 100):
                return -stop - FEE
            if lo[i] <= e * (1 - take / 100):
                return take - FEE
    return side * (cl[-1] / e - 1) * 100 - FEE


def analyse(sym, df):
    o, h, l, c, v, qv = (df[k].values for k in ("open", "high", "low", "close", "volume", "quote_volume"))
    t = df.open_time.values
    vm = pd.Series(v).rolling(180).mean().shift(1).values
    vw = (pd.Series(c * v).rolling(50).sum() / pd.Series(v).rolling(50).sum()).values
    rows, last = [], -10**9
    for i in range(MIN_AGE, len(df) - 1):
        if t[i] < FROM or not vm[i] or v[i] < X_MIN * vm[i] or qv[i] < MIN_TURN or i - last < COOL:
            continue
        rng = h[i] - l[i]
        if rng <= 0:
            continue
        last = i
        e = o[i + 1]
        hi, lo, cl = h[i + 1:i + 1 + HMAX], l[i + 1:i + 1 + HMAX], c[i + 1:i + 1 + HMAX]
        r = {"symbol": sym, "t": int(t[i]), "год": pd.to_datetime(t[i], unit="ms").year,
             "x": round(v[i] / vm[i], 2), "оборот $": round(qv[i]), "зелёная": int(c[i] > o[i]),
             "где закрылась": round((c[i] - l[i]) / rng, 3),
             "фитиль верх %": round((h[i] - max(o[i], c[i])) / rng * 100, 1),
             "фитиль низ %": round((min(o[i], c[i]) - l[i]) / rng * 100, 1),
             "свеча %": round(rng / l[i] * 100, 2), "ход свечи %": round((c[i] / o[i] - 1) * 100, 2),
             "к VWMA50 %": round((c[i] / vw[i] - 1) * 100, 2) if vw[i] else np.nan,
             "минимум выше VWMA": int(l[i] > vw[i]) if vw[i] else 0,
             "за 7д до %": round((c[i] / c[i - 42] - 1) * 100, 2)}
        for name, n in (("1д", 6), ("3д", 18), ("7д", 42)):
            r[f"ход {name} %"] = round((c[i + n] / e - 1) * 100, 2) if i + n < len(df) else np.nan
        full = len(hi) == HMAX
        for s in STOPS:
            for tk in TAKES:
                r[f"шорт с{s} т{tk}"] = round(trade(e, hi, lo, cl, -1, s, tk), 2) if full else np.nan
                r[f"лонг с{s} т{tk}"] = round(trade(e, hi, lo, cl, 1, s, tk), 2) if full else np.nan
        rows.append(r)
    return rows


def shard():
    k, n = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k::n]
    rows = []
    for m, s in enumerate(syms):
        try:
            df = Hst.load_klines(s, "4h")
            if df is not None and len(df) > MIN_AGE + 10:
                rows += analyse(s, df.reset_index(drop=True))
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if m % 10 == 0:
            print(f"{m}/{len(syms)} {s}: событий {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k}.csv.gz", index=False)


def stat(g, col):
    x = g[col].dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})" if len(x) else "—"


def combine():
    d = pd.concat([pd.read_csv(f) for f in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    d.to_csv(f"{DIR}/candle_vol_all.csv.gz", index=False)
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    d["xb"] = pd.cut(d.x, [3, 5, 10, 1e9], labels=["×3–5", "×5–10", "×10+"], right=False)
    d["закрытие"] = pd.cut(d["где закрылась"], [-0.01, 0.33, 0.5, 0.67, 1.01], labels=["низ трети", "ниже середины",
                                                                                      "выше середины", "верх трети"])
    d["VWMA"] = np.where(d["к VWMA50 %"] > 0, "выше", "ниже")
    md = [__doc__, f"\nСобытий: {len(d)} (монет {d.symbol.nunique()}).\n",
          "Ячейки: среднее / медиана (доля в плюсе), % цены, ход «по тренду» не перевёрнут: для шорта плюс = цена упала.\n"]

    # 1. общая картина: ход 3д по признакам (для шорта — минус хода)
    md.append("## 1. Ход цены через 3 дня после всплеска, % (плюс — вверх). Всплеск × где закрылась × VWMA\n")
    tab = []
    for (xb, zk, vw), g in d.groupby(["xb", "закрытие", "VWMA"], observed=True):
        row = {"всплеск": xb, "закрылась": zk, "VWMA": vw}
        for p, gp in g.groupby("период"):
            row[f"событий {p}"] = len(gp)
            row[f"ход 3д {p}"] = stat(gp, "ход 3д %")
        tab.append(row)
    md.append(pd.DataFrame(tab).to_markdown(index=False))

    # 2. идея А — шорт
    def block(title, mask, side):
        g = d[mask]
        md.append(f"\n## {title}\n\nСобытий: {len(g)}; по годам: {g.groupby('год').size().to_dict()}\n")
        md.append("Ход 1д / 3д / 7д (для шорта знак перевёрнут: плюс = в нашу сторону):\n")
        sg = -1 if side == "шорт" else 1
        rows = []
        for p, gp in list(g.groupby("год")) + [("2022–24", g[g["год"] <= 2024]), ("2025–26", g[g["год"] >= 2025])]:
            rr = {"период": p, "событий": len(gp)}
            for nm in ("1д", "3д", "7д"):
                x = sg * gp[f"ход {nm} %"].dropna()
                rr[nm] = f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%})" if len(x) else "—"
            rows.append(rr)
        md.append(pd.DataFrame(rows).to_markdown(index=False))
        md.append("\nСделки (с комиссией, до 7 дней): среднее % — 2022–24 | 2025–26 | 2026\n")
        rows = []
        for s in STOPS:
            for tk in TAKES:
                col = f"{side} с{s} т{tk}"
                rr = {"стоп/тейк": f"{s}/{tk}"}
                for p, gp in (("2022–24", g[g["год"] <= 2024]), ("2025–26", g[g["год"] >= 2025]), ("2026", g[g["год"] == 2026])):
                    x = gp[col].dropna()
                    rr[p] = f"{x.mean():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
                rows.append(rr)
        md.append(pd.DataFrame(rows).to_markdown(index=False))

    a = (d["где закрылась"] < 0.5) & (d["к VWMA50 %"] > 0)
    block("2. ИДЕЯ А: шорт — всплеск ×3+, закрылась ниже середины, выше VWMA50", a, "шорт")
    block("2а. ИДЕЯ А строже: ×5+, закрылась в нижней трети, верхний фитиль ≥ 40%, выше VWMA50",
          a & (d.x >= 5) & (d["где закрылась"] < 0.33) & (d["фитиль верх %"] >= 40), "шорт")
    block("2б. ИДЕЯ А на росте: как 2а + за 7 дней до вырос ≥ 15%",
          a & (d.x >= 5) & (d["где закрылась"] < 0.33) & (d["фитиль верх %"] >= 40) & (d["за 7д до %"] >= 15), "шорт")
    b = (d["зелёная"] == 0) & (d.x >= 5) & (d["к VWMA50 %"] <= -10)
    block("3. ИДЕЯ Б: лонг — красная свеча ×5+, закрылась ≥ 10% ниже VWMA50", b, "лонг")
    block("3а. ИДЕЯ Б строже: ×10+, ≥ 15% ниже VWMA50, свеча ≥ 10%", b & (d.x >= 10) & (d["к VWMA50 %"] <= -15) & (d["свеча %"] >= 10), "лонг")
    block("3б. ИДЕЯ Б с откупом: как 3 + нижний фитиль ≥ 30% (выкупили)", b & (d["фитиль низ %"] >= 30), "лонг")
    open(f"{DIR}/candle_vol_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
