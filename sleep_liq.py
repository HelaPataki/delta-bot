"""
«Уснувшая» монета + не было ли недавно мясорубки (идея Анастасии по MERL 18.01.2026 и PIPPIN 18.03.2026):
если за 1–2 месяца до сигнала по монете шли крупные ликвидации, толпа «пхалась» в неё и её выжимали —
такую монету скорее бросят и она сползёт. Ищем монеты, где сильных ликвидаций давно не было.

Берёт готовые снимки results/sleep_pump/sleep_pump_cands.csv.gz (признаки + итог за 30/60/90 дней) и добавляет:
  ВАРИАНТ 1 — реальные ликвидации: Coinalyze liquidation-history по дням (только Binance; Binance публикует
    не все ликвидации, поэтому суммы ниже, чем на Coinglass по всем биржам). За 60 дней ДО дня сигнала:
    максимум ликвидаций за сутки (лонги+шорты), отдельно лонгов, сколько дней было ≥ $0,25M / $0,5M / $1M.
    История ликвидаций по дням у Coinalyze — примерно с 2025 года, так что вариант 1 — только для 2025–26.
  ВАРИАНТ 2 — моя формула без ликвидаций: день-«вынос» = цена за день изменилась на 10%+ И OI за день упал
    на 10%+ (позиции закрыли принудительно). За 60 дней до сигнала: был ли такой день, самый большой
    провал OI в $ за день. OI по дням — Coinalyze (тоже Binance).
Только прошлое: окно [день сигнала − 60 дней, день сигнала). Итог — из готового файла (с открытия следующего дня).
Сравнение: памп +50% и «сначала −40%» в группах «мясорубка была / не было», относительно базы того же периода.
"""

import os
import time

import numpy as np
import pandas as pd
import requests

DIR = "results/sleep_pump"
OUT = "results/sleep_liq"
KEY = os.environ.get("COINALYZE_KEY", "")
D = 24 * 3600 * 1000
LOOK = 60
FRM = int(pd.Timestamp("2024-06-01").timestamp())
TO = int(pd.Timestamp("2026-12-01").timestamp())
HOR = (30, 60, 90)


def cz(endpoint, syms, rename):
    out = {}
    for i in range(0, len(syms), 10):
        batch = syms[i:i + 10]
        for _ in range(8):
            time.sleep(3)                                  # общий ключ с живыми ботами
            try:
                r = requests.get(f"https://api.coinalyze.net/v1/{endpoint}", headers={"api_key": KEY}, timeout=60,
                                 params={"symbols": ",".join(f"{s}_PERP.A" for s in batch), "interval": "daily",
                                         "from": FRM, "to": TO, "convert_to_usd": "true"})
            except requests.RequestException as e:
                print("сеть:", e)
                time.sleep(10)
                continue
            if r.status_code == 429:
                time.sleep(float(r.headers.get("Retry-After", 30)) + 2)
                continue
            if r.status_code != 200:
                print(endpoint, r.status_code, r.text[:200])
                break
            for item in r.json():
                h = pd.DataFrame(item.get("history") or [])
                if len(h):
                    h = h.rename(columns=rename)
                    h["t"] = h["t"].astype("int64") * 1000
                    out[item["symbol"].replace("_PERP.A", "")] = h
            break
        print(endpoint, f"{min(i + 10, len(syms))}/{len(syms)}", flush=True)
    return out


