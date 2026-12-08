"""
ПРОВЕРКА СПИСАНИЯ ФАНДИНГА — настоящие маленькие сделки (≈$10, плечо x2). 08.12.2026.

Вопрос: если шорт открыт через доли секунды ПОСЛЕ выплаты, спишет ли Binance с него фандинг?
  • Сделка 1 — КОНТРОЛЬ: шорт за 3 с ДО выплаты. Фандинг обязан списаться — так убеждаемся, что умеем его увидеть.
  • Сделки 2…MAX — шорт через 0,05 с ПОСЛЕ выплаты (по часам Binance).
  Монета: самый отрицательный фандинг среди тех, что платят в этот час (≤ −0,5% на 8 ч, оборот ≥ $20M, интервал 4/8 ч).
  Держим 5 мин, при движении против нас на 3% — закрываем сразу. Только днём 07:00–23:00 по Киеву.
  Через 1 мин и через 15 мин после закрытия смотрим историю начислений Binance (FUNDING_FEE, REALIZED_PNL, COMMISSION).
Пишет delta-data/funding_test.csv, отчёт — в Telegram. Стоп-кран: файл delta-data/STOP_TRADING (или удалить ключ на Binance).
"""

import csv
import datetime as dt
import json
import os
import time
import traceback

import latency as L
from common import DATA, KYIV, get, kyiv, log, server_time, tg

NOTIONAL = float(os.environ.get("FT_NOTIONAL", 10))      # $ на сделку
HARD_MAX = 15.0                                          # жёсткий потолок, $
LEVERAGE = 2
MAX_TESTS = int(os.environ.get("FT_MAX_TESTS", 2))   # 08.12: остановлено — фандинг списали и при входе через 60 мс
TH8 = -0.5                                               # фандинг на 8 ч, %
MIN_TURN = 20e6
HOLD_S, STOP_PCT = 300, 3.0
OUT = os.path.join(DATA, "funding_test.csv")
STATE = os.path.join(DATA, "funding_test_state.json")
STOPFILE = os.path.join(DATA, "STOP_TRADING")
COLS = ["выплата (Киев)", "монета", "вариант", "фандинг за выплату %", "вход: мс от выплаты (Binance)", "цена входа",
        "цена выхода", "кол-во", "сумма $", "закрыто", "PnL цены $", "комиссия $", "ФАНДИНГ $", "итог $",
        "фандинг списан?", "задержка ордера мс"]


def state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"done": 0}


def save_state(s):
    json.dump(s, open(STATE, "w"))


def candidate(T):
    info = {x["symbol"]: int(x.get("fundingIntervalHours") or 8) for x in (get("/fapi/v1/fundingInfo") or [])}
    turn = {x["symbol"]: float(x.get("quoteVolume") or 0) for x in (get("/fapi/v1/ticker/24hr") or [])}
    best = None
    for x in get("/fapi/v1/premiumIndex") or []:
        s = x["symbol"]
        try:
            if int(x["nextFundingTime"]) != T or not s.endswith("USDT"):
                continue
            rate = float(x["lastFundingRate"]) * 100
        except (KeyError, ValueError):
            continue
        h = info.get(s, 8)
        r8 = rate * 8 / h
        if h in (4, 8) and r8 <= TH8 and turn.get(s, 0) >= MIN_TURN and (best is None or r8 < best[2]):
            best = (s, rate, r8)
    return best


def position_amt(sym):
    c, j, _, _ = L.signed("GET", "/fapi/v2/positionRisk", {"symbol": sym})
    if c != 200:
        return None
    return sum(float(p.get("positionAmt", 0)) for p in j)


def order(sym, side, qty, close=False):
    p = {"symbol": sym, "side": side, "type": "MARKET", "quantity": qty, "newOrderRespType": "RESULT"}
    if L._dual:
        p["positionSide"] = "SHORT"
    elif close:
        p["reduceOnly"] = "true"
    return L.signed("POST", "/fapi/v1/order", p)


