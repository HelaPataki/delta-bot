"""
«Уснувшая» монета перед пампом: цена глубоко внизу, позиций (OI) почти не осталось, объём и движение затухли —
к монете потеряли интерес (на карте ликвидаций в такие периоды пусто). Плюс фандинг: поднимается ли он за
несколько дней до пампа (особенно у монет с выплатой раз в 4 ч).

Главный вопрос — не подгонка ли это. Поэтому сравнение с базой: как часто памп бывает у ЛЮБОЙ монеты в любой день.
Снимок — на закрытии каждого дня (00:00 UTC = 02:00 Киев зимой), только прошлые данные; вход — открытие следующего дня.
Кандидат дня (широкий отбор, пороги — уже в сводке):
  • цена ниже максимума 90 дней на 40% и больше;
  • объём 7 дней не выше обычного (≤ 1× медианы 90 дней);
  или «пробуждение»: вчера монета была кандидатом, а сегодня объём ≥ 3× медианы 30 дней и свеча зелёная.
Признаки: просадка от хая 90д, цена к минимуму 30–90д (ниже ли «нижнего предела»), объём 7д к медиане 90д,
  размах свечей 7д к 90д, OI сейчас к максимуму и минимуму OI за 90 дней, OI за 7 дней, фандинг: интервал выплат,
  последняя выплата, средняя за 3 дня, средняя за дни 4–10, рост (3д − 4–10д), сколько выплат подряд росло,
  оборот за день, возраст монеты.
Итог за 30 дней: максимум (памп +50% / +100%), падение до −40% раньше пампа, цена через 30 дней, делистинг.
Сделки лонгом по дневным свечам (если в одном дне стоп и тейк — стоп), комиссия 0,1%:
  стоп 15/20/30 × тейк 30/50/100 × 14/30 дней.
База: каждая 7-я дата каждой монеты (без отбора) — только свечные признаки и итог.
Период: снимки апрель 2022 — октябрь 2026 (нужно 90 дней истории до и 30 после).
MODE=shard (SHARD/NSHARDS) → MODE=combine.
"""

import datetime as dt
import glob
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2021-12-01"
import history as Hst  # noqa: E402
import pump_funding as PF  # noqa: E402
import pump_life as PL  # noqa: E402
import spike1h as S1  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/sleep_pump"
H, D = 3600 * 1000, 24 * 3600 * 1000
T0 = pd.Timestamp("2022-04-01").value // 10**6
T1 = pd.Timestamp("2026-11-01").value // 10**6
LAST_DAY = dt.date(2026, 11, 30)
DD_MIN, VOL_MAX, WAKE = 40.0, 1.0, 3.0
STOPS, TAKES, HOLDS = (15, 20, 30), (30, 50, 100, 200), (14, 30, 60, 90)
HORIZONS = (30, 60, 90)
MAIN = "20/50/30"


