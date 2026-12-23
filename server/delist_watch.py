"""Делистинг-шорт (19.12.2026, решение Анастасии): Binance объявил делистинг фьючерса или спота монеты →
шорт её USDT-фьючерса через 1 час после объявления, если за этот час цена упала хотя бы на 3%.
Стоп 25%, без тейка, выход за 1 час до делиста (не дольше 14 дней). Половина обычного залога, не больше 2 таких
сделок одновременно (правила в trader.py: SIZE_K, MAX_SAME). Общие 4 слота.

Исследование: results/delist_short (delist_short.py, delist_profile.py, delist_oi.py). 2024–26, 135 сделок:
в среднем +7,3% (с фильтром первого часа +10,6%), контроль (те же монеты за 30 дней до) ≈ −1…−2%.
Риск: сквиз (ALPACA 2025 ×30) — поэтому стоп обязателен и размер половинный.
Как ловим: раз в минуту раздел Delisting (161) ленты объявлений Binance. Опоздали больше чем на 2 ч — пропуск.
"""
import calendar
import json
import os
import re
import sys
import time
import traceback

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import trade_queue as TQ  # noqa: E402
from tradfi import TRADFI  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402

STATE = os.path.join(DATA, "delist_state.json")
CMS = "https://www.binance.com/bapi/composite/v1/public/cms/article"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
H, D = 3600, 86400
STOP, DROP1, LATE_H, MAX_D = 25.0, -3.0, 2, 14
DT = re.compile(r"(20\d\d-\d\d-\d\d)\s+(\d\d:\d\d)\s*\(UTC\)")
TITLE = re.compile(r"^Binance (Futures )?Will Delist")


def cms(path, **p):
    try:
        r = requests.get(f"{CMS}/{path}", params=p, headers=HDR, timeout=20)
        if r.status_code == 200:
            return r.json().get("data")
        log("cms", path, r.status_code)
    except Exception as e:  # noqa: BLE001
        log("cms", path, e)
    return None


