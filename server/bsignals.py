"""
ПОИСК СИГНАЛОВ ПО ДАННЫМ BINANCE (теневой режим) — шорт «фандинг + OI» и дельта-лонг. 08.12.2026.

Те же правила и те же функции, что у live.py (candle_feats, short_feats, is_short, poc_info, is_long), но данные — прямо
с Binance (свечи, taker buy, выплаченный фандинг, открытый интерес 5 мин), без лимитов Coinalyze: проверка всех монет
сразу после закрытия 4h-свечи, сигнал через ~1 мин.
С 08.12 21:30 — ОСНОВНОЙ поиск: сообщения в Telegram (те же тексты, что у live.py) и очередь торгующего бота.
live.py на сервере работает тихо (LIVE_SILENT=1) — только журнал live_signals.csv для сверки.
"""

import csv
import datetime as dt
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import random

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live as LV                                  # noqa: E402  правила и признаки — один в один с живым ботом
import trade_queue as TQ                           # noqa: E402
from common import DATA, get, kyiv, log          # noqa: E402

OUT = os.path.join(DATA, "bsignals.csv")
H, H4 = 3600, 4 * 3600
COLS = ["свеча (Киев)", "найдено через, с", "сторона", "монета", "цена закрытия", "фандинг 24ч %", "OI 24ч %",
        "цена 24ч %", "оборот $", "объём x", "дельта %", "POC позиция %", "цена ордера"]


def kl(sym, interval, start_s, limit):
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": interval, "startTime": int(start_s * 1000), "limit": limit}, tries=3)
    return [{"t": int(x[0]) // 1000, "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4]),
             "v": float(x[5]), "bv": float(x[9])} for x in (j or [])]


_uni = {"t": 0, "syms": [], "hours": {}}


def universe(refresh=False):
    """Монеты Binance с капитализацией $10–400M (CoinGecko). Обновляется раз в 6 ч, ЗАРАНЕЕ — не в момент проверки."""
    if not refresh or (time.time() - _uni["t"] < 6 * H and _uni["syms"]):
        if _uni["syms"]:
            return _uni["syms"]
    info = get("/fapi/v1/exchangeInfo") or {}
    caps = LV.coingecko_mcaps()
    syms = []
    for s in info.get("symbols", []):
        b = s["symbol"]
        if s.get("contractType") != "PERPETUAL" or s.get("quoteAsset") != "USDT" or s.get("status") != "TRADING":
            continue
        if b in LV.TRADFI:
            continue
        cap = caps.get(LV.base_asset(b), 0)
        if LV.MCAP_MIN <= cap <= LV.MCAP_MAX:
            syms.append(b)
    hours = {x["symbol"]: float(x.get("fundingIntervalHours") or 8) for x in (get("/fapi/v1/fundingInfo") or [])}
    if _uni["syms"] and len(syms) < 0.5 * len(_uni["syms"]):          # CoinGecko сбоил — оставляем прошлый список
        log(f"bsignals: список монет подозрительно мал ({len(syms)}), оставляю прошлый ({len(_uni['syms'])})")
        _uni["t"] = time.time() - 5 * H
        return _uni["syms"]
    _uni.update(t=time.time(), syms=syms, hours=hours or _uni["hours"])
    log(f"bsignals: монет в работе {len(syms)}")
    return syms


def fund_bars(sym, T, snap):
    """Бары «прогнозной ставки» в формате live.fund24: выплата в момент s → бар t = s − 1 ч, c = ставка в %."""
    j = get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": int((T - 40 * H) * 1000), "limit": 100}, tries=3) or []
    bars = {}
    for x in j:
        s = int(x["fundingTime"]) // 1000 // 60 * 60
        bars[s - H] = {"t": s - H, "c": float(x["fundingRate"]) * 100}
    if T - H not in bars and sym in snap:                  # выплата ровно на закрытии ещё не в истории — берём прогноз
        bars[T - H] = {"t": T - H, "c": snap[sym] * 100}
    return sorted(bars.values(), key=lambda b: b["t"])