def feats(c, liq, oi):
    rows = []
    for s, g in c.groupby("symbol"):
        L, O = liq.get(s), oi.get(s)
        if L is not None:
            L = L.sort_values("t")
            lt = L.t.to_numpy(np.int64)
            tot_all = (L["лонги"] + L["шорты"]).to_numpy(float)
            lon_all = L["лонги"].to_numpy(float)
        if O is not None:
            O = O.sort_values("t")
            ot = O.t.to_numpy(np.int64)
            oc_all = O["oi"].to_numpy(float)
            pc_all = O["цена"].to_numpy(float) if "цена" in O else None
        for idx, tc in zip(g.index, g.t.astype("int64")):
            f = {"idx": idx}
            if L is not None:
                lo, hi = np.searchsorted(lt, tc - LOOK * D), np.searchsorted(lt, tc)
                if hi - lo >= 30:
                    tot, lon = tot_all[lo:hi], lon_all[lo:hi]
                    f.update({"ликв: макс за сутки $M": tot.max() / 1e6, "ликв лонгов: макс за сутки $M": lon.max() / 1e6,
                              "дней ≥ $0,25M": int((tot >= 2.5e5).sum()), "дней ≥ $0,5M": int((tot >= 5e5).sum()),
                              "дней ≥ $1M": int((tot >= 1e6).sum()), "ликв за 60д $M": tot.sum() / 1e6})
                lo90 = np.searchsorted(lt, tc - 90 * D)
                if hi - lo90 >= 30:
                    f["ликв: макс за сутки 90д $M"] = tot_all[lo90:hi].max() / 1e6
            if O is not None:
                lo, hi = np.searchsorted(ot, tc - (LOOK + 1) * D), np.searchsorted(ot, tc)
                if hi - lo >= 30:
                    oc = oc_all[lo:hi]
                    with np.errstate(all="ignore"):
                        d_oi = np.diff(oc) / np.where(oc[:-1] > 0, oc[:-1], np.nan) * 100
                        flush = d_oi <= -10
                        if pc_all is not None:
                            pc = pc_all[lo:hi]
                            d_p = np.abs(np.diff(pc) / np.where(pc[:-1] > 0, pc[:-1], np.nan) * 100)
                            flush &= d_p >= 10
                    f.update({"вынос (цена ±10% и OI −10%) был": bool(np.nansum(flush) > 0),
                              "дней-выносов": int(np.nansum(flush)),
                              "макс падение OI за день %": float(-np.nanmin(d_oi)),
                              "макс падение OI за день $M": float(-np.nanmin(np.diff(oc))) / 1e6})
            rows.append(f)
    return pd.DataFrame(rows).set_index("idx")


def stat(x, H, base):
    sfx = "" if H == 30 else f" ({H}д)"
    x = x[(x["дней данных"] >= H) | x[f"делистинг{sfx}"]] if H != 30 else x
    if len(x) < 20:
        return f"мало ({len(x)})"
    p = x[f"памп 50{sfx}"].mean() * 100
    return f"памп {p:.1f}% (×{p / base:.1f}), −40 раньше {x[f'−40 раньше пампа{sfx}'].mean() * 100:.0f}%, n {len(x)}"


