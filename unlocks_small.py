"""
Мелкие разблокировки (меньше 1%): бывает ли перед ними памп или отскок? Идея Анастасии 03.12.2026.

СОБЫТИЕ (данные DefiLlama из results/unlocks, как в unlocks_study): день, когда разблокировалось сразу
  ≥ 0,1% от уже разблокированного (≈ предложения в обороте), «все категории».
  Только разовые выдачи, не ежедневные: за 25 дней до события не было дня с выдачей хотя бы 30% от этой,
  и обычная ежедневная выдача (медиана за 25 дней) ≤ 1/10 от события. События одной монеты — не чаще раза в 25 дней.
  Группы: 0,1–0,3%, 0,3–0,6%, 0,6–1%, для сравнения 1–3%. Периоды 2021–24 и 2025–26.
ЦЕНА: 1ч-свечи фьючерса Binance; момент события = 00:00 UTC дня разблокировки (02:00 Киев зимой).
ЧТО МЕРЯЕМ ПЕРЕД СОБЫТИЕМ (окна 14 / 7 дней):
  «памп» — максимум хая в окне к цене в начале окна; «отскок» — самый большой рост от минимума окна до хая после
  этого минимума; доли случаев ≥ +15% и ≥ +30%; всё то же минус BTC за окно.
  ФОН: те же монеты в обычные дни (каждые 7 дней, в ±30 днях нет разблокировки ≥0,1%) — чтобы понять, чаще ли
  памп перед разблокировкой, чем просто так.
ЛОНГ ПЕРЕД СОБЫТИЕМ: вход за 14 / 10 / 7 / 3 дня (открытие часа), выход за 1 день до события или раньше по тейку /
  стопу. Стоп −10 / −15%, тейк +15 / +30% / без тейка. Комиссия 0,1%, фандинг учтён. Для сравнения — те же
  сделки на фоне.
MODE=prep → shard → combine. Живых ботов не трогает.
"""

import datetime as dt
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import short_struct as SS

OUT = "results/unlocks_small"
SHARD, NSHARDS = int(os.environ.get("SHARD", "0")), int(os.environ.get("NSHARDS", "1"))
H, DAYMS = 3600 * 1000, 24 * 3600 * 1000
D0 = dt.date(2020, 11, 1)
ENTRIES = (14, 10, 7, 3)
STOPS = (10, 15)
TAKES = (15, 30, None)
FEE = 0.1
GROUPS = [0.1, 0.3, 0.6, 1, 3]
LABELS = ["0,1–0,3%", "0,3–0,6%", "0,6–1%", "1–3%"]


def events():
    meta = pd.read_csv("results/unlocks/unlocks_meta.csv", low_memory=False)
    daily = pd.read_csv("results/unlocks/unlocks_daily.csv.gz")
    perps = set(Hst.list_symbols())
    gsym = {}
    for _ in range(6):
        r = Hst.get("https://api.coingecko.com/api/v3/coins/list")
        if r is not None and r.status_code == 200:
            gsym = {x["id"]: x["symbol"] for x in r.json()}
            break
        import time
        time.sleep(20)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    rows, allev = [], []
    for _, m in meta.iterrows():
        tk = str(gsym.get(str(m.get("gecko_id")), "") or m.get("metadata.ticker") or "").upper().strip()
        if not tk or tk == "NAN":
            continue
        sym = next((s for s in (f"{tk}USDT", f"1000{tk}USDT") if s in perps), None)
        if sym is None:
            continue
        d = daily[daily.protocol == m.protocol].sort_values("date")
        d = d[(d.date >= "2020-06-01") & (d.date < today)]
        if len(d) < 60:
            continue
        tot = d["unlocked_total"].to_numpy(float)
        inc = np.r_[0, np.diff(tot)]
        prev = np.r_[np.nan, tot[:-1]]
        size = np.where(prev > 0, inc / prev * 100, 0.0)
        size = np.nan_to_num(size)
        last = None
        for i in np.where(size >= 0.1)[0]:
            day = pd.Timestamp(d.date.iloc[i])
            allev.append({"symbol": sym, "дата": d.date.iloc[i]})
            if i < 25 or size[i] >= 3 or day < pd.Timestamp("2021-01-01"):
                continue
            w = size[i - 25:i]
            if (w >= 0.3 * size[i]).any() or np.median(w) > size[i] / 10:
                continue
            if last is not None and (day - last).days < 25:
                continue
            last = day
            rows.append({"protocol": m.protocol, "symbol": sym, "дата": d.date.iloc[i], "размер, %": size[i]})
    return pd.DataFrame(rows), pd.DataFrame(allev)


