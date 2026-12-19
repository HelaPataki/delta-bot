"""Делистинг на Binance → шорт фьючерса до даты делистинга (идея 19.12.2026).

СОБЫТИЯ: раздел Delisting (161) ленты Binance с 2022: «Binance Futures Will Delist … Perpetual» (уберут фьючерс)
  и «Binance Will Delist X, Y on …» (уберут спот; фьючерс обычно закрывают тоже). Монеты — из текста статьи
  (фьючерс XUSDT/1000XUSDT, существовавший на момент объявления). Время T — публикация статьи.
ДАТА ДЕЛИСТИНГА: первая «YYYY-MM-DD HH:MM (UTC)» в тексте после слов settle/delist/close; иначе — последняя свеча.
ЧТО СМОТРИМ:
  мгновенная реакция: цена за минуту до T → минимум за первые 5 минут и цена через 5 минут (минутные свечи);
  шорт с T+5 мин, T+1 ч, T+4 ч, T+24 ч; выход через 1 / 3 дня или «до делиста» (за 1 ч до даты; не дольше 14 дней);
  стоп без / 25%; комиссия 0,1%, фандинг из архива.
КОНТРОЛЬ: те же монеты за 30 дней до объявления, шорт на 1 / 3 дня (они могли падать и без объявления).
Живых ботов не трогает.
"""
import os
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

os.environ.setdefault("START", "2022-01-01")
import history as Hst  # noqa: E402
from monitoring_tag import body_text  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402

OUT = "results/delist_short"
M, H, D, FEE = 60_000, 3600_000, 86_400_000, 0.1
DT = re.compile(r"(20\d\d-\d\d-\d\d)\s+(\d\d:\d\d)\s*\(UTC\)")


def minutes(sym, t):
    d = pd.to_datetime(t, unit="ms")
    fr = []
    for day in {d.date(), (d + pd.Timedelta(hours=6)).date()}:
        r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{day:%Y-%m-%d}.zip")
        if r is not None and r.status_code == 200:
            fr.append(Hst.read_zip(r.content))
    if not fr:
        return None
    return pd.concat(fr).drop_duplicates("open_time").set_index("open_time").sort_index()


