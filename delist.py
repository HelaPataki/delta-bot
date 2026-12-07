"""
Шорт перед делистингом фьючерса Binance (идея 07.12.2026). USDT-перпетуалы, закрытые с 2021 по ноябрь 2026.

КТО СЧИТАЕТСЯ ДЕЛИСТИНГОМ: контракт перестал торговаться (последняя дневная свеча раньше 28.11.2026), прожил ≥ 60 дней.
  Исключаем МИГРАЦИИ (это не «смерть» монеты, а замена контракта): если монета с тем же базовым активом
  (с учётом приставок 1000/1M) начала торговаться за 30 дней до конца или позже; и известные переименования/слияния
  (MATIC→POL, FTM→S, RNDR→RENDER, EOS→A, MKR→SKY, AGIX/OCEAN→FET и т. п. — список RENAMES ниже).
  Список исключённых — в итоговом файле, проверь глазами.
ДАТА ОБЪЯВЛЕНИЯ в архивах Binance НЕТ. Обычно Binance объявляет делистинг фьючерса за несколько дней (часто 3–7).
  Поэтому считаем шорт от открытия дня −30 / −14 / −7 / −5 / −3 / −2 / −1 до последнего закрытия
  (день −1 = последний полный день торгов перед днём делистинга). Реально войти можно только ПОСЛЕ объявления —
  какой из вариантов доступен, зависит от того, за сколько дней объявили (проверить на 3–5 примерах в анонсах).
ЧТО ПОКАЗЫВАЕМ: средний и медианный итог (% цены, комиссия 0,1%), долю в плюсе, худший случай,
  насколько цена успевала уйти ПРОТИВ шорта (макс. рост от входа — это сквизы), результат со стопами 15% / 30%.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import supertrend as ST
import tradfi

OUT = "results/delist"
END_CUT = dt.date(2026, 11, 28)
DAYS = (30, 14, 7, 5, 3, 2, 1)
STOPS = (15, 30)
FEE = 0.1
RENAMES = {"MATIC", "FTM", "RNDR", "EOS", "MKR", "AGIX", "OCEAN", "LEND", "BTT", "HNT", "TOMO", "BCC", "BCHSV",
           "KEEP", "NU", "MC"}


def month_range(sym):
    """Первый и последний месяц с дневными свечами (по списку файлов в архиве)."""
    prefix = f"data/futures/um/monthly/klines/{sym}/1d/"
    r = Hst.get(Hst.S3, params={"prefix": prefix})
    if r is None or r.status_code != 200:
        return None
    root = ElementTree.fromstring(r.content)
    ns = {"s": root.tag.split("}")[0].strip("{")}
    ms = sorted(k.text[-11:-4] for k in root.findall("s:Contents/s:Key", ns) if k.text.endswith(".zip"))
    if not ms:
        return None
    to = lambda s: dt.date(int(s[:4]), int(s[5:7]), 1)
    return to(ms[0]), to(ms[-1])


def coin(sym):
    mr = month_range(sym)
    if mr is None:
        return None
    first, last = mr
    info = {"symbol": sym, "база": Hst.base_asset(sym), "первый месяц": first.isoformat(), "конец": None}
    # архив Binance продолжает класть «пустые» свечи (объём 0) после делистинга — ищем последний день С ТОРГАМИ,
    # идя по месяцам назад от последнего файла
    load = lambda m: PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1d/{sym}-1d-{m:%Y-%m}.zip")
    parts, m, found = [], last, None
    while m >= first and len(parts) < 90:
        f = load(m)
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
            parts.append(f)
            if found is None and (f.iloc[:, 7] > 0).any():
                found = m
            if found is not None and m <= (pd.Timestamp(found) - pd.DateOffset(months=2)).date():
                break
        m = (pd.Timestamp(m) - pd.DateOffset(months=1)).date()
    if not parts or found is None:
        return info
    k = pd.concat(parts)
    k.columns = Hst.COLS
    k = k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    live = np.where(k.quote_volume.to_numpy() > 0)[0]
    k = k.iloc[:live[-1] + 1].reset_index(drop=True)          # обрезаем пустой «хвост» после делистинга
    d_last = pd.Timestamp(k.open_time.iloc[-1], unit="ms").date()
    info["конец"] = d_last.isoformat()
    if d_last >= END_CUT:
        return info
    o, h, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "close", "quote_volume"))
    n = len(k)
    info.update({"дней в архиве (3 мес)": n, "оборот 30д ср $": float(qv[-31:-1].mean()) if n > 31 else float(qv.mean()),
                 "цена конец": c[-1]})
    for dd in DAYS:
        i = n - 1 - dd                               # открытие дня −dd (последний день — день делистинга)
        if i < 0:
            continue
        e = o[i]
        res = (1 - c[-1] / e) * 100 - FEE
        mae = (h[i:].max() / e - 1) * 100
        info[f"шорт −{dd}д"] = res
        info[f"рост против −{dd}д"] = mae
        for s in STOPS:
            info[f"шорт −{dd}д стоп {s}"] = (-s - FEE) if mae >= s else res
    info["цена −30д → конец %"] = (c[-1] / o[max(0, n - 31)] - 1) * 100
    return info


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(ST.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return None

    with ThreadPoolExecutor(6) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            if r:
                R.append(r)
            if n % 50 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def cell(v):
    v = v.dropna()
    return f"{v.mean():+.1f} / {v.median():+.1f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else ""


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["первый месяц"] = pd.to_datetime(A["первый месяц"])
    A["конец"] = pd.to_datetime(A["конец"])
    D = A[A["конец"].notna() & (A["конец"] < pd.Timestamp(END_CUT))].copy()
    D = D[(D["конец"] - D["первый месяц"]).dt.days >= 60]
    why = []
    for idx, r in D.iterrows():
        if r["база"] in RENAMES:
            why.append("переименование/слияние")
            continue
        same = A[(A["база"] == r["база"]) & (A.symbol != r.symbol)
                 & (A["первый месяц"] >= r["конец"] - pd.Timedelta(days=45))]
        why.append(f"миграция → {', '.join(same.symbol)}" if len(same) else "")
    D["исключён"] = why
    X = D[D["исключён"] != ""].copy()
    X["конец"] = X["конец"].dt.date
    D = D[D["исключён"] == ""].copy()
    D["год"] = D["конец"].dt.year.astype(str)
    out = ["# Шорт перед делистингом фьючерса Binance", "", __doc__.strip(), "",
           f"Закрытых контрактов: {len(D) + len(X)}; исключено как миграции/переименования: {len(X)}; в тесте: {len(D)}.", "",
           "Ячейка: средний / медиана итога % цены (без плеча, комиссия 0,1%) (доля в плюсе).", ""]
    rows = []
    for yr in sorted(D["год"].unique()) + ["все"]:
        x = D if yr == "все" else D[D["год"] == yr]
        r = {"год делистинга": yr, "контрактов": len(x)}
        for dd in DAYS:
            r[f"с −{dd}д"] = cell(x[f"шорт −{dd}д"])
        rows.append(r)
    out += ["## 1. Шорт с дня −N до делистинга, без стопа", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for dd in DAYS:
        v = D[f"шорт −{dd}д"].dropna()
        m = D[f"рост против −{dd}д"].dropna()
        r = {"вход": f"−{dd}д", "сделок": len(v), "без стопа": cell(v), "худшая %": round(v.min(), 1),
             "цена росла против ≥ 15%": f"{(m >= 15).mean() * 100:.0f}%", "≥ 30%": f"{(m >= 30).mean() * 100:.0f}%",
             "≥ 50%": f"{(m >= 50).mean() * 100:.0f}%"}
        for s in STOPS:
            r[f"стоп {s}%"] = cell(D[f"шорт −{dd}д стоп {s}"])
        rows.append(r)
    out += ["## 2. Сквизы и стопы", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    D["оборот"] = pd.cut(D["оборот 30д ср $"], [0, 1e6, 5e6, 1e15], labels=["< $1M/сут", "$1–5M", "≥ $5M"])
    rows = []
    for g, x in D.groupby("оборот", observed=True):
        r = {"средний оборот за 30 дней": g, "контрактов": len(x)}
        for dd in (7, 5, 3, 2, 1):
            r[f"с −{dd}д"] = cell(x[f"шорт −{dd}д"])
        rows.append(r)
    out += ["## 3. По ликвидности (на маленьком обороте шорт может быть не открыть / сквиз)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    D["конец"] = D["конец"].dt.date
    show = D.sort_values("конец")[["symbol", "конец", "оборот 30д ср $", "цена −30д → конец %",
                                   "шорт −7д", "шорт −3д", "шорт −1д", "рост против −3д"]].round(1)
    out += ["## 4. Все контракты (для сверки с анонсами Binance)", "", show.to_markdown(index=False), "",
            "## 5. Исключённые (проверь, не выкинуто ли лишнее)", "",
            X[["symbol", "конец", "исключён"]].to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/delist_all.csv.gz", index=False)
    with open(f"{OUT}/delist_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
