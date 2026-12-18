"""Замена Coinalyze данными Binance напрямую (18.12.2026: весь api.coinalyze.net отвечает 404).
# самопроверка: delta-data/bn_selftest.txt после каждого обновления

cz(path, **params) отдаёт ответ в формате Coinalyze для тех эндпоинтов, что используют боты:
  /future-markets                      ← /fapi/v1/exchangeInfo (USDT-перпетуалы, символ «XUSDT_PERP.A»)
  /ohlcv-history                       ← /fapi/v1/klines: t — начало свечи (с), o h l c, v — объём в монетах, bv — покупки по рынку
  /open-interest-history (в монетах)   ← /futures/data/openInterestHist: бар t (начало периода) = OI на его конец, как у Coinalyze
  /long-short-ratio-history            ← /futures/data/globalLongShortAccountRatio: бар t = L/S на момент t (как у Coinalyze — на начало часа)
  /predicted-funding-rate-history      ← /fapi/v1/fundingRate + /fapi/v1/premiumIndex: бар, закрывающийся в момент выплаты,
                                          c = ставка этой выплаты в %; последний бар — текущий прогноз (lastFundingRate)
  /funding-rate                        ← /fapi/v1/premiumIndex (текущий прогноз, %)
Данные Binance «futures/data» доступны только за последние 30 дней — ботам больше и не нужно.
"""
import threading
import time

import requests

FAPI = "https://fapi.binance.com"
_tl = threading.local()
_lock = threading.Lock()
_ban_until = [0.0]
SUFFIX = "_PERP.A"
IV = {"1min": "1m", "5min": "5m", "15min": "15m", "30min": "30m", "1hour": "1h", "2hour": "2h", "4hour": "4h",
      "6hour": "6h", "12hour": "12h", "daily": "1d"}
IV_S = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600, "12h": 43200,
        "1d": 86400}


def _sess():
    s = getattr(_tl, "s", None)
    if s is None:
        s = _tl.s = requests.Session()
    return s


def get(path, params=None, tries=6):
    for k in range(tries):
        wait = _ban_until[0] - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            r = _sess().get(FAPI + path, params=params, timeout=20)
        except requests.RequestException:
            time.sleep(2 + 3 * k)
            continue
        if r.status_code in (418, 429):
            try:
                ra = float(r.headers.get("Retry-After", "30"))
            except ValueError:
                ra = 30
            with _lock:
                _ban_until[0] = max(_ban_until[0], time.time() + ra + 1)
            continue
        if r.status_code >= 500:
            time.sleep(2 + 3 * k)
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Binance {path} -> {r.status_code}: {r.text[:150]}")
        return r.json()
    raise RuntimeError(f"Binance {path}: не удалось получить данные")


def bsym(czsym):
    return czsym[:-len(SUFFIX)] if czsym.endswith(SUFFIX) else czsym.split("_")[0]


def future_markets():
    info = get("/fapi/v1/exchangeInfo")
    return [{"symbol": s["symbol"] + SUFFIX, "symbol_on_exchange": s["symbol"], "is_perpetual": True,
             "quote_asset": "USDT", "base_asset": s.get("baseAsset")}
            for s in info["symbols"] if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT"
            and s.get("status") == "TRADING"]


