"""Лонг «сквиз» (идея Анастасии «огромный объём», в бою с 24.12.2026). Полслота, не больше 2 сразу.
Раз в сутки, после закрытия дневной свечи (00:00 UTC = 02:00 Киев зимой):
  1) за последние 10 дней был день с оборотом ≥ 10 × медианы 20 дней до него и ≥ $1M — «свеча с огромным объёмом»;
  2) вчера цена ВПЕРВЫЕ после неё закрылась за её телом (тени не в счёт), и именно ВЫШЕ; оборот вчерашнего дня ≥ 3 × той же медианы;
  3) толпа в шортах: L/S всех счетов на закрытии дня < 0,5
  → лонг: стоп −15%, без тейка, после +50% подвижный стоп с откатом 10%, не дольше 14 дней (27.12.2026: было +20%; review*.py, sq_exit.py — лучше во всех полугодиях 2025–26).
История (big_day*.py, crowd_short*.py): 2021–24 +3,4%, 2025–26 +5,5% на сделку; почти половина сделок — стопы.
Предохранитель: 8 стопов в первых 10 закрытых сделках (до 27.12 было 6; с новым выходом стопов около 60%) → новые сигналы не отправляем и пишем Анастасии.
Сверка с историей — tools/squeeze_replay.py (в очередь не пишет)."""
import csv
import json
import os
import statistics
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trade_queue as TQ  # noqa: E402
import quiet_paper as QP  # noqa: E402
import smooth_paper as SP  # noqa: E402
import volume_paper as VP  # noqa: E402
from tradfi import TRADFI  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402

STATE, LOG = os.path.join(DATA, "squeeze_state.json"), os.path.join(DATA, "squeeze.csv")
JOURNAL = os.path.join(DATA, "trader_trades.csv")
D = 86400
BIG, MIN_USD, DAYS, BREAK, CROWD = 10, 1e6, 10, 3, .5
STOP, ACT, CB, HOLD_D = 15.0, 50.0, 10.0, 14
TRIP = 8
START_S, LATE_S = 240, 4 * 3600          # начинаем через 4 мин после закрытия дня (сначала — шорт по новостям, как в расчёте слотов); позже 4 ч не входим
STRAT = "сквиз"


def coins():
    """Торгуемые криптофьючерсы к USDT: без акций и металлов, без монет с назначенной датой делистинга (deliveryDate)."""
    far = (time.time() + (HOLD_D + 1) * D) * 1000
    j = get("/fapi/v1/exchangeInfo")
    return sorted(s["symbol"] for s in j["symbols"] if s.get("status") == "TRADING" and s.get("contractType") == "PERPETUAL"
                  and s.get("quoteAsset") == "USDT" and s.get("underlyingType") == "COIN" and s["symbol"] not in TRADFI
                  and s.get("deliveryDate", far) >= far and s["symbol"] not in ("BTCUSDT", "ETHUSDT")) if j else None