def oi_bars(sym, T):
    j = get("/futures/data/openInterestHist", {"symbol": sym, "period": "5m", "limit": 400,
                                               "endTime": int((T + 60) * 1000)}, tries=3) or []
    return sorted(({"t": int(x["timestamp"]) // 1000 - 300, "c": float(x["sumOpenInterest"])} for x in j),
                  key=lambda b: b["t"])


def scan(T, snap):
    t0 = time.time()
    syms = universe()
    with ThreadPoolExecutor(8) as ex:
        bars = dict(zip(syms, ex.map(lambda s: kl(s, "4h", T - 20 * H4, 21), syms)))
    feats = {s: LV.candle_feats(b, T) for s, b in bars.items()}
    rows = []
    # дельта-лонг
    pre = [s for s, f in feats.items() if f and f["vol_ratio"] >= 5 and f["delta_pct"] <= -17 and f["turnover"] >= LV.MIN_TURNOVER]
    for s in pre:
        mb = kl(s, "1m", T - H4, 240)
        p = LV.poc_info(mb, T)
        if LV.is_long(feats[s], p):
            lvl = round((p["poc"] + LV.TICKS * p["tick"]) / p["tick"]) * p["tick"]
            c = feats[s]
            rows.append({"сторона": "лонг", "монета": s, "цена закрытия": c["close"], "объём x": LV.rnd(c["vol_ratio"]),
                         "дельта %": LV.rnd(c["delta_pct"]), "POC позиция %": LV.rnd(p["poc_pos"], 1),
                         "цена ордера": LV.fmt_price(lvl, p["tick"]), "оборот $": LV.rnd(c["turnover"], 0),
                         "цена 24ч %": LV.rnd(c["px24"]), "_lvl": lvl, "_tick": p["tick"]})
    # шорт: фандинг всех монет, OI — только у тех, где фандинг вообще минусовой
    cand = [s for s, f in feats.items() if f and f["turnover"] >= LV.MIN_TURNOVER]
    with ThreadPoolExecutor(6) as ex:
        fb = dict(zip(cand, ex.map(lambda s: fund_bars(s, T, snap), cand)))
    hrs = _uni["hours"]
    neg = [s for s in cand if LV.fund24(fb[s], T, hrs.get(s, 8)) <= -0.2 or LV.fund24(fb[s], T - H4, hrs.get(s, 8)) <= -0.03]
    with ThreadPoolExecutor(4) as ex:
        ob = dict(zip(neg, ex.map(lambda s: oi_bars(s, T), neg)))
    for s in neg:
        sf = LV.short_feats(fb[s], ob[s], T, hrs.get(s, 8))
        c = feats[s]
        if LV.is_short(c, sf) and hrs.get(s, 8) >= 8:
            # 21.12 (Анастасия): монеты с выплатами раз в 8 ч не берём — на истории слабее во всех периодах (short_feat)
            log(f"bsignals: шорт {s} пропущен — выплаты фандинга раз в 8 ч")
            continue
        if LV.is_short(c, sf):
            rows.append({"сторона": "шорт", "монета": s, "цена закрытия": c["close"], "фандинг 24ч %": LV.rnd(sf["fund24"], 3),
                         "OI 24ч %": LV.rnd(sf["oi_chg24"], 1), "цена 24ч %": LV.rnd(c["px24"]),
                         "оборот $": LV.rnd(c["turnover"], 0), "объём x": LV.rnd(c["vol_ratio"]), "дельта %": LV.rnd(c["delta_pct"])})
    took = round(time.time() - T)
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        if new:
            w.writeheader()
        if not rows:
            w.writerow({"свеча (Киев)": kyiv(T * 1000), "найдено через, с": took, "сторона": "—"})
        for r in rows:
            w.writerow({"свеча (Киев)": kyiv(T * 1000), "найдено через, с": took, **r})
    send(T, rows)
    log(f"bsignals {kyiv(T * 1000)}: монет {len(syms)}, лонг-кандидатов {len(pre)}, шорт с минусовым фандингом {len(neg)}, "
        f"сигналы {[(r['сторона'], r['монета']) for r in rows]}, {time.time() - t0:.0f} с")
    return rows


PAPER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paper_strats.txt")   # в репозитории
PAPER_OUT = os.path.join(DATA, "short_paper.csv")
PCOLS = ["сигнал (Киев)", "свеча ms", "монета", "другие кандидаты", "вход", "стоп", "тейк", "выход до ms", "итог", "итог % цены", "выход"]


def paper_strats():
    try:
        return {x.strip() for x in open(PAPER_FILE, encoding="utf-8") if x.strip() and not x.startswith("#")}
    except OSError:
        return set()


def paper_add(sym, others, T):
    """Бумажная сделка шорта фандинг+OI по правилам живого бота: вход по рынку сейчас, стоп/тейк/24 ч."""
    try:
        px = float((get("/fapi/v1/ticker/price", {"symbol": sym}) or {})["price"])
    except Exception:  # noqa: BLE001
        log(f"bsignals: бумага {sym} — нет цены"); return
    new = not os.path.exists(PAPER_OUT)
    with open(PAPER_OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PCOLS)
        if new:
            w.writeheader()
        w.writerow({"сигнал (Киев)": kyiv(time.time() * 1000), "свеча ms": T * 1000, "монета": sym, "другие кандидаты": " ".join(others),
                    "вход": px, "стоп": round(px * (1 + LV.STOP / 100), 10), "тейк": round(px * (1 - LV.SHORT_TAKE / 100), 10),
                    "выход до ms": int((time.time() + LV.SHORT_HOLD_H * 3600) * 1000), "итог": "", "итог % цены": "", "выход": ""})
    log(f"bsignals: бумага — шорт {sym} по {px}")


def paper_update():
    """Досчитать бумажные сделки, у которых истёк срок: по 5-минутным свечам (стоп раньше тейка в одной свече)."""
    if not os.path.exists(PAPER_OUT):
        return
    rows = list(csv.DictReader(open(PAPER_OUT, encoding="utf-8")))
    ch = False
    for r in rows:
        if r["итог"] or time.time() * 1000 < float(r["выход до ms"]) + 600_000:
            continue
        t0 = int(float(r["свеча ms"])); t1 = int(float(r["выход до ms"]))
        k = get("/fapi/v1/klines", {"symbol": r["монета"], "interval": "5m", "startTime": t0, "endTime": t1, "limit": 1000})
        if not k:
            continue
        en, sl, tp = float(r["вход"]), float(r["стоп"]), float(r["тейк"])
        res, ex = None, None
        for c in k:
            if float(c[2]) >= sl:
                res, ex = "стоп", sl; break
            if float(c[3]) <= tp:
                res, ex = "тейк", tp; break
        if res is None:
            res, ex = "время", float(k[-1][4])
        r.update({"итог": res, "итог % цены": round((1 - ex / en) * 100 - 0.1, 2), "выход": ex})
        ch = True
    if ch:
        with open(PAPER_OUT, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=PCOLS)
            w.writeheader(); w.writerows(rows)


def send(T, rows):
    """Как live.send: по одной монете на сторону (как в тестах), сообщение + очередь торгующего бота."""
    shorts = [r["монета"] for r in rows if r["сторона"] == "шорт"]
    longs = [r for r in rows if r["сторона"] == "лонг"]
    if shorts and "шорт" in paper_strats():                     # 22.12: шорт фандинг+OI — только бумага, без TG и сделок
        pick = random.choice(shorts)
        paper_add(pick, [x for x in shorts if x != pick], T)
    elif shorts:
        pick = random.choice(shorts)
        close_at = int(time.time()) + (LV.SHORT_HOLD_H * 60 + 2) * 60
        LV.tg(LV.short_text(pick, [x for x in shorts if x != pick], T, False, close_at, "⚡ Binance, сразу после закрытия свечи"))
        TQ.emit("шорт", pick, "SELL", sl_pct=LV.STOP, tp_pct=LV.SHORT_TAKE, hold_h=LV.SHORT_HOLD_H, candle=T)
    if longs:
        r = random.choice(longs)
        tick = float(r["_tick"])
        lvl = float(r["_lvl"])
        LV.tg(LV.long_text(r["монета"], lvl, tick, [x["монета"] for x in longs if x is not r], T, False,
                           "⚡ Binance, сразу после закрытия свечи"))
        TQ.emit("лонг", r["монета"], "BUY", entry="touch", level=lvl, expires=T + H4, sl_pct=LV.STOP,
                trail={"activate_pct": LV.LONG_TAKE, "callback": 12.9}, hold_h=LV.LONG_HOLD_H, candle=T)


def main():
    universe(refresh=True)
    while True:
        try:
            now = time.time()
            T = (int(now // H4) + 1) * H4
            if T - now > 900:
                universe(refresh=True)
            if T - now > 90:
                time.sleep(min(600, T - now - 85))
                continue
            snap = {x["symbol"]: float(x["lastFundingRate"]) for x in (get("/fapi/v1/premiumIndex") or [])
                    if x.get("lastFundingRate") not in (None, "")}
            while time.time() < T + 8:
                time.sleep(1)
            scan(T, snap)
            paper_update()
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            time.sleep(120)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "once":             # проверка прошлой свечи (для отладки)
        T = int(time.time() // H4) * H4
        send.__code__ = (lambda T, rows: None).__code__          # отладка: без сообщений и сделок
        print(scan(T, {}))
    else:
        main()
