"""Ликвидации ДО пампа (идея Анастасии 16.12.2026): есть ли аномальные ликвидации за часы/дни до пампа.

ДАННЫЕ: Coinalyze (только Binance, $), часовые: ликвидации лонгов/шортов и цена (ohlcv) по всем USDT-перпетуалам,
  с 01.09.2026 по сегодня (часовую историю Coinalyze хранит несколько месяцев).
ПАМП: монета выросла ≥ 30% от минимума последних 24 ч (как наш журнал пампов). Событие — час, когда это впервые
  случилось; у монеты не чаще раза в 3 дня. СТАРТ ПАМПА — час того самого 24-часового минимума (до него памп ещё не шёл).
  Берём пампы 01.11–14.12.2026.
ПРИЗНАК: ликвидации за последний час (и за последние 24 ч) против среднего за такой же отрезок за 7 / 10 / 15 дней
  до этого. Во сколько раз больше. Отдельно лонги, шорты и всего. Смотрим в точках: за 1, 6, 24, 48, 72 ч до старта.
ГЛАВНОЕ — СРАВНЕНИЕ: те же признаки во ВСЕ остальные часы всех монет (обычная жизнь). Если «×3 ликвидаций» бывает
  перед пампом так же часто, как в обычный час, — это не признак. И обратный вопрос: после часа с «×3…×5» как часто
  за 72 ч начинается памп (точность сигнала) против обычной частоты пампов.
"""
import os
import time

import numpy as np
import pandas as pd
import requests

import history as Hst
import tradfi

OUT = "results/pre_liq"
KEY = os.environ.get("COINALYZE_KEY", "")
H = 3600
FRM = int(pd.Timestamp("2026-09-01", tz="UTC").timestamp())
P0, P1 = pd.Timestamp("2026-11-01", tz="UTC").timestamp(), pd.Timestamp("2026-12-15", tz="UTC").timestamp()
RATIOS = (2, 3, 4, 5)
BACKS = (7, 10, 15)


