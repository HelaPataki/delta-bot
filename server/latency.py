"""
Замер скорости работы с Binance через API-ключ (сервер в Токио). СДЕЛОК НЕ ДЕЛАЕТ.

Что меряем:
  1) подписанный запрос к аккаунту (баланс фьючерсов) — время туда-обратно;
  2) «тестовый» ордер (/order/test) — биржа проверяет ордер, но не исполняет;
  3) настоящий лимитный ордер, который не может исполниться: покупка далеко ниже рынка (до 20%), «только мейкер» (GTX),
     ~$6, и сразу отмена. Видно, через сколько мс биржа принимает ордер (по её отметке времени);
  4) то же самое в секунду выплаты фандинга (через 0,1 с после выплаты, на монете-кандидате) — не тормозит ли биржа.
Пишет в delta-data/latency.csv, итоги — в Telegram (при запуске и раз в сутки в 21:00 Киев).
"""

import csv
import datetime as dt
import hashlib
import hmac
import math
import os
import statistics
import time
import traceback
from urllib.parse import urlencode

from common import DATA, FAPI, KYIV, S, get, kyiv, log, clock_offset, restarted_cleanly, server_time, tg

KEY = os.environ.get("BINANCE_API_KEY", "")
SECRET = os.environ.get("BINANCE_API_SECRET", "").encode()
OUT = os.path.join(DATA, "latency.csv")
COLS = ["время (Киев)", "что", "монета", "мс туда-обратно", "мс до биржи (по её часам)", "ответ"]
MAX_NOTIONAL = 8.0           # жёсткий потолок ордера-замера, $
OFFSET = 0                   # отклонение наших часов от Binance, мс


def signed(method, path, params=None):
    p = {k: v for k, v in (params or {}).items() if k != "_retry"}
    p["timestamp"] = int(time.time() * 1000 + OFFSET)
    p["recvWindow"] = 5000
    q = urlencode(p)
    sig = hmac.new(SECRET, q.encode(), hashlib.sha256).hexdigest()
    t0 = time.time()
    r = S.request(method, f"{FAPI}{path}?{q}&signature={sig}", headers={"X-MBX-APIKEY": KEY}, timeout=10)
    t1 = time.time()
    try:
        j = r.json()
    except ValueError:
        j = {"raw": r.text[:200]}
    if isinstance(j, dict) and j.get("code") == -1021 and OFFSET and not (params or {}).get("_retry"):
        globals()["OFFSET"] = 0                           # поправка часов оказалась неверной — сразу повтор без неё
        log("часы: Binance отверг отметку времени, повтор без поправки")
        return signed(method, path, dict(params or {}, _retry=1))
    return r.status_code, j, t0, t1


def write(rows):
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        w.writerows(rows)


_rules = {}


def rules(sym):
    if not _rules:
        for s in (get("/fapi/v1/exchangeInfo") or {}).get("symbols", []):
            f = {x["filterType"]: x for x in s.get("filters", [])}
            _rules[s["symbol"]] = (float(f["PRICE_FILTER"]["tickSize"]), float(f["LOT_SIZE"]["stepSize"]),
                                   float(f.get("MIN_NOTIONAL", {}).get("notional", 5)),
                                   float(f.get("PERCENT_PRICE", {}).get("multiplierDown", 0.5)))
    return _rules.get(sym)


def fmt(x, step, up=False):
    d = max(0, -int(math.floor(math.log10(step)))) if step < 1 else 0
    n = math.ceil(x / step - 1e-9) if up else math.floor(x / step + 1e-9)
    return f"{n * step:.{d}f}"


_dual = None