def income(sym, a, b):
    c, j, _, _ = L.signed("GET", "/fapi/v1/income", {"symbol": sym, "startTime": a, "endTime": b, "limit": 1000})
    out = {"FUNDING_FEE": 0.0, "REALIZED_PNL": 0.0, "COMMISSION": 0.0}
    n_fund = 0
    if c == 200:
        for x in j:
            k = x.get("incomeType")
            if k in out:
                out[k] += float(x["income"])
                n_fund += k == "FUNDING_FEE"
    return out, n_fund, c


def run_test(T, cand, control):
    sym, rate, r8 = cand
    rl = L.rules(sym)
    pi = get("/fapi/v1/premiumIndex", {"symbol": sym})
    if not rl or not pi:
        return None
    tick, step, min_not, _ = rl
    mark = float(pi["markPrice"])
    qty_s = L.fmt(max(NOTIONAL, min_not * 1.2) / mark, step, up=True)
    if float(qty_s) * mark > HARD_MAX:
        log("пропуск: минимальный ордер больше потолка", sym)
        return None
    if L._dual is None:
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        L._dual = bool(j.get("dualSidePosition")) if c == 200 else False
    if position_amt(sym):
        log("пропуск: по монете уже есть позиция", sym)
        return None
    L.signed("POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": LEVERAGE})
    _, off, _ = server_time()
    L.OFFSET = off or L.OFFSET
    delay = -3.0 if control else 0.05
    target = T / 1000 + delay - L.OFFSET / 1000
    while time.time() < target - 0.5:
        time.sleep(0.2)
    while time.time() < target:
        pass
    st = state()
    st["open"] = {"sym": sym, "qty": qty_s}            # если сервер перезапустится посреди сделки — закроем при старте
    save_state(st)
    c, j, t0, t1 = order(sym, "SELL", qty_s)
    if c != 200:
        st.pop("open", None)
        save_state(st)
        tg(f"⚠️ Проверка фандинга: биржа не открыла шорт {sym}: {c} {str(j)[:200]}")
        return None
    entry = float(j.get("avgPrice") or 0) or mark
    t_ex = int(j.get("updateTime") or 0)
    # держим 5 мин (от выплаты), следим за стопом
    end = T / 1000 + HOLD_S - L.OFFSET / 1000
    how = "через 5 мин"
    while time.time() < end:
        time.sleep(1)
        p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=2)
        if p and float(p["markPrice"]) >= entry * (1 + STOP_PCT / 100):
            how = "по стопу 3%"
            break
    exit_px = None
    for _ in range(5):
        c2, j2, _, _ = order(sym, "BUY", qty_s, close=True)
        if c2 == 200:
            exit_px = float(j2.get("avgPrice") or 0) or None
            break
        time.sleep(2)
    left = None
    for _ in range(5):                                   # биржа отдаёт позицию с задержкой — перепроверяем
        time.sleep(1)
        left = position_amt(sym)
        if not left:
            break
    if not left:
        st = state()
        st.pop("open", None)
        save_state(st)
    if left:
        tg(f"🚨 Проверка фандинга: позиция {sym} НЕ закрылась ({left}). Закрой вручную в приложении Binance!")
    return {"sym": sym, "rate": rate, "control": control, "entry": entry, "exit": exit_px, "qty": float(qty_s),
            "t_ex": t_ex, "lag": round((t1 - t0) * 1000), "how": how, "t_open": int(t0 * 1000 + L.OFFSET)}