def cz(endpoint, syms, rename):
    out = {}
    to = int(time.time())
    for i in range(0, len(syms), 10):
        batch = syms[i:i + 10]
        for _ in range(8):
            time.sleep(2.5)
            try:
                r = requests.get(f"https://api.coinalyze.net/v1/{endpoint}", headers={"api_key": KEY}, timeout=60,
                                 params={"symbols": ",".join(f"{s}_PERP.A" for s in batch), "interval": "1hour",
                                         "from": FRM, "to": to, "convert_to_usd": "true"})
            except requests.RequestException as e:
                print("сеть", e)
                time.sleep(10)
                continue
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After", 30)) + 2)
                continue
            if r.status_code != 200:
                print(endpoint, r.status_code, r.text[:200])
                break
            for it in r.json():
                h = pd.DataFrame(it.get("history") or [])
                if len(h):
                    out[it["symbol"].replace("_PERP.A", "")] = h.rename(columns=rename)
            break
        if i % 100 == 0:
            print(endpoint, i, len(out), flush=True)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI]
    px = cz("ohlcv-history", syms, {"o": "o", "h": "h", "l": "l", "c": "c", "v": "v"})
    lq = cz("liquidation-history", list(px), {"l": "ll", "s": "ls"})
    print("цены", len(px), "ликвидации", len(lq), flush=True)
    pumps, hours = [], []
    for s, p in px.items():
        if s not in lq or len(p) < 24 * 40:
            continue
        p = p.set_index("t").sort_index()
        full = pd.RangeIndex(int(p.index.min()), int(p.index.max()) + H, H)
        p = p.reindex(full).ffill()
        q = lq[s].set_index("t").reindex(full).fillna(0)
        liq = pd.DataFrame({"ll": q.ll, "ls": q.ls, "all": q.ll + q.ls}, index=full)
        f = pd.DataFrame(index=full)
        for col in ("ll", "ls", "all"):
            for b in BACKS:
                base1 = liq[col].shift(1).rolling(24 * b).mean()            # средний час за b дней до этого часа
                f[f"{col} 1ч ×{b}д"] = liq[col] / base1.replace(0, np.nan)
                d24 = liq[col].rolling(24).sum()
                base24 = d24.shift(24).rolling(24 * b, min_periods=24 * b // 2).mean()  # средние сутки
                f[f"{col} 24ч ×{b}д"] = d24 / base24.replace(0, np.nan)
            f[f"{col} 1ч $"] = liq[col]
            f[f"{col} 24ч $"] = liq[col].rolling(24).sum()
        low24 = p.l.rolling(24).min()
        up = p.h / low24 - 1
        # пампы
        last = -10**12
        for t in full[(full >= P0) & (full < P1)]:
            if up[t] >= 0.30 and t - last >= 3 * 24 * H:
                w = p.l.loc[t - 23 * H:t]
                start = int(w.idxmin())
                last = t
                rec = {"монета": s, "памп (UTC)": pd.to_datetime(t, unit="s").strftime("%Y-%m-%d %H:%M"),
                       "старт (UTC)": pd.to_datetime(start, unit="s").strftime("%Y-%m-%d %H:%M"),
                       "рост %": round(up[t] * 100, 1)}
                for lag in (1, 6, 24, 48, 72):
                    tt = start - lag * H
                    if tt in f.index:
                        for c in f.columns:
                            rec[f"{c} @-{lag}ч"] = f.at[tt, c]
                pumps.append(rec)
        # обычные часы (для сравнения и точности) — каждый 3-й час периода
        sub = f.loc[(f.index >= P0) & (f.index < P1)].iloc[::3].copy()
        # был ли старт пампа в следующие 72 ч (по этой же монете)
        sub["памп за 72ч"] = 0
        sub["symbol"] = s
        hours.append(sub)
    P = pd.DataFrame(pumps)
    Hh = pd.concat(hours)
    # разметка «памп в ближайшие 72 ч» по стартам
    starts = {}
    for r in P.itertuples():
        starts.setdefault(r.монета, []).append(pd.Timestamp(r._3, tz="UTC").timestamp())
    lab = np.zeros(len(Hh), dtype=int)
    for i, (s, t) in enumerate(zip(Hh.symbol.values, Hh.index.values)):
        for st in starts.get(s, []):
            if 0 < st - t <= 72 * H:
                lab[i] = 1
                break
    Hh["памп за 72ч"] = lab
    P.to_csv(f"{OUT}/pumps.csv.gz", index=False)
    Hh.reset_index(names="t").to_csv(f"{OUT}/hours.csv.gz", index=False)

    md = [__doc__, f"\nПампов (≥30% от минимума 24 ч, 01.11–14.12): {len(P)}; монет: {P['монета'].nunique()}. "
                   f"Обычных часов в сравнении: {len(Hh)}; доля часов, после которых за 72 ч начался памп: "
                   f"{Hh['памп за 72ч'].mean():.2%}\n"]
    md.append("## 1. Как часто перед пампом ликвидации в N раз выше обычного — против обычного часа\n")
    md.append("Ячейка: доля пампов с признаком (в момент «за X ч до старта») | доля обычных часов с тем же признаком.\n")
    for kind in ("1ч", "24ч"):
        for col, nm in (("all", "всего"), ("ls", "шортов"), ("ll", "лонгов")):
            tab = []
            for b in BACKS:
                for k in RATIOS:
                    row = {"признак": f"{nm}: за {kind} ≥ ×{k} от среднего за {b} дн."}
                    base = (Hh[f"{col} {kind} ×{b}д"] >= k).mean()
                    for lag in (1, 6, 24, 48, 72):
                        c = f"{col} {kind} ×{b}д @-{lag}ч"
                        if c in P:
                            row[f"за {lag}ч"] = f"{(P[c] >= k).mean():.0%}"
                    row["обычный час"] = f"{base:.0%}"
                    tab.append(row)
            md.append(f"\n### {nm}, окно {kind}\n")
            md.append(pd.DataFrame(tab).to_markdown(index=False))
    md.append("\n## 2. Точность: после часа с признаком — как часто за 72 ч стартует памп (база — все часы)\n")
    tab = []
    for kind in ("1ч", "24ч"):
        for col, nm in (("all", "всего"), ("ls", "шортов"), ("ll", "лонгов")):
            for k in RATIOS:
                c = f"{col} {kind} ×10д"
                m = Hh[c] >= k
                m2 = m & (Hh[f"{col} {kind} $"] >= 20_000)
                tab.append({"признак (×к среднему за 10 дн.)": f"{nm} {kind} ≥ ×{k}", "часов": int(m.sum()),
                            "памп за 72ч": f"{Hh.loc[m, 'памп за 72ч'].mean():.2%}" if m.sum() else "—",
                            "то же и ≥ $20k": f"{Hh.loc[m2, 'памп за 72ч'].mean():.2%} ({int(m2.sum())})" if m2.sum() else "—"})
    md.append(f"База: {Hh['памп за 72ч'].mean():.2%}\n")
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    open(f"{OUT}/pre_liq_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:8000])


if __name__ == "__main__":
    main()