def long_trade(o, h, l, c, t, j, jx, stop, take, fund):
    """Лонг по открытию свечи j, выход по открытию свечи jx или раньше по стопу/тейку."""
    if jx <= j or jx >= len(o):
        return np.nan
    e = o[j]
    hh, ll = h[j:jx], l[j:jx]
    js = np.argmax(ll <= e * (1 - stop / 100)) if (ll <= e * (1 - stop / 100)).any() else 10**9
    jt = np.argmax(hh >= e * (1 + take / 100)) if take and (hh >= e * (1 + take / 100)).any() else 10**9
    if js == jt == 10**9:
        r, k = (o[jx] / e - 1) * 100, jx - j
    elif js <= jt:
        r, k = -stop, js + 1
    else:
        r, k = take, jt + 1
    return r - fund.short_gain(t[j], t[j] + k * H) - FEE


def coin(sym, evs, quiet_days, btc):
    k = PL.klines_any("um", sym, D0, dt.datetime.now(dt.timezone.utc).date())
    if k is None or len(k) < 24 * 60:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, h, l, c = (k[x].to_numpy() for x in ("open", "high", "low", "close"))
    fund = SS.Fund(*SS.funding_raw(sym))

    def idx(ts):
        i = int(np.searchsorted(t, ts))
        return i if i < len(t) and abs(t[i] - ts) < 2 * H else None

    def bpx(ts):
        i = np.searchsorted(btc[0], ts)
        return btc[1][i] if i < len(btc[0]) else np.nan

    def one(ts, base):
        j0 = idx(ts)
        if j0 is None:
            return None
        r = dict(base)
        r["t"] = ts
        for n in (14, 7):
            js = idx(ts - n * DAYMS)
            if js is None:
                return None
            hh, ll = h[js:j0], l[js:j0]
            b = (bpx(ts) / bpx(ts - n * DAYMS) - 1) * 100
            r[f"памп {n}д, %"] = (hh.max() / o[js] - 1) * 100
            imin = int(np.argmin(ll))
            r[f"отскок {n}д, %"] = (hh[imin:].max() / ll[imin] - 1) * 100
            r[f"цена {n}д, %"] = (o[j0] / o[js] - 1) * 100
            r[f"цена {n}д − BTC"] = r[f"цена {n}д, %"] - b
        jx = idx(ts - DAYMS)
        for en in ENTRIES:
            j = idx(ts - en * DAYMS)
            for st in STOPS:
                for tk in TAKES:
                    r[f"лонг −{en}д стоп{st} тейк{tk or 'нет'}"] = \
                        long_trade(o, h, l, c, t, j, jx, st, tk, fund) if j is not None and jx is not None else np.nan
        return r

    rows = []
    for _, e in evs.iterrows():
        ts = int(pd.Timestamp(e["дата"], tz="UTC").timestamp() * 1000)
        x = one(ts, {**dict(e), "вид": "разблокировка"})
        if x:
            rows.append(x)
    first = t[0] + 20 * DAYMS
    qd = np.array([pd.Timestamp(d, tz="UTC").timestamp() * 1000 for d in quiet_days], dtype="int64") \
        if len(quiet_days) else np.array([], dtype="int64")
    ts = int(pd.Timestamp("2021-01-04", tz="UTC").timestamp() * 1000)
    while ts < t[-1] - 2 * DAYMS:
        if ts > first and not (len(qd) and (np.abs(qd - ts) < 30 * DAYMS).any()):
            x = one(ts, {"symbol": sym, "дата": pd.Timestamp(ts, unit="ms").date().isoformat(), "вид": "фон"})
            if x:
                rows.append(x)
        ts += 7 * DAYMS
    return rows


def prep():
    os.makedirs(OUT, exist_ok=True)
    ev, allev = events()
    ev.to_csv(f"{OUT}/events_list.csv", index=False)
    allev.to_csv(f"{OUT}/all_unlock_days.csv.gz", index=False)
    print("событий:", len(ev), "монет:", ev.symbol.nunique() if len(ev) else 0)
    print(pd.cut(ev["размер, %"], GROUPS, labels=LABELS, right=False).value_counts())


