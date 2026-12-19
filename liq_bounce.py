"""Отскок после каскада ликвидаций у крупных монет (идея 19.12.2026).

Coinalyze с ликвидациями закрыт (404 с 18.12), архива ликвидаций у Binance нет — каскад узнаём по следам:
  цена за 1–2 ч упала ≥ 10 / 15 / 20%, открытый интерес за это же время упал (позиции принудительно закрыли),
  объём за эти часы во много раз выше обычного.
МОНЕТЫ: «крупные» — топ-50 по обороту фьючерса за 30 дней на день события (без акций/сырья), с 2023 года.
СОБЫТИЕ: час t, когда падение за 1 ч (закрытие t / закрытие t−1) или за 2 ч ≤ −10%; одна монета — раз в 24 ч.
ПРИЗНАКИ: падение 1 ч / 2 ч, падение BTC за те же 2 ч (общий обвал или своя монета), объём 2 ч к среднему
  за 7 дней, изменение OI за 2 ч (архив metrics), ход за 7 дней до события.
ЛОНГ с открытия часа t+1 / t+2 / t+4; выход через 12 / 24 / 48 ч; стопы 5 / 10%; тейки 10 / 15%
  (часовые свечи, стоп первым). Комиссия 0,1%, фандинг из архива.
ГЛАВНОЕ СРАВНЕНИЕ: такое же падение, но OI почти не упал (не каскад) — против падения с обвалом OI.
Режимы: MODE=prep (монеты), шарды SHARD/NSHARDS, MODE=combine. Живых ботов не трогает.
"""
import datetime as dt
import json
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2023-01-01")
import history as Hst  # noqa: E402
import pump_life as PL  # noqa: E402
import tradfi  # noqa: E402
from round_break import klines  # noqa: E402
from spot_listing2 import funding  # noqa: E402

DIR = "results/liq_bounce"
H, D, FEE = 3600_000, 86_400_000, 0.1
EXITS = [(None, None, h) for h in (12, 24, 48)] + [(s, t, h) for h in (24, 48) for s in (5, 10) for t in (None, 10, 15)]


def en(s, t, h):
    return f"с{s or 0} т{t or 0} {h}ч"


