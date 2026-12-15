"""Спот-листинг монеты, у которой УЖЕ есть фьючерс на Binance (идея 15.12.2026).

МЕХАНИКА: фьючерс есть, а спота на Binance нет. Объявление «Binance Will List …» / HODLer Airdrops / «Will Add … on
  Earn, Buy Crypto, Convert, Margin» открывает монету огромной аудитории спота. Вопрос: растёт ли фьючерс после
  объявления (лонг) и не продают ли «на новости» после открытия спота (шорт).
ДАННЫЕ: лента объявлений Binance (results/monitoring_tag/announcements.csv.gz, раздел 48 — новые листинги).
  Тикер из скобок заголовка; фьючерс TICKUSDT или 1000TICKUSDT, торговался ≥ 1 сутки ДО объявления.
СДЕЛКИ (часовые свечи, комиссия 0,1%, фандинг не учтён):
  ЛОНГ с открытия часа через 1 ч после объявления → выход через 4 ч / 24 ч / 3 / 7 дней; худший ход против за 24 ч.
  ШОРТ «продажа на новости» с +24 ч → выход через 3 / 7 / 14 дней (спот обычно открывается в течение суток).
  Ход до объявления (−24 ч → 0) и в первый час — видно, не утекает ли новость и не забирают ли всё роботы.
Живых ботов не трогает.
"""
import os
import re

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2021-01-01")
import history as Hst  # noqa: E402

OUT = "results/spot_listing"
H = 3600_000
FEE = 0.1


def load_window(sym, t0, t1):
    """1h свечи только за месяцы, задевающие [t0, t1] (быстро, вместо всей истории)."""
    a, b = pd.to_datetime(t0, unit="ms").date(), pd.to_datetime(t1, unit="ms").date()
    today = pd.Timestamp.utcnow().date()
    this_month = today.replace(day=1)
    frames = []
    for m in Hst.months(a, min(b, today)):
        if m < this_month:
            r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip")
            if r is not None and r.status_code == 200:
                frames.append(Hst.read_zip(r.content))
        else:
            d = max(m, a)
            while d < today and d <= b:
                r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
                if r is not None and r.status_code == 200:
                    frames.append(Hst.read_zip(r.content))
                d += pd.Timedelta(days=1)
    if not frames:
        return None
    return pd.concat(frames).drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    a = pd.read_csv("results/monitoring_tag/announcements.csv.gz")
    a = a[a.cat == 48].copy()
    kind = np.select([a.title.str.contains("HODLer", case=False), a.title.str.startswith("Binance Will List"),
                      a.title.str.contains(r"^Binance Will Add .* on Earn", regex=True)],
                     ["HODLer", "Will List", "Will Add (Earn/Margin)"], default="")
    a["вид"] = kind
    a = a[a["вид"] != ""]
    perps = set(Hst.list_symbols())
    ev = []
    for r in a.itertuples():
        for tk in re.findall(r"\(([A-Z0-9]{2,15})\)", r.title):
            for s in (tk + "USDT", "1000" + tk + "USDT"):
                if s in perps:
                    ev.append({"монета": s, "вид": r.вид, "t": int(r.t), "дата (UTC)": r._6, "статья": r.title})
                    break
    ev = pd.DataFrame(ev).drop_duplicates(["монета", "t"])
    print("кандидатов (тикер с фьючерсом):", len(ev))
    from concurrent.futures import ThreadPoolExecutor
    recs = ev.to_dict("records")

    def fetch(e):
        try:
            return load_window(e["монета"], e["t"] - 3 * 86_400_000, e["t"] + 17 * 86_400_000)
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
            return None
    with ThreadPoolExecutor(8) as ex:
        ks = list(ex.map(fetch, recs))
    rows = []
    for e, k in zip(recs, ks):
        if k is None or k.empty:
            continue
        first = int(k.open_time.min())
        h0 = e["t"] // H * H
        if first > h0 - 24 * H:
            continue                                         # фьючерс появился вместе со спотом — не наш случай
        first_note = "≥2 сут" if first <= h0 - 48 * H else "1–2 сут"
        k = k.set_index("open_time")
        P = lambda t: k.open.get(t)                          # noqa: E731
        r = {"монета": e["монета"], "вид": e["вид"], "дата (UTC)": e["дата (UTC)"], "год": int(e["дата (UTC)"][:4]),
             "фьючерс до объявления": first_note}
        p_m24, p0, p1 = P(h0 - 24 * H), P(h0), P(h0 + H)
        if not (p0 and p1):
            continue
        if p_m24:
            r["ход за сутки ДО %"] = round((p0 / p_m24 - 1) * 100, 2)
        r["ход в первый час %"] = round((p1 / p0 - 1) * 100, 2)
        for name, hrs in (("4ч", 4), ("24ч", 24), ("3д", 72), ("7д", 168)):
            p = P(h0 + H + hrs * H)
            if p:
                r[f"лонг {name} %"] = round((p / p1 - 1) * 100 - FEE, 2)
        w = k.loc[h0 + H:h0 + 25 * H]
        if len(w):
            r["лонг: худший ход против 24ч %"] = round((1 - w.low.min() / p1) * 100, 1)
            r["лонг: лучший ход за 24ч %"] = round((w.high.max() / p1 - 1) * 100, 1)
        p24 = P(h0 + 24 * H)
        if p24:
            for name, hrs in (("3д", 72), ("7д", 168), ("14д", 336)):
                p = P(h0 + 24 * H + hrs * H)
                if p:
                    r[f"шорт с +24ч {name} %"] = round((p24 / p - 1) * 100 - FEE, 2)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/spot_listing_trades.csv", index=False)
    md = [__doc__, f"\nКандидатов: {len(ev)}; со фьючерсом ≥ 1 сут до объявления: {len(d)}; "
                   f"по видам {d['вид'].value_counts().to_dict()}; по годам {d.groupby('год').size().to_dict()}\n",
          "Ячейки: среднее / медиана (доля в плюсе, сделок).\n"]
    cols = [c for c in d.columns if c.endswith("%")]
    for lab, g in [("все", d)] + list(d.groupby("вид")):
        md.append(f"\n## {lab} ({len(g)})\n")
        tab = []
        for c in cols:
            row = {"показатель": c}
            for p, gp in list(g.groupby("год")) + [("все", g)]:
                x = gp[c].dropna()
                row[str(p)] = f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
            tab.append(row)
        md.append(pd.DataFrame(tab).to_markdown(index=False))
    open(f"{OUT}/spot_listing_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    main()
