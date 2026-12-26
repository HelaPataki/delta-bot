"""
ТОРГУЮЩИЙ БОТ — исполняет сигналы основной стратегии на тестовом аккаунте Binance. 08.12.2026.

Откуда сигналы: live.py (шорт фандинг/OI, дельта-лонг), live_l3.py (L3), calendar_live.py (листинг, разблокировка)
  пишут их в delta-data/trade_queue.jsonl (trade_queue.emit). Бот читает очередь и торгует по правилам (docs/trading_bot_plan.md):
  • 4 общих слота, на сделку ¼ от (депозит − резерв $10 под проверку фандинга); свободно меньше — сколько есть; плечо x2, изолированная маржа;
  • сигналы, пришедшие почти одновременно (90 с), — по приоритету prio(); слот под листинг/разблокировку в ближайшие 12 ч
    держится свободным для остальных стратегий (правило Анастасии от 30.11);
  • вход: по рынку; дельта-лонг — когда цена коснётся уровня POC + 5 тиков (бот следит сам, 4 ч, потом отмена);
  • стоп и тейк — условные ордера на бирже (Algo API), т.е. работают даже если сервер выключится;
    дельта-лонг — подвижный стоп биржи: после +17,2% откат 12,9% от максимума; листинг — стоп на вход после −8%;
  • выход по времени — сам, по рынку.
Режим — файл server/trader_mode.txt в репозитории (меняется коммитом, сервер подтянет сам): paper (по умолчанию: ничего не торгует, пишет «открыл бы»), live, off.
Пауза новых входов — файл delta-data/STOP_TRADING (открытые сделки сопровождаются). Отключить совсем — удалить ключ на Binance.
"""

import csv
import json
import math
import os
import time
import traceback

import latency as L
import common
from common import DATA, get, kyiv, log, server_time

APP = os.environ.get("DELTA_APP") or os.path.expanduser("~/delta-app")
QUEUE = os.path.join(DATA, "trade_queue.jsonl")
STATE = os.path.join(DATA, "trader_state.json")
MODE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trader_mode.txt")   # в репозитории: server/trader_mode.txt
STOPFILE = os.path.join(DATA, "STOP_TRADING")
JOURNAL = os.path.join(DATA, "trader_trades.csv")
EVENTS = os.path.join(DATA, "trader_events.csv")        # каждое сообщение и каждый полученный сигнал — для сверки
LEV, SLOTS, RESERVE = 2, 4, 10.0
HARD_MAX_NOTIONAL = float(os.environ.get("TRADER_MAX_NOTIONAL", 1000))     # жёсткий потолок одной позиции, $
BATCH_S = 90
CAL_RESERVE_H = 12
# приоритет, если сигналов больше, чем слотов (меньше — важнее) — закреплённое сообщение Анастасии от 30.11:
# L3 ⚡ (тейк 30) → листинг → разблокировка → Upbit-шорт (15.12) → дельта-лонг → L3 обычный → шорт (фандинг + OI)
def is_flash(s):
    """L3 ⚡: с 24.12 метка flash (тейка больше нет), старые записи — по тейку 30."""
    return bool(s.get("flash")) or (s.get("tp_pct") or 0) >= 30


def prio(s):
    if s["strat"] == "L3":
        return 0 if is_flash(s) else 4
    return {"листинг": 1, "разблокировка": 2, "upbit": 2.5, "ФРС": 2.6, "делистинг": 2.7, "новости": 2.8, "лонг": 3, "шорт": 5, "памп": 5.5, "сквиз": 5.6}.get(s["strat"], 9)
CAL = ("листинг", "разблокировка")
COLS = ["открыта (Киев)", "закрыта (Киев)", "режим", "стратегия", "монета", "сторона", "вход", "выход", "сумма $",
        "причина", "итог % цены", "итог $", "комиссия $", "фандинг $"]


# ---------------- журнал событий ----------------
def event(what, sig_id="", text=""):
    new = not os.path.exists(EVENTS)
    with open(EVENTS, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["время (Киев)", "событие", "сигнал", "текст"])
        w.writerow([kyiv(int(time.time() * 1000), "%d.%m.%Y %H:%M:%S"), what, sig_id, text.replace("\n", " | ")[:400]])


CUR = {"id": ""}          # сигнал, по которому сейчас принимается решение


def tg(text):
    first = text.split("\n")[0]
    what = ("открыл" if "ОТКРЫЛ" in first else "закрыто" if "ЗАКРЫТО" in first else "пропуск" if "🤖⚪" in first
            else "жду уровня" if "🤖⏳" in first else "отмена по времени" if "🤖⏰" in first else "пауза" if "⏸" in first
            else "ошибка" if ("🚨" in first or "⚠" in first) else "сообщение")
    event(what, CUR["id"], text)
    return common.tg(text)


# ---------------- состояние ----------------
def mode():
    try:
        m = open(MODE_FILE).read().strip().lower()
    except OSError:
        m = "paper"
    return m if m in ("paper", "live", "off") else "paper"


def load():
    try:
        st = json.load(open(STATE))
    except (OSError, ValueError):
        st = {}
    st.setdefault("offset", os.path.getsize(QUEUE) if os.path.exists(QUEUE) else 0)
    st.setdefault("pos", [])
    st.setdefault("touch", [])
    st.setdefault("pending", [])
    st.setdefault("wait", [])                         # 10.12: очередь — сигналы, которым не хватило слота/денег
    st.setdefault("seen", [])
    return st


def save(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, STATE)


def read_queue(st):
    if not os.path.exists(QUEUE):
        return []
    out = []
    with open(QUEUE) as f:
        f.seek(st["offset"])
        for line in f:
            if not line.endswith("\n"):
                break
            st["offset"] += len(line.encode())
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def journal(row):
    new = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        w.writerow(row)


# ---------------- биржа ----------------
def price(sym):
    j = get("/fapi/v1/ticker/price", {"symbol": sym}, tries=3)
    return float(j["price"]) if j else None


# ---------------- фандинг для шорта (short_fund_exit, 09.12.2026) ----------------
L3_LATE_DROP = 3.0                         # % — опоздавший L3 не берём, если цена уже упала больше
FUND_IN_MAX, FUND_OUT_MAX = -0.5, -0.3     # % в час: не входить, если последняя выплата хуже; выйти до выплаты хуже
_fi = {"t": 0, "h": {}}


def fund_hours(sym, fresh=False):
    """Интервал выплат монеты, ч (Binance часто переводит монеты с экстремальным фандингом на 1–4 ч — внезапно,
    как IOTX 09.12: было 8 ч, стало 1 ч). fresh — без кэша (перед выплатой)."""
    if fresh or time.time() - _fi["t"] > 600:
        j = get("/fapi/v1/fundingInfo", tries=2)
        if j:
            _fi.update(t=time.time(), h={x["symbol"]: int(x.get("fundingIntervalHours") or 8) for x in j})
    return _fi["h"].get(sym, 8)


def fund_last_ph(sym):
    j = get("/fapi/v1/fundingRate", {"symbol": sym, "limit": 1}, tries=2)
    if not j:
        return None
    return float(j[-1]["fundingRate"]) * 100 / fund_hours(sym)


def fund_next(sym):
    """(предсказанная ставка следующей выплаты, % в час; время выплаты, с)."""
    j = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=2)
    if not j:
        return None, None
    return float(j["lastFundingRate"]) * 100 / fund_hours(sym, fresh=True), int(j["nextFundingTime"]) / 1000


LAST_ERR = {"txt": ""}


