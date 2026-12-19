"""Бумажное наблюдение (15.12.2026, Анастасия): шорт после спот-листинга монеты, у которой уже есть фьючерс.

Правило из исследования spot_listing3: объявление Binance «Will List …» / HODLer Airdrops / «Will Add … on Earn»
по монете, чей USDT-фьючерс торгуется ≥ 1 суток → ШОРТ через 48 ч после объявления, стоп 40%, выход через 7 дней.
ДЕНЬГИ НЕ ТРОГАЕТ: только считает «виртуальную» сделку и пишет в Телеграм + spotlist_paper.csv.
Через 1–2 месяца решаем по живым данным, включать ли в бой и каким размером.
"""
import csv
import json
import os
import re
import time
import traceback

import requests

from common import DATA, get, kyiv, log, tg

STATE = os.path.join(DATA, "spotlist_state.json")
JOURNAL = os.path.join(DATA, "spotlist_paper.csv")
CMS = "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
H, D = 3600_000, 86_400_000
LAG_H, STOP, HOLD_D, FEE = 48, 40.0, 7, 0.1
KIND = (("HODLer", re.compile(r"HODLer", re.I)), ("Will List", re.compile(r"^Binance Will List")),
        ("Will Add (Earn)", re.compile(r"^Binance Will Add .* on Earn")))


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"seen": [], "trades": [], "started": int(time.time() * 1000)}


def save(st):
    st["seen"] = st["seen"][-500:]
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"))
    os.replace(tmp, STATE)


def articles():
    try:
        r = requests.get(CMS, params={"type": 1, "pageNo": 1, "pageSize": 20, "catalogId": 48},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        return r.json()["data"]["catalogs"][0]["articles"] if r.status_code == 200 else []
    except Exception as e:  # noqa: BLE001
        log("cms", e)
        return []


_ex = {"t": 0, "on": {}}


def onboard():
    if time.time() - _ex["t"] > 3600:
        j = get("/fapi/v1/exchangeInfo")
        if j:
            _ex["on"] = {s["symbol"]: s.get("onboardDate", 0) for s in j["symbols"]
                         if s.get("status") == "TRADING" and s["symbol"].endswith("USDT")}
            _ex["t"] = time.time()
    return _ex["on"]


def kline_open(sym, t):
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1h", "startTime": t, "limit": 1})
    return float(j[0][1]) if j and int(j[0][0]) == t else None


def scan(st):
    now = int(time.time() * 1000)
    for a in articles():
        if a["id"] in st["seen"]:
            continue
        st["seen"].append(a["id"])
        t = int(a["releaseDate"])
        if now - t > LAG_H * H or t < st["started"] - 2 * D:
            continue
        kind = next((k for k, rx in KIND if rx.search(a["title"])), None)
        if not kind:
            continue
        on = onboard()
        for tk in re.findall(r"\(([A-Z0-9]{2,15})\)", a["title"]):
            sym = next((s for s in (tk + "USDT", "1000" + tk + "USDT") if s in on), None)
            if not sym or on[sym] > t - D:
                continue
            h0 = t // H * H
            tr = {"sym": sym, "kind": kind, "title": a["title"][:150], "t": t, "entry_at": h0 + LAG_H * H,
                  "state": "ждёт"}
            st["trades"].append(tr)
            log(f"📋🧪 БУМАЖНО (без денег) · спот-листинг монеты с фьючерсом\n{sym} · {kind}\n«{tr['title']}»\n"
               f"Шорт по правилу: вход {kyiv(tr['entry_at'])}, стоп +{STOP:g}%, выход через {HOLD_D} дней.\n"
               f"Только наблюдение — деньги не трогаю.")


def manage(st):
    now = int(time.time() * 1000)
    for tr in st["trades"]:
        if tr["state"] == "ждёт" and now >= tr["entry_at"] + 60_000:
            p = kline_open(tr["sym"], tr["entry_at"])
            if p is None:
                if now > tr["entry_at"] + 3 * H:
                    tr["state"] = "нет цены"
                continue
            tr.update(entry=p, state="открыта")
            log(f"📋🧪 БУМАЖНО · вход ШОРТ {tr['sym']} по {p:g} (стоп {p * (1 + STOP / 100):g}, "
               f"выход {kyiv(tr['entry_at'] + HOLD_D * D)})")
        elif tr["state"] == "открыта":
            j = get("/fapi/v1/klines", {"symbol": tr["sym"], "interval": "1h", "startTime": tr["entry_at"],
                                        "limit": HOLD_D * 24})
            if not j:
                continue
            closed = [k for k in j if int(k[6]) < now]
            hi = max((float(k[2]) for k in closed), default=0)
            end = tr["entry_at"] + HOLD_D * D
            why = None
            if hi >= tr["entry"] * (1 + STOP / 100):
                ex, why = tr["entry"] * (1 + STOP / 100), "стоп"
            elif now >= end + 60_000:
                ex, why = kline_open(tr["sym"], end) or float(closed[-1][4]), "время"
            if not why:
                continue
            fr = get("/fapi/v1/fundingRate", {"symbol": tr["sym"], "startTime": tr["entry_at"], "endTime": now, "limit": 1000}) or []
            fund = sum(float(f["fundingRate"]) for f in fr) * 100
            price_pct = (1 - ex / tr["entry"]) * 100
            res = price_pct - FEE + fund
            tr.update(state="закрыта", exit=ex, why=why, result=round(res, 2))
            new = not os.path.exists(JOURNAL)
            with open(JOURNAL, "a", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["монета", "вид", "объявление (Киев)", "вход (Киев)", "вход", "выход", "причина",
                                "цена %", "фандинг %", "итог % (с комиссией)", "статья"])
                w.writerow([tr["sym"], tr["kind"], kyiv(tr["t"]), kyiv(tr["entry_at"]), tr["entry"], round(ex, 8), why,
                            round(price_pct, 2), round(fund, 2), round(res, 2), tr["title"]])
            done = [x for x in st["trades"] if x["state"] == "закрыта"]
            tot = sum(x["result"] for x in done)
            log(f"📋🧪 БУМАЖНО · закрыт шорт {tr['sym']} ({why}): цена {price_pct:+.1f}%, фандинг {fund:+.1f}%, "
               f"итог {res:+.1f}%\nВсего бумажных сделок: {len(done)}, сумма {tot:+.1f}%, "
               f"в плюсе {sum(x['result'] > 0 for x in done)}")


def main():
    st = load()
    while True:
        try:
            scan(st)
            manage(st)
            save(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(600)


if __name__ == "__main__":
    main()
