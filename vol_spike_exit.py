"""
Лонг после огромного всплеска объёма с подсказкой первых суток — и как из него выходить.

Случаи (из vol_spike, с 2022): всплеск ×10 к 30 дням; за первые сутки OI вырос > +12% и толпа (L/S всех аккаунтов) снизилась;
L/S толпы на всплеске ≤ 1,2 (в сводке — отдельно ≤ 0,8 / ≤ 1,0 / ≤ 1,2).
Вход: по рынку через 24 часа после закрытия свечи всплеска. Дальше — по часовым свечам и метрикам до 60 дней.

Правила выхода (если в одном часе задеты стоп и тейк — считаем стоп; комиссия 0,1%, фандинг не учтён):
  ТЕЙК x / СТОП y   — фиксированные тейк 30/50/100% и стоп 20/30%, не больше 30 дней;
  ТОЛПА ≥ 1,0 + OI−15% — выход, когда L/S толпы поднялся до 1,0+ И открытый интерес упал на 15%+ от пика после входа; стоп 30%, до 60 дней;
  ТОЛПА +0,25 + OI−15% — L/S поднялся на 0,25+ от своего минимума после входа И OI −15% от пика; стоп 30%, до 60 дней;
  ТРЕЙЛИНГ 25%      — выход, когда цена упала на 25% от максимума после входа; стоп 30%, до 60 дней.
Плюс: как часто цена дошла до +30 / +50 / +100% раньше, чем до −30% (ответ на «какой тейк»).
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2022-01-01"
import pump_life as PL  # noqa: E402

SRC = "results/vol_spike/spikes.csv.gz"
DIR = "results/vol_spike_exit"
H, D = 3600 * 1000, 24 * 3600 * 1000
FEE = 0.1
FIXED = [(30, 20), (30, 30), (50, 20), (50, 30), (100, 30)]


def cases():
    f = pd.read_csv(SRC)
    m = (f["первые сутки: OI %"] > 12) & (f["первые сутки: L/S толпа изм."] < 0) & (f["L/S толпа"] <= 1.2)
    return f[m].copy()


def simulate(k, met, entry_t):
    """k — 1h-свечи с момента входа. Возвращает словарь результатов по правилам."""
    k = k[k.open_time >= entry_t].reset_index(drop=True)
    if len(k) < 24:
        return None
    o, h, l, c = (k[x].to_numpy() for x in ("open", "high", "low", "close"))
    t = k.open_time.to_numpy()
    px = o[0]
    OI, LS = PL.AsOf(met, "oi_usd"), PL.AsOf(met, "glob")
    oi = np.array([OI.at(x + H, 2 * H) for x in t])
    ls = np.array([LS.at(x + H, 2 * H) for x in t])
    res = {}
    n30, n60 = min(len(k), 30 * 24), min(len(k), 60 * 24)
    for take, stop in FIXED:
        r, why = None, "время"
        for j in range(n30):
            if l[j] <= px * (1 - stop / 100):
                r, why = -stop, "стоп"
                break
            if h[j] >= px * (1 + take / 100):
                r, why = take, "тейк"
                break
        if r is None:
            r = (c[n30 - 1] / px - 1) * 100
        res[f"ТЕЙК {take} / СТОП {stop}"] = (r - FEE, why, (j + 1) / 24)

    def rule(cond, name):
        peak_oi, min_ls, hi = -np.inf, np.inf, px
        for j in range(n60):
            if l[j] <= px * 0.7:
                res[name] = (-30 - FEE, "стоп", (j + 1) / 24)
                return
            hi = max(hi, h[j])
            if oi[j] == oi[j]:
                peak_oi = max(peak_oi, oi[j])
            if ls[j] == ls[j]:
                min_ls = min(min_ls, ls[j])
            if j >= 4 and cond(j, peak_oi, min_ls, hi):
                res[name] = ((c[j] / px - 1) * 100 - FEE, "сигнал", (j + 1) / 24)
                return
        res[name] = ((c[n60 - 1] / px - 1) * 100 - FEE, "время", n60 / 24)

    rule(lambda j, p, m, hi: ls[j] >= 1.0 and oi[j] <= p * 0.85, "ТОЛПА ≥ 1,0 + OI −15%")
    rule(lambda j, p, m, hi: ls[j] >= m + 0.25 and oi[j] <= p * 0.85, "ТОЛПА +0,25 + OI −15%")
    rule(lambda j, p, m, hi: c[j] <= hi * 0.75, "ТРЕЙЛИНГ 25%")
    # что раньше: +30/+50/+100 или −30
    for up in (30, 50, 100):
        hit = "ничего"
        for j in range(n60):
            if l[j] <= px * 0.7:
                hit = "−30"
                break
            if h[j] >= px * (1 + up / 100):
                hit = f"+{up}"
                break
        res[f"до +{up} раньше −30"] = hit
    res["макс рост 60д %"] = (h[:n60].max() / px - 1) * 100
    return res


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    cs = cases()
    syms = sorted(cs.symbol.unique())[k_::n_]
    rows = []
    for s in syms:
        for r in cs[cs.symbol == s].itertuples():
            entry = int(r.t) + 4 * H + D
            d0 = dt.datetime.fromtimestamp(entry / 1000, dt.timezone.utc).date() - dt.timedelta(days=1)
            d1 = d0 + dt.timedelta(days=62)
            try:
                k = PL.klines_any("um", s, d0, d1)
                met = PL.metrics(s, {d0 + dt.timedelta(days=i) for i in range(63)})
                if k is None or met is None or not len(met):
                    continue
                out = simulate(k, met, entry)
            except Exception as e:  # noqa: BLE001
                print(s, "ошибка", repr(e), flush=True)
                continue
            if not out:
                continue
            row = {"symbol": s, "t": int(r.t), "год": int(r.год)}
            for name, v in out.items():
                if isinstance(v, tuple):
                    row[f"{name} | %"], row[f"{name} | итог"], row[f"{name} | дней"] = v
                else:
                    row[name] = v
            rows.append(row)
        print(s, "сделок", len(rows), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def combine():
    d = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    sp = pd.read_csv(SRC)[["symbol", "t", "L/S толпа"]].rename(columns={"L/S толпа": "LS"})
    d = d.drop(columns=["L/S толпа"], errors="ignore").merge(sp, on=["symbol", "t"], how="left")
    d.to_csv(f"{DIR}/trades.csv.gz", index=False)
    d["период"] = np.where(d["год"] <= 2024, "2022–24", "2025–26")
    rules = [c[:-4] for c in d.columns if c.endswith(" | %")]
    out = ["# Лонг после огромного всплеска (OI ↑ и толпа ↓ за первые сутки): какой тейк и когда выходить", "",
           "Вход через 24 ч после всплеска. Средний результат на сделку в % цены (комиссия 0,1%, фандинг не учтён), "
           "в плюсе — доля прибыльных, сумма — сумма % за период, дней — сколько в среднем держали.", ""]
    for th in (0.8, 1.0, 1.2):
        g = d[d["LS"] <= th]
        out += [f"## Толпа на всплеске ≤ {th} — сделок: {len(g)} "
                f"(2022–24: {int((g['период'] == '2022–24').sum())}, 2025–26: {int((g['период'] == '2025–26').sum())})", ""]
        rows = []
        for rname in rules:
            row = {"правило": rname}
            for p in ("2022–24", "2025–26"):
                x = g[g["период"] == p][f"{rname} | %"]
                row[f"в среднем {p}"] = f"{x.mean():+.1f}%" if len(x) else "—"
                row[f"в плюсе {p}"] = f"{(x > 0).mean() * 100:.0f}%" if len(x) else "—"
                row[f"сумма {p}"] = f"{x.sum():+.0f}%" if len(x) else "—"
            row["дней"] = f"{g[f'{rname} | дней'].mean():.1f}"
            yrs = g.groupby("год")[f"{rname} | %"].mean()
            for y, v in yrs.items():
                row[str(y)] = f"{v:+.1f}%"
            rows.append(row)
        out += [pd.DataFrame(rows).to_markdown(index=False), ""]
        hit = []
        for up in (30, 50, 100):
            col = f"до +{up} раньше −30"
            for p in ("2022–24", "2025–26"):
                x = g[g["период"] == p][col]
                hit.append({"цель": f"+{up}%", "период": p, "дошла до цели": f"{(x == f'+{up}').mean() * 100:.0f}%",
                            "сначала −30%": f"{(x == '−30').mean() * 100:.0f}%", "ни то, ни другое за 60 дн.": f"{(x == 'ничего').mean() * 100:.0f}%"})
        out += ["**Какой тейк: что раньше — цель или −30% от входа (за 60 дней)**", "", pd.DataFrame(hit).to_markdown(index=False), "",
                f"Максимальный рост за 60 дней после входа (медиана): {g['макс рост 60д %'].median():+.0f}%", ""]
    open(f"{DIR}/vol_spike_exit_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