def ask(path):
    """Запрос состояния аккаунта с 3 попытками (09.12 18:01 IOTX: один неудачный ответ — и сделка пропущена)."""
    for i in range(3):
        c, j, _, _ = L.signed("GET", path)
        if c == 200:
            return j
        LAST_ERR["txt"] = f"{c} {str(j)[:120]}"
        log("биржа:", path, LAST_ERR["txt"])
        if isinstance(j, dict) and j.get("code") == -1021:
            L.OFFSET = 0
        time.sleep(0.3 * (i + 1))
    return None


def account():
    j = ask("/fapi/v2/account")
    if j is None:
        return None
    return float(j["totalMarginBalance"]), float(j["availableBalance"])


def positions():
    j = ask("/fapi/v2/positionRisk")
    if j is None:
        return None
    out = {}
    for p in j:
        a = float(p.get("positionAmt", 0))
        if a:
            out[p["symbol"]] = out.get(p["symbol"], 0) + a
    return out


def dual():
    if L._dual is None:
        c, j, _, _ = L.signed("GET", "/fapi/v1/positionSide/dual")
        L._dual = bool(j.get("dualSidePosition")) if c == 200 else False
    return L._dual


def pos_side(side):
    return "LONG" if side == "BUY" else "SHORT"


def opp(side):
    return "SELL" if side == "BUY" else "BUY"


def market(sym, side, qty, close_side=None):
    """side — направление ордера; close_side — сторона позиции, которую закрываем (для reduceOnly / hedge)."""
    p = {"symbol": sym, "side": side, "type": "MARKET", "quantity": qty, "newOrderRespType": "RESULT"}
    if dual():
        p["positionSide"] = pos_side(close_side or side)
    elif close_side:
        p["reduceOnly"] = "true"
    return L.signed("POST", "/fapi/v1/order", p)


def algo(sym, pside, otype, trigger=None, qty=None, activate=None, callback=None):
    """Условный ордер на закрытие позиции pside (BUY=лонг / SELL=шорт)."""
    tick = L.rules(sym)[0]
    p = {"algoType": "CONDITIONAL", "symbol": sym, "side": opp(pside), "type": otype, "workingType": "CONTRACT_PRICE"}
    if dual():
        p["positionSide"] = pos_side(pside)
    if otype == "TRAILING_STOP_MARKET":
        p.update({"quantity": qty, "activatePrice": L.fmt(activate, tick), "callbackRate": f"{callback:.1f}"})
        if not dual():
            p["reduceOnly"] = "true"
    elif qty:                                  # стоп на кол-во (перенос стопа: два «closePosition» сразу биржа не даёт, -4130)
        p.update({"triggerPrice": L.fmt(trigger, tick), "quantity": qty})
        if not dual():
            p["reduceOnly"] = "true"
    else:
        p.update({"triggerPrice": L.fmt(trigger, tick), "closePosition": "true"})
    c, j, _, _ = L.signed("POST", "/fapi/v1/algoOrder", p)
    for _ in range(12):                        # 23.12 (BTW): сразу после входа биржа ещё «не видит» позицию (-4509) — повторяем до ~4 с
        if c == 200 or not isinstance(j, dict) or j.get("code") != -4509:
            break
        time.sleep(0.3)
        c, j, _, _ = L.signed("POST", "/fapi/v1/algoOrder", p)
    return (j.get("algoId") if c == 200 else None), (c, j)


def guard_liq(p, why=""):
    """20.12 (OUSDT: ликвидация 0,6440 оказалась НИЖЕ стопа 0,7471 после перезахода): при изолированной марже x2 стоп
    40% почти совпадает с ликвидацией, а перезаход по более низкой цене двигает ликвидацию ещё ближе. Если ликвидация
    ближе к цене, чем стоп + 5%, добавляем позиции маржу, чтобы ликвидация ушла за стоп (стоп срабатывает раньше)."""
    if p.get("mode") != "live" or not p.get("sl"):
        return
    j = ask("/fapi/v2/positionRisk")
    if not j:
        return
    row = [x for x in j if x["symbol"] == p["sym"] and float(x.get("positionAmt") or 0)]
    if not row:
        return
    r = row[0]
    liq, entry = float(r.get("liquidationPrice") or 0), float(r["entryPrice"])
    qty, im = abs(float(r["positionAmt"])), float(r.get("isolatedWallet") or r.get("isolatedMargin") or 0)
    sgn = 1 if p["side"] == "BUY" else -1
    target = p["sl"] * (1 - sgn * 0.05)                       # ликвидация хотя бы на 5% дальше стопа
    if liq <= 0 or (sgn < 0 and liq >= target) or (sgn > 0 and liq <= target):
        return
    loss = qty * abs(target - entry)                          # убыток до целевой цены ликвидации
    need = loss + qty * target * 0.015 - im + 0.5             # + поддерживающая маржа (~1,5%) и запас
    acc = account()
    if not acc:
        return
    add = round(min(need, acc[1] - RESERVE), 2)
    if add < 0.5:
        if need < 0.5:                                         # маржа уже добавлена, биржа просто ещё не пересчитала
            return
        tg(f"⚠️ {p['sym']}: ликвидация {liq:g} ближе стопа {p['sl']:g}, а свободных денег добавить маржу нет")
        return
    q = {"symbol": p["sym"], "amount": f"{add:.2f}", "type": 1}
    if dual():
        q["positionSide"] = pos_side(p["side"])
    c, jj, _, _ = L.signed("POST", "/fapi/v1/positionMargin", q)
    if c != 200:
        tg(f"⚠️ {p['sym']}: не смог добавить маржу ${add:.2f} ({str(jj)[:120]}) — ликвидация {liq:g} ближе стопа {p['sl']:g}")
        return
    p["margin"] = p.get("margin", 0) + add
    nl = liq
    for _ in range(4):                                         # биржа пересчитывает ликвидацию не мгновенно
        time.sleep(1)
        j2 = ask("/fapi/v2/positionRisk") or []
        nl = next((float(x.get("liquidationPrice") or 0) for x in j2 if x["symbol"] == p["sym"] and float(x.get("positionAmt") or 0)), 0)
        if nl and nl != liq:
            break
    ok = (sgn < 0 and nl > p["sl"]) or (sgn > 0 and 0 < nl < p["sl"])
    if p.get("liq_told") and ok:                               # 20.12: после перезаходов (пропуск фандинга) — молча
        log(f"guard_liq {p['sym']}: +${add:.2f} маржи, ликвидация {liq:g} → {nl:g}")
        return
    p["liq_told"] = True
    tg(f"🛡 {p['sym']}: ликвидация была {liq:g} — ближе стопа {p['sl']:g}{why}. Добавил ${add:.2f} маржи, "
       f"ликвидация теперь {nl:g}" + (": сработает стоп, а не ликвидация." if ok else " — всё ещё ближе стопа, проверю ещё раз."))
    if not ok and p.get("liq_try", 0) < 2:
        p["liq_try"] = p.get("liq_try", 0) + 1
        p["liq_chk"] = None


def cancel_algos(sym):
    L.signed("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": sym})


def cancel_algo(aid):
    if aid:
        L.signed("DELETE", "/fapi/v1/algoOrder", {"algoId": aid})


def income(sym, a):
    c, j, _, _ = L.signed("GET", "/fapi/v1/income", {"symbol": sym, "startTime": int(a), "limit": 1000})
    out = {"REALIZED_PNL": 0.0, "COMMISSION": 0.0, "FUNDING_FEE": 0.0}
    if c == 200:
        for x in j:
            if x.get("incomeType") in out:
                out[x["incomeType"]] += float(x["income"])
    return out


# ---------------- решения ----------------
def cal_reserved(now):
    """Сколько слотов держать под листинг/разблокировку, входящие в ближайшие 12 ч."""
    try:
        cs = json.load(open(os.path.join(APP, "calendar_state.json")))
    except (OSError, ValueError):
        return 0
    return sum(1 for p in cs.get("planned", []) if now < p.get("entry", 0) <= now + CAL_RESERVE_H * 3600)