def far_order(sym, label):
    """Лимит-покупка далеко ниже рынка (GTX), сразу отмена. → строка журнала."""
    global _dual
    rl = rules(sym)
    pi = get("/fapi/v1/premiumIndex", {"symbol": sym})
    if not rl or not pi:
        return None
    tick, step, min_not, down = rl
    price = float(pi["markPrice"]) * min(0.8, down + 0.03)     # как можно дальше от рынка, но в пределах правил биржи
    price = float(fmt(price, tick))
    qty = float(fmt(max(min_not * 1.25, 6.3) / price, step, up=True))   # с запасом и округлением вверх
    if qty * price > MAX_NOTIONAL or min_not * 1.1 > MAX_NOTIONAL:
        return {"время (Киев)": kyiv(int(time.time() * 1000), "%d.%m %H:%M:%S"), "что": label, "монета": sym,
                "мс туда-обратно": "", "мс до биржи (по её часам)": "", "ответ": f"пропуск: мин. ордер ${min_not:.0f}"}
    if _dual is None:
        c, j, _, _ = signed("GET", "/fapi/v1/positionSide/dual")
        _dual = bool(j.get("dualSidePosition")) if c == 200 else False
    p = {"symbol": sym, "side": "BUY", "type": "LIMIT", "timeInForce": "GTX",
         "price": fmt(price, tick), "quantity": fmt(qty, step, up=True), "newOrderRespType": "ACK"}
    if _dual:
        p["positionSide"] = "LONG"
    c, j, t0, t1 = signed("POST", "/fapi/v1/order", p)
    if c == 200 and "orderId" in j:
        cc, cj, _, _ = signed("DELETE", "/fapi/v1/order", {"symbol": sym, "orderId": j["orderId"]})
        filled = float(cj.get("executedQty", 0) or 0) if cc == 200 else 0.0
        if filled > 0:                                           # почти невозможно, но если исполнился — сразу закрыть
            cp = {"symbol": sym, "side": "SELL", "type": "MARKET", "quantity": fmt(filled, step)}
            if _dual:
                cp["positionSide"] = "LONG"
            else:
                cp["reduceOnly"] = "true"
            signed("POST", "/fapi/v1/order", cp)
            tg(f"⚠️ Замер скорости: лимит-ордер {sym} неожиданно исполнился ({filled}), позиция закрыта по рынку.")
        ex = j.get("updateTime")
        one_way = round(ex - (t0 * 1000 + OFFSET)) if ex else ""
        ans = "принят и отменён"
    else:
        one_way, ans = "", f"{c} {str(j)[:120]}"
    return {"время (Киев)": kyiv(int(t0 * 1000), "%d.%m %H:%M:%S"), "что": label, "монета": sym,
            "мс туда-обратно": round((t1 - t0) * 1000), "мс до биржи (по её часам)": one_way, "ответ": ans}


def cycle(label="обычный замер"):
    rows = []
    for _ in range(5):
        c, j, t0, t1 = signed("GET", "/fapi/v2/balance")
        rows.append({"время (Киев)": kyiv(int(t0 * 1000), "%d.%m %H:%M:%S"), "что": "аккаунт (баланс)", "монета": "",
                     "мс туда-обратно": round((t1 - t0) * 1000), "мс до биржи (по её часам)": "",
                     "ответ": "ок" if c == 200 else f"{c} {str(j)[:120]}"})
        time.sleep(0.3)
    rl = rules("DOGEUSDT")
    pi = get("/fapi/v1/premiumIndex", {"symbol": "DOGEUSDT"}) or {}
    tq = fmt(20 / float(pi.get("markPrice", 0.1)), rl[1] if rl else 1, up=True)   # ~$20, проверка без исполнения
    for _ in range(5):
        c, j, t0, t1 = signed("POST", "/fapi/v1/order/test", {"symbol": "DOGEUSDT", "side": "BUY", "type": "MARKET",
                                                              "quantity": tq})
        rows.append({"время (Киев)": kyiv(int(t0 * 1000), "%d.%m %H:%M:%S"), "что": "тестовый ордер", "монета": "DOGEUSDT",
                     "мс туда-обратно": round((t1 - t0) * 1000), "мс до биржи (по её часам)": "",
                     "ответ": "ок" if c == 200 else f"{c} {str(j)[:120]}"})
        time.sleep(0.3)
    for _ in range(3):
        r = far_order("DOGEUSDT", "лимит-ордер (не исполнится)")
        if r:
            rows.append(r)
        time.sleep(0.5)
    write(rows)
    return rows