def klines(sym, iv, frm, to):
    step = IV_S[iv]
    out, start = [], int(frm // step * step) * 1000
    end = int(to) * 1000
    while start <= end:
        need = (end - start) // (step * 1000) + 1
        lim = 99 if need < 99 else (499 if need < 499 else 1500)
        k = get("/fapi/v1/klines", {"symbol": sym, "interval": iv, "startTime": start, "endTime": end, "limit": lim})
        if not k:
            break
        for x in k:
            out.append({"t": int(x[0]) // 1000, "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4]),
                        "v": float(x[5]), "bv": float(x[9]), "tx": int(x[8])})
        if len(k) < lim:
            break
        start = int(k[-1][0]) + step * 1000
    return out


def _data(path, sym, period, frm, to, key):
    step = IV_S[period]
    out, start, end = [], max(int(frm), int(time.time()) - 30 * 86400 + 600) * 1000, int(to) * 1000
    while start <= end:
        d = get(path, {"symbol": sym, "period": period, "startTime": start, "endTime": end, "limit": 500})
        if not d:
            break
        out += [(int(x["timestamp"]) // 1000, float(x[key])) for x in d]
        if len(d) < 500:
            break
        start = int(d[-1]["timestamp"]) + step * 1000
    return out


def open_interest(sym, iv, frm, to):
    step = IV_S[iv]
    return [{"t": t - step, "o": v, "h": v, "l": v, "c": v} for t, v in
            _data("/futures/data/openInterestHist", sym, iv, frm, to + step, "sumOpenInterest") if t - step <= to]


def long_short(sym, iv, frm, to):
    return [{"t": t, "r": v} for t, v in _data("/futures/data/globalLongShortAccountRatio", sym, iv, frm, to,
                                               "longShortRatio")]


_pi = {"t": 0, "d": {}}


def premium_all():
    with _lock:
        if time.time() - _pi["t"] > 20:
            _pi["d"] = {x["symbol"]: x for x in get("/fapi/v1/premiumIndex")}
            _pi["t"] = time.time()
        return _pi["d"]


def predicted_funding(sym, frm, to):
    f = get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": int(frm) * 1000, "endTime": int(to) * 1000 + 3600_000,
                                    "limit": 1000})
    bars = {}
    for x in f:
        pay = round(int(x["fundingTime"]) / 3600_000) * 3600
        if frm <= pay - 3600 <= to:
            bars[pay - 3600] = float(x["fundingRate"]) * 100
    now = time.time()
    if to >= now - 3600:
        p = premium_all().get(sym, {})
        cur = int(now // 3600 * 3600)
        if cur not in bars and p.get("lastFundingRate") not in (None, ""):
            bars[cur] = float(p["lastFundingRate"]) * 100
    return [{"t": t, "o": c, "h": c, "l": c, "c": c} for t, c in sorted(bars.items())]


def cz(path, **params):
    """Ответ в формате Coinalyze."""
    if path == "/future-markets":
        return future_markets()
    if path == "/funding-rate":
        idx = premium_all()
        out = []
        for c in params["symbols"].split(","):
            x = idx.get(bsym(c))
            if x and x.get("lastFundingRate") not in (None, ""):
                out.append({"symbol": c, "value": float(x["lastFundingRate"]) * 100})
        return out
    ep = path.strip("/")
    frm, to, iv = float(params["from"]), float(params["to"]), IV.get(params.get("interval", ""), "1h")
    out = []
    for c in params["symbols"].split(","):
        s = bsym(c)
        try:
            if ep == "ohlcv-history":
                h = klines(s, iv, frm, to)
            elif ep == "open-interest-history":
                h = open_interest(s, iv, frm, to)
            elif ep == "long-short-ratio-history":
                h = long_short(s, iv, frm, to)
            elif ep == "predicted-funding-rate-history":
                h = predicted_funding(s, frm, to)
            else:
                raise RuntimeError(f"bn_data: {path} не поддерживается")
        except RuntimeError as e:
            if "не поддерживается" in str(e):
                raise
            continue                                 # нет монеты / нет данных — как у Coinalyze: просто пусто
        out.append({"symbol": c, "history": h})
    return out


def selftest():
    """Проверка на сервере после обновления: что отдаёт каждый эндпоинт (пишется в delta-data/bn_selftest.txt)."""
    now = int(time.time())
    lines = []
    try:
        m = cz("/future-markets")
        lines.append(f"монет: {len(m)}")
        for ep, iv, back, ex in (("ohlcv-history", "4hour", 20 * 14400, {}), ("ohlcv-history", "1min", 600, {}),
                                 ("open-interest-history", "5min", 30 * 3600, {}), ("open-interest-history", "1hour", 3 * 86400, {}),
                                 ("long-short-ratio-history", "1hour", 30 * 3600, {}),
                                 ("predicted-funding-rate-history", "1hour", 30 * 3600, {})):
            t0 = time.time()
            d = cz("/" + ep, symbols="ETHUSDT_PERP.A,DOGEUSDT_PERP.A", interval=iv, **{"from": now - back, "to": now}, **ex)
            h = d[0]["history"] if d else []
            lines.append(f"{ep} {iv}: баров {len(h)}, первый {h[0] if h else None}, последний {h[-1] if h else None}, "
                         f"{time.time() - t0:.1f} с")
        lines.append(f"funding-rate: {cz('/funding-rate', symbols='ETHUSDT_PERP.A')}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"ОШИБКА: {e!r}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(selftest())
