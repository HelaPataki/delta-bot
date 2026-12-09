"""
Проверки торгующего бота (вызываются из trader.py).

hourly(): каждый час в :50 (за 10 мин до закрытия свечей и выплат) — подписанные запросы, которые бот делает перед входом:
  баланс, позиции, режим позиций, тестовый ордер. При сбое — заново сверяет часы и повторяет; не прошло — 🚨 в Telegram.
full(): ОДИН РАЗ (по метке FULL_TAG) — настоящая мини-сделка ~$6 на DOGE в обе стороны, через ТЕ ЖЕ функции, что и боевые входы:
  изолированная маржа и плечо, вход по рынку, стоп, тейк, подвижный стоп, перенос стопа на вход, снятие условных ордеров,
  лимитная заявка дельта-лонга (далеко от цены) с проверкой статуса и снятием, закрытие по рынку. Стоимость — комиссия ~1 цент.
"""

import os
import time

import latency as L
import common
from common import DATA, log

FULL_TAG = "2026-12-09b"
FULL_MARK = os.path.join(DATA, "preflight_full.txt")
SYM = "DOGEUSDT"


def hourly(T):
    """True — всё работает."""
    fails = []
    for attempt in range(2):
        fails = []
        for name, fn in (("баланс", T.account), ("позиции", T.positions)):
            if fn() is None:
                fails.append(f"{name}: {T.LAST_ERR['txt']}")
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        if c != 200:
            fails.append(f"режим позиций: {c} {str(j)[:100]}")
        px = T.price(SYM)
        rl = L.rules(SYM)
        if px and rl:
            q = L.fmt(6 / px, rl[1], up=True)
            c, j, _, _ = L.signed("POST", "/fapi/v1/order/test", {"symbol": SYM, "side": "BUY", "type": "MARKET", "quantity": q})
            if c != 200:
                fails.append(f"тестовый ордер: {c} {str(j)[:100]}")
        if not fails:
            return True
        L.OFFSET = common.clock_offset()
        time.sleep(2)
    T.tg("🚨 Торгующий бот: часовая проверка связи с Binance НЕ прошла (2 попытки):\n" + "\n".join(fails)
         + "\nСледующие сигналы могут не открыться. Напиши Claude.")
    return False


def full(T):
    mark = open(FULL_MARK).read().strip() if os.path.exists(FULL_MARK) else ""
    tries = int(mark.split(":")[1]) if mark.startswith(FULL_TAG + ":") else 0
    if mark == FULL_TAG or tries >= 3:                  # прошла, или 3 неудачи подряд — ждём исправления (новой метки)
        return
    if T.mode() != "live":
        return
    ok, bad = [], []

    def chk(name, cond, info=""):
        (ok if cond else bad).append(name + ("" if cond else f" — {str(info)[:120]}"))
        return cond

    try:
        ex = T.positions()
        if not chk("позиции", ex is not None, T.LAST_ERR["txt"]) or ex.get(SYM):
            raise RuntimeError("нет ответа или по DOGE уже есть позиция")
        rl = L.rules(SYM)
        tick, step = rl[0], rl[1]
        c, j, _, _ = L.signed("POST", "/fapi/v1/marginType", {"symbol": SYM, "marginType": "ISOLATED"})
        chk("изолированная маржа", c == 200 or (isinstance(j, dict) and j.get("code") == -4046), j)
        c, j, _, _ = L.signed("POST", "/fapi/v1/leverage", {"symbol": SYM, "leverage": T.LEV})
        chk("плечо x2", c == 200, j)
        for side in ("BUY", "SELL"):
            nm = "лонг" if side == "BUY" else "шорт"
            sgn = 1 if side == "BUY" else -1
            px = T.price(SYM)
            qty = L.fmt(6.0 / px, step, up=True)
            c, j, _, _ = T.market(SYM, side, qty)
            if not chk(f"{nm}: вход по рынку", c == 200, j):
                continue
            entry = float(j.get("avgPrice") or 0) or px
            q = j.get("executedQty") or qty
            sl, info = T.algo(SYM, side, "STOP_MARKET", trigger=entry * (1 - sgn * 0.3))
            chk(f"{nm}: стоп", sl, info)
            tp, info = T.algo(SYM, side, "TAKE_PROFIT_MARKET", trigger=entry * (1 + sgn * 0.3))
            chk(f"{nm}: тейк", tp, info)
            T.cancel_algo(tp)
            tr, info = T.algo(SYM, side, "TRAILING_STOP_MARKET", qty=q, activate=entry * (1 + sgn * 0.172), callback=12.9)
            chk(f"{nm}: подвижный стоп", tr, info)
            be, info = T.algo(SYM, side, "STOP_MARKET", trigger=entry * (1 - sgn * 0.2), qty=q)     # «перенос стопа»: новый, потом снять старый
            chk(f"{nm}: перенос стопа", be, info)
            T.cancel_algo(sl)
            T.cancel_algos(SYM)
            c, j, _, _ = T.market(SYM, T.opp(side), q, close_side=side)
            chk(f"{nm}: закрытие по рынку", c == 200, j)
            time.sleep(1)
            left = (T.positions() or {}).get(SYM)
            chk(f"{nm}: позиция закрыта", not left, left)
            if left:                                   # подстраховка
                T.market(SYM, "SELL" if left > 0 else "BUY", L.fmt(abs(left), step), close_side="BUY" if left > 0 else "SELL")
        # лимитная заявка дельта-лонга — далеко ниже цены, не исполнится
        px = T.price(SYM)
        lvl = float(L.fmt(px * 0.8, tick))
        o = {"sym": SYM, "level": lvl, "prev": px, "strat": "проверка"}
        T.place_limit(o, "проверка")
        if chk("лимитная заявка на уровне", o.get("oid"), "не встала"):
            j = T.order_state(SYM, o["oid"])
            chk("статус заявки", j and j.get("status") == "NEW", j)
            qd, _, _ = T.cancel_limit(o)
            j = T.order_state(SYM, o["oid"])
            chk("снятие заявки", j and j.get("status") == "CANCELED" and qd == 0, j)
        inc = T.income(SYM, (time.time() - 600) * 1000)
        chk("журнал доходов (income)", True)
        fee = inc["COMMISSION"] + inc["REALIZED_PNL"]
    except Exception as e:                              # noqa: BLE001
        bad.append(f"сбой проверки: {e}")
        fee = 0.0
    T.cancel_algos(SYM)
    msg = (f"🧰 Полная проверка торгующего бота на бирже (мини-сделки DOGE ~$6 в обе стороны, итог {fee:+.3f}$):\n"
           + ("✅ Всё работает: " + ", ".join(ok) if not bad else
              f"🚨 НЕ работает: {'; '.join(bad)}\nРаботает: {', '.join(ok)}\nНапиши Claude."))
    T.tg(msg)
    if not bad:
        open(FULL_MARK, "w").write(FULL_TAG)
    else:
        open(FULL_MARK, "w").write(f"{FULL_TAG}:{tries + 1}")
        log("полная проверка не прошла, повторю через час")