def main():
    os.makedirs(OUT, exist_ok=True)
    c = pd.read_csv(f"{DIR}/sleep_pump_cands.csv.gz")
    for col in [x for x in c.columns if x.startswith(("памп", "−40", "делист"))] + ["кандидат", "пробуждение"]:
        c[col] = c[col].astype(str).str.lower().isin(["true", "1", "1.0"])
    c = c[c["кандидат"] & (c.t >= pd.Timestamp("2025-01-01").value // 10**6)].copy()
    syms = sorted(c.symbol.unique())
    print("монет:", len(syms), "снимков:", len(c))
    liq = cz("liquidation-history", syms, {"l": "лонги", "s": "шорты"})
    oi = cz("open-interest-history", syms, {"c": "oi"})
    # цена по дням — из OHLCV Coinalyze
    px = cz("ohlcv-history", syms, {"c": "цена"})
    for s in oi:
        if s in px:
            oi[s] = oi[s][["t", "oi"]].merge(px[s][["t", "цена"]], on="t", how="left")
    print("есть ликвидации:", len(liq), "есть OI:", len(oi))
    raw = [L.assign(symbol=s)[["symbol", "t", "лонги", "шорты"]] for s, L in liq.items()]
    if raw:
        pd.concat(raw).to_csv(f"{OUT}/liq_daily.csv.gz", index=False)   # сырые ликвидации по дням — для пересчётов без API
    c = c.join(feats(c, liq, oi))
    c.to_csv(f"{OUT}/sleep_liq_cands.csv.gz", index=False)

    base_rate = {30: 13.9, 60: 22.9, 90: 28.2}                  # база 2025–26 из прогона sleep_pump (любая монета, каждый 7-й день)
    rules = {
        "все «уснувшие» 2025–26": c.index == c.index,
        "+ цена у мин 90д и OI ≤ 0,3 (лучшее правило)": (c["цена к мин 90д %"] <= 5) & (c["OI / макс 90д"] <= 0.3),
    }
    out = ["# «Уснувшая» монета: была ли мясорубка ликвидаций за 60 дней до сигнала (2025–26)", "",
           "Ликвидации — Coinalyze, только Binance и не все (Binance публикует не больше одной ликвидации в секунду на монету): "
           "$1M на Coinglass по всем биржам здесь выглядит примерно как $0,3–0,6M. Поэтому пороги — несколько. "
           "«×» — во сколько раз чаще пампа +50%, чем у любой монеты в 2025–26 (база: 30д 13,9%, 60д 22,9%, 90д 28,2%). "
           "«−40 раньше» — сначала упала ещё на 40%.", ""]
    for rn, rm in rules.items():
        x0 = c[rm]
        groups = {"нет данных Coinalyze": x0["ликв: макс за сутки $M"].isna()}
        m = x0["ликв: макс за сутки $M"]
        for thr in (0.1, 0.25, 0.5, 1, 2):
            groups[f"макс ликвидаций за сутки < ${thr}M (тихо)"] = m < thr
            groups[f"был день ≥ ${thr}M (мясорубка)"] = m >= thr
        v = x0.get("вынос (цена ±10% и OI −10%) был")
        if v is not None:
            groups["вариант 2: выноса не было"] = v.eq(False)
            groups["вариант 2: вынос был"] = v.eq(True)
        rows = [{"группа": g, **{f"{H}д": stat(x0[gm.fillna(False)], H, base_rate[H]) for H in HOR}} for g, gm in groups.items()]
        out += [f"## {rn}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # первый день сигнала лучшего правила (одна история — одна строка)
    x = c[rules["+ цена у мин 90д и OI ≤ 0,3 (лучшее правило)"]].sort_values(["symbol", "t"])
    gap = x.groupby("symbol").t.diff().fillna(1e18)
    first = x[gap > 14 * D]
    m = first["ликв: макс за сутки $M"]
    rows = []
    for thr in (0.1, 0.25, 0.5, 1):
        for lab, gm in ((f"тихо (< ${thr}M)", m < thr), (f"мясорубка (≥ ${thr}M)", m >= thr)):
            rows.append({"первый день лучшего правила": lab, **{f"{H}д": stat(first[gm.fillna(False)], H, base_rate[H]) for H in HOR}})
    out += ["## Первый день лучшего правила (повтор у монеты не раньше чем через 14 дней)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    ex = first.assign(дата=pd.to_datetime(first.t, unit="ms").dt.strftime("%d.%m.%Y"))
    cols = ["symbol", "дата", "ликв: макс за сутки $M", "ликв лонгов: макс за сутки $M", "дней ≥ $0,5M",
            "вынос (цена ±10% и OI −10%) был", "макс (90д) %", "мин 30д %", "памп 50 (90д)"]
    cols = [x for x in cols if x in ex]
    pick = ex[ex.symbol.isin(["MERLUSDT", "PIPPINUSDT", "MOODENGUSDT", "PEOPLEUSDT", "TROYUSDT"])]
    out += ["## Примеры из разбора", "", pick[cols].round(2).to_markdown(index=False), ""]
    open(f"{OUT}/sleep_liq_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    main()