def run_shard():
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    ev = pd.read_csv(f"{OUT}/events_list.csv")
    allev = pd.read_csv(f"{OUT}/all_unlock_days.csv.gz")
    syms = sorted(ev.symbol.unique())
    mine = [s for i, s in enumerate(syms) if i % NSHARDS == SHARD]
    b = PL.klines_any("um", "BTCUSDT", D0, dt.datetime.now(dt.timezone.utc).date())
    btc = (b.open_time.to_numpy(), b.open.to_numpy())

    def work(s):
        try:
            return coin(s, ev[ev.symbol == s], allev[allev.symbol == s]["дата"].tolist(), btc)
        except Exception as ex:  # noqa: BLE001
            print(f"{s}: {ex!r}", file=sys.stderr)
            return []

    rows = []
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(work, mine):
            rows += r
    pd.DataFrame(rows).to_csv(f"{OUT}/parts/u{SHARD}.csv.gz", index=False)
    print(f"часть {SHARD}: строк {len(rows)}, монет {len(mine)}")


def combine():
    parts = []
    for fn in sorted(os.listdir(f"{OUT}/parts")):
        try:
            parts.append(pd.read_csv(f"{OUT}/parts/{fn}"))
        except pd.errors.EmptyDataError:
            pass
    A = pd.concat(parts, ignore_index=True)
    A["период"] = np.where(pd.to_datetime(A.t, unit="ms").dt.year <= 2024, "2021–24", "2025–26")
    A["группа"] = np.where(A["вид"] == "фон", "фон (обычные дни)",
                           pd.cut(A["размер, %"], GROUPS, labels=LABELS, right=False).astype(str))
    order = ["фон (обычные дни)"] + LABELS
    out = ["# Мелкие разблокировки: памп или отскок перед ними?", "", __doc__.strip(), "",
           f"Событий: {(A['вид'] == 'разблокировка').sum()}, монет: {A[A['вид'] == 'разблокировка'].symbol.nunique()}; "
           f"фоновых дней: {(A['вид'] == 'фон').sum()}.", ""]
    rows = []
    for (g, p), x in A.groupby(["группа", "период"]):
        r = {"группа": g, "период": p, "событий": len(x)}
        for n in (14, 7):
            r[f"памп {n}д ≥15%, %"] = round((x[f"памп {n}д, %"] >= 15).mean() * 100)
            r[f"памп {n}д ≥30%, %"] = round((x[f"памп {n}д, %"] >= 30).mean() * 100)
            r[f"отскок {n}д ≥15%, %"] = round((x[f"отскок {n}д, %"] >= 15).mean() * 100)
            r[f"цена {n}д − BTC, медиана"] = round(x[f"цена {n}д − BTC"].median(), 1)
        rows.append(r)
    T = pd.DataFrame(rows)
    T["о"] = T["группа"].map({g: i for i, g in enumerate(order)})
    out += ["## 1. Как часто перед событием был памп / отскок (и то же в обычные дни)", "",
            T.sort_values(["о", "период"]).drop(columns="о").to_markdown(index=False), ""]
    tcols = [c for c in A.columns if c.startswith("лонг ")]
    rows = []
    for c in tcols:
        for g in order:
            r = {"сделка": c, "группа": g}
            for p in ("2021–24", "2025–26"):
                v = A[(A["группа"] == g) & (A["период"] == p)][c].dropna()
                r[f"{p} n"] = len(v)
                r[f"{p} ср %"] = round(v.mean(), 2) if len(v) else np.nan
                r[f"{p} в плюсе %"] = round((v > 0).mean() * 100) if len(v) else np.nan
            rows.append(r)
    L = pd.DataFrame(rows)
    L["хуже из двух"] = L[["2021–24 ср %", "2025–26 ср %"]].min(axis=1)
    bg = L[L["группа"] == "фон (обычные дни)"].set_index("сделка")["хуже из двух"]
    L["лучше фона на"] = (L["хуже из двух"] - L["сделка"].map(bg)).round(2)
    ev = L[L["группа"] != "фон (обычные дни)"].sort_values("хуже из двух", ascending=False)
    out += ["## 2. Лонг перед разблокировкой — лучшие 25 (по худшему периоду)", "", ev.head(25).to_markdown(index=False), "",
            "## 3. Те же сделки в обычные дни (фон)", "",
            L[L["группа"] == "фон (обычные дни)"].sort_values("хуже из двух", ascending=False).head(10).to_markdown(index=False), ""]
    ex = A[(A["вид"] == "разблокировка") & A["группа"].isin(LABELS[:3])].nlargest(15, "памп 14д, %")
    out += ["## Примеры: самые сильные пампы перед мелкой разблокировкой", "",
            ex[["symbol", "дата", "размер, %", "памп 14д, %", "отскок 14д, %", "цена 14д − BTC"]].round(2).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/unlocks_small_all.csv.gz", index=False)
    with open(f"{OUT}/unlocks_small_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), run_shard)()