def report(T, r, final):
    a = min(r["t_open"], T) - 120_000
    inc, n_fund, c = income(r["sym"], a, int(time.time() * 1000) + 60_000)
    fund = inc["FUNDING_FEE"]
    charged = "да" if n_fund else "нет"
    row = {"выплата (Киев)": kyiv(T), "монета": r["sym"],
           "вариант": "контроль: вход за 3 с ДО" if r["control"] else "вход через 0,05 с ПОСЛЕ",
           "фандинг за выплату %": round(r["rate"], 4),
           "вход: мс от выплаты (Binance)": (r["t_ex"] - T) if r["t_ex"] else "",
           "цена входа": r["entry"], "цена выхода": r["exit"], "кол-во": r["qty"],
           "сумма $": round(r["qty"] * r["entry"], 2), "закрыто": r["how"],
           "PnL цены $": round(inc["REALIZED_PNL"], 4), "комиссия $": round(inc["COMMISSION"], 4),
           "ФАНДИНГ $": round(fund, 4), "итог $": round(sum(inc.values()), 4), "фандинг списан?": charged,
           "задержка ордера мс": r["lag"]}
    if final:
        new = not os.path.exists(OUT)
        with open(OUT, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if new:
                w.writeheader()
            w.writerow(row)
    head = "🧪 ПРОВЕРКА ФАНДИНГА" + (" (итог через 15 мин)" if final else "")
    tg(f"{head} · выплата {kyiv(T, '%H:%M')} · {r['sym']}\n"
       f"{row['вариант']}; фандинг {r['rate']:+.3f}% за выплату\n"
       f"Вход по часам биржи: {row['вход: мс от выплаты (Binance)']} мс от выплаты (ордер шёл {r['lag']} мс)\n"
       f"Сумма ${row['сумма $']}, закрыто {r['how']}\n"
       f"Цена: {inc['REALIZED_PNL']:+.4f}$ · комиссия {inc['COMMISSION']:+.4f}$ · фандинг {fund:+.4f}$\n"
       f"Итог: {sum(inc.values()):+.4f}$\n"
       f"ФАНДИНГ СПИСАН: {'ДА ❌' if n_fund and fund < 0 else 'ДА (начислен в плюс)' if n_fund else 'НЕТ ✅'}"
       + ("" if c == 200 else f"\n⚠️ история начислений недоступна ({c})"))


def main():
    if not L.KEY or not L.SECRET:
        log("нет ключа — проверка фандинга не запускается")
        while True:
            time.sleep(3600)
    _, off, _ = server_time()
    L.OFFSET = off or 0
    st = state()
    log("проверка фандинга: уже сделано", st["done"], "из", MAX_TESTS)
    if st.get("open"):                                  # сделка осталась открытой после перезапуска — закрыть
        o = st["open"]
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        L._dual = bool(j.get("dualSidePosition")) if c == 200 else False
        amt = position_amt(o["sym"])
        if amt and amt < 0:
            c2, j2, _, _ = order(o["sym"], "BUY", L.fmt(abs(amt), L.rules(o["sym"])[1]), close=True)
            tg(f"🧪 После перезапуска закрыл оставшийся шорт {o['sym']}: {'ок' if c2 == 200 else str(j2)[:150]}")
        st.pop("open", None)
        save_state(st)
    while True:
        try:
            st = state()
            if st["done"] >= MAX_TESTS:
                time.sleep(3600)
                continue
            now = time.time()
            T = (int(now // 3600) + 1) * 3600
            if T - now > 100:
                time.sleep(min(60, T - now - 95))
                continue
            h = dt.datetime.fromtimestamp(T, KYIV).hour
            if not (7 <= h < 23) or os.path.exists(STOPFILE):
                time.sleep(T - now + 5)
                continue
            cand = candidate(T * 1000)
            if not cand:
                log("проверка фандинга: нет подходящей монеты к", kyiv(T * 1000))
                time.sleep(T - now + 5)
                continue
            control = st["done"] == 0
            if control:
                tg(f"🧪 Через ~1,5 мин первая проверка (контроль): шорт {cand[0]} на ~${NOTIONAL:.0f} за 3 с ДО выплаты "
                   f"{kyiv(T * 1000, '%H:%M')}, фандинг {cand[1]:+.3f}%. Тут фандинг должен списаться.")
            r = run_test(T * 1000, cand, control)
            if not r:
                time.sleep(max(5, T - time.time() + 5))
                continue
            st["done"] += 1
            save_state(st)
            time.sleep(60)
            report(T * 1000, r, final=False)
            time.sleep(14 * 60)
            report(T * 1000, r, final=True)
            if st["done"] >= MAX_TESTS:
                tg(f"🧪 Проверки фандинга закончены ({MAX_TESTS}). Дальше сделок нет — ждём решения.")
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            tg("⚠️ Ошибка в проверке фандинга:\n" + traceback.format_exc()[-500:])
            time.sleep(120)


if __name__ == "__main__":
    main()