def short(k, f, te, p0, t_end, stop):
    w = k.loc[te // H * H:t_end - H]
    if len(w) < 1:
        return None
    if stop:
        sl = p0 * (1 + stop / 100)
        hit = w[w.high >= sl]
        if len(hit):
            ex, tx = sl, hit.index[0] + H
        else:
            ex, tx = w.close.iloc[-1], t_end
    else:
        ex, tx = w.close.iloc[-1], t_end
    r = (1 - ex / p0) * 100 - FEE
    if f is not None:
        r += f[(f.t >= te) & (f.t < tx)].r.sum() * 100
    return round(r, 2)


def main():
    os.makedirs(OUT, exist_ok=True)
    a = pd.read_csv("results/monitoring_tag/announcements.csv.gz")
    a = a[(a.cat == 161) & a.title.str.match(r"Binance (Futures )?Will Delist")].sort_values("t")
    perps = set(Hst.list_symbols())
    ev = []
    for r in a.itertuples():
        body = body_text(r.code)
        fut = r.title.startswith("Binance Futures")
        if fut:
            syms = sorted({s for s in re.findall(r"\b(?:1000)?[A-Z0-9]{2,15}USDT\b", body + " " + r.title) if s in perps})
        else:
            head = re.sub(r"^Binance Will Delist\s+|\s+on\s+20\d\d-.*$", "", r.title)
            coins = [c.strip() for c in re.split(r",|\band\b", head) if c.strip()]
            syms = [next((x for x in (c + "USDT", "1000" + c + "USDT") if x in perps), None) for c in coins]
            syms = [s for s in syms if s]
        m = None
        for kw in ("settle", "delist", "close", "cease"):
            i = body.lower().find(kw)
            if i >= 0:
                m = DT.search(body, i)
                if m:
                    break
        m = m or DT.search(body)
        tend = int(pd.Timestamp(f"{m.group(1)} {m.group(2)}", tz="UTC").timestamp() * 1000) if m else None
        for s in syms:
            ev.append({"тип": "фьючерс" if fut else "спот", "монета": s, "T": int(r.t), "делист": tend, "статья": r.title})
    ev = pd.DataFrame(ev).drop_duplicates(["монета", "T"])
    # одна монета — первое объявление (повтор «спот» после «фьючерс» и наоборот — не новое событие)
    ev = ev.sort_values("T").groupby("монета", as_index=False).first()
    ev.to_csv(f"{OUT}/events.csv", index=False)
    print("событий:", len(ev), ev["тип"].value_counts().to_dict(), flush=True)

    def fetch(e):
        try:
            return (load_window(e["монета"], e["T"] - 32 * D, e["T"] + 16 * D),
                    funding(e["монета"], e["T"] - 32 * D, e["T"] + 16 * D), minutes(e["монета"], e["T"]))
        except Exception as x:  # noqa: BLE001
            print(e["монета"], x)
            return None, None, None
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, ev.to_dict("records")))
    rows = []
    for e, (k, f, mk) in zip(ev.to_dict("records"), data):
        if k is None or k.empty:
            continue
        k = k.set_index("open_time")
        T = e["T"]
        last = int(k.index.max()) + H
        if last < T + 2 * H:
            continue
        tdel = min(e["делист"] or last, last, T + 14 * D)
        r = {"монета": e["монета"], "тип": e["тип"], "объявление (UTC)": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d %H:%M"),
             "год": pd.to_datetime(T, unit="ms").year, "дней до делиста": round((tdel - T) / D, 1)}
        p5 = None
        if mk is not None and len(mk.loc[T - 2 * M:T - M]):
            pre = mk.loc[:T - M].close.iloc[-1]
            w5 = mk.loc[T:T + 5 * M]
            if len(w5):
                r["мин за 5 мин %"] = round((w5.low.min() / pre - 1) * 100, 1)
                a5 = mk.loc[T + 5 * M:T + 6 * M]
                if len(a5):
                    p5 = a5.open.iloc[0]
                    r["через 5 мин %"] = round((p5 / pre - 1) * 100, 1)
        for lag, name in ((5 * M, "+5м"), (H, "+1ч"), (4 * H, "+4ч"), (24 * H, "+24ч")):
            te = T + lag
            if lag == 5 * M:
                if p5 is None:
                    continue
                p0 = p5
            else:
                tb = (te + H - 1) // H * H
                if tb not in k.index or tb >= tdel - H:
                    continue
                te, p0 = tb, k.open[tb]
            for hold, hn in ((D, "1д"), (3 * D, "3д"), (None, "до делиста")):
                t_end = tdel - H if hold is None else min(te + hold, tdel - H)
                if t_end <= te:
                    continue
                for st in (0, 25):
                    r[f"{name} {hn} {'стоп 25' if st else 'без стопа'}"] = short(k, f, te, p0, t_end, st)
        tc = (T - 30 * D) // H * H
        if tc in k.index:
            for hold, hn in ((D, "1д"), (3 * D, "3д")):
                r[f"контроль {hn}"] = short(k, f, tc, k.open[tc], tc + hold, 0)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/trades.csv", index=False)

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    L = ["# Делистинг на Binance → шорт фьючерса", "", __doc__.strip(), "",
         f"Событий с ценами: {len(d)}; {d.groupby(['год', 'тип']).size().to_dict()}", "",
         f"Мгновенная реакция: минимум за 5 мин {cell(d.get('мин за 5 мин %', pd.Series(dtype=float)))}; "
         f"через 5 мин {cell(d.get('через 5 мин %', pd.Series(dtype=float)))}", "",
         f"Дней от объявления до делиста: медиана {d['дней до делиста'].median()}", "",
         "Ячейки: среднее / медиана (доля в плюсе, сделок), шорт, % с фандингом и комиссией.", ""]
    for title, g in (("Все", d), ("Фьючерс", d[d["тип"] == "фьючерс"]), ("Спот", d[d["тип"] == "спот"])):
        tab = []
        for c in [c for c in d.columns if c.startswith("+") or c.startswith("контроль")]:
            row = {"вариант": c}
            for p, gp in list(g.groupby("год")) + [("все", g)]:
                row[str(p)] = cell(gp[c])
            tab.append(row)
        L += [f"## {title}", "", pd.DataFrame(tab).to_markdown(index=False), ""]
    open(f"{OUT}/delist_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:9000])


if __name__ == "__main__":
    main()
