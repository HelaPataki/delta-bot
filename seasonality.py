"""
Время суток и дни недели на фьючерсах Binance (идея 03.12.2026). Все часы — по Киеву.

ДАННЫЕ: 1h-свечи всех USDT-перпетуалов (без TradFi и стейблов) 2024-01 … 2026-11; монета входит в расчёт часа,
  если её оборот за последние 7 дней ≥ $5M в сутки.
КОРЗИНА АЛЬТОВ: средняя доходность часа по всем таким монетам (кроме BTC) — «как ведёт себя типичный альт».
  Отдельно BTC и «альт минус BTC» (убираем общий рынок).
ЧТО СЧИТАЕМ:
  1) Час суток (Киев): средняя доходность корзины, доля растущих часов, волатильность (средний |ход|),
     доля монет с ходом ≥ ±3% за час — по годам 2024 / 2025 / 2026 (держится ли из года в год).
  2) День недели: то же по дням.
  3) Окна: накопленная доходность корзины в блоки (ночь 00–06, утро 06–12, день 12–18, вечер 18–24; выходные и
     будни) — если какой-то блок устойчиво в минусе/плюсе каждый год, проверяем простую сделку
     «шорт/лонг корзины на этот блок» с комиссией 0,1%.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import premium_spot as PS
import tradfi

OUT = "results/seasonality"
PS.D0 = dt.date(2023, 12, 1)
T0 = pd.Timestamp("2024-01-01").value // 10**6
DAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


def coin(sym):
    k = PS.series("data/futures/um", sym, "klines")
    if k is None or len(k) < 24 * 30:
        return None
    r = (k["c"] / k["o"] - 1) * 100
    turn = k["qv"].rolling(24 * 7, min_periods=24).sum() / 7
    df = pd.DataFrame({"t": k.index.astype("int64"), "r": r.to_numpy(), "ok": (turn >= 5e6).to_numpy()})
    df = df[(df.t >= T0) & df.ok].drop(columns="ok")
    df["symbol"] = sym
    return df


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(PS.STABLE)][k_::n_]
    out = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return None

    with ThreadPoolExecutor(4) as ex:
        for n, f in enumerate(ex.map(work, syms)):
            if f is not None and len(f):
                out.append(f)
            if n % 20 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.concat(out).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    A = A[A.r.abs() < 60]                                     # выбросы данных
    btc = A[A.symbol == "BTCUSDT"].set_index("t").r.rename("BTC")
    alts = A[A.symbol != "BTCUSDT"].assign(a=lambda d: d.r.abs(), up=lambda d: (d.r >= 3) * 100.0,
                                           dn=lambda d: (d.r <= -3) * 100.0)
    g = alts.groupby("t")
    H = pd.DataFrame({"альты": g.r.mean(), "монет": g.size(), "|ход|": g.a.mean(), "≥+3%": g.up.mean(), "≤−3%": g.dn.mean()})
    H = H.join(btc, how="inner")
    H = H[H["монет"] >= 30]
    H["альт−BTC"] = H["альты"] - H["BTC"]
    ts = pd.to_datetime(H.index, unit="ms", utc=True).tz_convert("Europe/Kyiv")
    H["час"], H["день"], H["год"] = ts.hour, ts.dayofweek, ts.year
    H.to_csv(f"{OUT}/hourly_basket.csv.gz")
    out = ["# Время суток и дни недели", "", __doc__.strip(), "",
           f"Часов: {len(H)}, монет в среднем в часе: {H['монет'].mean():.0f}.", ""]

    def table(key, labels=None):
        rows = []
        for v, x in H.groupby(key):
            r = {key: labels[v] if labels else f"{v:02d}:00"}
            for y in (2024, 2025, 2026):
                xy = x[x["год"] == y]
                r[f"альты {y}, %"] = round(xy["альты"].mean(), 3)
            r["альты: растущих часов %"] = round((x["альты"] > 0).mean() * 100)
            for y in (2024, 2025, 2026):
                r[f"альт−BTC {y}"] = round(x[x["год"] == y]["альт−BTC"].mean(), 3)
            r["BTC, %"] = round(x["BTC"].mean(), 3)
            r["|ход| альта, %"] = round(x["|ход|"].mean(), 2)
            r["монет ≥+3% за час, %"] = round(x["≥+3%"].mean(), 2)
            r["монет ≤−3% за час, %"] = round(x["≤−3%"].mean(), 2)
            same = np.sign([r[f"альты {y}, %"] for y in (2024, 2025, 2026)])
            r["знак каждый год"] = "+" if (same > 0).all() else ("−" if (same < 0).all() else "")
            rows.append(r)
        return pd.DataFrame(rows)

    out += ["## 1. Час суток (Киев): средний ход корзины альтов за час", "", table("час").to_markdown(index=False), ""]
    out += ["## 2. День недели", "", table("день", DAYS).to_markdown(index=False), ""]
    # 3) блоки
    blocks = {"ночь 00–06": range(0, 6), "утро 06–12": range(6, 12), "день 12–18": range(12, 18), "вечер 18–24": range(18, 24)}
    H["дата"] = ts.date
    rows = []
    for name, hrs in blocks.items():
        for wk, mask in (("будни", H["день"] < 5), ("выходные", H["день"] >= 5)):
            x = H[H["час"].isin(hrs) & mask]
            d = x.groupby(["год", "дата"])["альты"].sum().reset_index()
            r = {"блок": name, "дни": wk}
            for y in (2024, 2025, 2026):
                v = d[d["год"] == y]["альты"]
                r[f"{y}: ср за блок %"] = round(v.mean(), 3)
                r[f"{y}: блоков в плюсе %"] = round((v > 0).mean() * 100)
            vv = d["альты"]
            r["лонг корзины, ср % (с комиссией)"] = round(vv.mean() - 0.1, 3)
            r["шорт корзины, ср % (с комиссией)"] = round(-vv.mean() - 0.1, 3)
            rows.append(r)
    out += ["## 3. Блоки по 6 часов: сумма хода корзины за блок", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # волатильность по часам и дням (теплокарта средним |ходом|)
    hm = H.pivot_table(index="час", columns="день", values="|ход|", aggfunc="mean").round(2)
    hm.columns = [DAYS[c] for c in hm.columns]
    out += ["## 4. Волатильность: средний |ход| альта за час, % (час × день)", "", hm.to_markdown(), ""]
    hr = H.pivot_table(index="час", columns="день", values="альты", aggfunc="mean").round(3)
    hr.columns = [DAYS[c] for c in hr.columns]
    out += ["## 5. Средний ход корзины, % (час × день, все годы)", "", hr.to_markdown(), ""]
    with open(f"{OUT}/seasonality_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:50]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