SIZE_K = {"делистинг": 0.5, "новости": 0.25, "шорт": 0.5, "памп": 0.5, "сквиз": 0.5, "разблокировка": 0.5}   # 19.12 делистинг — полслота; 20.12 новости — 1/16; 21.12 шорт фандинг+OI — полслота (слабый период)
# 26.12 (Анастасия): разблокировка — полслота, резерв под неё прежний, 1 слот (unlock_size2.py); откат — убрать из SIZE_K
MAX_SAME = {"делистинг": 2, "новости": 4, "памп": 2, "сквиз": 2}   # делистинг: объявляют пачками, стопы бьют разом; 22.12 новости: не больше 1 слота (4 × 0,25)
L3_K = 0.5       # 23.12 (Анастасия): обычный L3 — полслота (честные +1,6% на сделку); L3 ⚡ (тейк ≥ 30) — целый слот (combo_audit23.py)
PART_MIN = 0.5   # 22.12 (Анастасия): нет целого слота, но свободно ≥ 0,5 — обычную сделку берём остатком (combo_newspart.py)


def used(st):
    """19.12 (Анастасия): слоты по весу — половинная сделка занимает полслота (было: по штукам)."""
    return sum(p.get("w") or SIZE_K.get(p.get("strat"), 1.0) for p in st["pos"])


def need(s):
    if s.get("strat") == "L3" and not is_flash(s):
        return L3_K
    return SIZE_K.get(s.get("strat"), 1.0)


def fit(st, s, res=0):
    """Какую долю слота дать сделке: полную, остаток (только обычным сделкам, ≥ PART_MIN) или 0 — места нет."""
    k, free = need(s), SLOTS - used(st) - res
    if free >= k - 1e-9:
        return k
    return round(free, 4) if k >= 1 and free >= PART_MIN - 1e-9 else 0


def slots_txt(st):
    return f"{used(st):g} из {SLOTS}"


def size_for(st, sym, md, strat=None, w=None):
    """(залог $, сумма позиции $) или (None, причина)."""
    if md == "paper":
        eq = st.get("paper_eq", 110.0)
        used = sum(p["margin"] for p in st["pos"])
        avail = eq - used
    else:
        a = account()
        if not a:
            return None, "биржа не ответила (баланс)"
        eq, avail = a
    base = max(0.0, eq - RESERVE)
    margin = min(base / SLOTS * (w or SIZE_K.get(strat, 1.0)), avail - RESERVE - 0.3)
    rl = L.rules(sym)
    if not rl:
        return None, "нет правил монеты"
    if margin * LEV < max(rl[2] * 1.05, 5.5):
        return None, f"мало свободных денег (залог ${max(margin, 0):.2f})"
    notional = min(margin * LEV, HARD_MAX_NOTIONAL)
    return (notional / LEV, notional), None


WAIT_MAX = 4 * 3600          # сколько сигнал ждёт свободного места (L3 и так отсеет, если цена ушла на −3%)
WAIT_BY = {"шорт": 30 * 60, "памп": 3600}  # 10.12 (Анастасия): шорт входит по рынку и быстро — ждёт не больше 30 мин


def enqueue(st, s, head, why, quiet=False):
    """10.12 (Анастасия): нет места — не пропускать, а ждать; освободится слот или деньги — бот берёт сигнал."""
    if s["strat"] in CAL:                             # календарь ждать не может — у него точное время
        tg(f"🤖⚪️ {head}: {why} — пропуск")
        return
    until = min(s["t"] + WAIT_BY.get(s["strat"], WAIT_MAX), s.get("expires") or 1e18)
    if time.time() >= until:
        if not quiet:
            tg(f"🤖⚪️ {head}: {why}, ждать уже поздно — пропуск")
        return
    if all(w["id"] != s["id"] for w in st["wait"]):
        st["wait"].append({**s, "wait_until": until})
        if quiet:                                     # уже стоял в очереди — молча ждёт дальше
            return
        tg(f"🤖⏳ {head}: {why} — ставлю в очередь, войду, как только освободится место "
           f"(до {kyiv(int(until * 1000), '%H:%M')})")


def try_waiting(st, md):
    """Каждый круг: очередь по приоритету; сработало или истекло — убрать."""
    if not st["wait"]:
        return
    now = time.time()
    keep = []
    for s in sorted(st["wait"], key=lambda x: (prio(x), x["t"])):
        if now >= s["wait_until"]:
            tg(f"🤖⌛ {s['strat']} · {s['sym']}: место так и не освободилось до "
               f"{kyiv(int(s['wait_until'] * 1000), '%H:%M')} — убираю из очереди")
            continue
        keep.append(s)
    st["wait"] = []
    n_free = SLOTS - used(st) - cal_reserved(now)
    if n_free < min(SIZE_K.values()) - 1e-9:
        st["wait"] = keep
        return
    for s in keep:
        if any(p["sym"] == s["sym"] for p in st["pos"]):
            continue
        decide(st, [s], md, quiet=True)               # нет места/денег — decide молча вернёт в очередь


def decide(st, batch, md, quiet=False):
    now = time.time()
    batch.sort(key=lambda s: (prio(s), s["t"]))
    for s in batch:
        CUR["id"] = s["id"]
        busy = {p["sym"] for p in st["pos"]} | {o["sym"] for o in st["touch"]}
        n_open = used(st)
        res = cal_reserved(now) if s["strat"] not in CAL else 0
        head = f"{'🔴 ШОРТ' if s['side'] == 'SELL' else '🟢 ЛОНГ'} {s['strat']} · {s['sym']}"
        if os.path.exists(STOPFILE):
            tg(f"🤖⏸ {head}: пауза (STOP_TRADING) — не вхожу")
            continue
        if s["sym"] in busy:
            tg(f"🤖⚪️ {head}: по монете уже есть сделка бота — пропуск")
            continue
        if s["strat"] in MAX_SAME and sum(p["strat"] == s["strat"] for p in st["pos"]) >= MAX_SAME[s["strat"]]:
            tg(f"🤖⚪️ {head}: уже открыто {MAX_SAME[s['strat']]} сделки «{s['strat']}» — больше не беру (правило) — пропуск")
            continue
        s["w"] = fit(st, s, res)
        if not s["w"]:
            why = f"занято {n_open:g} из {SLOTS} слотов" + (f", ещё {res} держу под календарь (12 ч)" if res else "")
            enqueue(st, s, head, why, quiet)
            continue
        if s["entry"] == "touch":
            o = {**s, "prev": price(s["sym"])}
            r = place_limit(o, head) if md == "live" else True
            if r == "nomoney":
                enqueue(st, s, head, LAST_WHY["txt"], quiet)
                continue
            if not r:
                continue
            st["touch"].append(o)
            tg(f"🤖⏳ {head}: жду касания {s['level']:g} до {kyiv(int(s['expires'] * 1000), '%H:%M')}"
               + (" — заявка уже стоит на бирже, вход сработает мгновенно" if o.get("oid") else "")
               + (" (БУМАГА)" if md == "paper" else ""))
            continue
        r = open_pos(st, s, md, quiet=quiet)
        if r == "nomoney":
            enqueue(st, s, head, LAST_WHY["txt"], quiet)


def test_pos_same_side(sym, side, amt):
    """Позиция по монете — это 5-минутная проверка фандинга в ту же сторону? Тогда сигнал основной стратегии
    не пропускаем: входим, проверка через пару минут закроет только свои $10."""
    try:
        o = json.load(open(os.path.join(DATA, "funding_test_state.json"))).get("open") or {}
    except (OSError, ValueError):
        return False
    return o.get("sym") == sym and (amt > 0) == (side == "BUY")


