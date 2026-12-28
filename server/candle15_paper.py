"""БУМАГА (без денег и без Telegram): шорт сразу после огромной 15-минутки, с которой ушла толпа, с 27.12.2026 (Анастасия).
Закрылась зелёная 15м-свеча: объём ≥ ×30 медианы 7 дней, ≥ $200k, тело ≥ +4%, и за неё L/S всех счетов упал на ≥ 20% (точка за 5 мин до закрытия против точки на открытии)
→ шорт в ту же секунду по лучшей цене покупателя, стоп 15%, 1 день (рядом — 3 дня). У монеты не чаще раза в сутки.
Кандидатов ищем двумя снимками всех цен (вес 2), историю берём только у них — на торгующие боты не влияет.
Файл candle15_paper.csv: «свеча» (подошла по объёму, толпа не ушла), «вход», «итог» (через 3 дня, с фандингом и −0,1%; отдельно от цены открытия следующей свечи — как в истории).
История (candle15.py): +2,2% / +1,9% за день, в плюсе 57–70%, стопов ~20%. Сверка — tools/candle15_replay.py."""
import csv
import json
import os
import statistics
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import DATA, get, kyiv, log  # noqa: E402
from tradfi import TRADFI  # noqa: E402

LOG, STATE = os.path.join(DATA, "candle15_paper.csv"), os.path.join(DATA, "candle15_state.json")
Q, D = 900, 86400
MULT, MIN_USD, BODY, DROP, STOP = 30, 2e5, 4.0, -20.0, 15.0
HEAD = ["свеча (Киев)", "событие", "монета", "объём ×", "объём $", "тело %", "L/S до", "L/S после", "изменение L/S %", "OI %", "вход", "открытие след. свечи", "вход через с",
        "итог 1 день %", "итог 3 дня %", "итог 1 день от открытия %", "стоп", "фандинг 1 день %", "макс против 1 день %"]


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def candle(s, t0):
    """(кратность, оборот $, тело %) свечи, открывшейся в t0; None — нет данных или монете меньше 14 дней."""
    j = get("/fapi/v1/klines", {"symbol": s, "interval": "15m", "startTime": (t0 - 1344 * Q) * 1000, "endTime": (t0 + Q) * 1000 - 1, "limit": 1400}, tries=2)
    if not j or int(j[-1][0]) != t0 * 1000 or len(j) < 1340:
        return None
    med = statistics.median(float(x[7]) for x in j[-673:-1])
    x = j[-1]
    return (float(x[7]) / med if med > 0 else 0), float(x[7]), (float(x[4]) / float(x[1]) - 1) * 100


def change(path, field, s, t0):
    """(точка на открытии свечи, точка за 5 мин до закрытия)."""
    j = get(path, {"symbol": s, "period": "5m", "startTime": (t0 - 900) * 1000, "endTime": (t0 + 600) * 1000, "limit": 10}, tries=2) or []
    v = {int(x["timestamp"]) // 1000: float(x[field]) for x in j}
    a, b = [k for k in v if k <= t0], [k for k in v if t0 < k <= t0 + 600]
    return (v[max(a)], v[max(b)]) if a and b else (None, None)


def judge(s, t0):
    """Строка для файла, если свеча подходит по объёму и телу; r["событие"] = «вход» или «свеча»."""
    c = candle(s, t0)
    if c is None or c[0] < MULT or c[1] < MIN_USD or abs(c[2]) < BODY:
        return None
    r = {"свеча (Киев)": kyiv(t0 * 1000), "монета": s, "объём ×": round(c[0]), "объём $": round(c[1]), "тело %": round(c[2], 1), "событие": "свеча"}
    if c[2] < 0:
        return r
    a, b = change("/futures/data/globalLongShortAccountRatio", "longShortRatio", s, t0)
    if a:
        ch = (b / a - 1) * 100
        r.update({"L/S до": a, "L/S после": b, "изменение L/S %": round(ch, 1)})
        if ch <= DROP:
            r["событие"] = "вход"
    return r


def result(p):
    """Итог по 15м-свечам и фандингу. None — биржа не ответила."""
    t = p["t"]
    j = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "15m", "startTime": t * 1000, "endTime": (t + 3 * D) * 1000 - 1, "limit": 300})
    f = get("/fapi/v1/fundingRate", {"symbol": p["s"], "startTime": t * 1000 + 60000, "endTime": (t + 3 * D) * 1000 + 60000, "limit": 1000})
    if j is None or f is None:
        return None
    if not j:
        return {}
    o, fr = {}, [(x["fundingTime"] / 1000, float(x["fundingRate"]) * 100) for x in f]
    for nm, e, d in (("1", p["e"], 1), ("3", p["e"], 3), ("1о", p["o"], 1)):
        z = [x for x in j if x[0] / 1000 < t + d * D]
        px, t1, st = float(z[-1][4]), t + d * D, ""
        for x in z:
            if float(x[2]) >= e * (1 + STOP / 100):
                px, t1, st = max(e * (1 + STOP / 100), float(x[1])), x[0] / 1000 + Q, "стоп"
                break
        fu = sum(v for k, v in fr if k <= t1 - 60)
        o[nm] = (round((1 - px / e) * 100 + fu - .1, 2), st, round(fu, 2))
    o["макс"] = round((max(float(x[2]) for x in j if x[0] / 1000 < t + D) / p["e"] - 1) * 100, 1)
    return o


