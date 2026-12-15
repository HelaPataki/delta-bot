"""Шорт «продажа на новости» после спот-листинга монеты с фьючерсом — честная проверка (15.12.2026).

Первый прогон (spot_listing.py): шорт с +24 ч после объявления, 7 дней — медиана +15.7%, 76% в плюсе. Здесь:
1) ДУБЛИ: одна монета — одно событие (самое раннее объявление; повторные в течение 14 дней — мимо).
2) СТОПЫ: шорт с открытия часа h0+24ч, стоп 15 / 25 / 40% по максимумам часовых свечей, выход через 7 / 14 дней.
3) ФАНДИНГ: из архива fundingRate — сумма ставок за время сделки (шорт получает положительный, платит отрицательный).
4) КОНТРОЛЬ «молодые монеты и так падают»: та же монета, такой же шорт на 7 дней, но начатый за 30 / 21 / 14 дней
   до объявления (если фьючерс уже был). Если контроль даёт столько же — спот-листинг ничего не добавляет.
Комиссия 0,1%. Часовые свечи архива. Живых ботов не трогает.
"""
import io
import os
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2021-01-01")
import history as Hst  # noqa: E402
from spot_listing import load_window  # noqa: E402

OUT = "results/spot_listing"
H = 3600_000
D = 24 * H
FEE = 0.1


def funding(sym, t0, t1):
    a, b = pd.to_datetime(t0, unit="ms").date(), pd.to_datetime(t1, unit="ms").date()
    fr = []
    for m in Hst.months(a, b):
        r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        if r is not None and r.status_code == 200:
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                df = pd.read_csv(z.open(z.namelist()[0]))
            df.columns = [c.strip().lower() for c in df.columns]
            fr.append(df)
    if not fr:
        return None
    f = pd.concat(fr)
    tc = "calc_time" if "calc_time" in f else f.columns[0]
    rc = "last_funding_rate" if "last_funding_rate" in f else f.columns[-1]
    return pd.DataFrame({"t": f[tc].astype("int64"), "r": f[rc].astype(float)})


def short(k, te, days, stop):
    """Шорт с открытия часа te. Возврат % цены (без фандинга)."""
    if te not in k.index:
        return None
    p0 = k.open[te]
    w = k.loc[te:te + days * D - H]
    if len(w) < days * 24 * 0.9:
        return None
    if stop and (w.high.max() / p0 - 1) * 100 >= stop:
        return -stop - FEE
    p1 = k.open.get(te + days * D, w.close.iloc[-1])
    return (1 - p1 / p0) * 100 - FEE


def main():
    a = pd.read_csv("results/monitoring_tag/announcements.csv.gz")
    a = a[a.cat == 48].copy()
    a["вид"] = np.select([a.title.str.contains("HODLer", case=False), a.title.str.startswith("Binance Will List"),
                          a.title.str.contains(r"^Binance Will Add .* on Earn", regex=True)],
                         ["HODLer", "Will List", "Will Add (Earn/Margin)"], default="")
    a = a[a["вид"] != ""].sort_values("t")
    perps = set(Hst.list_symbols())
    ev, last = [], {}
    for r in a.to_dict("records"):
        for tk in re.findall(r"\(([A-Z0-9]{2,15})\)", r["title"]):
            s = next((x for x in (tk + "USDT", "1000" + tk + "USDT") if x in perps), None)
            if s and r["t"] - last.get(s, -10**15) > 14 * D:
                ev.append({"монета": s, "вид": r["вид"], "t": int(r["t"]), "дата (UTC)": r["дата (UTC)"]})
            if s:
                last[s] = r["t"]
    print("событий без дублей:", len(ev), flush=True)

    def fetch(e):
        try:
            k = load_window(e["монета"], e["t"] - 40 * D, e["t"] + 17 * D)
            f = funding(e["монета"], e["t"] - 40 * D, e["t"] + 17 * D)
            return k, f
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
            return None, None
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, ev))
    rows = []
    for e, (k, f) in zip(ev, data):
        if k is None or k.empty:
            continue
        h0 = e["t"] // H * H
        if k.open_time.min() > h0 - D:
            continue
        k = k.set_index("open_time")
        te = h0 + D
        r = {"монета": e["монета"], "вид": e["вид"], "дата (UTC)": e["дата (UTC)"], "год": int(e["дата (UTC)"][:4])}
        for days in (7, 14):
            for st in (0, 15, 25, 40):
                v = short(k, te, days, st)
                r[f"{days}д {'без стопа' if not st else f'стоп {st}%'}"] = None if v is None else round(v, 2)
            if f is not None:
                fs = f[(f.t >= te) & (f.t < te + days * D)].r.sum() * 100
                r[f"фандинг {days}д %"] = round(fs, 2)          # шорт получает +, платит −
            w = k.loc[te:te + days * D - H]
            if len(w) and te in k.index:
                r[f"худший ход против {days}д %"] = round((w.high.max() / k.open[te] - 1) * 100, 1)
        for back in (30, 21, 14):
            v = short(k, te - back * D, 7, 0)
            r[f"контроль: шорт 7д за {back}д до"] = None if v is None else round(v, 2)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/spot_listing2_trades.csv", index=False)
    for days in (7, 14):
        if f"фандинг {days}д %" in d:
            for st in ("без стопа", "стоп 25%"):
                d[f"{days}д {st} + фандинг"] = d[f"{days}д {st}"] + d[f"фандинг {days}д %"].fillna(0)
    md = [__doc__, f"\nСобытий без дублей: {len(ev)}; с ценами и фьючерсом ≥ 1 сут до объявления: {len(d)}; "
                   f"по годам {d.groupby('год').size().to_dict()}; по видам {d['вид'].value_counts().to_dict()}\n",
          "Ячейки: среднее / медиана (доля в плюсе, сделок). Шорт: плюс = цена упала.\n"]
    cols = [c for c in d.columns if c not in ("монета", "вид", "дата (UTC)", "год")]
    tab = []
    for c in cols:
        row = {"показатель": c}
        for p, gp in list(d.groupby("год")) + [("все", d)]:
            x = gp[c].dropna()
            row[str(p)] = f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
        tab.append(row)
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    md.append("\n### По видам (7д стоп 25% + фандинг)\n")
    c = "7д стоп 25% + фандинг"
    if c in d:
        md.append(d.groupby("вид")[c].agg(["mean", "median", "count", lambda x: (x > 0).mean()]).round(2).to_markdown())
    open(f"{OUT}/spot_listing2_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:7000])


if __name__ == "__main__":
    main()