def place_limit(o, head):
    """Дельта-лонг: если цена выше уровня — сразу ставим на бирже лимитную покупку по уровню (вход в момент касания,
    без задержки опроса). Если цена уже ниже уровня — следим сами, как раньше. False — входить не надо (причина отправлена)."""
    sym = o["sym"]
    px = o.get("prev")
    if not px or px <= o["level"]:
        return True
    ex = positions()
    if ex is None or ex.get(sym):
        tg(f"🤖⚪️ {head}: " + ("биржа не ответила (позиции)" if ex is None else "на бирже уже есть позиция по монете (не моя)")
           + " — пропуск")
        return False
    sz, why = size_for(None, sym, "live", w=o.get("w"))
    if sz is None:
        if why.startswith("мало свободных денег"):     # 14.12: деньги заняты (шорт на фандинге) — в очередь, не пропуск
            LAST_WHY["txt"] = why
            return "nomoney"
        tg(f"🤖⚪️ {head}: {why} — пропуск")
        return False
    margin, notional = sz
    tick, step = L.rules(sym)[0], L.rules(sym)[1]
    qty = L.fmt(notional / o["level"], step)
    if float(qty) <= 0:
        tg(f"🤖⚪️ {head}: слишком маленький объём — пропуск")
        return False
    L.signed("POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})
    L.signed("POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": LEV})
    p = {"symbol": sym, "side": "BUY", "type": "LIMIT", "timeInForce": "GTC", "quantity": qty,
         "price": L.fmt(o["level"], tick), "newOrderRespType": "ACK"}
    if dual():
        p["positionSide"] = pos_side("BUY")
    c, j, _, _ = L.signed("POST", "/fapi/v1/order", p)
    if c == 200 and j.get("orderId"):
        o.update(oid=j["orderId"], margin=margin)
    else:
        log("лимитная заявка не встала, слежу сам:", c, str(j)[:200])
    return True


def order_state(sym, oid):
    c, j, _, _ = L.signed("GET", "/fapi/v1/order", {"symbol": sym, "orderId": oid})
    return j if c == 200 else None


def cancel_limit(o):
    """Снять заявку; вернуть (исполнено кол-во, средняя цена) с учётом того, что могло исполниться в последний момент."""
    L.signed("DELETE", "/fapi/v1/order", {"symbol": o["sym"], "orderId": o["oid"]})
    j = order_state(o["sym"], o["oid"]) or {}
    return float(j.get("executedQty") or 0), float(j.get("avgPrice") or 0), j.get("executedQty")


LAST_WHY = {"txt": ""}


def open_pos(st, s, md, filled=None, quiet=False):
    """filled = (цена, кол-во, залог) — позиция уже открыта лимитной заявкой, осталось поставить стоп/тейк."""
    sym, side = s["sym"], s["side"]
    head = f"{'🔴 ШОРТ' if side == 'SELL' else '🟢 ЛОНГ'} {s['strat']} · {sym}"
    tag = " (БУМАГА — без сделки)" if md == "paper" else ""
    if filled:
        return protect(st, s, md, head, tag, filled[0], filled[1], filled[2], time.time())
    if s["strat"] == "L3" and s.get("ref"):              # l3_late (10.12): цена упала >3% от свечи сигнала — сделка
        px0 = price(sym)                                 # в среднем ≈0%, а слот занимает до 7 дней
        if px0 and px0 <= s["ref"] * (1 - L3_LATE_DROP / 100):
            tg(f"🤖⚪️ {head}: цена {px0:g} уже на {(1 - px0 / s['ref']) * 100:.1f}% ниже закрытия свечи сигнала "
               f"({s['ref']:g}) — по истории такие входы в среднем около нуля, пропуск")
            return
    if s["strat"] == "шорт":
        fund_hours(sym, fresh=True)
        fl = fund_last_ph(sym)
        if fl is not None and fl <= FUND_IN_MAX:
            tg(f"🤖⚪️ {head}: последняя выплата фандинга {fl:.2f}% в час (хуже {FUND_IN_MAX}%) — на истории такие шорты "
               f"в минусе из-за платы, пропуск")
            return
    if md == "live":
        ex = positions()
        if ex is None:
            tg(f"🤖⚠️ {head}: биржа не ответила (позиции, 3 попытки: {LAST_ERR['txt']}) — не вхожу")
            return
        if ex.get(sym) and not test_pos_same_side(sym, side, ex[sym]):
            tg(f"🤖⚪️ {head}: на бирже уже есть позиция по монете (не моя) — пропуск")
            return
    sz, why = size_for(st, sym, md, s["strat"], s.get("w"))
    if sz is None:
        if why.startswith("мало свободных денег"):     # деньги заняты (шорт на фандинге 5 мин) — в очередь
            LAST_WHY["txt"] = why
            return "nomoney"
        tg(f"🤖⚪️ {head}: {why} — пропуск")
        return
    margin, notional = sz
    tick, step = L.rules(sym)[0], L.rules(sym)[1]
    px = price(sym)
    if not px:
        tg(f"🤖⚠️ {head}: нет цены — не вхожу")
        return
    qty = L.fmt(notional / px, step)
    if float(qty) <= 0:
        tg(f"🤖⚪️ {head}: слишком маленький объём — пропуск")
        return
    entry = px
    opened = time.time()
    sl_id = tp_id = None
    if md == "live":
        L.signed("POST", "/fapi/v1/marginType", {"symbol": sym, "marginType": "ISOLATED"})
        L.signed("POST", "/fapi/v1/leverage", {"symbol": sym, "leverage": LEV})
        c, j, _, _ = market(sym, side, qty)
        if c != 200:
            tg(f"🤖⚠️ {head}: биржа не открыла сделку: {c} {str(j)[:200]}")
            return
        entry = float(j.get("avgPrice") or 0) or px
        qty = j.get("executedQty") or qty
    return protect(st, s, md, head, tag, entry, qty, margin, opened)


def protect(st, s, md, head, tag, entry, qty, margin, opened):
    sym, side = s["sym"], s["side"]
    tick = L.rules(sym)[0]
    sl_id = tp_id = None
    sgn = 1 if side == "BUY" else -1
    sl_px = entry * (1 - sgn * s["sl_pct"] / 100)
    tp_px = entry * (1 + sgn * s["tp_pct"] / 100) if s.get("tp_pct") else None
    if md == "live":
        sl_id, info = algo(sym, side, "STOP_MARKET", trigger=sl_px)
        if not sl_id:
            market(sym, opp(side), qty, close_side=side)
            tg(f"🚨 {head}: биржа не приняла СТОП ({str(info)[:200]}) — позицию сразу закрыл, чтобы не висела без стопа")
            return
        if s.get("trail"):
            tp_id, info = algo(sym, side, "TRAILING_STOP_MARKET", qty=qty,
                               activate=entry * (1 + sgn * s["trail"]["activate_pct"] / 100), callback=s["trail"]["callback"])
        elif tp_px:
            tp_id, info = algo(sym, side, "TAKE_PROFIT_MARKET", trigger=tp_px)
        if not tp_id and (s.get("trail") or tp_px):
            tg(f"⚠️ {head}: биржа не приняла тейк/подвижный стоп ({str(info)[:150]}) — стоп стоит, тейк буду ловить сам")
    close_at = min([x for x in (s.get("close_at"), opened + s["hold_h"] * 3600 if s.get("hold_h") else None) if x])
    p = {"open_ts": time.time(), "id": s["id"], "strat": s["strat"], "sym": sym, "side": side, "qty": qty, "entry": entry, "margin": margin,
         "notional": float(qty) * entry, "opened": opened, "close_at": close_at, "sl": sl_px, "tp": tp_px,
         "trail": s.get("trail"), "be_pct": s.get("be_pct"), "be_done": False, "sl_id": sl_id, "tp_id": tp_id,
         "max_fav": 0.0, "mode": md, "w": s.get("w") or need(s)}
    st["pos"].append(p)
    tp_txt = (f"подвижный стоп: после {s['trail']['activate_pct']:+.1f}% — откат {s['trail']['callback']:g}%"
              if s.get("trail") else f"тейк {L.fmt(tp_px, tick)} ({-sgn * -s['tp_pct']:+.2f}%)" if tp_px else "без тейка")
    tg(f"🤖✅ ОТКРЫЛ {head}{tag}\nВход {L.fmt(entry, tick)} · сумма ${p['notional']:.2f} (залог ${margin:.2f}, x{LEV})\n"
       f"Стоп {L.fmt(sl_px, tick)} ({-s['sl_pct'] * sgn:+.1f}%) · {tp_txt}\n"
       + (f"Безубыток после {sgn * s['be_pct']:+g}%\n" if s.get("be_pct") else "")
       + f"Закрыть по времени: {kyiv(int(close_at * 1000))}\nСлотов занято: {slots_txt(st)}"
       + (f"\nЦелого слота не было — взял остатком {p['w']:g} слота" if p["w"] < need(s) - 1e-9 else ""))
    res = cal_reserved(time.time())
    for o in st["touch"]:                                      # места стало меньше — заявки на уровне снять или уменьшить
        if o.get("oid") and o["id"] != s["id"]:
            w = fit(st, o, res)
            if not w:
                o["slots_full"] = True
            elif w < (o.get("w") or need(o)) - 1e-9:
                o["refit"] = w