def close_done(st, now):
    for p in list(st["op"]):
        if now < p["t"] + 3 * D + 60:
            continue
        r = result(p)
        if r is None and now < p["t"] + 6 * D:
            continue
        if r:
            write(**{"свеча (Киев)": kyiv((p["t"] - Q) * 1000), "событие": "итог", "монета": p["s"], "вход": p["e"], "открытие след. свечи": p["o"], "итог 1 день %": r["1"][0], "итог 3 дня %": r["3"][0],
                     "итог 1 день от открытия %": r["1о"][0], "стоп": r["1"][1] or (r["3"][1] and "стоп после 1-го дня"), "фандинг 1 день %": r["1"][2], "макс против 1 день %": r["макс"]})
        st["op"].remove(p)


def prices():
    j = get("/fapi/v2/ticker/price", tries=2)
    return {x["symbol"]: float(x["price"]) for x in j} if j else {}


def universe():
    j = get("/fapi/v1/exchangeInfo")
    return {s["symbol"] for s in j["symbols"] if s.get("status") == "TRADING" and s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT"
            and s.get("underlyingType") == "COIN" and s["symbol"] not in TRADFI} if j else set()


def main():
    try:
        st = json.load(open(STATE))
    except (OSError, ValueError):
        st = {"op": [], "last": {}}
    u, u_at, p0, b0 = universe(), time.time(), {}, 0
    log("бумага 15м: монет", len(u), "открытых", len(st["op"]))
    while True:
        b = (int(time.time()) // Q + 1) * Q                       # ближайшая граница 15 минут
        time.sleep(max(0, b + .7 - time.time()))
        try:
            p1 = prices()
            if b0 == b - Q and p0 and p1:                         # снимки ровно у открытия и закрытия свечи
                c = sorted((s for s in u if s in p0 and s in p1 and abs(p1[s] / p0[s] - 1) >= .03 and b - Q - st["last"].get(s, 0) >= D), key=lambda s: -abs(p1[s] / p0[s] - 1))
                for s in c[:25]:                                  # общий обвал/взлёт рынка — не больше 25 запросов истории
                    r = judge(s, b - Q)
                    if not r:
                        continue
                    st["last"][s] = b - Q
                    if r["событие"] == "вход":
                        k, late = get("/fapi/v1/ticker/bookTicker", {"symbol": s}, tries=2), round(time.time() - b, 1)
                        x = None
                        for _ in range(5):                        # новой свечи нет, пока нет первой сделки (28.12 VTHO)
                            x = get("/fapi/v1/klines", {"symbol": s, "interval": "15m", "startTime": b * 1000, "limit": 1}, tries=2)
                            if x or not k:
                                break
                            time.sleep(1)
                        if k and float(k["bidPrice"]) > 0:
                            r.update({"вход": float(k["bidPrice"]), "открытие след. свечи": float(x[0][1]) if x else float(k["bidPrice"]), "вход через с": late})
                            st["op"].append({"s": s, "t": b, "e": r["вход"], "o": r["открытие след. свечи"]})
                            oi = change("/futures/data/openInterestHist", "sumOpenInterest", s, b - Q)
                            r["OI %"] = round((oi[1] / oi[0] - 1) * 100, 1) if oi[0] else ""
                        else:
                            r["событие"] = "вход пропущен: нет цены"
                    write(**r)
                    log("бумага 15м:", r["событие"], s, r.get("изменение L/S %"))
            p0, b0 = p1, b
            close_done(st, time.time())
            st["last"] = {s: t for s, t in st["last"].items() if b - t < 2 * D}
            json.dump(st, open(STATE + ".tmp", "w"))
            os.replace(STATE + ".tmp", STATE)
            if time.time() - u_at > 6 * 3600:
                u, u_at = universe() or u, time.time()
        except Exception:  # noqa: BLE001
            log("бумага 15м: ошибка", traceback.format_exc()[-600:])


if __name__ == "__main__":
    main()