def summary(rows, title):
    def med(kind, col):
        v = [r[col] for r in rows if r["что"].startswith(kind) and isinstance(r[col], (int, float))]
        return f"{statistics.median(v):.0f}" if v else "—"
    errs = [r for r in rows if r["ответ"] not in ("ок", "принят и отменён")]
    txt = [title,
           f"Запрос к аккаунту: {med('аккаунт', 'мс туда-обратно')} мс туда-обратно",
           f"Тестовый ордер: {med('тестовый', 'мс туда-обратно')} мс",
           f"Лимит-ордер: {med('лимит', 'мс туда-обратно')} мс туда-обратно, до биржи ≈ {med('лимит', 'мс до биржи (по её часам)')} мс",
           f"Отклонение часов от Binance: {OFFSET} мс"]
    fr = [r for r in rows if r["что"].startswith("в секунду выплаты")]
    if fr:
        txt.append(f"В секунду выплат (+0,1 с): до биржи ≈ {med('в секунду выплаты', 'мс до биржи (по её часам)')} мс, "
                   f"туда-обратно {med('в секунду выплаты', 'мс туда-обратно')} мс ({len(fr)} замеров)")
    if errs:
        txt.append("⚠️ Ошибки: " + "; ".join(sorted({r['ответ'][:80] for r in errs}))[:400])
    txt.append("Сделок не было — только замер.")
    tg("\n".join(txt))


def candidate_for(T):
    """Монета для замера в секунду выплаты: самая сильная по фандингу среди тех, что платят в T."""
    best = None
    for x in get("/fapi/v1/premiumIndex") or []:
        try:
            if int(x["nextFundingTime"]) == T and x["symbol"].endswith("USDT"):
                r = abs(float(x["lastFundingRate"]))
                if best is None or r > best[0]:
                    best = (r, x["symbol"])
        except (KeyError, ValueError):
            pass
    return best[1] if best else "DOGEUSDT"


def main():
    global OFFSET
    if not KEY or not SECRET:
        log("нет ключа Binance — замер скорости не запускаю")
        while True:
            time.sleep(3600)
    st, off, rtt = server_time()
    OFFSET = clock_offset()
    day_rows = cycle("при запуске")
    if not restarted_cleanly("latency"):                       # после обновления кода — без сообщения
        summary(day_rows, f"⏱ Замер скорости Binance (сервер Токио), {kyiv(int(time.time() * 1000))}")
    day_file = os.path.join(DATA, "latency_summary_day.txt")      # дата последнего вечернего итога (переживает перезапуск)
    try:
        last_day = dt.date.fromisoformat(open(day_file).read().strip())
    except (OSError, ValueError):
        last_day = None
    while True:
        try:
            now = time.time()
            T = (int(now // 3600) + 1) * 3600                 # ближайший час — время выплаты
            if T - now > 120:
                time.sleep(min(60, T - now - 115))
                continue
            sym = candidate_for(T * 1000)
            rules(sym)
            OFFSET = clock_offset()
            target = T + 0.1 - OFFSET / 1000                  # 0,1 с после выплаты по часам Binance
            while time.time() < target - 0.5:
                time.sleep(0.2)
            while time.time() < target:
                pass
            r = far_order(sym, "в секунду выплаты (+0,1 с)")
            if r:
                write([r])
                day_rows.append(r)
            time.sleep(5)
            k = dt.datetime.now(KYIV)
            if k.hour >= 21 and last_day != k.date():
                last_day = k.date()
                with open(day_file, "w") as f:
                    f.write(k.date().isoformat())
                day_rows += cycle("вечерний замер")
                summary(day_rows, f"⏱ Скорость Binance за сутки ({k:%d.%m})")
                day_rows = []
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            time.sleep(60)


if __name__ == "__main__":
    main()