def body_text(code):
    d = cms("detail/query", articleCode=code) or {}
    b = d.get("body") or ""
    out = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("text"), str):
                out.append(x["text"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    try:
        walk(json.loads(b))
    except (ValueError, TypeError):
        out.append(re.sub(r"<[^>]+>", " ", b))
    return " ".join(out)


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


_ex = {"t": 0, "on": set(), "trad": set()}


def perps():
    if time.time() - _ex["t"] > 900:
        j = get("/fapi/v1/exchangeInfo")
        if j:
            _ex["on"] = {s["symbol"] for s in j["symbols"] if s.get("status") == "TRADING" and s["symbol"].endswith("USDT")}
            _ex["trad"] = {s["symbol"] for s in j["symbols"] if "TRAD" in str(s.get("contractType", "")).upper()
                           or str(s.get("underlyingType", "COIN")).upper() in ("EQUITY", "STOCK", "COMMODITY", "FOREX", "ETF")}
            _ex["t"] = time.time()
    return _ex["on"]


def is_stock(sym):
    """23.12 (FLEX): акции/фонды/сырьё пропускаем — стратегия проверена только на крипте. Метка биржи, список tradfi.py
    или объём в выходные в 4+ раза ниже будней (у крипты — в 1–2,5)."""
    perps()
    if sym in _ex["trad"] or sym in TRADFI:
        return True
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1d", "limit": 30}) or []
    v = [(time.gmtime(k[0] // 1000).tm_wday >= 5, float(k[7])) for k in j[:-1]]
    wd, we = [q for w, q in v if not w], [q for w, q in v if w]
    return len(wd) >= 8 and len(we) >= 3 and sum(wd) / len(wd) >= 4 * max(1e-9, sum(we) / len(we))


def parse(title, body):
    on = perps()
    if title.startswith("Binance Futures"):
        syms = sorted({s for s in re.findall(r"\b(?:1000)?[A-Z0-9]{2,15}USDT\b", body + " " + title) if s in on})
    else:
        head = re.sub(r"^Binance Will Delist\s+|\s+on\s+20\d\d-.*$", "", title)
        coins = [c.strip() for c in re.split(r",|\band\b", head) if c.strip()]
        syms = [next((x for x in (c + "USDT", "1000" + c + "USDT") if x in on), None) for c in coins]
        syms = [s for s in syms if s]
    m = None
    for kw in ("settle", "delist", "close", "cease"):
        i = body.lower().find(kw)
        if i >= 0:
            m = DT.search(body, i)
            if m:
                break
    m = m or DT.search(body)
    tdel = calendar.timegm(time.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M")) if m else None
    return syms, tdel


def close_before(sym, t):
    """Цена закрытия последней часовой свечи, закрывшейся не позже t − 1 ч (как в исследовании)."""
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1h", "endTime": (t - H) * 1000, "limit": 2})
    return float(j[-1][4]) if j else None


def step(st):
    d = cms("list/query", type=1, pageNo=1, pageSize=20, catalogId=161)
    arts = ((d or {}).get("catalogs") or [{}])[0].get("articles") or []
    if not arts:
        return
    if st["known"] is None:                      # первый запуск: всё, что уже есть, — не новое
        st["known"] = [a["id"] for a in arts]
        tg("🧹 Делистинг-шорт включён: слежу за объявлениями Binance о делистинге. Правило: шорт фьючерса через 1 ч "
           f"после объявления, если за час цена упала ≥ 3%; стоп {STOP:g}%, без тейка, выход за 1 ч до делиста; "
           "половина обычного залога, не больше 2 таких сделок сразу.")
        return
    known = set(st["known"])
    now = time.time()
    for a in sorted(arts, key=lambda x: x["releaseDate"]):
        if a["id"] in known:
            continue
        st["known"].append(a["id"])
        if not TITLE.match(a.get("title", "")):
            continue
        T = int(a["releaseDate"] // 1000)
        syms, tdel = parse(a["title"], body_text(a["code"]))
        if not syms:
            tg(f"🧹 Binance: «{a['title']}» — фьючерсов по этим монетам нет, мимо")
            continue
        stocks = [s for s in syms if is_stock(s)]
        if stocks:
            tg(f"🧹⚪️ Binance объявил делистинг: {', '.join(stocks)} — это акции/фонды, не крипта. Стратегия на них не проверена — пропуск")
            syms = [s for s in syms if s not in stocks]
            if not syms:
                continue
        tdel = min(tdel or T + MAX_D * D, T + MAX_D * D)
        te = (T + 2 * H - 1) // H * H
        for s in syms:
            st["pending"][f"{s}:{T}"] = {"sym": s, "T": T, "te": te, "tdel": tdel, "p0": close_before(s, T),
                                         "title": a["title"]}
        tg(f"🧹👀 Binance объявил делистинг: {', '.join(syms)} (делист {kyiv(tdel * 1000)}).\n"
           f"Шорт в {kyiv(te * 1000, '%H:%M')}, если к тому времени цена упадёт ≥ 3% от цены до объявления. "
           f"Стоп {STOP:g}%, выход за 1 ч до делиста, половина залога.")
    for key, p in list(st["pending"].items()):
        if now < p["te"]:
            continue
        del st["pending"][key]
        sym, head = p["sym"], f"🧹 {p['sym']}"
        if now > p["te"] + LATE_H * H:
            tg(f"{head}: опоздал больше чем на {LATE_H} ч — пропуск")
            continue
        if is_stock(sym):                          # объявление пришло до установки этой проверки
            tg(f"{head}: это акция/фонд, не крипта — пропуск")
            continue
        if p["tdel"] - H - now < 2 * H:
            tg(f"{head}: до делиста меньше 3 ч — не вхожу")
            continue
        j = get("/fapi/v1/ticker/price", {"symbol": sym})
        px = float(j["price"]) if j else None
        if not px or not p["p0"]:
            tg(f"{head}: нет цены — пропуск")
            continue
        drop = (px / p["p0"] - 1) * 100
        if drop > DROP1:
            tg(f"{head}: за час после объявления цена {drop:+.1f}% (нужно ≤ −3%) — монета держится, риск сквиза — "
               f"не вхожу")
            continue
        TQ.emit("делистинг", sym, "SELL", sl_pct=STOP, tp_pct=None, close_at=int(p["tdel"] - H), candle=p["T"],
                note=p["title"][:80])
        tg(f"🔴 ШОРТ делистинг · {sym}\n🧹 {p['title']}\nЗа час после объявления {drop:+.1f}%.\n"
           f"Стоп +{STOP:g}% · без тейка · закрыть за 1 ч до делиста ({kyiv(int((p['tdel'] - H) * 1000))})\n"
           f"Половина обычного залога. 🤖 Торгующий бот входит сам.")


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
