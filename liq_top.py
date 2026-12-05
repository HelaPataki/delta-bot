"""
Топ монет по «жирности» ликвидаций на один день (идея Анастасии 05.12.2026).

Берём день (DATE=ГГГГ-ММ-ДД или случайный день с марта 2025 по «сегодня − 10 дней»), все USDT-фьючерсы Binance
с капой ≥ $10M (без акций/TradFi). Карта ликвидаций — та же модель, что в liq_cap / L3 (по OI архива Binance),
снимок на закрытии суток (00:00 UTC = 02:00 Киев зимой). Капа — CoinGecko сейчас × цена тогда / цена сейчас.
Для каждой монеты: сумма ликвидаций шортов ВЫШЕ цены и лонгов НИЖЕ цены в пределах ±10% и ±20%, в % от капы,
карты «14д» (как в L3) и «45д». Модель завышает суммы примерно в 10–13 раз против реальных ликвидаций Binance —
поэтому смотрим на проценты от капы как на сравнение монет между собой (пороги L3: сверху ≥ 3% капы).
Сторона — где жирнее. Плюс что было потом (7 дней): куда цена сначала ушла на 5% / 10%, итог через 72 ч.
MODE=prep → shard → combine. Живых ботов не трогает.
"""

import datetime as dt
import json
import os
import random

import numpy as np
import pandas as pd

today = dt.datetime.now(dt.timezone.utc).date()
if not os.environ.get("DATE"):
    rnd = random.Random(os.environ.get("GITHUB_RUN_ID", "0"))
    a, b = dt.date(2025, 3, 1), today - dt.timedelta(days=10)
    os.environ["DATE"] = str(a + dt.timedelta(days=rnd.randrange((b - a).days)))
DAY = dt.date.fromisoformat(os.environ["DATE"])
os.environ["FROM"] = str(DAY)
os.environ["TO"] = str(DAY + dt.timedelta(days=1))
os.environ["OBS_H"] = "24"
os.environ["START"] = str(DAY - dt.timedelta(days=120))
os.environ.setdefault("OUT_DIR", "results/liq_top")

import liq_cap as LC  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402

OUT = LC.OUT
_metrics = PL.metrics
PL.metrics = lambda sym, days: _metrics(sym, {d for d in days if d <= DAY + dt.timedelta(days=9)})
LC.PL.metrics = PL.metrics


def prep():
    os.makedirs(OUT, exist_ok=True)
    syms = [s for s in LC.Hst.list_symbols() if s not in LC.STOCKS and s not in tradfi.TRADFI]
    caps = LC.caps_with_fallback()
    uni = {s: caps.get(LC.Hst.base_asset(s)) for s in syms}
    uni = {s: v for s, v in uni.items() if v and v >= 10e6}
    json.dump(uni, open(f"{OUT}/universe.json", "w"))
    print("день:", DAY, "монет:", len(uni))


def combine():
    parts = []
    for fn in sorted(os.listdir(f"{OUT}/parts")):
        try:
            parts.append(pd.read_csv(f"{OUT}/parts/{fn}"))
        except pd.errors.EmptyDataError:
            pass
    a = pd.concat(parts, ignore_index=True)
    a = a[~a.get("снимок", pd.Series(False, index=a.index)).fillna(False).astype(bool)].copy()
    a = a.dropna(subset=["14д вверх10 %капы"])
    for m in ("14д", "45д"):
        for R in (10, 20):
            up, dn = a[f"{m} вверх{R} %капы"], a[f"{m} вниз{R} %капы"]
            a[f"{m} ±{R}: сторона"] = np.where(up >= dn, "сверху (шорты)", "снизу (лонги)")
            a[f"{m} ±{R}: жирнее %капы"] = np.maximum(up, dn)
            a[f"{m} ±{R}: перевес ×"] = (np.maximum(up, dn) / np.minimum(up, dn).clip(lower=1e-6)).clip(upper=99)
    show = ["symbol", "капа $M", "14д ±10: сторона", "14д вверх10 %капы", "14д вниз10 %капы", "14д ±10: перевес ×",
            "45д вверх10 %капы", "45д вниз10 %капы", "14д кластер вверх %", "14д кластер вниз %",
            "L/S все", "OI$/капа %", "цена 24ч %", "±5%", "±10%", "ret72"]
    ren = {"symbol": "монета", "14д ±10: сторона": "сторона (14д, ±10%)", "14д вверх10 %капы": "сверху 14д %капы",
           "14д вниз10 %капы": "снизу 14д %капы", "14д ±10: перевес ×": "перевес ×", "45д вверх10 %капы": "сверху 45д",
           "45д вниз10 %капы": "снизу 45д", "14д кластер вверх %": "кластер сверху, % от цены",
           "14д кластер вниз %": "кластер снизу, % от цены", "L/S все": "толпа L/S", "±5%": "потом ±5% сначала",
           "±10%": "потом ±10% сначала", "ret72": "через 72 ч %"}
    top = a.sort_values("14д ±10: жирнее %капы", ascending=False).head(40)[show].rename(columns=ren).round(2)
    a["L3-условие"] = (a["14д вверх10 %капы"] >= 3) & (a["14д вверх10 %капы"] > a["14д вниз10 %капы"]) & (a["L/S все"] < 0.8)
    L = [f"# Самые «жирные» по ликвидациям монеты на {DAY:%d.%m.%Y} (снимок 02:00 Киев зимой / 03:00 летом)", "",
         __doc__.strip(), "", f"Монет с данными: {len(a)}.", "",
         "## Топ-40 по ликвидациям в пределах ±10% от цены (карта 14д), в % от капы", "", top.to_markdown(index=False), ""]
    for side, col in (("сверху (шорты)", "14д вверх10 %капы"), ("снизу (лонги)", "14д вниз10 %капы")):
        t2 = a.sort_values(col, ascending=False).head(15)[show].rename(columns=ren).round(2)
        L += [f"## Топ-15: больше всего {side}", "", t2.to_markdown(index=False), ""]
    L3 = a[a["L3-условие"]][show].rename(columns=ren).round(2)
    L += ["## Монеты, где в этот день было условие L3 (сверху ≥ 3% капы, сверху > снизу, толпа L/S < 0,8)", "",
          L3.to_markdown(index=False) if len(L3) else "нет", ""]
    big = a[a["14д ±10: жирнее %капы"] >= 3]
    rows = []
    for side, g in big.groupby("14д ±10: сторона"):
        rows.append({"жирнее": side, "монет": len(g),
                     "потом сначала +5%": f"{(g['±5%'] == 'вверх').mean() * 100:.0f}%",
                     "потом сначала −5%": f"{(g['±5%'] == 'вниз').mean() * 100:.0f}%",
                     "через 72 ч, медиана %": round(g["ret72"].median(), 2)})
    L += ["## Пошла ли цена к жирной стороне (монеты, где жирнее ≥ 3% капы)", "",
          pd.DataFrame(rows).to_markdown(index=False) if rows else "нет таких монет", "",
          "Один день — это иллюстрация, не статистика (статистика по всем дням — в results/liq_cap).", ""]
    a.to_csv(f"{OUT}/liq_top_{DAY}.csv", index=False)
    with open(f"{OUT}/liq_top_summary.md", "w") as f:
        f.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), LC.run_shard)()
