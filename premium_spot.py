"""
Премия фьючерса к споту: шортить фьючерс, когда он заметно дороже спота, и ждать схождения (идея 03.12.2026).

ДАННЫЕ (архив Binance, 1h, 2024-01 … 2026-11): индекс премии фьючерса (premiumIndexKlines: (фьючерс − индекс
  спота разных бирж) / индекс), свечи фьючерса, свечи спота Binance (если есть), фандинг.
СОБЫТИЕ: закрытие часа с премией ≥ P (0,5 / 1 / 2 / 3%) — «фьючерс дороже спота»; зеркально премия ≤ −P —
  «фьючерс дешевле спота». По монете — не чаще раза в 24 ч на каждом пороге. Монеты с оборотом ≥ $5M в сутки.
ЧТО ДАЛЬШЕ: за сколько часов премия вернулась к ≤ P/4 (схождение); что сделала цена фьючерса за 4 / 24 / 72 ч.
СДЕЛКИ (вход по открытию следующего часа, комиссия 0,1% за ногу за круг, фандинг учтён):
  «только фьючерс» — шорт фьючерса (при отрицательной премии — лонг); выход при схождении премии или по времени
  24 / 72 ч; стоп 5 / 10 / 15% по цене.
  «с хеджем» — шорт фьючерса + лонг спота на ту же сумму (только монеты со спотом на Binance): зарабатываем
  схождение премии и фандинг, движение цены почти гасится. Выход при схождении или через 72 ч.
Результат «с хеджем» — % от суммы ОДНОЙ ноги (на обе ноги нужен двойной капитал).
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL
import short_struct as SS
import tradfi

OUT = "results/premium_spot"
D0 = dt.date(2023, 12, 1)
T0 = pd.Timestamp("2024-01-01").value // 10**6
H = 3600 * 1000
PS = (0.5, 1.0, 2.0, 3.0)
STOPS = (5, 10, 15)
HOLDS = (24, 72)
FEE = 0.1
STABLE = ("USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "BTCDOM", "USDE", "XUSD", "RLUSD")
SS.D0 = D0


def series(base, sym, kind):
    """1h-ряд из архива: месячные файлы; если месячного нет (последний месяц) — дневные."""
    today = dt.datetime.now(dt.timezone.utc).date()
    frames = []
    for m in Hst.months(D0, today):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/{base}/monthly/{kind}/{sym}/1h/{sym}-1h-{m:%Y-%m}.zip") \
            if m < dt.date(today.year, today.month, 1) else None
        if f is not None:
            frames.append(f)
            continue
        if m < dt.date(today.year, today.month, 1) - dt.timedelta(days=40):
            continue
        d = m
        while d < today and d < (m + dt.timedelta(days=32)).replace(day=1):
            g = PL.zip_csv(f"{Hst.ARCHIVE}/{base}/daily/{kind}/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
            if g is not None:
                frames.append(g)
            d += dt.timedelta(days=1)
    if not frames:
        return None
    df = pd.concat(frames)
    df = df[pd.to_numeric(df.iloc[:, 0], errors="coerce").notna()].iloc[:, :8].astype(float)
    df = df.iloc[:, [0, 1, 2, 3, 4, 7]]
    df.columns = ["t", "o", "h", "l", "c", "qv"]
    t = df.t.to_numpy()
    df["t"] = np.where(t > 1e14, t // 1000, t)
    return df.drop_duplicates("t").sort_values("t").set_index("t")


def coin(sym, spot_ok):
    fut = series("data/futures/um", sym, "klines")
    prem = series("data/futures/um", sym, "premiumIndexKlines")
    if fut is None or prem is None or len(fut) < 24 * 60:
        return []
    spot = series("data/spot", sym, "klines") if spot_ok else None
    idx = fut.index
    P = prem["c"].reindex(idx).to_numpy() * 100
    o, h, l, c = (fut[x].to_numpy() for x in ("o", "h", "l", "c"))
    so = spot["o"].reindex(idx).to_numpy() if spot is not None else None
    turn = pd.Series(fut["qv"].to_numpy()).rolling(24 * 7, min_periods=24).sum().to_numpy() / 7
    fund = SS.Fund(*SS.funding_raw(sym))
    t = idx.to_numpy().astype("int64")
    rows = []
    n = len(t)
    for p in PS:
        for sgn in (1, -1):                               # 1: фьючерс дороже (шорт), −1: дешевле (лонг)
            hit = np.where((sgn * P >= p) & (t >= T0))[0]
            last = -10**9
            for i in hit:
                if i - last < 24 or i + 73 >= n or not (turn[i] >= 5e6):
                    continue
                last = i
                j = i + 1                                  # вход по открытию следующего часа
                e = o[j]
                conv = np.where(sgn * P[j:j + 168] <= p / 4)[0]
                r = {"symbol": sym, "t": int(t[i]), "порог": p, "премия": "фьючерс дороже" if sgn > 0 else "фьючерс дешевле",
                     "премия %": P[i], "схождение, ч": int(conv[0]) if len(conv) else np.nan,
                     "спот": so is not None}
                side = -sgn                                # шорт при дороже
                for hh in (4, 24, 72):
                    r[f"цена {hh}ч, %"] = (o[j + hh] / e - 1) * 100
                for hold in HOLDS:
                    cj = int(conv[0]) if len(conv) and conv[0] < hold else hold
                    for st in STOPS:
                        seg_h, seg_l = h[j:j + cj], l[j:j + cj]
                        bad = (seg_h >= e * (1 + st / 100)) if side < 0 else (seg_l <= e * (1 - st / 100))
                        if bad.any():
                            k = int(np.argmax(bad)) + 1
                            res = -st
                        else:
                            k = max(cj, 1)
                            res = side * (o[j + k] / e - 1) * 100
                        g = fund.short_gain(t[j], t[j] + k * H)
                        r[f"фьючерс {hold}ч стоп{st}"] = res + (g if side < 0 else -g) - FEE
                if so is not None and np.isfinite(so[j]):
                    k = int(conv[0]) if len(conv) and conv[0] < 72 else 72
                    if np.isfinite(so[j + k]):
                        g = fund.short_gain(t[j], t[j] + k * H)
                        fr = side * (o[j + k] / e - 1) * 100
                        sr = -side * (so[j + k] / so[j] - 1) * 100
                        r["с хеджем, %"] = fr + sr + (g if side < 0 else -g) - 2 * FEE
                        r["с хеджем: фандинг %"] = g if side < 0 else -g
                rows.append(r)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(STABLE)][k_::n_]
    try:
        r = Hst.get("https://api.binance.com/api/v3/exchangeInfo")
        spot_set = {s["symbol"] for s in r.json()["symbols"]} if r is not None and r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        spot_set = None
    R = []

    def work(s):
        try:
            return coin(s, True if spot_set is None else s in spot_set)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["t"], unit="ms").dt.year
    out = ["# Премия фьючерса к споту", "", __doc__.strip(), "",
           f"Событий: {len(A)}, монет: {A.symbol.nunique()}.", ""]
    rows = []
    for (side, p), x in A.groupby(["премия", "порог"]):
        rows.append({"премия": side, "порог %": p, "событий": len(x),
                     "сошлась за 24ч, %": round((x["схождение, ч"] <= 24).mean() * 100),
                     "медиана схождения, ч": x["схождение, ч"].median(),
                     "цена 4ч медиана %": round(x["цена 4ч, %"].median(), 2),
                     "цена 24ч медиана %": round(x["цена 24ч, %"].median(), 2),
                     "цена 72ч медиана %": round(x["цена 72ч, %"].median(), 2),
                     "в 2024 / 2025 / 2026": " / ".join(str(int((x["год"] == y).sum())) for y in (2024, 2025, 2026))})
    out += ["## 1. Что происходит после большой премии", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    tc = [c for c in A.columns if c.startswith("фьючерс ")] + ["с хеджем, %"]
    rows = []
    for (side, p), x in A.groupby(["премия", "порог"]):
        for c in tc:
            v = x[c].dropna()
            if len(v) < 20:
                continue
            r = {"премия": side, "порог %": p, "сделка": c, "сделок": len(v), "средний %": round(v.mean(), 2),
                 "медиана %": round(v.median(), 2), "в плюсе %": round((v > 0).mean() * 100)}
            for y in (2024, 2025, 2026):
                r[str(y)] = round(x[x["год"] == y][c].mean(), 2)
            r["худший год"] = min(r["2024"], r["2025"], r["2026"])
            rows.append(r)
    T = pd.DataFrame(rows).sort_values("худший год", ascending=False)
    out += ["## 2. Сделки (лучшие 30 по худшему году)", "", T.head(30).to_markdown(index=False), "",
            "## 3. С хеджем (шорт фьючерса + лонг спота) — все пороги", "",
            T[T["сделка"] == "с хеджем, %"].sort_values(["премия", "порог %"]).to_markdown(index=False), ""]
    hx = A.dropna(subset=["с хеджем, %"])
    if len(hx):
        out += [f"Фандинг в хедже, в среднем: {hx['с хеджем: фандинг %'].mean():.2f}% за сделку.", ""]
    top = A[A["премия"] == "фьючерс дороже"].nlargest(15, "премия %")
    out += ["## Примеры: самые большие премии", "",
            top[["symbol", "t", "премия %", "схождение, ч", "цена 24ч, %", "с хеджем, %"]]
            .assign(t=lambda d: pd.to_datetime(d["t"], unit="ms").dt.strftime("%Y-%m-%d %H:%M")).round(2)
            .to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/premium_spot_all.csv.gz", index=False)
    with open(f"{OUT}/premium_spot_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
