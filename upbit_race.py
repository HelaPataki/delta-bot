"""Upbit-листинг: (1) контроль для шорта, (2) «гонка роботов» — лонг следом за пампом (15.12.2026).

(1) КОНТРОЛЬ. Шорт через 1 ч после старта KRW-торгов, 7 дней, стоп 25% дал +4.0% (2026: +6.9%). Тот же шорт
    той же монеты, но начатый за 35 / 28 / 21 / 14 дней до старта (в обычное время). Если там столько же —
    Upbit ни при чём, просто «альты падают».
(2) ГОНКА. Время объявления Upbit неизвестно (лента закрыта), поэтому момент «боты ринулись» ищем по минуткам
    фьючерса Binance: первая минута в окне [T−8 ч, T+30 мин], где цена выросла ≥ 3% за минуту и объём ≥ 10×
    медианы прошлого часа (T — старт торгов на Upbit). Это минута J.
    ЛОНГ с открытия минуты J+1 (мы на ~30–60 с позже ботов), J+2, J+5, J+15, J+60.
    Выход через 15 мин / 1 ч / 4 ч после входа; стоп 10%. Комиссия 0,1% и проскальзывание 0,3% (книга в пампе тонкая).
    Отдельно: ход от открытия J до максимума за 4 ч (сколько всего дал памп).
"""
import io
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2022-06-01")
import history as Hst  # noqa: E402
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402
from upbit_listing import short  # noqa: E402

OUT = "results/upbit_listing"
H, D, M = 3600_000, 86_400_000, 60_000
COST = 0.4                                     # комиссия 0,1 + проскальзывание 0,3


def m1(sym, t0, t1):
    days = pd.date_range(pd.to_datetime(t0, unit="ms").normalize(), pd.to_datetime(t1, unit="ms").normalize())
    fr = []
    for d in days:
        r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{d:%Y-%m-%d}.zip")
        if r is not None and r.status_code == 200:
            fr.append(Hst.read_zip(r.content))
    if not fr:
        return None
    return pd.concat(fr).drop_duplicates("open_time").sort_values("open_time").set_index("open_time")


def main():
    ev = pd.read_csv(f"{OUT}/upbit_starts.csv").to_dict("records")

    def fetch(e):
        try:
            return (load_window(e["монета"], e["T"] - 36 * D, e["T"] + 9 * D),
                    funding(e["монета"], e["T"] - 36 * D, e["T"] + 9 * D),
                    m1(e["монета"], e["T"] - 9 * H, e["T"] + 6 * H))
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
            return None, None, None
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, ev))
    rows = []
    for e, (k, f, mm) in zip(ev, data):
        if k is None or k.empty or k.open_time.min() > e["T"] - D:
            continue
        k = k.set_index("open_time")
        T = e["T"]
        r = {"монета": e["монета"], "год": pd.to_datetime(T, unit="ms").year}
        r["событие: +1ч 7д стоп 25"] = short(k, f, T + H, 7, 25)
        for back in (35, 28, 21, 14):
            r[f"контроль: за {back}д, 7д стоп 25"] = short(k, f, T + H - back * D, 7, 25)
        # гонка
        if mm is not None and len(mm) > 100:
            mm = mm.copy()
            mm["ret"] = (mm.close / mm.open - 1) * 100
            mm["vmed"] = mm.volume.rolling(60).median().shift(1)
            win = mm.loc[T - 8 * H:T + 30 * M]
            hit = win[(win.ret >= 3) & (win.volume >= 10 * win.vmed)]
            if len(hit):
                J = int(hit.index[0])
                r["рывок: минут до старта Upbit"] = int((T - J) / M)
                r["памп от J до макс 4ч %"] = round((mm.loc[J:J + 4 * H].high.max() / mm.open[J] - 1) * 100, 1)
                for lag in (1, 2, 5, 15, 60):
                    te = J + lag * M
                    if te not in mm.index:
                        continue
                    p0 = mm.open[te]
                    for hold, nm in ((15, "15м"), (60, "1ч"), (240, "4ч")):
                        w = mm.loc[te:te + hold * M - M]
                        if len(w) < hold * 0.8:
                            continue
                        if (1 - w.low.min() / p0) * 100 >= 10:
                            v = -10 - COST
                        else:
                            ex_ = mm.open.get(te + hold * M, w.close.iloc[-1])
                            v = (ex_ / p0 - 1) * 100 - COST
                        r[f"лонг J+{lag}м, держать {nm}"] = round(v, 2)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/upbit_race.csv", index=False)
    md = [__doc__, f"\nСобытий: {len(d)}; рывок найден: {d['памп от J до макс 4ч %'].notna().sum() if 'памп от J до макс 4ч %' in d else 0}\n",
          "Ячейки: среднее / медиана (доля в плюсе, сделок), %.\n", "## 1. Контроль шорта\n"]

    def tbl(cols):
        out = []
        for c in cols:
            row = {"вариант": c}
            for p, gp in [("2024", d[d["год"] == 2024]), ("2025", d[d["год"] == 2025]), ("2026", d[d["год"] == 2026]), ("все", d)]:
                x = gp[c].dropna()
                row[p] = f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
            out.append(row)
        return pd.DataFrame(out).to_markdown(index=False)
    md.append(tbl([c for c in d.columns if c.startswith(("событие", "контроль"))]))
    if "памп от J до макс 4ч %" in d:
        md.append("\n## 2. Гонка: лонг следом за ботами (комиссия + проскальзывание 0,4%, стоп 10%)\n")
        md.append(f"Рывок за сколько минут до старта торгов Upbit: медиана {d['рывок: минут до старта Upbit'].median():.0f}; "
                  f"памп от минуты рывка до максимума за 4 ч: медиана {d['памп от J до макс 4ч %'].median():.1f}%, "
                  f"среднее {d['памп от J до макс 4ч %'].mean():.1f}%\n")
        md.append(tbl([c for c in d.columns if c.startswith("лонг")]))
    open(f"{OUT}/upbit_race_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:7000])


if __name__ == "__main__":
    main()
