"""Upbit-шорт (в бою с 15.12.2026, решение Анастасии): листинг монеты на Upbit (новый рынок KRW-…) → шорт её
USDT-фьючерса на Binance через 1 час после старта торгов на Upbit. Стоп 30%, без тейка, выход через 7 дней.
Общие 4 слота, приоритет после разблокировки (сделку открывает торгующий бот, trader.py).

Исследование: results/upbit_listing (upbit_listing.py, upbit_race.py, upbit_grid.py). 2026: в среднем +9% на сделку,
73% в плюсе; 2024–25 слабее (+2…3%). Фьючерс Binance должен торговаться ≥ 1 суток до старта на Upbit.
Как ловим: раз в минуту список рынков Upbit (api.upbit.com/v1/market/all). Новый KRW-рынок → ждём первую
часовую свечу (старт торгов T) → в T+1 ч отдаём сигнал торгующему боту. Опоздали больше чем на 4 ч — пропуск.
"""
import calendar
import json
import os
import sys
import time
import traceback

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trade_queue as TQ  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402

STATE = os.path.join(DATA, "upbit_state.json")
UP = "https://api.upbit.com/v1"
H, D = 3600, 86400
STOP, HOLD_D, LATE_H = 30.0, 7, 4


def up(path, **p):
    try:
        r = requests.get(UP + path, params=p, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code == 200:
            return r.json()
        log("upbit", path, r.status_code, r.text[:150])
    except Exception as e:  # noqa: BLE001
        log("upbit", path, e)
    return None


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"known": None, "pending": {}}


def save(st):
    st["alive"] = int(time.time())
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, STATE)


_ex = {"t": 0, "on": {}}


def perps():
    if time.time() - _ex["t"] > 1800:
        j = get("/fapi/v1/exchangeInfo")
        if j:
            _ex["on"] = {s["symbol"]: s.get("onboardDate", 0) / 1000 for s in j["symbols"]
                         if s.get("status") == "TRADING" and s["symbol"].endswith("USDT")}
            _ex["t"] = time.time()
    return _ex["on"]


def step(st):
    mk = up("/market/all")
    if not mk:
        return
    krw = sorted(m["market"] for m in mk if m["market"].startswith("KRW-"))
    if st["known"] is None:                      # первый запуск: всё, что уже есть, — не новое
        st["known"] = krw
        tg(f"🇰🇷 Upbit-шорт включён: слежу за новыми KRW-рынками Upbit (сейчас их {len(krw)}). "
           f"Правило: шорт фьючерса Binance через 1 ч после старта торгов на Upbit, стоп {STOP:g}%, без тейка, "
           f"выход через {HOLD_D} дней.")
        return
    known = set(st["known"])
    for m in krw:
        if m in known:
            continue
        st["known"].append(m)
        base = m[4:]
        on = perps()
        sym = next((s for s in (base + "USDT", "1000" + base + "USDT") if s in on), None)
        if not sym:
            tg(f"🇰🇷 Upbit добавил {m} — фьючерса на Binance нет, мимо")
            continue
        st["pending"][m] = {"sym": sym, "seen": int(time.time()), "T": None}
        tg(f"🇰🇷👀 Upbit добавил {m} → шорт {sym} через 1 ч после старта торгов на Upbit "
           f"(стоп {STOP:g}%, без тейка, {HOLD_D} дней). Жду старта торгов.")
    now = time.time()
    for m, p in list(st["pending"].items()):
        if p["T"] is None:
            c = up("/candles/minutes/60", market=m, count=200)
            if c:
                p["T"] = min(calendar.timegm(time.strptime(x["candle_date_time_utc"], "%Y-%m-%dT%H:%M:%S")) for x in c)
                tg(f"🇰🇷 {m}: торги на Upbit начались {kyiv(p['T'] * 1000)} → шорт {p['sym']} в {kyiv((p['T'] + H) * 1000)}")
            elif now - p["seen"] > 3 * D:
                tg(f"🇰🇷 {m}: торги на Upbit так и не начались за 3 дня — снимаю наблюдение")
                del st["pending"][m]
            continue
        te = p["T"] + H
        if now < te:
            continue
        del st["pending"][m]
        if now > te + LATE_H * H:
            tg(f"🇰🇷⚪️ {p['sym']}: опоздал больше чем на {LATE_H} ч после входа по правилу — пропуск")
            continue
        on = perps()
        if p["sym"] not in on or on[p["sym"]] > p["T"] - D:
            tg(f"🇰🇷⚪️ {p['sym']}: фьючерс Binance торгуется меньше суток до старта на Upbit — по правилу не входим")
            continue
        TQ.emit("upbit", p["sym"], "SELL", sl_pct=STOP, tp_pct=None, close_at=int(te + HOLD_D * D), candle=p["T"],
                note=f"Upbit {m}")
        tg(f"🔴 ШОРТ Upbit · {p['sym']}\n🇰🇷 Листинг {m} на Upbit, торги начались {kyiv(p['T'] * 1000)}.\n"
           f"Стоп +{STOP:g}% · без тейка · закрыть через {HOLD_D} дней ({kyiv(int((te + HOLD_D * D) * 1000))})\n"
           f"На сделку ¼ депозита (один из 4 общих слотов). 🤖 Торгующий бот входит сам.")


def main():
    st = load()
    while True:
        try:
            step(st)
            save(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(60)


if __name__ == "__main__":
    main()