def milestone30(st):
    """14.12 (Анастасия): написать, когда у торгующего бота будет 30 закрытых сделок, — подведём статистику."""
    if st.get("m30"):
        return
    try:
        rows = [r for r in csv.DictReader(open(JOURNAL)) if r.get("режим") == "live"]
    except OSError:
        return
    if len(rows) < 30:
        return
    st["m30"] = True
    v = [float(r.get("итог $") or 0) for r in rows]
    by = {}
    for r, x in zip(rows, v):
        by.setdefault(r["стратегия"], []).append(x)
    tg(f"📊 У торгующего бота {len(rows)} закрытых сделок — пора подвести статистику (напиши Claude).\n"
       f"Итог {sum(v):+.2f}$, в плюсе {sum(x > 0 for x in v)} из {len(v)}.\n"
       + "\n".join(f"• {k}: {len(x)} сделок, {sum(x):+.2f}$" for k, x in by.items()))


def finish(st, p, reason, exit_px=None):
    tick = L.rules(p["sym"])[0]
    sgn = 1 if p["side"] == "BUY" else -1
    usd = fee = fund = 0.0
    if p["mode"] == "live":
        time.sleep(2)
        inc = income(p["sym"], p["opened"] * 1000 - 5000)
        usd, fee, fund = inc["REALIZED_PNL"] + inc["COMMISSION"] + inc["FUNDING_FEE"], inc["COMMISSION"], inc["FUNDING_FEE"]
        rp, q = inc["REALIZED_PNL"], float(p.get("qty") or 0)
        if rp and q:                                   # реальная цена исполнения из прибыли биржи, а не текущая цена
            exit_px = p["entry"] + sgn * rp / q
        if not exit_px:
            exit_px = price(p["sym"])
    if exit_px and p["mode"] == "paper":
        usd = p["notional"] * sgn * (exit_px / p["entry"] - 1) - p["notional"] * 0.001
        st["paper_eq"] = st.get("paper_eq", 110.0) + usd
    pct = sgn * (exit_px / p["entry"] - 1) * 100 if exit_px else None
    st["pos"] = [x for x in st["pos"] if x["id"] != p["id"]]
    journal({"открыта (Киев)": kyiv(int(p["opened"] * 1000), "%d.%m.%Y %H:%M"),
             "закрыта (Киев)": kyiv(int(time.time() * 1000), "%d.%m.%Y %H:%M"), "режим": p["mode"],
             "стратегия": p["strat"], "монета": p["sym"], "сторона": "шорт" if sgn < 0 else "лонг",
             "вход": p["entry"], "выход": exit_px or "", "сумма $": round(p["notional"], 2), "причина": reason,
             "итог % цены": round(pct, 2) if pct is not None else "", "итог $": round(usd, 4),
             "комиссия $": round(fee, 4), "фандинг $": round(fund, 4)})
    icon = {"стоп": "🛑", "тейк": "🎯", "подвижный стоп": "🎯", "время": "⏰", "безубыток": "⚪️", "фандинг": "💸"}.get(reason, "🤖")
    tg(f"{icon} ЗАКРЫТО ({reason}) · {'🔴 ШОРТ' if sgn < 0 else '🟢 ЛОНГ'} {p['strat']} · {p['sym']}"
       + (" (БУМАГА)" if p["mode"] == "paper" else "") + "\n"
       f"Вход {L.fmt(p['entry'], tick)} → выход {L.fmt(exit_px, tick) if exit_px else '?'}"
       + (f" · {pct:+.2f}% цены" if pct is not None else "") + f"\nИтог: {usd:+.2f}$"
       + (f" (комиссия {fee:+.2f}$, фандинг {fund:+.2f}$)" if p["mode"] == "live" else "")
       + f"\nСлотов занято: {slots_txt(st)}")
    milestone30(st)


CLOSE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "close_now.txt")


def close_now():
    """21.12: ручное закрытие по просьбе — id сигналов (стратегия:монета:время) в server/close_now.txt (в репозитории)."""
    try:
        return {x.strip() for x in open(CLOSE_FILE, encoding="utf-8") if x.strip() and not x.startswith("#")}
    except OSError:
        return set()


ADOPT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "adopt.json")


