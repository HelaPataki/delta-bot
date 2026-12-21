"""
Изменение плеча / маржинальных уровней фьючерсов Binance (идея 21.12.2026).
ДАННЫЕ: анонсы Binance 10.2023–12.2026 (levtier_fetch.py / levtier_detail.py, results/levtier/details.json):
  по каждой монете — макс. плечо до и после, предел позиции на последнем уровне до/после, время вступления.
ГРУППЫ: «плечо урезали» (макс. плечо после < до), «плечо подняли», «плечо то же» (меняют только уровни/лимиты).
ВХОД: открытие первого часа после публикации анонса (обычно анонс за ~1 ч до вступления).
СМОТРИМ: ход цены за 24 ч до анонса (что вызвало), и после входа — до вступления, +1 / +3 / +7 дней;
  шорт: −ход − комиссия 0,1%; со стопом 20% по максимумам часов. Плюс то же для BTC (контроль рынка).
"""
import datetime as dt
import json
import os
import re

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/levtier"


def num(s):
    m = re.findall(r"(\d+)\s*x", s or "")
    return max(map(int, m)) if m else None


def cap(rows, col):
    for r in reversed(rows):
        if len(r) > col:
            m = re.findall(r"[\d,]{3,}", r[col])
            if m:
                return float(m[-1].replace(",", ""))
    return None


def events():
    D = json.load(open(f"{OUT}/details.json"))
    ev = []
    for a in D:
        txt = a["text"].replace("Ⓢ", "S")
        syms = re.findall(r"([A-Z0-9]{2,}USDT)\s*\(USD", txt)
        eff = re.search(r"(?:at|from)\s+(\d{4}-\d\d-\d\d \d\d:\d\d) \(UTC\)", txt)
        tabs = [t for t in a["tables"] if len(t) > 2 and "Leverage Before" in " ".join(t[1])]
        for i, t in enumerate(tabs):
            if i >= len(syms):
                continue
            rows = t[2:]
            bef = num(rows[0][0]) if rows else None
            aft = next((num(r[3]) for r in rows if len(r) >= 4 and num(r[3])), None)
            cb, ca = cap(rows, 1), cap(rows, 4)
            ev.append(dict(symbol=syms[i], before=bef, after=aft, cap_before=cb, cap_after=ca,
                           pub=int(a["ts"]), eff=int(pd.Timestamp(eff.group(1), tz="UTC").timestamp() * 1000) if eff else None,
                           already="has updated" in txt))
    E = pd.DataFrame(ev).dropna(subset=["before", "after"])
    E["группа"] = np.where(E.after < E.before, "плечо урезали", np.where(E.after > E.before, "плечо подняли", "плечо то же"))
    E["лимит позиции"] = np.where(E.cap_after < E.cap_before, "урезали", np.where(E.cap_after > E.cap_before, "подняли", "тот же"))
    return E.drop_duplicates(["symbol", "pub"])


def hours(sym, t0, t1):
    parts = []
    for m in Hst.months(t0.date(), t1.date()):
        if m.year == 2026 and m.month == 12:
            for d in pd.date_range(max(t0.normalize(), pd.Timestamp("2026-12-01")), min(t1.normalize(), pd.Timestamp("2026-12-20"))):
                f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
                if f is not None:
                    parts.append(f)
            continue
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return None
    f = pd.concat(parts)
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float)
    f.columns = ["t", "o", "h", "l", "c", "qv"]
    return f.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def main():
    E = events()
    print(len(E), E["группа"].value_counts().to_dict())
    cache, rows = {}, []
    for e in (type("E", (), d) for d in E.to_dict("records")):
        t = pd.Timestamp(e.pub, unit="ms")
        key = (e.symbol, t.strftime("%Y-%m"))
        if key not in cache:
            cache[key] = hours(e.symbol, t - pd.Timedelta(days=3), t + pd.Timedelta(days=9))
        if ("BTCUSDT", t.strftime("%Y-%m")) not in cache:
            cache[("BTCUSDT", t.strftime("%Y-%m"))] = hours("BTCUSDT", t - pd.Timedelta(days=3), t + pd.Timedelta(days=9))
        k, b = cache[key], cache[("BTCUSDT", t.strftime("%Y-%m"))]
        if k is None or b is None:
            continue
        i = int(np.searchsorted(k.t.to_numpy(), e.pub, side="right"))
        if i >= len(k) or i < 24:
            continue
        en = k.o[i]
        r = {"symbol": e.symbol, "pub": e.pub, "группа": e.группа, "лимит позиции": getattr(e, "лимит позиции"), "до": e.before, "после": e.after,
             "уже вступило": e.already, "год": t.year, "24ч до %": (k.c[i - 1] / k.c[i - 25] - 1) * 100, "оборот 24ч $M": k.qv[i - 24:i].sum() / 1e6}
        bi = int(np.searchsorted(b.t.to_numpy(), e.pub, side="right"))
        for name, hrs in (("1д", 24), ("3д", 72), ("7д", 168)):
            j = min(len(k) - 1, i + hrs - 1)
            if k.t[j] - k.t[i] < (hrs - 1) * 3600_000 * 0.9:
                r[name] = np.nan; continue
            r[name] = (k.c[j] / en - 1) * 100
            jb = min(len(b) - 1, bi + hrs - 1)
            r[f"BTC {name}"] = (b.c[jb] / b.o[bi] - 1) * 100 if bi < len(b) else np.nan
            hi = k.h[i:j + 1].max() / en - 1
            hit = np.nonzero(k.h[i:j + 1] >= en * 1.2)[0]
            r[f"шорт {name} стоп20"] = (-20 if len(hit) else -r[name]) - 0.1
        rows.append(r)
    R = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    R.to_csv(f"{OUT}/levtier_events.csv", index=False)
    L = ["# Изменение плеча на фьючерсах Binance", "", __doc__.strip(), "", f"Событий с ценой: {len(R)}", ""]
    cols = ["24ч до %", "1д", "3д", "7д", "BTC 7д", "шорт 1д стоп20", "шорт 3д стоп20", "шорт 7д стоп20"]
    for g in (["группа"], ["группа", "год"], ["группа", "лимит позиции"], ["группа", "уже вступило"]):
        t = R.groupby(g)[cols].mean().round(2)
        t["n"] = R.groupby(g).size()
        t["шорт 3д в плюсе %"] = R.groupby(g)["шорт 3д стоп20"].apply(lambda x: (x > 0).mean() * 100).round(0)
        L += [f"## По {' × '.join(g)}", "", t.to_markdown(), ""]
    cut = R[R["группа"] == "плечо урезали"].copy()
    cut["рост до"] = pd.cut(cut["24ч до %"], [-100, -10, 0, 10, 30, 1e9])
    t = cut.groupby("рост до", observed=True)[cols].mean().round(2); t["n"] = cut.groupby("рост до", observed=True).size()
    L += ["## Урезали: по росту за 24 ч до анонса", "", t.to_markdown(), ""]
    open(f"{OUT}/levtier_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
