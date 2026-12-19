"""Макро-новости США и крипта: инфляция (CPI) и решения ФРС по ставке (FOMC), 2023–2026 (идея 19.12.2026).

ДАТЫ: CPI — сайт BLS (выход в 08:30 по Нью-Йорку), FOMC — сайт ФРС (решение в 14:00 по Нью-Йорку, второй день
  заседания). Окт-2025 CPI не выходил (остановка правительства).
МОНЕТЫ: BTC, ETH, SOL и «корзина альтов» (медиана 20 ликвидных альтов), фьючерсы Binance, 15-мин свечи.
ЧТО СМОТРИМ (T — время выхода):
  ДО: ход за 24 ч и 4 ч до T (известный «дрейф перед ФРС» на акциях — есть ли в крипте);
  РЕАКЦИЯ: |ход| за 15 мин и 1 ч после T — против контроля (то же время ровно за неделю, без новости);
  ПОСЛЕ: ход T+1ч → T+24ч и → T+72ч; продолжение или разворот первого часа;
  СДЕЛКИ (вход на T+1ч, комиссия 0,1%): «по первому часу» и «против первого часа» на 24 / 72 ч, если первый час
  ушёл больше чем на 0,5%; «лонг перед ФРС» (вход T−24ч, выход T).
Живых ботов не трогает.
"""
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2023-01-01")
from round_break import klines  # noqa: E402

OUT = "results/macro_events"
NY = ZoneInfo("America/New_York")
M15, H = 900_000, 3600_000
FEE = 0.1
CPI = """2023-01-12 2023-02-14 2023-03-14 2023-04-12 2023-05-10 2023-06-13 2023-07-12 2023-08-10 2023-09-13 2023-10-12
2023-11-14 2023-12-12 2024-01-11 2024-02-13 2024-03-12 2024-04-10 2024-05-15 2024-06-12 2024-07-11 2024-08-14 2024-09-11
2024-10-10 2024-11-13 2024-12-11 2025-01-15 2025-02-12 2025-03-12 2025-04-10 2025-05-13 2025-06-11 2025-07-15 2025-08-12
2025-09-11 2025-10-24 2025-12-18 2026-01-13 2026-02-13 2026-03-11 2026-04-10 2026-05-12 2026-06-10 2026-07-14 2026-08-12
2026-09-11 2026-10-14 2026-11-10 2026-12-10""".split()
FOMC = """2023-02-01 2023-03-22 2023-05-03 2023-06-14 2023-07-26 2023-09-20 2023-11-01 2023-12-13 2024-01-31 2024-03-20
2024-05-01 2024-06-12 2024-07-31 2024-09-18 2024-11-07 2024-12-18 2025-01-29 2025-03-19 2025-05-07 2025-06-18 2025-07-30
2025-09-17 2025-10-29 2025-12-10 2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28
2026-12-09""".split()
ALTS = ["XRPUSDT", "DOGEUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "LTCUSDT", "BCHUSDT", "NEARUSDT", "APTUSDT",
        "ARBUSDT", "OPUSDT", "SUIUSDT", "INJUSDT", "TIAUSDT", "UNIUSDT", "AAVEUSDT", "FILUSDT", "ATOMUSDT", "ETCUSDT"]


def events():
    ev = [("CPI", pd.Timestamp(f"{d} 08:30", tz=NY)) for d in CPI] + [("FOMC", pd.Timestamp(f"{d} 14:00", tz=NY)) for d in FOMC]
    return [(k, int(t.timestamp() * 1000)) for k, t in ev]