def prep():
    os.makedirs(DIR, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s != "BTCDOMUSDT"]
    json.dump(syms, open(f"{DIR}/universe.json", "w"))
    b = klines("BTCUSDT", "1h")[["open_time", "close"]]
    b.to_csv(f"{DIR}/btc.csv.gz", index=False)
    print("монет", len(syms))


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"])
    syms = json.load(open(f"{DIR}/universe.json"))[k::n]
    btc = pd.read_csv(f"{DIR}/btc.csv.gz").set_index("open_time").close
    ev, vol = [], []
    for s in syms:
        try:
            e, v = coin(s, btc)
            ev += e
            vol.append(v)
        except Exception as x:  # noqa: BLE001
            print(s, "ошибка", x, flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(ev).to_csv(f"{DIR}/parts/ev{k}.csv.gz", index=False)
    if vol:
        pd.concat(vol).to_csv(f"{DIR}/parts/vol{k}.csv.gz", index=False)


def coin(sym, btc):
    k = klines(sym, "1h")
    if k is None or len(k) < 24 * 40:
        return [], None
    ot = k.open_time.to_numpy().astype("int64")
    o, h, l, c, qv = (k[x].to_numpy() for x in ("open", "high", "low", "close", "quote_volume"))
    day = pd.Series(qv, index=pd.to_datetime(ot, unit="ms")).resample("1D").sum()
    vol = pd.DataFrame({"день": day.index.strftime("%Y-%m-%d"), "монета": sym,
                        "оборот30": day.rolling(30, min_periods=20).sum().shift(1).to_numpy()})
    cand, last = [], -10**15
    for i in range(24 * 8, len(ot) - 4):
        d1, d2 = c[i] / c[i - 1] - 1, c[i] / c[i - 2] - 1
        if min(d1, d2) > -0.10 or ot[i] - last < 24 * H:
            continue
        last = ot[i]
        cand.append(i)
    if not cand:
        return [], vol
    days = set()
    for i in cand:
        d0 = dt.datetime.fromtimestamp(ot[i] / 1000, dt.timezone.utc).date()
        days |= {d0, d0 - dt.timedelta(days=1)}
    met = PL.metrics(sym, days)
    f = funding(sym, int(ot[cand[0]]), int(ot[cand[-1]] + 3 * D))
    out = []
    for i in cand:
        t_close = int(ot[i]) + H            # закрытие часа падения
        r = {"монета": sym, "t": t_close, "день": pd.to_datetime(ot[i], unit="ms").strftime("%Y-%m-%d"),
             "падение 1ч %": round((c[i] / c[i - 1] - 1) * 100, 2), "падение 2ч %": round((c[i] / c[i - 2] - 1) * 100, 2),
             "объём 2ч / обычный": round(qv[i - 1:i + 1].sum() / (qv[i - 24 * 7:i - 1].mean() * 2 + 1e-9), 1),
             "ход 7д до %": round((c[i - 2] / c[i - 24 * 7] - 1) * 100, 1)}
        b0, b1 = btc.get(int(ot[i - 2])), btc.get(int(ot[i]))
        r["BTC 2ч %"] = round((b1 / b0 - 1) * 100, 2) if b0 and b1 else None
        if met is not None and len(met):
            a = met[met.t <= int(ot[i - 1])]            # конец часа i−2 ≈ начало окна
            b = met[met.t <= t_close]
            if len(a) and len(b) and t_close - b.t.iloc[-1] <= 15 * 60_000:
                r["OI 2ч %"] = round((b.oi.iloc[-1] / a.oi.iloc[-1] - 1) * 100, 2)
        for lag in (1, 2, 4):
            j0 = i + lag
            if j0 >= len(ot):
                continue
            p0 = o[j0]
            for s, t, hh in EXITS:
                j1 = j0 + hh
                if j1 > len(ot):
                    continue
                res, tx = (c[j1 - 1] / p0 - 1) * 100, ot[j1 - 1] + H
                for j in range(j0, j1):
                    if s and l[j] <= p0 * (1 - s / 100):
                        res, tx = -s, ot[j] + H
                        break
                    if t and h[j] >= p0 * (1 + t / 100):
                        res, tx = t, ot[j] + H
                        break
                if f is not None:
                    res -= f[(f.t >= ot[j0]) & (f.t < tx)].r.sum() * 100      # лонг платит положительный фандинг
                r[f"+{lag}ч {en(s, t, hh)}"] = round(res - FEE, 2)
        out.append(r)
    return out, vol


def combine():
    P = f"{DIR}/parts"
    ev = pd.concat([pd.read_csv(f"{P}/{x}") for x in os.listdir(P) if x.startswith("ev")], ignore_index=True)
    vol = pd.concat([pd.read_csv(f"{P}/{x}") for x in os.listdir(P) if x.startswith("vol")], ignore_index=True)
    vol["ранг"] = vol.groupby("день")["оборот30"].rank(ascending=False)
    ev = ev.merge(vol[["день", "монета", "ранг"]], on=["день", "монета"], how="left")
    ev.to_csv(f"{DIR}/events_all.csv.gz", index=False)
    d = ev[ev["ранг"] <= 50].copy()
    d["полугодие"] = pd.to_datetime(d.t, unit="ms").dt.year.astype(str) + "-H" + \
        ((pd.to_datetime(d.t, unit="ms").dt.month > 6) + 1).astype(str)
    d["падение"] = np.minimum(d["падение 1ч %"], d["падение 2ч %"])
    d["каскад"] = np.where(d["OI 2ч %"] <= -5, "OI упал ≥5%", np.where(d["OI 2ч %"] > -2, "OI почти не упал", "OI −2…−5%"))
    d["тип"] = np.where(d["BTC 2ч %"] <= -4, "общий обвал", "своя монета")
    cols = [c for c in d.columns if c.startswith("+")]

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    L = ["# Отскок после каскада ликвидаций (топ-50)", "", __doc__.strip(), "",
         f"Событий у топ-50: {len(d)} (из {len(ev)} у всех монет); с OI: {d['OI 2ч %'].notna().sum()}", "",
         "Ячейки: среднее / медиана (доля в плюсе, n), лонг, % с комиссией и фандингом.", ""]
    main_cols = ["+1ч с0 т0 12ч", "+1ч с0 т0 24ч", "+1ч с0 т0 48ч", "+2ч с0 т0 24ч", "+4ч с0 т0 24ч",
                 "+1ч с10 т15 48ч", "+1ч с5 т10 24ч"]
    for name, g in (("По силе падения", d.groupby(pd.cut(d["падение"], [-100, -20, -15, -10], right=True))),
                    ("По падению OI", d.groupby("каскад")),
                    ("Общий обвал или своя монета", d.groupby("тип"))):
        L += [f"## {name}", "", pd.DataFrame({str(k): {c: cell(x[c]) for c in main_cols} | {"n": len(x)}
                                              for k, x in g}).to_markdown(), ""]
    best = d[(d["падение"] <= -15) & (d["OI 2ч %"] <= -5)]
    L += ["## Падение ≥15% и OI упал ≥5% — все варианты выхода", "",
          pd.DataFrame({c: [cell(best[c])] for c in cols}).T.rename(columns={0: "лонг"}).to_markdown(), ""]
    L += ["## По полугодиям (+1ч, 24 ч без стопа)", ""]
    t = d.groupby(["полугодие", "каскад"])["+1ч с0 т0 24ч"].apply(cell).unstack()
    L += [t.to_markdown(), ""]
    # базовая линия: средний 24-ч ход любой монеты топ-50 в случайный час — по всем событиям всех монет не считаем;
    # вместо неё — «падение без каскада» выше и контроль «своя монета / общий обвал»
    open(f"{DIR}/liq_bounce_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:10000])


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), shard)()