def days(sym, end, n=45):
    """Закрытые дневные свечи до end (с): [t, o, h, l, c, оборот $, доля покупок по рынку (для бумаги)]. None — биржа не ответила."""
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1d", "endTime": int(end * 1000) - 1, "limit": n})
    if j is None:
        return None
    return [[int(x[0]) // 1000, float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[7]), float(x[9]) / float(x[5]) if float(x[5]) else .5] for x in j if int(x[0]) // 1000 < end]


def setup(k, end):
    """Условия 1–2 по дневным свечам. Возвращает лучший (самый большой всплеск) или None."""
    n = len(k) - 1
    if n < 21 or k[n][0] != end - D:
        return None
    best = None
    for i in range(max(20, n - DAYS), n):
        base = statistics.median(x[5] for x in k[i - 20:i])
        if base <= 0 or k[i][5] < MIN_USD or k[i][5] < BIG * base or k[n][0] - k[i][0] > DAYS * D:
            continue
        lo, hi = min(k[i][1], k[i][4]), max(k[i][1], k[i][4])
        if any(x[4] > hi or x[4] < lo for x in k[i + 1:n]) or k[n][4] <= hi or k[n][5] < BREAK * base:
            continue
        z = {"день": k[i][0], "x": k[i][5] / base, "верх": hi, "x дня": k[n][5] / base, "цена": k[n][4]}
        if best is None or z["x"] > best["x"]:
            best = z
    return best


def crowd(sym, end):
    """L/S всех счетов на закрытии дня: точка ровно end (или последняя за 15 мин до неё). None — ещё не появилась."""
    j = get("/futures/data/globalLongShortAccountRatio", {"symbol": sym, "period": "5m", "startTime": int((end - 900) * 1000),
                                                          "endTime": int(end * 1000), "limit": 10})
    v = {int(x["timestamp"]) // 1000: float(x["longShortRatio"]) for x in j or []}
    if end in v:
        return v[end]
    return v[max(v)] if v and time.time() > end + 1200 else None


def tripped():
    try:
        r = [x for x in csv.DictReader(open(JOURNAL)) if x["стратегия"] == STRAT and x["режим"] == "live"][:10]
    except (OSError, KeyError):
        return False
    return sum(x["причина"] == "стоп" for x in r) >= TRIP


def write(row):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(["день закрылся (Киев)", "монета", "свеча с объёмом", "её объём ×", "верх тела", "закрытие", "объём дня ×", "L/S", "решение"])
        w.writerow(row)


def day(st, end):
    """Проверка дня, закрывшегося в end. True — день полностью разобран."""
    if st.get("scan") != end:                             # свечи смотрим один раз, дальше только ждём L/S
        u = coins()
        if not u:
            return False
        cand, miss, vol, smo, qui = {}, 0, {}, {}, {}
        for s in u:
            k = days(s, end)
            if k is None:
                miss += 1
            elif (z := setup(k, end)):
                cand[s] = z
            try:                                          # бумага: ошибки здесь не должны мешать «сквизу»
                if k and (v := VP.setup(k, end)):
                    vol[s] = v
                if k and (v := SP.setup(k, end)):
                    smo[s] = v
                if k and (v := QP.setup(k, end)):
                    qui[s] = v
            except Exception:  # noqa: BLE001
                log("бумага:", s, traceback.format_exc()[-200:])
            time.sleep(0.05)
        if miss > len(u) // 20:
            log("сквиз: нет свечей у", miss, "монет — повторю")
            return False
        st.update(scan=end, cand=cand, done=[], vol=vol, smo=smo, qui=qui)
        write([kyiv(end * 1000), "—", "", "", "", "", "", "", f"проверено монет {len(u)}, без ответа {miss}, кандидатов {len(cand)}"])
        log("сквиз: монет", len(u), "кандидаты", {s: round(z["x"]) for s, z in cand.items()})
    left = False
    for s, z in sorted(st["cand"].items(), key=lambda q: -q[1]["x"]):
        if s in st["done"]:
            continue
        ls = crowd(s, end)
        if ls is None:
            if time.time() < end + 3600:
                left = True
                continue
            why, ok = "нет данных о толпе", False
        else:
            ok = ls < CROWD
            why = "СИГНАЛ" if ok else "толпа в шортах слабо (нужно L/S ниже 0.5)"
        if ok and time.time() > end + LATE_S:
            ok, why = False, "опоздал"
        if ok and tripped():
            ok, why = False, "предохранитель"
            if not st.get("tripped"):
                st["tripped"] = True
                tg(f"🛑 Лонг «сквиз»: {TRIP} стопов в первых 10 сделках — новые сделки больше не открываю. Напиши Claude, разберёмся.")
        st["done"].append(s)
        write([kyiv(end * 1000), s, kyiv(z["день"] * 1000, "%d.%m"), round(z["x"], 1), z["верх"], z["цена"], round(z["x дня"], 1), ls, why])
        if ok:
            close = end + HOLD_D * D
            TQ.emit(STRAT, s, "BUY", sl_pct=STOP, trail={"activate_pct": ACT, "callback": CB}, close_at=close, candle=end, note="огромный объём + толпа в шортах")
            tg(f"🟢 ЛОНГ сквиз · {s}\nСвеча с огромным объёмом {kyiv(z['день'] * 1000, '%d.%m')} (×{z['x']:.0f}), вчера закрылись выше её тела "
               f"на объёме ×{z['x дня']:.0f}.\nТолпа в шортах: на 1 лонг {1 / ls:.1f} шорта (L/S {ls:.2f}).\n"
               f"Стоп −{STOP:g}% · тейка нет, после +{ACT:g}% подвижный стоп с откатом {CB:g}% · закрыть до {kyiv(close * 1000)}\n"
               f"На сделку полслота. 🤖 Торгующий бот входит сам.")
        json_save(st)
    if not left and st.get("vol_done") != end:            # бумага — после всех боевых сигналов, один раз в сутки
        st["vol_done"] = end
        json_save(st)
        try:
            VP.step(st, st.get("vol") or {}, end, crowd)
        except Exception:  # noqa: BLE001
            log("бумага:", traceback.format_exc()[-400:])
        try:
            SP.step(st, st.get("smo") or {}, end)
        except Exception:  # noqa: BLE001
            log("бумага плавный:", traceback.format_exc()[-400:])
        try:
            QP.step(st, st.get("qui") or {}, end)
        except Exception:  # noqa: BLE001
            log("бумага набор:", traceback.format_exc()[-400:])
        json_save(st)
    return not left


def json_save(st):
    json.dump(st, open(STATE + ".tmp", "w"))
    os.replace(STATE + ".tmp", STATE)


def main():
    try:
        st = json.load(open(STATE))
    except (OSError, ValueError):
        st = {"last": int(time.time() // D * D)}          # первый запуск: прошедшую ночь не разбираем, ждём следующую
        tg("🚀 Лонг «сквиз» включён: раз в сутки, в 02:04, ищу монеты с недавним огромным объёмом, которые закрылись выше той свечи, "
           "пока толпа сидит в шортах. Стоп 15%, без тейка, подвижный стоп после +50%, до 14 дней, полслота, не больше 2 сразу.")
    while True:
        try:
            now = time.time()
            end = int(now // D * D)
            if st["last"] != end and now >= end + START_S:
                if now > end + LATE_S + 600 or day(st, end):
                    st["last"] = end
            st["alive"] = int(now)
            json_save(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(30)


if __name__ == "__main__":
    main()
