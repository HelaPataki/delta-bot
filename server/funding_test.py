"""
ПРОВЕРКА СПИСАНИЯ ФАНДИНГА — настоящие маленькие сделки (≈$10, плечо x2). 08.12.2026.

Вопрос: если шорт открыт через доли секунды ПОСЛЕ выплаты, спишет ли Binance с него фандинг?
  • Сделка 1 — КОНТРОЛЬ: шорт за 3 с ДО выплаты. Фандинг обязан списаться — так убеждаемся, что умеем его увидеть.
  • Сделка 2 — шорт через 0,05 с ПОСЛЕ выплаты: фандинг СПИСАЛИ (08.12, NMR, вход +60 мс).
  • Этап 2 (до 6 сделок): вход через 3 с ПОСЛЕ выплаты. Только ЛОНГ при фандинге ≥ +0,3% на 8 ч (шорт на 3 с уже не прибылен — не проверяем).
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
from common import DATA, KYIV, clock_offset, get, kyiv, log, server_time, tg

NOTIONAL = float(os.environ.get("FT_NOTIONAL", 10))      # $ на сделку
HARD_MAX = 15.0                                          # жёсткий потолок, $
LEVERAGE = 2
MAX_TESTS = int(os.environ.get("FT_MAX_TESTS", 2))   # этап 1 (08.12): фандинг списали и при входе через 60 мс
MAX3 = int(os.environ.get("FT_MAX3", 6))              # этап 2: вход через 3 с после выплаты (лонг или шорт)
DELAY3 = 2.0            # 10.12: лонг входит через 2 с (на 1,112 с шорту фандинг списали — момент плавает)
TH8_LONG = 0.3
TH8 = -0.5                                               # фандинг на 8 ч, %
MIN_TURN = 20e6
HOLD_S, STOP_PCT = 300, 3.0
OUT = os.path.join(DATA, "funding_test.csv")
STATE = os.path.join(DATA, "funding_test_state.json")
STOPFILE = os.path.join(DATA, "STOP_TRADING")
COLS = ["выплата (Киев)", "монета", "вариант", "фандинг за выплату %", "вход: мс от выплаты (Binance)", "цена входа",
        "цена выхода", "кол-во", "сумма $", "закрыто", "PnL цены $", "комиссия $", "ФАНДИНГ $", "итог $",
        "фандинг списан?", "задержка ордера мс", "биржа сменила выплату, мс"]


def state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"done": 0}


def save_state(s):
    json.dump(s, open(STATE, "w"))


def candidate(T, short_th=None, long_th=None):
    """short_th задан — ищем только ШОРТ с фандингом ≤ short_th (на 8 ч), самый сильный; long_th — только ЛОНГ ≥ long_th."""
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
        if h not in (4, 8) or turn.get(s, 0) < MIN_TURN:
            continue
        if short_th is not None:
            if r8 <= short_th and (best is None or r8 < best[2]):
                best = (s, rate, r8, "SHORT")
            continue
        if long_th is not None:
            if r8 >= long_th and (best is None or r8 > best[2]):
                best = (s, rate, r8, "LONG")
            continue
        if r8 >= TH8_LONG and (best is None or best[3] == "SHORT" or r8 > best[2]):
            best = (s, rate, r8, "LONG")                 # лонг — в приоритете
        elif r8 <= TH8 and (best is None or (best[3] == "SHORT" and r8 < best[2])):
            best = (s, rate, r8, "SHORT")
    return best


def candidates_all(T):
    """Все монеты с выплатой в T: [(монета, ставка за выплату %, ставка на 8 ч %, LONG/SHORT)], самые сильные первыми."""
    info = {x["symbol"]: int(x.get("fundingIntervalHours") or 8) for x in (get("/fapi/v1/fundingInfo") or [])}
    turn = {x["symbol"]: float(x.get("quoteVolume") or 0) for x in (get("/fapi/v1/ticker/24hr") or [])}
    out = []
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
        if h in (4, 8) and turn.get(s, 0) >= MIN_TURN and (r8 <= TH8 or r8 >= TH8_LONG):
            out.append((s, rate, r8, "LONG" if r8 > 0 else "SHORT"))
    return sorted(out, key=lambda c: -abs(c[2]))


def position_amt(sym):
    c, j, _, _ = L.signed("GET", "/fapi/v2/positionRisk", {"symbol": sym})
    if c != 200:
        return None
    return sum(float(p.get("positionAmt", 0)) for p in j)


def order(sym, side, qty, close=False, pos="SHORT", ack=False):
    p = {"symbol": sym, "side": side, "type": "MARKET", "quantity": qty, "newOrderRespType": "ACK" if ack else "RESULT"}
    if L._dual:
        p["positionSide"] = pos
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


def run_test(T, cand, control, phase2=False, delay_s=None, notional=None):
    """notional — боевой режим (10.12): размер позиции $, ставим и биржевой стоп 3%."""
    sym, rate, r8, pos = cand
    o_in, o_out = ("BUY", "SELL") if pos == "LONG" else ("SELL", "BUY")
    sgn = 1 if pos == "LONG" else -1
    rl = L.rules(sym)
    pi = get("/fapi/v1/premiumIndex", {"symbol": sym})
    if not rl or not pi:
        return None
    tick, step, min_not, _ = rl
    mark = float(pi["markPrice"])
    qty_s = L.fmt(max(notional or NOTIONAL, min_not * 1.2) / mark, step, up=not notional)
    if float(qty_s) * mark > (LIVE_MAX if notional else HARD_MAX):
        log("пропуск: минимальный ордер больше потолка", sym)
        return None
    if L._dual is None:
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        L._dual = bool(j.get("dualSidePosition")) if c == 200 else False
    if position_amt(sym):
        log("пропуск: по монете уже есть позиция", sym)
        return None
    L.signed("POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})   # как у торгующего бота
    L.signed("POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": LEVERAGE})
    L.OFFSET = clock_offset()
    delay = delay_s if delay_s is not None else (-3.0 if control else (DELAY3 if phase2 else 0.05))
    target = T / 1000 + delay - L.OFFSET / 1000
    if notional or phase2:          # 10.12 (Анастасия): ровно на 2,000 с по часам биржи — отправляем раньше на путь до биржи (~5 мс)
        target -= 0.005
    st = state()
    st["open"] = {"sym": sym, "qty": qty_s, "pos": pos, "end": T / 1000 + HOLD_S}            # если сервер перезапустится посреди сделки — закроем при старте
    save_state(st)
    roll = {}

    def watch_roll():
        """10.12: на 1,147 с не списали, на 1,112 с списали — момент списания у Binance плавает. Смотрим, когда биржа
        переводит «следующую выплату» (premiumIndex.nextFundingTime) — если это совпадает со списанием, вход можно
        делать сразу после этого момента. Публичный запрос, ~10 в секунду, всего несколько секунд."""
        end = T / 1000 + max(delay, 0) + 4 - L.OFFSET / 1000
        while time.time() < end and "ms" not in roll:
            p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=1)
            if p and int(p.get("nextFundingTime") or 0) > T:
                roll["ms"] = int(p.get("time") or 0) - T
            time.sleep(0.1)
    import threading
    while time.time() < T / 1000 - 1.5 - L.OFFSET / 1000:
        time.sleep(0.1)
    if not control:
        threading.Thread(target=watch_roll, daemon=True).start()
    live_roll = bool(notional) and bool(state().get("live_roll"))
    if live_roll:
        # 11.12 (Анастасия): после 5 проб из 5 — вход СРАЗУ после переворота выплаты, но не позже 2 с
        off = L.OFFSET / 1000
        while time.time() < T / 1000 - 1.2 - off:
            time.sleep(0.05)
        L.signed("GET", "/fapi/v2/balance")                        # прогрев соединения
        while time.time() < T / 1000 - 0.3 - off:
            time.sleep(0.01)
        while time.time() < target:
            p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=1)
            if p and int(p.get("nextFundingTime") or 0) > T:
                roll["ms"] = int(p.get("time") or 0) - T
                break
            time.sleep(0.02)
    else:
        while time.time() < target - 1.5:
            time.sleep(0.2)
        L.signed("GET", "/fapi/v2/balance")                        # прогрев соединения за ~1 с до входа
        while time.time() < target:
            pass
    c, j, t0, t1 = order(sym, o_in, qty_s, pos=pos, ack=True)
    if notional and c != 200 and isinstance(j, dict) and j.get("code") == -2019:     # 11.12 BARD: не хватило маржи —
        qty_s = L.fmt(float(qty_s) * 0.85, step)                                      # сразу повтор на 85%
        st["open"]["qty"] = float(qty_s)
        c, j, t0, t1 = order(sym, o_in, qty_s, pos=pos, ack=True)
    if c != 200:
        st.pop("open", None)
        save_state(st)
        tg(f"⚠️ Проверка фандинга: биржа не открыла {pos} {sym}: {c} {str(j)[:200]}")
        return None
    t_ex = int(j.get("updateTime") or 0)
    entry = mark
    for _ in range(5):                                              # цену исполнения узнаём после (ответ ACK — быстрый)
        c3, j3, _, _ = L.signed("GET", "/fapi/v1/order", {"symbol": sym, "orderId": j.get("orderId")})
        if c3 == 200 and float(j3.get("avgPrice") or 0) > 0:
            entry = float(j3["avgPrice"])
            t_ex = int(j3.get("updateTime") or t_ex)
            break
        time.sleep(0.3)
    stop_id = None
    if notional:                                                    # боевой режим: стоп на бирже, а не только опросом
        p = {"algoType": "CONDITIONAL", "symbol": sym, "side": o_out, "type": "STOP_MARKET",
             "workingType": "CONTRACT_PRICE", "closePosition": "true",
             "triggerPrice": L.fmt(entry * (1 - sgn * STOP_PCT / 100), tick)}
        if L._dual:
            p["positionSide"] = pos
        c4, j4, _, _ = L.signed("POST", "/fapi/v1/algoOrder", p)
        stop_id = j4.get("algoId") if c4 == 200 else None
        if not stop_id:
            log("боевой шорт: стоп на бирже не встал", c4, str(j4)[:200])
    # держим 5 мин (от выплаты), следим за стопом
    end = T / 1000 + HOLD_S - L.OFFSET / 1000
    how = "через 5 мин"
    while time.time() < end:
        time.sleep(1)
        p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=2)
        if p and sgn * (float(p["markPrice"]) / entry - 1) * 100 <= -STOP_PCT:
            how = "по стопу 3%"
            break
    if notional:
        L.signed("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": sym})
    exit_px = None
    for _ in range(5):
        if notional and not position_amt(sym):                     # закрыл биржевой стоп
            how = "по стопу 3% (на бирже)"
            break
        c2, j2, _, _ = order(sym, o_out, qty_s, close=True, pos=pos)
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
    return {"sym": sym, "rate": rate, "control": control, "pos": pos, "phase2": phase2, "delay": delay, "entry": entry, "exit": exit_px, "qty": float(qty_s),
            "t_ex": t_ex, "lag": round((t1 - t0) * 1000), "how": how, "t_open": int(t0 * 1000 + L.OFFSET),
            "roll": roll.get("ms"), "live": bool(notional), "on_roll": live_roll}


def report(T, r, final):
    a = min(r["t_open"], T) - 120_000
    inc, n_fund, c = income(r["sym"], a, int(time.time() * 1000) + 60_000)
    fund = inc["FUNDING_FEE"]
    charged = "да" if n_fund else "нет"
    row = {"выплата (Киев)": kyiv(T), "монета": r["sym"],
           "вариант": ("контроль: вход за 3 с ДО" if r["control"] else
                       f"{'ЛОНГ' if r.get('pos') == 'LONG' else 'ШОРТ'} сразу после переворота (не позже 2 с)" if r.get("on_roll") else
                       f"{'ЛОНГ' if r.get('pos') == 'LONG' else 'ШОРТ'} через {str(r.get('delay', 0.05)).replace('.', ',')} с ПОСЛЕ"),
           "фандинг за выплату %": round(r["rate"], 4),
           "вход: мс от выплаты (Binance)": (r["t_ex"] - T) if r["t_ex"] else "",
           "цена входа": r["entry"], "цена выхода": r["exit"], "кол-во": r["qty"],
           "сумма $": round(r["qty"] * r["entry"], 2), "закрыто": r["how"],
           "PnL цены $": round(inc["REALIZED_PNL"], 4), "комиссия $": round(inc["COMMISSION"], 4),
           "ФАНДИНГ $": round(fund, 4), "итог $": round(sum(inc.values()), 4), "фандинг списан?": charged,
           "задержка ордера мс": r["lag"], "биржа сменила выплату, мс": r.get("roll")}
    if final:
        if os.path.exists(OUT):                         # 10.12: добавилась колонка — переписать заголовок старого файла
            with open(OUT, newline="") as f:
                old = list(csv.DictReader(f))
            if old and list(old[0].keys()) != COLS:
                with open(OUT, "w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
                    w.writeheader()
                    w.writerows(old)
        new = not os.path.exists(OUT)
        with open(OUT, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            if new:
                w.writeheader()
            w.writerow(row)
    head = (f"🤖⚡ {'ЛОНГ' if r['pos'] == 'LONG' else 'ШОРТ'} НА ФАНДИНГЕ — итог" if r.get("live") else
            "🧪 ПРОВЕРКА ФАНДИНГА" + (" (итог через 15 мин)" if final else ""))
    tg(f"{head} · выплата {kyiv(T, '%H:%M')} · {r['sym']}\n"
       f"{row['вариант']}; фандинг {r['rate']:+.3f}% за выплату\n"
       f"Вход по часам биржи: {row['вход: мс от выплаты (Binance)']} мс от выплаты (ордер шёл {r['lag']} мс)\n"
       + (f"Binance перевёл «следующую выплату» через {r['roll']} мс\n" if r.get("roll") is not None else
          "Момент смены выплаты не пойман\n" if not r["control"] else "")
       + f"Сумма ${row['сумма $']}, закрыто {r['how']}\n"
       f"Цена: {inc['REALIZED_PNL']:+.4f}$ · комиссия {inc['COMMISSION']:+.4f}$ · фандинг {fund:+.4f}$\n"
       f"Итог: {sum(inc.values()):+.4f}$\n"
       f"ФАНДИНГ СПИСАН: {'ДА ❌' if n_fund and fund < 0 else 'ДА (начислен в плюс)' if n_fund else 'НЕТ ✅'}"
       + ("" if c == 200 else f"\n⚠️ история начислений недоступна ({c})"))
    return bool(n_fund and fund < 0)


P3_TH8 = -2.0          # этап 3 (09.12): ШОРТ при фандинге ≤ −2% на 8 ч; вход через 2 с, если спишут — через 3 с
P3_CONFIRM = 3         # сколько раз подряд «не списали», чтобы считать ответ надёжным


def phase3_step(st, p3):
    """Один шаг этапа 3. True — шаг выполнен/ожидание (лонг-этап в этот час не трогаем)."""
    now = time.time()
    T = (int(now // 3600) + 1) * 3600
    if T - now > 100:
        time.sleep(min(60, T - now - 95))
        return True
    if os.path.exists(STOPFILE):
        time.sleep(T - now + 5)
        return True
    cand = candidate(T * 1000, short_th=P3_TH8)
    if not cand:
        log("этап 3: нет шорта ≤ −2% к", kyiv(T * 1000))
        return False                               # пусть в этот час попробует лонг-этап
    d = p3["delay"]
    tg(f"🧪 Через ~1,5 мин проверка: ШОРТ {cand[0]} на ~${NOTIONAL:.0f} через {str(d).replace('.', ',')} с ПОСЛЕ выплаты "
       f"{kyiv(T * 1000, '%H:%M')}, фандинг {cand[1]:+.3f}% за выплату ({cand[2]:+.2f}%/8ч).")
    r = run_test(T * 1000, cand, False, False, delay_s=d)
    if not r:
        time.sleep(max(5, T - time.time() + 5))
        return True
    time.sleep(60)
    report(T * 1000, r, final=False)
    time.sleep(14 * 60)
    charged = report(T * 1000, r, final=True)
    st = state()
    p3 = st.setdefault("p3", {"delay": 2.0, "ok": 0, "done": False})
    late = (r["t_ex"] - T * 1000) / 1000 - d if r["t_ex"] else 0
    if not charged and late > (0.3 if d < 2 else 0.7):
        tg(f"🧪 Вход опоздал на {late:.1f} с (ордер шёл {r['lag']} мс) — эту проверку не засчитываю, повторю с входом через "
           f"{str(d).replace('.', ',')} с. Заодно ясно: через {d + late:.1f} с фандинг НЕ списали.")
        p3.setdefault("late_ok", []).append(round(d + late, 2))
        save_state(st)
        return True
    if charged:
        if d < 2:                                        # 10.12: пробуем раньше 2 с; списали — назад к 2 с (там уже не списывали)
            p3["delay"] = 2.0
            tg(f"🧪 Через {str(d).replace('.', ',')} с фандинг СПИСАЛИ. Возвращаюсь ко входу через 2 с "
               f"(там уже не списывали: {p3['ok']} из {P3_CONFIRM}).")
        elif d < 3:
            p3["delay"], p3["ok"] = 3.0, 0
            tg("🧪 На 2-й секунде фандинг СПИСАЛИ. Следующая проверка — вход через 3 секунды.")
        else:
            p3["done"] = True
            tg("🧪 На 3-й секунде фандинг тоже СПИСАЛИ. Шорт сразу после выплаты не работает — проверки шорта закончены.")
    else:
        p3["ok"] += 1
        if p3["ok"] >= P3_CONFIRM:
            p3["done"] = True
            tg(f"🧪 Через {str(d).replace('.', ',')} с фандинг НЕ списали {P3_CONFIRM} раза подряд ✅ — ответ надёжный. "
               "Проверки шорта закончены, ждём решения о запуске.")
        else:
            tg(f"🧪 Не списали ({p3['ok']} из {P3_CONFIRM}). Повторю с тем же входом для надёжности.")
    save_state(st)
    return True


LIVE_TH8_LONG = 0.5     # 11.12 (Анастасия): боевой лонг — фандинг от +0,5%/8ч (слабее — в среднем +0,25%, мало за риск)
LIVE_MAX = 1000.0       # боевой шорт на фандинге: жёсткий потолок позиции, $
LIVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "funding_live.txt")   # «on» — боевой режим


def live_margin():
    """Весь свободный депозит (10.12, Анастасия), кроме слотов под листинг/разблокировку в ближайшие 10 мин."""
    c, j, _, _ = L.signed("GET", "/fapi/v2/account")
    if c != 200:
        return 0.0
    eq, avail = float(j["totalMarginBalance"]), float(j["availableBalance"])
    res = 0
    try:
        cs = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "calendar_state.json")))
        # 15.12 (ARK): сделка длится 5 мин — резерв нужен, только если вход календаря в ближайшие 10 мин
        res = sum(1 for p in cs.get("planned", []) if time.time() < p.get("entry", 0) <= time.time() + 10 * 60)
    except (OSError, ValueError):
        pass
    # 11.12 BARD (-2019): весь «свободный» в упор не влезает — комиссия, плавающий PnL открытых сделок и $10-проба
    # на соседней монете за секунду до входа. Берём 92% и оставляем $6 под пробу.
    probe_res = 0.0 if state().get("probe", {}).get("done") else 6.0
    # 15.12: если календарь входит в эти же минуты (02:00 — разблокировки), оставляем ему и запас торгующего бота
    # ($10.3), иначе вторая разблокировка вошла бы урезанной суммой
    cal_buf = 10.3 if res else 0.0
    return max(0.0, (avail - 0.5 - probe_res - res * max(0.0, eq - 10) / 4 - cal_buf) * 0.92)


PROBE_OK = 5            # 11.12: «вход сразу после переворота» — сколько раз подряд «не списали», чтобы перейти на него
PROBE_OUT = os.path.join(DATA, "funding_probe.csv")


def probe(T, cand):
    """Проба на $10 (11.12, Анастасия): вход СРАЗУ после того, как Binance перевернул выплату по монете
    (premiumIndex.nextFundingTime > T), но не позже 2 с. Держим 30 с, закрываем, через минуту смотрим, списали ли фандинг."""
    sym, rate, r8, pos = cand
    o_in, o_out = ("BUY", "SELL") if pos == "LONG" else ("SELL", "BUY")
    try:
        rl = L.rules(sym)
        pi = get("/fapi/v1/premiumIndex", {"symbol": sym})
        if not rl or not pi or position_amt(sym):
            return
        qty = L.fmt(max(NOTIONAL, rl[2] * 1.2) / float(pi["markPrice"]), rl[1], up=True)
        if float(qty) * float(pi["markPrice"]) > HARD_MAX:
            return
        L.signed("POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})
        L.signed("POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": LEVERAGE})
        off = L.OFFSET / 1000
        while time.time() < T / 1000 - 0.3 - off:
            time.sleep(0.02)
        roll, how = None, "переворот"
        while True:
            now_ex = (time.time() + off) * 1000
            if now_ex >= T + 2000:
                how = "таймер 2 с (переворот не пойман)"
                break
            p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=1)
            if p and int(p.get("nextFundingTime") or 0) > T:
                roll = int(p.get("time") or 0) - T
                break
            time.sleep(0.03)
        c, j, t0, t1 = order(sym, o_in, qty, pos=pos, ack=True)
        if c != 200:
            log("проба: ордер не прошёл", c, str(j)[:150])
            return
        t_ex = int(j.get("updateTime") or 0)
        time.sleep(30)
        for _ in range(5):
            c2, _, _, _ = order(sym, o_out, qty, close=True, pos=pos)
            if c2 == 200 or not position_amt(sym):
                break
            time.sleep(2)
        time.sleep(60)
        inc, n_fund, _ = income(sym, T - 120_000, int(time.time() * 1000) + 60_000)
        charged = bool(n_fund)
        st = state()
        pr = st.setdefault("probe", {"ok": 0, "done": False, "n": 0})
        pr["n"] += 1
        if charged:
            pr["ok"], pr["done"], pr["fail"] = 0, True, kyiv(T)
        else:
            pr["ok"] += 1
            if pr["ok"] >= PROBE_OK:
                pr["done"] = True
                st["live_roll"] = True                   # 11.12 (Анастасия): 5 из 5 — боевые сразу на переворот
        save_state(st)
        first = not os.path.exists(PROBE_OUT)
        with open(PROBE_OUT, "a", newline="") as f:
            w = csv.writer(f)
            if first:
                w.writerow(["выплата (Киев)", "монета", "сторона", "ставка %", "переворот мс", "вход мс", "как вошли",
                            "фандинг $", "итог $", "списан?"])
            w.writerow([kyiv(T), sym, pos, round(rate, 4), roll, (t_ex - T) if t_ex else "", how,
                        round(inc["FUNDING_FEE"], 4), round(sum(inc.values()), 4), "да" if charged else "нет"])
        ent = f"{(t_ex - T) / 1000:.3f}".replace(".", ",") if t_ex else "?"
        rr = f"{roll / 1000:.3f}".replace(".", ",") if roll is not None else "не пойман"
        if charged:
            tg(f"🧪 Проба «сразу после переворота» · {sym}: переворот {rr} с, вход {ent} с — фандинг СПИСАЛИ ❌ "
               f"({inc['FUNDING_FEE']:+.4f}$). Переворот ≠ списание: боевые сделки остаются на 2 с. Пробы закончены.")
        elif pr["done"]:
            tg(f"🧪 Проба · {sym}: переворот {rr} с, вход {ent} с — не списали ✅ ({PROBE_OK} из {PROBE_OK}).\n"
               "🤖⚡ Переключил боевые шорт и лонг на фандинге: теперь вход СРАЗУ после переворота выплаты, "
               "но не позже 2 с. Пробы закончены.")
        else:
            tg(f"🧪 Проба «сразу после переворота» · {sym}: переворот {rr} с, вход {ent} с — фандинг не списан ✅ "
               f"({pr['ok']} из {PROBE_OK}). Итог $10-пробы {sum(inc.values()):+.4f}$.")
    except Exception:                                    # noqa: BLE001
        log("проба: ошибка\n" + traceback.format_exc()[-400:])


def start_probe(T, skip_sym=None):
    st = state()
    if st.get("probe", {}).get("done"):
        return
    cands = [c for c in candidates_all(T) if c[0] != skip_sym]
    if cands:
        import threading
        threading.Thread(target=probe, args=(T, cands[0]), daemon=True).start()


def live_step(st):
    """Боевой шорт на выплате фандинга: ≤ −2%/8ч, вход через 2 с, стоп 3%, 5 мин, весь свободный депозит x2.
    10.12 22:33 (Анастасия): и ЛОНГ сразу в бой, если шорта в этот час нет; с 11.12 — фандинг от +0,5%/8ч.
    True — час занят; False — кандидата нет (пусть работает лонг-проверка)."""
    now = time.time()
    T = (int(now // 3600) + 1) * 3600
    if T - now > 100:
        time.sleep(min(60, T - now - 95))
        return True
    if os.path.exists(STOPFILE):
        time.sleep(T - now + 5)
        return True
    cand = candidate(T * 1000, short_th=P3_TH8) or candidate(T * 1000, long_th=LIVE_TH8_LONG)   # шорт сильнее — он первый
    start_probe(T * 1000, cand[0] if cand else None)        # проба на другой монете, параллельно
    if not cand:
        time.sleep(max(5, T - time.time() + 5))
        return True                                     # лонг-проверка больше не нужна: лонг в боевом режиме
    side = "ШОРТ" if cand[3] == "SHORT" else "ЛОНГ"
    m = live_margin()
    notional = min(m * LEVERAGE, LIVE_MAX)
    if notional < 6:
        tg(f"🤖⚡ {side} на фандинге {cand[0]} ({cand[2]:+.2f}%/8ч): свободных денег нет (все в сделках) — пропуск.")
        time.sleep(max(5, T - time.time() + 5))
        return True
    tg(f"🤖⚡ Через ~1,5 мин {side} НА ФАНДИНГЕ: {cand[0]} на ${notional:.0f} (весь свободный депозит, x{LEVERAGE}), "
       + ("вход сразу после переворота выплаты (не позже 2 с)" if state().get("live_roll") else "вход через 2 с")
       + f" после выплаты {kyiv(T * 1000, '%H:%M')}, фандинг {cand[1]:+.3f}% ({cand[2]:+.2f}%/8ч). "
       "Стоп 3%, выход через 5 мин. Сигналы, что придут в эти минуты, бот поставит в очередь.")
    r = run_test(T * 1000, cand, False, False, delay_s=2.0, notional=notional)
    if not r:
        time.sleep(max(5, T - time.time() + 5))
        return True
    time.sleep(60)
    report(T * 1000, r, final=True)
    milestone()
    return True


def milestone(n_goal=30):
    """14.12 (Анастасия): написать, когда наберётся 30 боевых сделок на фандинге, — подведём статистику."""
    st = state()
    if st.get("m30"):
        return
    try:
        rows = [x for x in csv.DictReader(open(OUT)) if float(x.get("сумма $") or 0) >= 40]   # боевые (не $10-тесты)
    except (OSError, ValueError):
        return
    if len(rows) < n_goal:
        return
    v = [float(x["итог $"] or 0) for x in rows]
    st["m30"] = True
    save_state(st)
    tg(f"📊 Набралось {len(rows)} боевых сделок на фандинге — пора подвести статистику (напиши Claude).\n"
       f"Итог {sum(v):+.2f}$, в плюсе {sum(x > 0 for x in v)} из {len(v)}, лучшая {max(v):+.2f}$, худшая {min(v):+.2f}$; "
       f"фандинг списан: {sum(1 for x in rows if x.get('фандинг списан?') == 'да')} раз.")


PAPER_OUT = os.path.join(DATA, "funding_paper.csv")
PAPER_COLS = ["выплата (Киев)", "монета", "сторона", "фандинг за выплату %", "фандинг %/8ч", "переворот, мс", "цена входа",
              "цена выхода", "закрыто", "итог % (с комиссией)", "сумма $ (как в бою)", "итог $", "примечание"]
FEE_SIDE = 0.05          # % taker за сторону (как в боевых сделках: CFG $123.47 → −0.1226$)


def _book(sym, side_in):
    b = get("/fapi/v1/ticker/bookTicker", {"symbol": sym}, tries=2)
    if not b:
        return None
    return float(b["bidPrice"] if side_in == "SELL" else b["askPrice"])


def paper_step(st):
    """16.12 21:48 (Анастасия): боевой шорт/лонг на фандинге ВЫКЛЮЧЕН до конца месяца, но статистику пишем.
    Те же правила, что в бою (шорт ≤ −2%/8ч, лонг ≥ +0,5%/8ч, вход сразу после переворота выплаты, стоп 3%, 5 мин),
    только без ордеров: цена входа/выхода — лучшая цена стакана в тот момент, комиссия 0,05% за сторону,
    фандинг считаем несписанным (вход после переворота). Пишет delta-data/funding_paper.csv."""
    now = time.time()
    T = (int(now // 3600) + 1) * 3600
    if T - now > 100:
        time.sleep(min(60, T - now - 95))
        return
    cand = candidate(T * 1000, short_th=P3_TH8) or candidate(T * 1000, long_th=LIVE_TH8_LONG)
    if not cand:
        time.sleep(max(5, T - time.time() + 5))
        return
    sym, rate, r8, pos = cand
    sgn = 1 if pos == "LONG" else -1
    o_in = "BUY" if pos == "LONG" else "SELL"
    notional = min(live_margin() * LEVERAGE, LIVE_MAX)
    L.OFFSET = clock_offset()
    off = L.OFFSET / 1000
    while time.time() < T - 0.3 - off:
        time.sleep(0.05)
    roll, entry = None, None
    while time.time() < T + 2 - off:                     # как в бою: сразу после переворота, не позже 2 с
        p = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=1)
        if p and int(p.get("nextFundingTime") or 0) > T * 1000:
            roll = int(p.get("time") or 0) - T * 1000
            break
        time.sleep(0.02)
    entry = _book(sym, o_in)
    if not entry:
        time.sleep(max(5, T - time.time() + 5))
        return
    stop_px = entry * (1 - sgn * STOP_PCT / 100)
    how, exit_px = "через 5 мин", None
    while time.time() < T + HOLD_S - off:
        time.sleep(1)
        t = get("/fapi/v1/ticker/price", {"symbol": sym}, tries=2)
        if t and sgn * (float(t["price"]) - stop_px) <= 0:   # биржевой стоп по последней цене (CONTRACT_PRICE)
            how, exit_px = "по стопу 3%", stop_px
            break
    if exit_px is None:
        exit_px = _book(sym, "BUY" if pos == "SHORT" else "SELL") or entry
    pct = sgn * (exit_px / entry - 1) * 100 - 2 * FEE_SIDE
    usd = notional * pct / 100 if notional >= 6 else 0.0
    row = {"выплата (Киев)": kyiv(T * 1000), "монета": sym, "сторона": "шорт" if pos == "SHORT" else "лонг",
           "фандинг за выплату %": round(rate, 4), "фандинг %/8ч": round(r8, 3), "переворот, мс": roll,
           "цена входа": entry, "цена выхода": exit_px, "закрыто": how, "итог % (с комиссией)": round(pct, 3),
           "сумма $ (как в бою)": round(notional, 2), "итог $": round(usd, 4),
           "примечание": "" if notional >= 6 else "в бою был бы пропуск: свободных денег нет"}
    new = not os.path.exists(PAPER_OUT)
    with open(PAPER_OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PAPER_COLS)
        if new:
            w.writeheader()
        w.writerow(row)
    try:
        allp = [float(x["итог $"] or 0) for x in csv.DictReader(open(PAPER_OUT))]
    except (OSError, ValueError):
        allp = [usd]
    log(f"📝 Фандинг на бумаге (без денег) · {kyiv(T * 1000, '%H:%M')} · {row['сторона'].upper()} {sym} "
       f"({r8:+.2f}%/8ч): {pct:+.2f}% → {usd:+.2f}$ на ${notional:.0f}, закрыто {how}.\n"
       f"Всего на бумаге: {len(allp)} сделок, итог {sum(allp):+.2f}$")


def main():
    if not L.KEY or not L.SECRET:
        log("нет ключа — проверка фандинга не запускается")
        while True:
            time.sleep(3600)
    L.OFFSET = clock_offset()
    st = state()
    if not st.get("p3_fix1") and st.get("p3"):          # 09.12 14:00 KAT: вход вышел на 4,6 с, а не на 2 — не засчитываем
        st["p3"]["ok"] = 0
        st["p3"].setdefault("late_ok", []).append(4.63)
        st["p3_fix1"] = True
        save_state(st)
    if not st.get("p3_fix2"):                            # 10.12: этап 3 не сохранялся в файл (KeyError 'p3') — восстановить
        p3 = st.setdefault("p3", {"delay": 2.0, "ok": 0, "done": False})
        p3.setdefault("late_ok", [])
        if 4.63 not in p3["late_ok"]:
            p3["late_ok"].append(4.63)                  # 09.12 14:00 KAT: вход на 4,6 с — не засчитан
        p3["ok"] = max(p3.get("ok", 0), 1)              # 10.12 02:00 KAT: вход 2,035 с — фандинг НЕ списан (1 из 3)
        st["p3_fix1"] = st["p3_fix2"] = True
        save_state(st)
        tg("🧪 Исправил сбой учёта проверок (KeyError 'p3'). Проверка 02:00 KAT засчитана: вход через 2,0 с — "
           f"фандинг НЕ списан ({p3['ok']} из {P3_CONFIRM}). Дальше — снова вход через 2 с.")
    if not st.get("p3_fix3"):                            # 10.12: по просьбе Анастасии — проверить вход через 1,059 с
        p3 = st.setdefault("p3", {"delay": 2.0, "ok": 0, "done": False})
        p3["delay"], p3["done"] = 1.059, False
        st["p3_fix3"] = True
        save_state(st)
        tg("🧪 Следующая проверка шорта — вход через 1,059 с после выплаты (на истории +0,75% на сделку против +0,51% "
           "через 2 с). Если спишут — вернусь к 2 с.")
    log("проверка фандинга: уже сделано", st["done"], "из", MAX_TESTS)
    if st.get("open"):                                  # сделка осталась открытой после перезапуска — закрыть
        o = st["open"]
        wait = (o.get("end") or 0) - time.time()
        if 0 < wait < HOLD_S + 60:                      # 14.12 (MIRA): перезапуск посреди сделки — не закрывать раньше времени,
            tg(f"🧪 Перезапуск посреди сделки {o['sym']}: стоп на бирже стоит, держу до положенного выхода "
               f"(ещё {wait:.0f} с), потом закрою")    # стоп на бирже стоит, держим до положенных 5 минут
            time.sleep(wait)
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        L._dual = bool(j.get("dualSidePosition")) if c == 200 else False
        amt = position_amt(o["sym"])
        if amt:
            pos = "LONG" if amt > 0 else "SHORT"
            c2, j2, _, _ = order(o["sym"], "SELL" if amt > 0 else "BUY",          # только свои $10 (рядом может быть сделка бота)
                                 L.fmt(min(abs(amt), float(o.get("qty") or abs(amt))), L.rules(o["sym"])[1]),
                                 close=True, pos=pos)
            tg(f"🧪 После перезапуска закрыл оставшуюся позицию {o['sym']}: {'ок' if c2 == 200 else str(j2)[:150]}")
        L.signed("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": o["sym"]})   # снять оставшийся стоп
        st.pop("open", None)
        save_state(st)
    while True:
        try:
            st = state()
            if "p3" not in st:
                st["p3"] = {"delay": 2.0, "ok": 0, "done": False}
                save_state(st)
            p3 = st["p3"]
            mode = open(LIVE_FILE).read().strip() if os.path.exists(LIVE_FILE) else ""
            if mode == "paper":                         # 16.12: боевой режим выключен, только статистика
                paper_step(st)
                continue
            if not p3["done"]:
                if phase3_step(st, p3):
                    continue
            elif mode == "on":
                if live_step(st):
                    continue
            phase2 = st["done"] >= MAX_TESTS
            if phase2 and st.get("done3", 0) >= MAX3:
                time.sleep(3600)
                continue
            now = time.time()
            T = (int(now // 3600) + 1) * 3600
            if T - now > 100:
                time.sleep(min(60, T - now - 95))
                continue
            if os.path.exists(STOPFILE):                   # ночью тоже проверяем (09.12: ночные случаи ловим)
                time.sleep(T - now + 5)
                continue
            cand = candidate(T * 1000)
            if cand and cand[3] != ("LONG" if phase2 else "SHORT"):   # этап 2 — только лонг (шорт на 3 с не прибылен)
                cand = None
            if not cand:
                log("проверка фандинга: нет подходящей монеты к", kyiv(T * 1000))
                time.sleep(T - now + 5)
                continue
            control = not phase2 and st["done"] == 0
            if phase2:
                tg(f"🧪 Через ~1,5 мин проверка {st.get('done3', 0) + 1}/{MAX3}: "
                   f"{'ЛОНГ' if cand[3] == 'LONG' else 'ШОРТ'} {cand[0]} на ~${NOTIONAL:.0f} через {str(DELAY3).replace('.', ',')} с ПОСЛЕ выплаты "
                   f"{kyiv(T * 1000, '%H:%M')}, фандинг {cand[1]:+.3f}%.")
            r = run_test(T * 1000, cand, control, phase2)
            if not r:
                time.sleep(max(5, T - time.time() + 5))
                continue
            if phase2:
                st["done3"] = st.get("done3", 0) + 1
            else:
                st["done"] += 1
            save_state(st)
            time.sleep(60)
            report(T * 1000, r, final=False)
            time.sleep(14 * 60)
            report(T * 1000, r, final=True)
            if phase2 and st["done3"] >= MAX3:
                tg(f"🧪 Проверки лонга закончены ({MAX3}). Дальше сделок нет — ждём решения.")
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            tg("⚠️ Ошибка в проверке фандинга:\n" + traceback.format_exc()[-500:])
            time.sleep(120)


if __name__ == "__main__":
    main()