def kl1d(sym):
    k = Hst.load_klines(sym, "1d")
    if k is not None and len(k):
        k = k.copy()
        for c_ in ("open_time", "open", "high", "low", "close", "quote_volume"):
            k[c_] = pd.to_numeric(k[c_], errors="coerce")
    need = pd.Timestamp(LAST_DAY).value // 10**6
    if k is not None and len(k) and k.open_time.max() >= need:
        return k
    # месячный файл за прошлый месяц ещё не выложен — дневные файлы
    d0 = dt.date(LAST_DAY.year, LAST_DAY.month, 1)
    urls = [f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1d/{sym}-1d-{d0 + dt.timedelta(days=x):%Y-%m-%d}.zip"
            for x in range((LAST_DAY - d0).days + 1)]
    fr = [f for f in map(PL.zip_csv, urls) if f is not None]
    if fr:
        x = pd.concat(fr)
        x = x[pd.to_numeric(x.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
        x.columns = Hst.COLS
        k = x if k is None or not len(k) else pd.concat([k, x])
    if k is None or not len(k):
        return None
    k = k.copy()
    for c_ in ("open_time", "open", "high", "low", "close", "quote_volume"):
        k[c_] = pd.to_numeric(k[c_], errors="coerce")
    return k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def outcome(o, h, l, c, t, i, end_ok):
    """Итог от открытия дня i+1 на 30 / 60 / 90 дней (для 60 и 90 — те же поля с припиской «(60д)», «(90д)»)."""
    j = i + 1
    e = o[j]
    n = min(max(HORIZONS), len(t) - j)
    r = {"дней данных": n}
    for H in HORIZONS:
        m = min(H, n)
        hh, ll = h[j:j + m] / e * 100 - 100, l[j:j + m] / e * 100 - 100
        sfx = "" if H == 30 else f" ({H}д)"
        p50 = np.flatnonzero(hh >= 50)
        d40 = np.flatnonzero(ll <= -40)
        r[f"макс{sfx or ' 30д'} %"] = hh.max()
        r[f"памп 50{sfx}"] = bool(len(p50))
        r[f"памп 100{sfx}"] = bool((hh >= 100).any())
        r[f"−40 раньше пампа{sfx}"] = bool(len(d40) and (not len(p50) or d40[0] < p50[0]))
        r[f"делистинг{sfx}"] = bool(m < H and not end_ok)
        if H == 30:
            r["день макса"] = int(np.argmax(hh)) + 1
            r["мин 30д %"] = ll.min()
            r["через 30д %"] = (c[j + m - 1] / e - 1) * 100
    return r


def coin(sym):
    k = kl1d(sym)
    if k is None or len(k) < 130:
        return [], []
    t = k.open_time.to_numpy().astype(np.int64)
    o, h, l, c, qv = (k[x].to_numpy(float) for x in ("open", "high", "low", "close", "quote_volume"))
    end_ok = t[-1] >= pd.Timestamp(LAST_DAY).value // 10**6 - 2 * D
    rng = (h - l) / np.where(c > 0, c, np.nan) * 100
    base, cand = [], []
    state = np.zeros(len(t), bool)
    for i in range(90, len(t) - 1):
        hi90 = h[i - 89:i + 1].max()
        dd = (1 - c[i] / hi90) * 100 if hi90 > 0 else np.nan
        med90 = np.median(qv[i - 89:i + 1])
        v7 = qv[i - 6:i + 1].mean() / med90 if med90 > 0 else np.nan
        state[i] = dd >= DD_MIN and v7 <= VOL_MAX
        tc = t[i] + D                                                # закрытие дня i
        if tc < T0 or tc >= T1 or o[i + 1] <= 0:
            continue
        kf = {"symbol": sym, "t": int(tc), "просадка от хая 90д %": dd, "объём 7д / медиана 90д": v7,
              "возраст дн": i}
        if i % 7 == 0:
            base.append({**kf, **outcome(o, h, l, c, t, i, end_ok)})
        med30 = np.median(qv[i - 30:i])
        wake = bool(state[i - 1] and med30 > 0 and qv[i] >= WAKE * med30 and c[i] > o[i])
        if not (state[i] or wake):
            continue
        lo30, lo90 = l[i - 30:i].min(), l[i - 90:i].min()
        r = {**kf, "кандидат": bool(state[i]), "пробуждение": wake,
             "объём дня / медиана 30д": qv[i] / med30 if med30 > 0 else np.nan,
             "свеча дня %": (c[i] / o[i] - 1) * 100,
             "цена к мин 30д %": (c[i] / lo30 - 1) * 100, "цена к мин 90д %": (c[i] / lo90 - 1) * 100,
             "размах 7д / 90д": np.nanmean(rng[i - 6:i + 1]) / np.nanmean(rng[i - 89:i + 1]),
             "оборот дня $M": qv[i] / 1e6,
             "дней подряд кандидат": int(np.argmin(state[i::-1])) if not state[:i + 1].all() else i + 1}
        r.update(outcome(o, h, l, c, t, i, end_ok))
        e = o[i + 1]
        for st in STOPS:
            for tk in TAKES:
                for n in HOLDS:
                    if i + 1 + n > len(t) and end_ok:
                        continue
                    v, _ = S1.sim_x(o, h, l, c, i + 1, e, 1, st, tk, n)
                    r[f"{st}/{tk}/{n}"] = round(v, 3)
        cand.append(r)
    if not cand:
        return base, []
    # OI и фандинг — только для кандидатов
    days = set()
    for r in cand:
        d_ = dt.datetime.fromtimestamp(r["t"] / 1000, dt.timezone.utc).date()
        days |= {d_ - dt.timedelta(days=1), d_ - dt.timedelta(days=7), d_ - dt.timedelta(days=8)}
        days |= {d_ - dt.timedelta(days=x) for x in range(8, 91) if (d_ - dt.timedelta(days=x)).toordinal() % 7 == 0}
    met = PL.metrics(sym, days)
    f = PF.funding_full(sym)
    mt = met.t.to_numpy() if met is not None and len(met) else np.array([])
    mo = met.oi_usd.to_numpy(float) if met is not None and len(met) else np.array([])
    OI = PL.AsOf(met, "oi_usd")
    for r in cand:
        tc = r["t"]
        oi0, oi7 = OI.at(tc, 3 * H), OI.at(tc - 7 * D, 3 * H)
        w = mo[(mt <= tc) & (mt > tc - 90 * D)] if len(mt) else np.array([])
        w = w[np.isfinite(w) & (w > 0)]
        r["OI / макс 90д"] = oi0 / w.max() if len(w) and oi0 == oi0 else np.nan
        r["OI / мин 90д"] = oi0 / w.min() if len(w) and oi0 == oi0 else np.nan
        r["OI за 7д %"] = (oi0 / oi7 - 1) * 100 if oi7 == oi7 and oi7 and oi0 == oi0 else np.nan
        r["OI $M"] = oi0 / 1e6 if oi0 == oi0 else np.nan
        if f is not None and len(f):
            x = f[f.t <= tc]
            if len(x):
                r["интервал ч"] = float(x.hours.iloc[-1])
                r["фандинг выплата %"] = float(x.rate.iloc[-1]) * 100
                a = x[x.t > tc - 3 * D].rate * 100
                b = x[(x.t <= tc - 3 * D) & (x.t > tc - 10 * D)].rate * 100
                r["фандинг 3д ср %"] = a.mean() if len(a) else np.nan
                r["фандинг 4–10д ср %"] = b.mean() if len(b) else np.nan
                r["фандинг рост %"] = r["фандинг 3д ср %"] - r["фандинг 4–10д ср %"]
                rr = x.rate.to_numpy()[-12:]
                up = 0
                for q in range(len(rr) - 1, 0, -1):
                    if rr[q] > rr[q - 1]:
                        up += 1
                    else:
                        break
                r["выплат подряд рост"] = up
    return base, cand


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s.endswith("USDT")
            and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    B, C = [], []
    for n, s in enumerate(syms):
        try:
            b, c_ = coin(s)
            B += b
            C += c_
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if n % 10 == 0:
            print(f"{n}/{len(syms)} {s}: база {len(B)}, кандидатов {len(C)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(B).to_csv(f"{DIR}/parts/base{k_}.csv.gz", index=False)
    pd.DataFrame(C).to_csv(f"{DIR}/parts/cand{k_}.csv.gz", index=False)


# ---------------- сводка ----------------
def rd(p):
    out = []
    for f_ in glob.glob(f"{DIR}/parts/{p}*.csv.gz"):
        try:
            x = pd.read_csv(f_)
            if len(x):
                out.append(x)
        except pd.errors.EmptyDataError:
            pass
    d = pd.concat(out, ignore_index=True).replace([np.inf, -np.inf], np.nan)
    for c_ in [x for x in d.columns if x.startswith(("памп ", "−40 раньше", "делистинг"))] + ["кандидат", "пробуждение"]:
        if c_ in d:
            d[c_] = d[c_].map(lambda v: str(v).strip().lower() in ("true", "1", "1.0"))
    d["период"] = np.where(pd.to_datetime(d.t, unit="ms").dt.year <= 2024, "2022–24", "2025–26")
    return d


PER = ("2022–24", "2025–26")


def stat(x, base_rate=None, H=30):
    sfx = "" if H == 30 else f" ({H}д)"
    x = x[(x["дней данных"] >= H) | x[f"делистинг{sfx}"]] if H != 30 else x
    if not len(x):
        return "—"
    p = x[f"памп 50{sfx}"].mean() * 100
    s = f"памп {p:.1f}%"
    if base_rate:
        s += f" (×{p / base_rate:.1f})"
    return s + (f", −40 раньше {x[f'−40 раньше пампа{sfx}'].mean() * 100:.0f}%, делист {x[f'делистинг{sfx}'].mean() * 100:.0f}%, "
                f"n {len(x)}")


def brate(b, p, H):
    sfx = "" if H == 30 else f" ({H}д)"
    x = b[b["период"] == p]
    x = x[(x["дней данных"] >= H) | x[f"делистинг{sfx}"]] if H != 30 else x
    return x[f"памп 50{sfx}"].mean() * 100


def combine():
    b, d = rd("base"), rd("cand")
    d.to_csv(f"{DIR}/sleep_pump_cands.csv.gz", index=False)
    br = {(p, H): brate(b, p, H) for p in PER for H in HORIZONS}
    out = ["# «Уснувшая» монета перед пампом", "",
           "Памп — максимум +50% от входа за 30 / 60 / 90 дней (столбцы «30д», «60д», «90д»; для 60 и 90 дней — только снимки, у которых после входа есть столько дней данных, или монета делистнута). «×» — во сколько раз чаще, чем у любой монеты в любой день (база). "
           "«−40 раньше» — доля случаев, когда цена сначала упала на 40% (до пампа или без него). Делист — данные кончились раньше срока. "
           "Монета в выборке каждый день, пока она в состоянии, поэтому соседние дни повторяют одну историю — "
           "отдельно показаны «первые дни» (вошла в состояние после ≥ 14 дней вне его).", "",
           "## База (любая монета, каждый 7-й день)", ""]
    out += [f"- {p}, {H}д: {stat(b[b['период'] == p], None, H)}" for p in PER for H in HORIZONS] + [""]
    first = d[d["кандидат"] & (d["дней подряд кандидат"] <= 1)]
    sel = {"все дни-кандидаты": d[d["кандидат"]], "первый день в состоянии": first,
           "пробуждение (всплеск объёма ×3)": d[d["пробуждение"]]}
    rows = [{"выборка": k, "срок": f"{H}д", **{p: stat(x[x["период"] == p], br[(p, H)], H) for p in PER}}
            for k, x in sel.items() for H in HORIZONS]
    out += ["## Кандидаты против базы", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    feats = ["просадка от хая 90д %", "цена к мин 30д %", "цена к мин 90д %", "объём 7д / медиана 90д", "размах 7д / 90д",
             "OI / макс 90д", "OI / мин 90д", "OI за 7д %", "OI $M", "оборот дня $M", "интервал ч", "фандинг выплата %",
             "фандинг 3д ср %", "фандинг 4–10д ср %", "фандинг рост %", "выплат подряд рост", "дней подряд кандидат",
             "возраст дн", "объём дня / медиана 30д", "свеча дня %"]
    c0 = d[d["кандидат"]]
    out += ["## Признаки по группам (дни-кандидаты, границы — пятые части)", ""]
    for f_ in feats:
        if f_ not in c0:
            continue
        v = c0[f_].astype(float)
        if v.dropna().nunique() < 2:
            continue
        if v.dropna().nunique() <= 4:
            grp = [(f"{u:g}", v == u) for u in sorted(v.dropna().unique())]
        else:
            qs = np.unique(np.nanquantile(v, [0, .2, .4, .6, .8, 1]))
            qs[0], qs[-1] = -np.inf, np.inf
            grp = [(f"{a:.3g} … {bb:.3g}".replace("-inf", "−∞").replace("inf", "∞"), (v > a) & (v <= bb)) for a, bb in zip(qs[:-1], qs[1:])]
        rows = [{f_: lab, **{f"{p} · {H}д": stat(c0[m & (c0["период"] == p)], br[(p, H)], H) for p in PER for H in (30, 90)}}
                for lab, m in grp]
        out += [f"### {f_}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # фандинг у 4-часовых
    f4 = c0[c0["интервал ч"] == 4]
    if len(f4):
        rows = []
        for lab, m in (("рост фандинга > 0", f4["фандинг рост %"] > 0), ("≤ 0", f4["фандинг рост %"] <= 0),
                       ("3+ выплат подряд рост", f4["выплат подряд рост"] >= 3), ("6+ выплат подряд рост", f4["выплат подряд рост"] >= 6)):
            rows.append({"4-часовые монеты": lab, **{f"{p} · {H}д": stat(f4[m & (f4["период"] == p)], br[(p, H)], H)
                                                      for p in PER for H in (30, 90)}})
        out += ["## Фандинг у монет с выплатой раз в 4 ч", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # комбинации
    combos = {"просадка ≥60% + OI ≤ 0,3 макс": (c0["просадка от хая 90д %"] >= 60) & (c0["OI / макс 90д"] <= 0.3),
              "+ объём 7д ≤ 0,5": (c0["просадка от хая 90д %"] >= 60) & (c0["OI / макс 90д"] <= 0.3) & (c0["объём 7д / медиана 90д"] <= 0.5),
              "+ фандинг растёт": (c0["просадка от хая 90д %"] >= 60) & (c0["OI / макс 90д"] <= 0.3) & (c0["объём 7д / медиана 90д"] <= 0.5) & (c0["фандинг рост %"] > 0),
              "цена ниже мин 90д (≤ +5%) + OI ≤ 0,3": (c0["цена к мин 90д %"] <= 5) & (c0["OI / макс 90д"] <= 0.3)}
    rows = [{"правило": k, "срок": f"{H}д", **{p: stat(c0[m & (c0["период"] == p)], br[(p, H)], H) for p in PER}}
            for k, m in combos.items() for H in HORIZONS]
    out += ["## Комбинации (дни-кандидаты)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # первый день комбинации (одна история — одна сделка)
    for k, m in combos.items():
        x = c0[m].sort_values(["symbol", "t"])
        gap = x.groupby("symbol").t.diff().fillna(1e18)
        combos_first = x[gap > 14 * 24 * 3600 * 1000]
        rows = [{"срок": f"{H}д", **{p: stat(combos_first[combos_first["период"] == p], br[(p, H)], H) for p in PER}} for H in HORIZONS]
        out += [f"### Первый день правила «{k}» (повтор у монеты не раньше чем через 14 дней)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # сделки
    grid = [c_ for c_ in d.columns if c_.count("/") == 2]
    for lab, x0 in (("все дни-кандидаты", c0), ("первый день в состоянии", first), ("пробуждение", d[d["пробуждение"]])):
        rk = []
        for col in grid:
            a = {p: x0[x0["период"] == p][col].dropna() for p in PER}
            rk.append({"стоп/тейк/дней": col, **{p: f"{a[p].mean():+.2f}% ({(a[p] > 0).mean() * 100:.0f}%, {len(a[p])})" if len(a[p]) else "—" for p in PER},
                       "_s": a["2022–24"].mean() if len(a["2022–24"]) else -99})
        rk = pd.DataFrame(rk).sort_values("_s", ascending=False).drop(columns="_s")
        out += [f"## Сделки лонгом: {lab} (сверху — лучшие на 2022–24)", "", rk.to_markdown(index=False), ""]
    open(f"{DIR}/sleep_pump_summary.md", "w").write("\n".join(out))
    print("\n".join(out[:30]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