def measure(o, h, l, T):
    need = [T - 24 * H, T - 4 * H, T, T + M15, T + H, T + 24 * H, T + 72 * H]
    if any(x not in o.index for x in need):
        return None
    r = {"до 24ч %": (o[T] / o[T - 24 * H] - 1) * 100, "до 4ч %": (o[T] / o[T - 4 * H] - 1) * 100,
         "15 мин %": (o[T + M15] / o[T] - 1) * 100, "1 ч %": (o[T + H] / o[T] - 1) * 100,
         "1ч→24ч %": (o[T + 24 * H] / o[T + H] - 1) * 100, "1ч→72ч %": (o[T + 72 * H] / o[T + H] - 1) * 100}
    w = slice(T, T + H - M15)
    r["размах 1ч %"] = (h.loc[w].max() / l.loc[w].min() - 1) * 100
    m = r["1 ч %"]
    if abs(m) >= 0.5:
        sg = np.sign(m)
        for hh in (24, 72):
            r[f"по 1-му часу {hh}ч %"] = sg * r[f"1ч→{hh}ч %"] - FEE
            r[f"против 1-го часа {hh}ч %"] = -sg * r[f"1ч→{hh}ч %"] - FEE
    r["лонг за 24ч до %"] = r["до 24ч %"] - FEE
    return r


def cell(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def main():
    os.makedirs(OUT, exist_ok=True)
    ev = events()
    data = {}
    for s in ["BTCUSDT", "ETHUSDT", "SOLUSDT"] + ALTS:
        k = klines(s, "15m")
        if k is not None:
            k = k.set_index("open_time")
            data[s] = (k.open, k.high, k.low)
    rows = []
    for kind, T in ev:
        for ctl, tt in (("новость", T), ("контроль (за неделю)", T - 7 * 24 * H)):
            alt = []
            for s, (o, h, l) in data.items():
                r = measure(o, h, l, tt)
                if r is None:
                    continue
                if s in ALTS:
                    alt.append(r)
                else:
                    rows.append({"монета": s, "тип": kind, "что": ctl, "дата": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d"),
                                 "год": pd.to_datetime(T, unit="ms").year, **r})
            if len(alt) >= 8:
                a = pd.DataFrame(alt).median(numeric_only=True).to_dict()
                rows.append({"монета": "корзина альтов", "тип": kind, "что": ctl,
                             "дата": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d"), "год": pd.to_datetime(T, unit="ms").year, **a})
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/rows.csv", index=False)
    L = ["# Макро-новости США и крипта", "", __doc__.strip(), "",
         "Ячейки: среднее / медиана (доля > 0, n), %. Размах и |ход| — медиана.", ""]
    for kind in ("CPI", "FOMC"):
        L += [f"## {kind}", ""]
        g = d[d["тип"] == kind]
        rx = g.assign(**{"|15 мин|": g["15 мин %"].abs(), "|1 ч|": g["1 ч %"].abs()}).groupby(["монета", "что"])[
            ["|15 мин|", "|1 ч|", "размах 1ч %"]].median().round(2)
        L += ["### Сила реакции (медиана)", "", rx.to_markdown(), ""]
        cols = ["до 24ч %", "до 4ч %", "1ч→24ч %", "1ч→72ч %", "по 1-му часу 24ч %", "против 1-го часа 24ч %",
                "по 1-му часу 72ч %", "против 1-го часа 72ч %", "лонг за 24ч до %"]
        for s, x in g[g["что"] == "новость"].groupby("монета"):
            c = g[(g["монета"] == s) & (g["что"] != "новость")]
            t = pd.DataFrame({"новость": {k: cell(x[k]) for k in cols}, "контроль": {k: cell(c[k]) for k in cols}})
            cr = round(x["1 ч %"].corr(x["1ч→24ч %"]), 2)
            L += [f"### {kind} · {s} (связь 1-го часа и следующих суток: {cr})", "", t.to_markdown(), ""]
        n = g[g["что"] == "новость"]
        L += ["По годам — «против 1-го часа 24ч» и «лонг за 24ч до»", "",
              n.groupby(["год", "монета"])[["против 1-го часа 24ч %", "лонг за 24ч до %"]].mean().round(2).unstack().to_markdown(), ""]
    open(f"{OUT}/macro_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