def adopt(st):
    """22.12: взять обратно под управление позицию, которая есть на бирже, но бот её не ведёт (server/adopt.json в репо).
    Запись: {"id", "strat", "sym", "side", "sl", "close_at"} — берём фактические кол-во/вход/маржу с биржи, ставим стоп."""
    try:
        items = json.load(open(ADOPT_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return
    done = st.setdefault("adopted", [])
    for a in items:
        if a["id"] in done or any(p["sym"] == a["sym"] for p in st["pos"]):
            continue
        j = ask("/fapi/v2/positionRisk") or []
        r = next((x for x in j if x["symbol"] == a["sym"] and float(x.get("positionAmt", 0))), None)
        sgn = 1 if a["side"] == "BUY" else -1
        if not r or float(r["positionAmt"]) * sgn <= 0:
            done.append(a["id"]); event("взять под управление", a["id"], "позиции на бирже нет — пропускаю"); save(st)
            continue
        qty = abs(float(r["positionAmt"])); entry = float(r["entryPrice"])
        margin = float(r.get("isolatedWallet") or r.get("isolatedMargin") or 0)
        cancel_algos(a["sym"])
        sl_id, info = algo(a["sym"], a["side"], "STOP_MARKET", trigger=a["sl"])
        tick = L.rules(a["sym"])[0]
        if not sl_id:
            tg(f"🚨 {a['sym']}: взять под управление не вышло — биржа не приняла стоп ({str(info)[:150]}). Позиция без стопа, закрой вручную!")
            done.append(a["id"]); save(st)
            continue
        now = time.time()
        p = {"open_ts": now, "id": a["id"], "strat": a["strat"], "sym": a["sym"], "side": a["side"], "qty": f"{qty:g}", "entry": entry,
             "margin": margin, "notional": qty * entry, "opened": now, "close_at": a["close_at"], "sl": a["sl"], "tp": None,
             "trail": None, "be_pct": None, "be_done": False, "sl_id": sl_id, "tp_id": None, "max_fav": 0.0, "mode": "live"}
        st["pos"].append(p); done.append(a["id"]); save(st)
        event("взять под управление", a["id"], f"{a['sym']} {qty:g} по {entry}")
        tg(f"🤖🔁 Снова веду {NAME.get(a['strat'], a['strat'])} · {a['sym']}\nПозиция {qty:g} шт., вход {L.fmt(entry, tick)}, "
           f"стоп {L.fmt(a['sl'], tick)} поставлен, выплаты фандинга ≤ −0,3% пропускаю как обычно.\n"
           f"Закрыть по времени: {kyiv(int(a['close_at'] * 1000))}\nСлотов занято: {slots_txt(st)}")


def trailed(p, sgn):
    """Сработал ли подвижный стоп на бирже (по состоянию его ордера); нет ответа — False, решат остальные признаки."""
    if not p.get("trail") or not p.get("tp_id"):
        return False
    try:
        c, j, _, _ = L.signed("GET", "/fapi/v1/algoOrder", {"algoId": p["tp_id"]})
    except Exception:                                         # noqa: BLE001
        return False
    return c == 200 and isinstance(j, dict) and j.get("algoStatus") in ("TRIGGERED", "FINISHED")


def manage(st, md_now):
    now = time.time()
    # касания уровня (дельта-лонг)
    keep = []
    for o in st["touch"]:
        CUR["id"] = o["id"]
        if o.get("oid"):                                    # заявка стоит на бирже
            head = f"🟢 ЛОНГ {o['strat']} · {o['sym']}"
            j = order_state(o["sym"], o["oid"])
            if j is None:
                keep.append(o)
                continue
            if j.get("status") == "FILLED":
                open_pos(st, o, md_now, filled=(float(j["avgPrice"]), j["executedQty"], o["margin"]))
                continue
            if j.get("status") in ("CANCELED", "EXPIRED", "REJECTED") and not float(j.get("executedQty") or 0):
                tg(f"🤖⚠️ {head}: биржа сняла заявку ({j.get('status')}) — отмена, слот свободен")
                continue
            if o.get("slots_full") or o.get("refit") or now > o["expires"]:
                q, ap, q_s = cancel_limit(o)
                if q > 0:                                    # успела исполниться (частично) — защищаем то, что есть
                    open_pos(st, o, md_now, filled=(ap, q_s, o["margin"] * q / max(float(j.get("origQty") or q), q)))
                elif o.get("refit") and not o.get("slots_full") and now <= o["expires"]:
                    o["w"] = o.pop("refit"); o.pop("oid", None); o["prev"] = price(o["sym"])   # та же заявка, но на остаток слота
                    if place_limit(o, head) is True:
                        keep.append(o)
                    else:
                        tg(f"🤖⚪️ {head}: заявку на остаток слота ({o['w']:g}) поставить не вышло — сигнал снят")
                elif o.get("slots_full"):
                    tg(f"🤖⚪️ {head}: все слоты заняты — заявку на уровне {o['level']:g} снял")
                else:
                    tg(f"🤖⏰ {head}: уровень {o['level']:g} за 4 ч не задет — заявку снял, слот свободен")
                continue
            keep.append(o)
            continue
        px = price(o["sym"])
        hit = px is not None and o.get("prev") is not None and min(px, o["prev"]) <= o["level"] <= max(px, o["prev"])
        if not hit and o.get("money_wait") and px is not None and abs(px / o["level"] - 1) <= 0.005:
            hit = True                                       # уровень задели, пока деньги были заняты, — цена ещё у уровня
        if hit:
            o["w"] = fit(st, o, cal_reserved(now))
            if not o["w"]:
                tg(f"🤖⚪️ 🟢 ЛОНГ {o['strat']} · {o['sym']}: уровень задет, но слоты заняты — отмена")
            elif open_pos(st, o, md_now, quiet=o.get("money_wait", False)) == "nomoney" and now <= o["expires"]:
                # 14.12: деньги заняты (шорт/лонг на фандинге 5 мин) — не терять сигнал: ждём денег,
                # входим, если цена ещё у уровня (±0,5%) или при новом касании
                if not o.get("money_wait"):
                    tg(f"🤖⏳ 🟢 ЛОНГ {o['strat']} · {o['sym']}: уровень задет, но {LAST_WHY['txt']} — жду денег, "
                       f"войду, если цена ещё у уровня (±0,5%) или коснётся снова (до {kyiv(int(o['expires'] * 1000), '%H:%M')})")
                o["money_wait"] = True
                o["prev"] = px
                keep.append(o)
            continue
        if now > o["expires"]:
            tg(f"🤖⏰ 🟢 ЛОНГ {o['strat']} · {o['sym']}: уровень {o['level']:g} за 4 ч не задет — отмена, слот свободен")
            continue
        o["prev"] = px if px is not None else o.get("prev")
        keep.append(o)
    st["touch"] = keep
    if not st["pos"]:
        return
    live_pos = positions() if any(p["mode"] == "live" for p in st["pos"]) else {}
    for p in list(st["pos"]):
        CUR["id"] = p["id"]
        sgn = 1 if p["side"] == "BUY" else -1
        px = price(p["sym"])
        if p["mode"] == "live":
            if live_pos is None:
                return
            if not live_pos.get(p["sym"]) and p.get("skip_state") == "closed":   # перезапуск посреди пропуска выплаты
                p.pop("skip_state", None)
                tg(f"⚠️ {NAME.get(p['strat'], p['strat'])} · {p['sym']}: бот перезапустился, пока шорт был закрыт на выплату — сделку считаю закрытой")
                finish(st, p, "фандинг")
                continue
            if not live_pos.get(p["sym"]):                      # закрылась на бирже (стоп / тейк / подвижный стоп)
                # 22.12: после входа/перезахода Binance может ещё секунду-другую не показывать позицию —
                # не верим одному ответу: 60 с после (пере)входа не трогаем, и перепроверяем через 2 с
                if time.time() - p.get("open_ts", 0) < 60:
                    continue
                time.sleep(2)
                chk = positions()
                if chk is None or chk.get(p["sym"]):
                    continue
                cancel_algos(p["sym"])
                fav = sgn * ((px or p["entry"]) / p["entry"] - 1) * 100
                near = lambda lvl: bool(lvl) and bool(px) and abs(px / lvl - 1) < 0.02   # цена у стопа / тейка (±2%)
                trail_on = p.get("trail") and p.get("max_fav", 0) >= p["trail"]["activate_pct"]
                if p["be_done"] and abs(fav) < 1:
                    reason = "безубыток"
                elif trailed(p, sgn):                         # 24.12: спрашиваем биржу, какой ордер сработал
                    reason = "подвижный стоп"
                elif near(p.get("tp")):
                    reason = "тейк"
                elif near(p.get("sl")):
                    reason = "стоп"
                elif trail_on and fav > 0:
                    reason = "подвижный стоп"
                else:                                         # 21.12: ни стоп, ни тейк — закрыли руками в приложении
                    reason = "вручную"
                    tg(f"🤖✋ {NAME.get(p['strat'], p['strat'])} · {p['sym']}: позиции на бирже нет, а стоп/тейк не сработали — "
                       f"считаю закрытой вручную, слот свободен")
                finish(st, p, reason)
                continue
        if px is None:
            continue
        fav = sgn * (px / p["entry"] - 1) * 100
        p["max_fav"] = max(p.get("max_fav", 0.0), fav)
        reason = "время" if now >= p["close_at"] else None
        if not reason and p["mode"] == "live" and p.get("trail") and not p.get("tp_id") \
                and p["max_fav"] >= p["trail"]["activate_pct"]:       # 24.12: биржа не приняла подвижный стоп — ведём сами
            peak = p["entry"] * (1 + sgn * p["max_fav"] / 100)
            if sgn * (px - peak * (1 - sgn * p["trail"]["callback"] / 100)) <= 0:
                reason = "подвижный стоп"
        if not reason and p["id"] in close_now():
            reason = "вручную"
        if not reason and p["strat"] == "шорт" and p["side"] == "SELL":
            if not p.get("nf") or now > p["nf"]:
                p["nf"] = fund_next(p["sym"])[1]
            if p.get("nf") and 10 < p["nf"] - now <= 90:             # за 90…10 с до выплаты смотрим ставку
                r, _ = fund_next(p["sym"])
                if r is not None and r <= FUND_OUT_MAX:
                    reason = "фандинг"
                    tg(f"🤖💸 {p['sym']}: следующая выплата фандинга {r:.2f}% в час (хуже {FUND_OUT_MAX}%) — "
                       f"закрываю шорт до выплаты")
        if reason:
            if p["mode"] == "live":
                cancel_algos(p["sym"])
                c, j, _, _ = market(p["sym"], opp(p["side"]), p["qty"], close_side=p["side"])
                if c != 200:
                    tg(f"🚨 {p['sym']}: не смог закрыть ({reason}): {str(j)[:200]} — закрой вручную!")
                    continue
                finish(st, p, reason, float(j.get("avgPrice") or 0) or px)
            else:
                finish(st, p, reason, px)
            continue
        if p["mode"] == "paper":                              # бумага: стоп/тейк/подвижный стоп считаем сами
            stop = p["sl"]
            if p.get("trail") and p["max_fav"] >= p["trail"]["activate_pct"]:
                peak = p["entry"] * (1 + sgn * p["max_fav"] / 100)
                stop = peak * (1 - sgn * p["trail"]["callback"] / 100)
            if (sgn > 0 and px <= stop) or (sgn < 0 and px >= stop):
                finish(st, p, "подвижный стоп" if p.get("trail") and p["max_fav"] >= p["trail"]["activate_pct"]
                       else "безубыток" if p["be_done"] else "стоп", px)
                continue
            if p.get("tp") and ((sgn > 0 and px >= p["tp"]) or (sgn < 0 and px <= p["tp"])):
                finish(st, p, "тейк", px)
                continue
        if p.get("be_pct") and not p["be_done"] and fav >= p["be_pct"]:      # листинг: стоп на вход
            if p["mode"] == "live":
                new_id, info = algo(p["sym"], p["side"], "STOP_MARKET", trigger=p["entry"], qty=p["qty"])
                if new_id:
                    cancel_algo(p["sl_id"])
                    p["sl_id"] = new_id
                else:
                    tg(f"⚠️ {p['sym']}: не смог перенести стоп на вход ({str(info)[:150]})")
                    continue
            p["sl"], p["be_done"] = p["entry"], True
            tg(f"🔁 {p['strat']} · {p['sym']}: цена ушла на {fav:+.1f}% — стоп перенесён на вход"
               + (" (БУМАГА)" if p["mode"] == "paper" else ""))


UPBIT_SKIP = -1.0        # 24.12 (было −0,3): пропускаем только большие выплаты. По тикам 2026 и живым сделкам при −0,3…−1% пользы нет
                         # (цена к перезаходу падает на размер выплаты), при ≤ −1% около +0,2…0,3% за выплату, при ≤ −1,5% +0,5%


SKIP_STRATS = ("upbit", "новости", "делистинг")
NAME = {"upbit": "Upbit-шорт", "новости": "Шорт по новостям", "делистинг": "Делистинг-шорт", "памп": "Шорт корейского пампа", "сквиз": "Лонг «сквиз»"}


def fits(p):
    """Хватит ли денег открыть тот же объём снова: свободные + залог этой позиции (с её убытком), запас 3%."""
    a, j = account(), ask("/fapi/v2/positionRisk")
    z = next((x for x in j or [] if x.get("symbol") == p["sym"] and float(x.get("positionAmt") or 0) < 0), None)
    if not a or not z:
        return False
    need = float(p["qty"]) * float(z["markPrice"]) / LEV
    return a[1] + float(z.get("isolatedMargin") or 0) >= need * 1.03


def refit(p, px):
    """Объём (строка), который помещается в свободный залог; None, если меньше половины прежнего."""
    a, rl, old = account(), L.rules(p["sym"]), float(p["qty"])
    if not a or not rl or not px:
        return None
    step = rl[1]
    q = math.floor(min(old, a[1] * LEV * 0.96 / px) / step + 1e-9) * step
    return L.fmt(q, step) if q >= old * 0.5 and q * px >= max(rl[2] * 1.05, 5.5) else None


def upbit_skip(st, md):
    """Upbit-шорт: перед выплатой со ставкой ≤ −1% закрыть позицию за ~8 с, сразу после смены выплаты открыть
    тем же объёмом; стоп — на прежней цене, срок — прежний. На истории 2023–26: +5,6% → +8,1% на сделку
    (results/upbit_listing/upbit_funding_summary.md). Только сделки бота (ручные позиции не трогаем)."""
    now = time.time()
    # 20.12 (OUSDT платил −0,41%/ч): то же для шорта по новостям и делистинг-шорта — у монет после обвала часовые выплаты
    mine = [p for p in st["pos"] if p["strat"] in SKIP_STRATS and p["side"] == "SELL" and p["mode"] == "live"]
    for p in mine:
        if not p.get("nf") or now > p["nf"] + 5:
            p["nf"] = fund_next(p["sym"])[1]
    due = [p for p in mine if p.get("nf") and 0 < p["nf"] - now <= 30 and p.get("skip_t") != p["nf"]]
    if not due:
        return
    T = min(p["nf"] for p in due)
    sel = []
    for p in [x for x in due if x["nf"] == T]:
        p["skip_t"] = T
        j = get("/fapi/v1/premiumIndex", {"symbol": p["sym"]}, tries=2)
        r = float(j["lastFundingRate"]) * 100 if j else None
        if r is not None and r <= UPBIT_SKIP:
            sel.append((p, r))
    save(st)
    if not sel:
        return
    off = L.OFFSET / 1000
    while time.time() < T - 8 - off:
        time.sleep(0.2)
    done = []
    for p, r in sel:
        if not fits(p):                                             # 24.12 (DIA): на перезаход не хватит залога — не закрываем, платим
            log("выплата", p["sym"], r, "залога на перезаход мало — держим")
            tg(f"ℹ️ {NAME[p['strat']]} · {p['sym']}: выплата {r:+.2f}%, но на повторный вход не хватит залога — держу и плачу")
            continue
        c, j, _, _ = market(p["sym"], "BUY", p["qty"], close_side="SELL")
        if c != 200:
            tg(f"⚠️ {NAME[p['strat']]} · {p['sym']}: не смог закрыть перед выплатой ({str(j)[:150]}) — держу как есть, заплачу фандинг")
            continue
        cancel_algos(p["sym"])
        p["skip_state"] = "closed"
        done.append((p, r, float(j.get("avgPrice") or 0) or (price(p["sym"]) or 0)))   # avgPrice в ответе бывает 0
    save(st)
    if not done:
        return
    left = {p["sym"] for p, _, _ in done}
    while left and time.time() < T + 5 - off:                     # ждём, когда биржа перевернёт выплату (≤ 2 с обычно)
        for sym in list(left):
            j = get("/fapi/v1/premiumIndex", {"symbol": sym}, tries=1)
            if j and int(j.get("nextFundingTime") or 0) > T * 1000:
                left.discard(sym)
        time.sleep(0.05)
    for p, r, px_out in done:
        CUR["id"] = p["id"]
        px = price(p["sym"])
        if px and px >= p["sl"]:                                   # цена уже выше стопа — не перезаходим
            p.pop("skip_state", None)
            finish(st, p, "стоп", px_out or None)
            continue
        c, j, _, _ = market(p["sym"], "SELL", p["qty"])
        if c != 200 and "-2019" in str(j):                          # 24.12 (DIA): залога на прежний объём не хватило — открыть, на сколько хватает
            q = refit(p, px)
            if q:
                c, j, _, _ = market(p["sym"], "SELL", q)
                if c == 200:
                    tg(f"ℹ️ {NAME[p['strat']]} · {p['sym']}: залога на прежний объём не хватило — открыл снова меньше: {q} вместо {p['qty']}")
                    p["qty"] = q
        if c != 200:
            p.pop("skip_state", None)
            tg(f"🚨 {NAME[p['strat']]} · {p['sym']}: после выплаты не смог открыть шорт снова ({str(j)[:150]}) — сделка закрыта")
            finish(st, p, "фандинг", px_out or None)
            continue
        px_in = float(j.get("avgPrice") or 0) or px
        sl_id, info = algo(p["sym"], "SELL", "STOP_MARKET", trigger=p["sl"])
        if not sl_id:
            market(p["sym"], "BUY", p["qty"], close_side="SELL")
            p.pop("skip_state", None)
            tg(f"🚨 {NAME[p['strat']]} · {p['sym']}: биржа не приняла стоп после перезахода ({str(info)[:150]}) — закрыл сделку")
            finish(st, p, "фандинг", px_in)
            continue
        p["sl_id"] = sl_id
        p["open_ts"] = time.time()
        p.pop("skip_state", None)
        p["skips"] = p.get("skips", 0) + 1
        p["entry_n"] = p.get("entry_n", 0) + 1           # новая цена входа → снова проверить ликвидацию против стопа
        tick = L.rules(p["sym"])[0]
        tg(f"💸 {NAME[p['strat']]} · {p['sym']}: выплату фандинга {r:+.2f}% пропустил — закрыл {L.fmt(px_out, tick) if px_out else '?'}, "
           f"открыл снова {L.fmt(px_in, tick)}. Стоп прежний ({L.fmt(p['sl'], tick)}), выход {kyiv(int(p['close_at'] * 1000))}.")
    save(st)


def daily(st, md):
    """09:00 Киев: сверка за сутки — каждый сигнал получил решение? баланс, открытые сделки."""
    now = time.time()
    rows = []
    try:
        with open(EVENTS) as f:
            for r in csv.DictReader(f):
                rows.append(r)
    except OSError:
        pass
    import datetime as dt
    day_ago = dt.datetime.fromtimestamp(now - 86400, common.KYIV)
    def ts(r):
        try:
            return dt.datetime.strptime(r["время (Киев)"], "%d.%m.%Y %H:%M:%S").replace(tzinfo=common.KYIV)
        except ValueError:
            return day_ago
    rows = [r for r in rows if ts(r) > day_ago]
    got = {r["сигнал"] for r in rows if r["событие"] == "сигнал получен"}
    decided = {r["сигнал"] for r in rows if r["событие"] not in ("сигнал получен", "сообщение") and r["сигнал"]}
    lost = got - decided - {x["id"] for x in st["pending"]}
    cnt = {}
    for r in rows:
        cnt[r["событие"]] = cnt.get(r["событие"], 0) + 1
    bal = account() if md == "live" else None
    txt = [f"🤖📋 Торгующий бот за сутки ({'ТОРГОВЛЯ' if md == 'live' else 'БУМАГА' if md == 'paper' else 'выключен'})",
           f"Сигналов получено: {len(got)} · открыто: {cnt.get('открыл', 0)} · пропущено: {cnt.get('пропуск', 0)} · "
           f"закрыто сделок: {cnt.get('закрыто', 0)}",
           f"Открытых сделок сейчас: {len(st['pos'])}, слотов занято {slots_txt(st)}" + (f", ждут уровня: {len(st['touch'])}" if st["touch"] else "")]
    for p in st["pos"]:
        txt.append(f"  • {p['strat']} {p['sym']} с {kyiv(int(p['opened'] * 1000), '%d.%m %H:%M')}, до {kyiv(int(p['close_at'] * 1000), '%d.%m %H:%M')}")
    if bal:
        txt.append(f"Баланс фьючерсов: ${bal[0]:.2f} (свободно ${bal[1]:.2f})")
    if cnt.get("ошибка"):
        txt.append(f"⚠️ Ошибок/предупреждений: {cnt['ошибка']} — см. сообщения выше")
    txt.append("✅ Каждый сигнал получил решение." if not lost else f"🚨 Без решения остались: {', '.join(sorted(lost))}")
    common.tg("\n".join(txt))


def main():
    if not L.KEY or not L.SECRET:
        log("нет ключа Binance — торгующий бот не запускается")
        while True:
            time.sleep(3600)
    L.OFFSET = common.clock_offset()
    st = load()
    md = mode()
    say = log if common.restarted_cleanly("trader") else tg     # после обновления кода — молча
    say(f"🤖 Торгующий бот запущен. Режим: {'БУМАГА (без сделок)' if md == 'paper' else 'ТОРГОВЛЯ' if md == 'live' else 'выключен'}.\n"
       f"Открытых сделок бота: {len(st['pos'])}, ждут касания уровня: {len(st['touch'])}.")
    last_manage = 0
    import datetime as dt
    import sys
    import preflight
    me = sys.modules[__name__]
    last_check = ""
    last_daily = st.get("last_daily") or dt.datetime.now(common.KYIV).date().isoformat()   # первый отчёт — завтра в 09:00
    while True:
        try:
            md = mode()
            new = read_queue(st)
            for s in new:
                if s["id"] in st["seen"]:
                    continue
                st["seen"] = (st["seen"] + [s["id"]])[-300:]
                st["pending"].append(s)
                event("сигнал получен", s["id"], f"{s['strat']} {s['sym']} {s['side']} вход {s['entry']}")
            if st["pending"] and md != "off":
                first = min(x["t"] for x in st["pending"])
                free = SLOTS - used(st) - cal_reserved(time.time())
                # 11.12: свободно ≥2 слотов — выбирать не из чего, входим сразу (L3: опоздание на 4 мин стоит ~8% прибыли)
                if time.time() - first >= BATCH_S or free >= 2 or any(x["strat"] in CAL for x in st["pending"]):
                    batch, st["pending"] = st["pending"], []
                    decide(st, batch, md)
            elif md == "off":
                st["pending"] = []
            if md == "live":
                adopt(st)
                upbit_skip(st, md)
                for p_ in st["pos"]:
                    if p_.get("mode") == "live" and p_.get("liq_chk") != p_.get("entry_n", 0) and not p_.get("skip_state"):
                        p_["liq_chk"] = p_.get("entry_n", 0)
                        guard_liq(p_)
                        save(st)
            if time.time() - last_manage >= (2 if any(o.get("oid") for o in st["touch"]) else 5 if st["touch"] else 15):
                manage(st, md)
                last_manage = time.time()
                if md != "off" and not st["pending"]:
                    try_waiting(st, md)
            k = dt.datetime.now(common.KYIV)
            hk = k.strftime("%d %H")
            if last_check != hk and (k.minute >= 50 or (not last_check and 4 <= k.minute <= 56)) and not st["pending"]:
                last_check = hk                       # раз в час в :50 (и сразу после запуска) — связь с биржей
                L.OFFSET = common.clock_offset()
                if preflight.hourly(me):
                    preflight.full(me)
            if k.hour >= 9 and last_daily != k.date().isoformat():
                last_daily = st["last_daily"] = k.date().isoformat()
                daily(st, md)
            save(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            tg("⚠️ Торгующий бот: ошибка\n" + traceback.format_exc()[-600:])
            time.sleep(30)
        time.sleep(2)


if __name__ == "__main__":
    main()
