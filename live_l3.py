"""
Живой бот L3 (отдельный от live.py, свои файлы l3_state.json / l3_signals.csv / l3_universe.json).

L3 ЛОНГ, проверка каждый час (по закрытию часовой свечи), как в тесте l3_hourly:
  • монеты: USDT-перпетуалы Binance с капой $10M–$2B (без акций/металлов);
  • карта ликвидаций «14д» (та же модель, что liq_map / liq_cap): шортовых ликвидаций в пределах +10% от цены
    ≥ 3% капы и больше, чем лонговых в пределах −10%;
  • все аккаунты L/S < 0,8 (толпа в шортах);
  • сигнал «свежий»: прошлые 24 часа условие не выполнялось; по монете одна сделка за раз;
  • вход по рынку, стоп −10%, без тейка: после +20% подвижный стоп на 10% ниже максимума, выход через 14 дней, у ⚡ через 5 (с 24.12, l3_trail*.py; раньше тейк 20/30 и 7 дней); по ¼ депозита на сделку (4 общих слота со всеми стратегиями; бот следит только
    за своими сделками — занятость слотов проверяешь сама).

Данные: история до вчера — архив Binance (как в тесте), последние часы — Coinalyze (общий ключ с live.py, поэтому
бот бережливый): сначала по вчерашнему архиву отбираются монеты с L/S < 1,3, и только по ним идёт запрос в Coinalyze.
MODE=test — сообщения с пометкой ТЕСТ, состояние не сохраняется, в конце — кто ближе всего к сигналу.
"""

import csv
import datetime as dt
import json
import math
import os
import sys
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

DAYS_BACK = 80
os.environ["START"] = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=DAYS_BACK)).isoformat()

import numpy as np
import pandas as pd
import requests

import bn_data as BND

import trade_queue as TQ

import history as Hst
import liq_cap as LC
import liq_map as LM
import pump_life as PL
from tradfi import TRADFI

MODE = os.environ.get("MODE", "live")
TEST = MODE == "test"
TOKEN = os.environ.get("TG_TOKEN", "")
CHAT = os.environ.get("TG_CHAT", "")
KEY = os.environ.get("COINALYZE_KEY", "")
CZ = "https://api.coinalyze.net/v1"
KYIV = ZoneInfo("Europe/Kyiv")
H = 3600 * 1000

CAP_MIN, CAP_MAX = 10e6, 2e9
UP_MIN, LS_MAX, PREFILTER_LS = 3.0, 0.8, 1.3
TAKE, STOP, HOLD_H = 20.0, 10.0, 168
# вспышки фандинга (l3_funding / l3_flash_tp): 3+ одиночных выплат ×2 за 30 дней → тейк 30% (остальное как обычно)
FLASH_N, FLASH_TAKE, FLASH_X2, FLASH_NORM = 3, 30.0, 0.019, 0.015
TRAIL_ACT, TRAIL_CB, TRAIL_H = 20.0, 10.0, 336   # 24.12 (Анастасия): подвижный стоп вместо тейка для новых сделок, и обычных, и ⚡
FLASH_H = 120   # 24.12 (Анастасия): ⚡ держим 5 дней — быстрый отскок, после 5-го дня 14 из 16 сделок ухудшились (hold_an2.py, hold_slots.py)
SLOTS = 4                         # общие слоты всех стратегий; бот видит только свои сделки L3
HL_DAYS = 14
CALLS_PER_MIN = int(os.environ.get("CZ_PER_MIN", "25"))      # половина лимита ключа — вторая половина у live.py

STATE_FILE, SIGNALS_FILE, UNI_FILE = "l3_state.json", "l3_signals.csv", "l3_universe.json"


def log(*a):
    print(dt.datetime.now(KYIV).strftime("%H:%M:%S"), *a, flush=True)


def kyiv(ms, fmt="%d.%m, %H:%M"):
    return dt.datetime.fromtimestamp(ms / 1000, KYIV).strftime(fmt)


def tg(text):
    if TEST:
        text = "🧪 ТЕСТ\n" + text
    if not TOKEN:
        print("---- TELEGRAM ----\n" + text + "\n------------------")
        return True
    for attempt in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                              data={"chat_id": CHAT, "text": text[:4000]}, timeout=30)
            if r.status_code == 200:
                return True
            log("telegram:", r.status_code, r.text[:150])
            if r.status_code != 429 and 400 <= r.status_code < 500:
                return False
        except requests.RequestException as e:
            log("telegram ошибка:", e)
        time.sleep(5 * (attempt + 1))
    return False


# ---------------- Coinalyze (бережно, общий ключ) ----------------
_used = deque()


def _take(k):
    while True:
        now = time.time()
        while _used and now - _used[0][0] > 61:
            _used.popleft()
        if sum(x[1] for x in _used) + k <= CALLS_PER_MIN:
            _used.append((now, k))
            return
        time.sleep(1)


SOURCE = os.environ.get("MARKET_DATA", "binance")   # binance | coinalyze


def cz(path, cost=1, **params):
    if SOURCE == "binance":                       # 18.12: Coinalyze API лёг (404) — данные напрямую с Binance
        return BND.cz(path, **params)
    for _ in range(8):
        _take(cost)
        try:
            r = requests.get(CZ + path, params=params, headers={"api_key": KEY}, timeout=40)
        except requests.RequestException as e:
            log("coinalyze сеть:", e)
            time.sleep(10)
            continue
        if r.status_code == 429:
            try:
                wait = float(r.headers.get("Retry-After", "30"))
            except ValueError:
                wait = 30
            log(f"Coinalyze просит подождать {wait:.0f} с")
            time.sleep(wait + 2)
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Coinalyze {path} -> {r.status_code}: {r.text[:150]}")
        return r.json()
    raise RuntimeError(f"Coinalyze {path}: не удалось получить данные")


def cz_history(endpoint, czsyms, interval, frm_s, to_s, **extra):
    out = {}
    czsyms = list(czsyms)
    for i in range(0, len(czsyms), 20):
        b = czsyms[i:i + 20]
        try:
            data = cz(f"/{endpoint}", cost=len(b), symbols=",".join(b), interval=interval,
                      **{"from": int(frm_s), "to": int(to_s)}, **extra)
        except RuntimeError as e:
            log(e)
            continue
        for item in data:
            out[item["symbol"]] = sorted(item.get("history") or [], key=lambda x: x["t"])
    return out


# ---------------- состояние ----------------
def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def save_json(path, obj):
    if TEST:
        return
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


COLS = ["время (Киев)", "событие", "монета", "цена", "тейк", "стоп", "итог %", "сверху %капы", "снизу %капы",
        "L/S все", "капа $M", "слоты заняты", "BTC ниже MA50", "спот", "проверка", "пришёл через, мин"]


def journal(row):
    if TEST:
        return
    new = not os.path.exists(SIGNALS_FILE)
    if not new:
        with open(SIGNALS_FILE, encoding="utf-8") as f:
            old = list(csv.DictReader(f))
            hdr = old[0].keys() if old else []
        if old and list(hdr) != COLS:
            with open(SIGNALS_FILE, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=COLS)
                w.writeheader()
                for r in old:
                    w.writerow({k: r.get(k, "") for k in COLS})
    with open(SIGNALS_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in COLS})


# ---------------- монеты и капа (раз в сутки) ----------------
def universe():
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    u = load_json(UNI_FILE, {})
    if u.get("date") == today and u.get("coins") and not TEST:
        return u["coins"]
    if TEST and u.get("coins"):
        return u["coins"]
    caps = LC.caps_with_fallback()
    coins = {}
    if BN:
        info = bget("/fapi/v1/exchangeInfo") or {}
        for x in info.get("symbols", []):
            b = x["symbol"]
            if x.get("contractType") != "PERPETUAL" or x.get("quoteAsset") != "USDT" or x.get("status") != "TRADING":
                continue
            if b in TRADFI or b in LC.STOCKS:
                continue
            cap = caps.get(Hst.base_asset(b), 0)
            if CAP_MIN <= cap <= CAP_MAX:
                coins[b] = {"cz": f"{b}_PERP.A", "cap": cap}
        old = load_json(UNI_FILE, {}).get("coins", {})
        if old and len(coins) < 0.5 * len(old):
            log(f"монет подозрительно мало ({len(coins)}) — оставляю прошлый список ({len(old)})")
            return old
        log(f"монет с капой ${CAP_MIN / 1e6:g}M–${CAP_MAX / 1e9:g}B (Binance): {len(coins)}")
        with open(UNI_FILE, "w") as f:
            json.dump({"date": today, "coins": coins}, f, indent=0)
        return coins
    for m in cz("/future-markets"):
        s = m.get("symbol", "")
        if not s.endswith(".A") or not m.get("is_perpetual") or m.get("quote_asset") != "USDT":
            continue
        b = (m.get("symbol_on_exchange") or s.split("_")[0]).upper()
        if not b.endswith("USDT") or b in TRADFI or b in LC.STOCKS:
            continue
        cap = caps.get(Hst.base_asset(b), 0)
        if CAP_MIN <= cap <= CAP_MAX:
            coins[b] = {"cz": s, "cap": cap}
    log(f"монет с капой ${CAP_MIN / 1e6:g}M–${CAP_MAX / 1e9:g}B: {len(coins)}")
    with open(UNI_FILE, "w") as f:
        json.dump({"date": today, "coins": coins}, f, indent=0)
    return coins


# ---------------- данные: архив Binance + хвост из Coinalyze ----------------
def archive_ls_yesterday(syms, st):
    """Последнее значение L/S всех аккаунтов из дневного архива (вчера, если нет — позавчера). Кэш на сутки."""
    today = dt.datetime.now(dt.timezone.utc).date()
    cache = st.get("ls_cache", {})
    if cache.get("date") == today.isoformat() and set(syms) <= set(cache.get("ls", {})):
        return cache["ls"]

    def one(sym):
        for back in (1, 2):
            m = PL.metrics(sym, {today - dt.timedelta(days=back)})
            if m is not None and len(m) and m.glob.notna().any():
                return sym, float(m.glob.dropna().iloc[-1])
        return sym, None

    with ThreadPoolExecutor(8) as ex:
        ls = dict(ex.map(one, syms))
    st["ls_cache"] = {"date": today.isoformat(), "ls": ls}
    return ls


_ARCH = {}


def archive(sym):
    """Архив Binance по монете (1h-свечи + метрики), кэш в памяти на сутки UTC."""
    day = dt.datetime.now(dt.timezone.utc).date()
    hit = _ARCH.get(sym)
    if hit and hit[0] == day:
        return hit[1], hit[2]
    k = Hst.load_klines(sym, "1h")
    if k is None or not len(k):
        k = pd.DataFrame(columns=["open_time", "open", "high", "low", "close", "volume", "quote_volume"])
    k = k[["open_time", "open", "high", "low", "close", "volume", "quote_volume"]].astype(float)
    start = day - dt.timedelta(days=DAYS_BACK)
    met = PL.metrics(sym, {start + dt.timedelta(days=i) for i in range(DAYS_BACK)})
    if met is None:
        met = pd.DataFrame(columns=["t"] + PL.MCOLS)
    _ARCH[sym] = (day, k, met)
    return k, met


def load_coin(sym, czsym, cz_ohlcv, cz_oi, cz_ls):
    """1h-свечи и метрики: архив, а за часы, которых в архиве ещё нет, — Coinalyze."""
    k, met = archive(sym)
    last = k.open_time.max() if len(k) else -1
    tail = [{"open_time": b["t"] * 1000.0, "open": b["o"], "high": b["h"], "low": b["l"], "close": b["c"],
             "volume": b.get("v", 0) or 0, "quote_volume": (b.get("v", 0) or 0) * (b["h"] + b["l"] + b["c"]) / 3}
            for b in cz_ohlcv.get(czsym, []) if b["t"] * 1000 > last]
    if tail:
        k = pd.concat([k, pd.DataFrame(tail)], ignore_index=True)
    now_ms = time.time() * 1000
    k = k[k.open_time + H <= now_ms].sort_values("open_time").reset_index(drop=True)     # только закрытые свечи

    mlast = met.t.max() if len(met) else -1
    # OI: значение бара Coinalyze t — конец часа (сверено с архивом).
    # L/S: значение бара t — это L/S на НАЧАЛО часа (сверка l3_diag 21.11: L/S Coinalyze отставал от архива ровно на час),
    # поэтому L/S на закрытии свечи T берём из бара, который начинается в T. Если его ещё нет — берётся прошлый (как раньше).
    rows = [{"t": (b["t"] + 3300) * 1000.0, "oi": b["c"], "glob": np.nan}
            for b in cz_oi.get(czsym, []) if (b["t"] + 3300) * 1000 > mlast]
    rows += [{"t": b["t"] * 1000.0, "oi": np.nan, "glob": b.get("r") if b.get("r") is not None else np.nan}
             for b in cz_ls.get(czsym, []) if b["t"] * 1000 > mlast]
    if rows:
        met = pd.concat([met, pd.DataFrame(rows)], ignore_index=True)
    met = met.sort_values("t").reset_index(drop=True)
    return k, met


# ---------------- данные Binance напрямую (сервер, с 08.12.2026) ----------------
BN = os.environ.get("L3_SOURCE") == "binance"
FAPI = "https://fapi.binance.com"
CACHE_DIR = os.path.join(os.environ.get("DELTA_DATA") or os.path.expanduser("~/delta-data"), "l3_cache")
_bn_sess = requests.Session()


def bget(path, params=None):
    for i in range(4):
        try:
            r = _bn_sess.get(FAPI + path, params=params, timeout=20)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429):
                time.sleep(30 * (i + 1))
                continue
            if r.status_code == 400:
                return None
        except requests.RequestException:
            pass
        time.sleep(2 * (i + 1))
    return None


def bn_klines(sym, start_ms):
    rows = []
    while True:
        # 14.12: Binance берёт вес по запрошенному limit, а не по ответу: 1500 → 10 единиц, <100 → 1. На ежечасном
        # обновлении нужно 3 свечи — 371 монета × 10 = 3700 единиц выбивали лимит IP (2400/мин) у всех ботов.
        need = int((time.time() * 1000 - start_ms) // H) + 2
        lim = 99 if need < 99 else 1500
        j = bget("/fapi/v1/klines", {"symbol": sym, "interval": "1h", "startTime": int(start_ms), "limit": lim})
        if not j:
            break
        rows += [[float(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5]), float(x[7])] for x in j]
        if len(j) < lim:
            break
        start_ms = float(j[-1][0]) + H
    return pd.DataFrame(rows, columns=["open_time", "open", "high", "low", "close", "volume", "quote_volume"])


def bn_hist(path, field, sym, start_ms):
    """5-мин ряд (openInterestHist / globalLongShortAccountRatio) с start_ms, только точки ровно на часах."""
    out, t0 = [], int(start_ms)
    for _ in range(12):
        j = bget(path, {"symbol": sym, "period": "5m", "startTime": t0, "limit": 500})
        if not j:
            break
        out += [(float(x["timestamp"]), float(x[field])) for x in j if int(x["timestamp"]) % H == 0]
        if len(j) < 500:
            break
        t0 = int(j[-1]["timestamp"]) + 1
    return out


CACHE_VER = 2


def bn_coin(sym):
    """1h-свечи и метрики (OI, L/S всех аккаунтов — по часам): кэш на диске + хвост из API Binance."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{sym}.pkl")
    now_ms = time.time() * 1000
    k = met = None
    if os.path.exists(path):
        try:
            obj = pd.read_pickle(path)
            k, met = obj[0], obj[1]
            if len(obj) < 3 or obj[2] != CACHE_VER:      # 12.12: старый кэш с «застрявшими» незакрытыми свечами — с нуля
                k = met = None
        except Exception:  # noqa: BLE001
            k = met = None
    if met is not None and len(met) and now_ms - met.t.max() > 25 * 24 * H:     # API даёт метрики только за 30 дней
        k = met = None
    if met is None:
        day = dt.datetime.now(dt.timezone.utc).date()
        start = day - dt.timedelta(days=DAYS_BACK)
        m = PL.metrics(sym, {start + dt.timedelta(days=i) for i in range(DAYS_BACK)})
        met = (m[m.t % H == 0][["t", "oi", "glob"]].copy() if m is not None and len(m)
               else pd.DataFrame(columns=["t", "oi", "glob"]))
        k = bn_klines(sym, now_ms - DAYS_BACK * 24 * H)
    else:
        # 12.12: последние 3 свечи перекачиваем всегда — раньше незакрытая свеча попадала в кэш на 75-й секунде часа
        # и так и оставалась (максимум, минимум, закрытие и объём — за первую минуту), карта ликвидаций портилась
        last = k.open_time.max() if len(k) else now_ms - DAYS_BACK * 24 * H
        k = pd.concat([k[k.open_time < last - 2 * H], bn_klines(sym, last - 2 * H)], ignore_index=True)
    # 19.12: докачиваем с последнего часа, где есть И OI, И L/S (минус час с запасом). Раньше брали просто последний
    # час: если Binance в :01 уже отдал OI, но ещё не L/S (или наоборот), недостающая точка больше не докачивалась,
    # карта свечи пересчитывалась позже по другим данным — и сигнал INIT 14:00 пришёл только в 15:01 «с опозданием».
    full = met.dropna(subset=["oi", "glob"]) if len(met) else met
    mlast = (full.t.max() - H) if len(full) else now_ms - 29 * 24 * H
    oi = bn_hist("/futures/data/openInterestHist", "sumOpenInterest", sym, mlast + 1)
    ls = bn_hist("/futures/data/globalLongShortAccountRatio", "longShortRatio", sym, mlast + 1)
    if oi or ls:
        add = pd.merge(pd.DataFrame(oi, columns=["t", "oi"]), pd.DataFrame(ls, columns=["t", "glob"]), on="t", how="outer")
        met = pd.concat([met, add], ignore_index=True)
    cut = now_ms - (DAYS_BACK + 2) * 24 * H
    k = k[k.open_time >= cut].drop_duplicates("open_time", keep="last").sort_values("open_time").reset_index(drop=True)
    met = met[met.t >= cut].groupby("t", as_index=False).last().sort_values("t").reset_index(drop=True)  # не затирать NaN-ом
    k = k[k.open_time + H <= now_ms].reset_index(drop=True)                     # только закрытые свечи
    pd.to_pickle((k, met, CACHE_VER), path)                                     # и в кэш — тоже только закрытые
    return k, met


TOP_MAX, TAKER_MIN = 0.7, 1.4     # фильтр 09.12 (top_traders): крупные счета тоже в шортах ИЛИ агрессивные покупки


def bn_top(sym, t_ms):
    """L/S топ-трейдеров по счетам и taker buy/sell (5 мин) на момент t_ms — значения ровно на закрытии часа."""
    out = []
    for path, field in (("/futures/data/topLongShortAccountRatio", "longShortRatio"),
                        ("/futures/data/takerlongshortRatio", "buySellRatio")):
        j = bget(path, {"symbol": sym, "period": "5m", "startTime": int(t_ms - 15 * 60_000), "endTime": int(t_ms + 60_000),
                        "limit": 10}) or []
        v = [(int(x["timestamp"]), float(x[field])) for x in j if int(x["timestamp"]) <= t_ms]
        out.append(max(v)[1] if v else None)
    return out


def top_filter(hits):
    """Оставляет сигналы, где L/S крупных < 0,7 или покупки по рынку > 1,4. Остальные — в журнал «отсеян»."""
    keep = []
    for s, r in hits:
        top, tk = bn_top(s, r["t"])
        r["top"], r["taker"] = top, tk
        if (top is not None and top < TOP_MAX) or (tk is not None and tk > TAKER_MIN):
            keep.append((s, r))
        else:
            log(f"L3 {s}: отсеян фильтром топ-трейдеров (L/S крупных {top}, покупки/продажи {tk})")
            try:
                with open(os.path.join(os.path.dirname(CACHE_DIR), "l3_status.csv"), "a") as f:
                    f.write(f"{dt.datetime.now(KYIV):%d.%m %H:%M:%S},отсеян {s} @ {kyiv(r['t'])}: L/S крупных {top}, taker {tk}\n")
            except OSError:
                pass
    return keep


def bn_check(st):
    """Все монеты сразу после закрытия часа, данные Binance. Сигналы за последние 2 часа (повторов нет — st['sent'])."""
    t0 = time.time()
    coins = universe()
    follow(st, coins)

    def work(s):
        try:
            k, met = bn_coin(s)
            g = met.glob.dropna() if len(met) else []
            if len(g) and float(g.iloc[-1]) >= SCAN_LS:          # толпа не в шортах — карту не считаем (как раньше)
                return s, []
            return s, condition_series(k, met, coins[s]["cap"])
        except Exception as e:  # noqa: BLE001
            log(s, "ошибка:", repr(e))
            return s, []

    with ThreadPoolExecutor(4) as ex:
        res = dict(ex.map(work, sorted(coins)))
    hits = []
    for s, ser in res.items():
        if ser:
            hits += [(s, r) for r in fresh_hits(ser, 2)]
            seen_log(s, ser, 2)
    hits = top_filter([h for h in hits if f"{h[0]}@{int(h[1]['t'])}" not in st["sent"]])
    n = send_signals(st, coins, hits, "Binance")
    msg = (f"проверка Binance: монет {len(coins)}, посчитано карт {sum(1 for v in res.values() if v)}, сигналов {n}, "
           f"{time.time() - t0:.0f} с")
    log(msg)
    try:
        with open(os.path.join(os.path.dirname(CACHE_DIR), "l3_status.csv"), "a") as f:
            f.write(f"{dt.datetime.now(KYIV):%d.%m %H:%M:%S},{msg}\n")
    except OSError:
        pass
    persist(st, "l3: state (Binance)")


def condition_series(k, met, cap, hours=28):
    """Карта «14д» по той же модели, что в тесте (liq_cap.coin): по каждому из последних часов —
    шорты в пределах +10% и лонги в пределах −10% в % капы, L/S всех аккаунтов, цена."""
    if len(k) < 24 * 20 or met is None or len(met) < 100:
        return []
    o, h, l, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    v, qv, t = k.volume.to_numpy(float), k.quote_volume.to_numpy(float), k.open_time.to_numpy(float)
    n, c_now = len(k), c[-1]
    OI, LSA = PL.AsOf(met, "oi"), PL.AsOf(met, "glob")
    lo_g = math.log(np.nanmin(l[l > 0]) * 0.3)
    G = int((math.log(np.nanmax(h) * 3) - lo_g) / LM.STEP) + 2
    longs, shorts = np.zeros(G), np.zeros(G)
    dec = 0.5 ** (1 / (HL_DAYS * 24))
    lvl = np.exp(lo_g + (np.arange(G) + 0.5) * LM.STEP)
    gi = lambda p: min(G - 1, max(0, int((math.log(p) - lo_g) / LM.STEP)))
    prev, out = np.nan, []
    for i in range(n):
        if not (h[i] > 0 and l[i] > 0):
            continue
        oi = OI.at(t[i] + H, 2 * H)
        ih, il = gi(h[i]), gi(l[i])
        add = (oi - prev) if (np.isfinite(oi) and np.isfinite(prev) and oi > prev and v[i] > 0) else 0.0
        p = qv[i] / v[i] if v[i] > 0 else c[i]
        longs *= dec
        shorts *= dec
        shorts[:ih + 1] = 0
        longs[il:] = 0
        if add > 0:
            for L, wgt in LM.LEV.items():
                longs[gi(p * (1 - 1 / L + LM.MMR))] += add * wgt
                shorts[gi(p * (1 + 1 / L - LM.MMR))] += add * wgt
        if np.isfinite(oi) and oi > 0:
            for arr in (longs, shorts):
                s_ = arr.sum()
                if s_ > oi:
                    arr *= oi / s_
        if np.isfinite(oi):
            prev = oi
        if i < n - hours:
            continue
        px = c[i]
        mcap = cap * px / c_now
        ip = gi(px)
        up = (shorts * lvl)[ip + 1:gi(px * 1.10) + 1].sum() / mcap * 100
        dn = (longs * lvl)[gi(px * 0.90):ip].sum() / mcap * 100
        out.append({"t": t[i] + H, "px": px, "up": up, "dn": dn, "ls": LSA.at(t[i] + H, 2 * H), "mcap": mcap})
    return out


def is_on(r):
    return bool(np.isfinite(r["up"]) and np.isfinite(r["ls"]) and r["up"] >= UP_MIN and r["up"] > r["dn"]
                and r["ls"] < LS_MAX)


def btc_below_ma50():
    try:
        now = int(time.time())
        d = cz_history("ohlcv-history", ["BTCUSDT_PERP.A"], "daily", now - 70 * 86400, now).get("BTCUSDT_PERP.A", [])
        c = [b["c"] for b in d][:-1]                         # без текущего незакрытого дня
        if len(c) >= 50:
            return c[-1] < float(np.mean(c[-50:]))
    except Exception as e:  # noqa: BLE001
        log("BTC MA50:", e)
    return None


def has_spot(sym):
    try:
        b = Hst.base_asset(sym) + "USDT"
        r = Hst.get(Hst.S3, params={"prefix": f"data/spot/daily/klines/{b}/", "delimiter": "/", "max-keys": "1"})
        return r is not None and r.status_code == 200 and "<CommonPrefixes>" in r.text
    except Exception:  # noqa: BLE001
        return None


def fmt_price(x):
    if x >= 100:
        return f"{x:.2f}"
    if x >= 1:
        return f"{x:.4f}"
    d = max(4, -int(math.floor(math.log10(x))) + 3)
    return f"{x:.{d}f}"


# ---------------- вспышки фандинга ----------------
_HOURS = {}


def funding_hours(sym):
    """Интервал фандинга монеты (ч) — из месячного архива Binance за прошлый / позапрошлый месяц; нет — 4 ч."""
    if sym in _HOURS:
        return _HOURS[sym]
    hours = None
    m = dt.date.today().replace(day=1)
    for _ in range(2):
        m = (m - dt.timedelta(days=1)).replace(day=1)
        try:
            f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m:%Y-%m}.zip")
        except Exception as e:  # noqa: BLE001
            log("интервал фандинга", sym, e)
            f = None
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()]
            if len(f):
                hours = float(f.iloc[-1, 1])
                break
    _HOURS[sym] = hours or 4.0
    return _HOURS[sym]


def flashes_30d(sym, czsym, t_ms):
    """Сколько одиночных вспышек фандинга (≥ 0,02% за 8 ч, соседние выплаты < 0,015%) подтвердилось за 30 дней до t.
    Ставка выплаты — закрытие часового бара прогнозной ставки Coinalyze перед выплатой (как в live.py). None — нет данных."""
    try:
        hours = funding_hours(sym)
        bars = cz_history("predicted-funding-rate-history", [czsym], "1hour", t_ms / 1000 - 32 * 86400, t_ms / 1000)
        bars = {b["t"] * 1000: b.get("c") for b in bars.get(czsym, [])}
    except Exception as e:  # noqa: BLE001
        log("вспышки фандинга", sym, e)
        return None
    if not bars:
        return None
    step = int(hours * H)
    pays = []
    s_ = (int(t_ms) // step) * step
    while s_ > t_ms - 31 * 86400 * 1000:
        c = bars.get(s_ - H)
        if c is not None:
            pays.append((s_, c * 8 / hours))
        s_ -= step
    pays.sort()
    n = 0
    for i in range(1, len(pays) - 1):
        (_, a), (_, b), (tc, c) = pays[i - 1], pays[i], pays[i + 1]
        if b >= FLASH_X2 and a < FLASH_NORM and c < FLASH_NORM and t_ms - 30 * 86400 * 1000 < tc <= t_ms:
            n += 1
    return n


# ---------------- сопровождение открытых сделок ----------------
def follow(st, coins):
    opened = st.get("open", [])
    if not opened:
        return
    now = int(time.time())
    czs = [coins.get(p["sym"], {}).get("cz") or p.get("cz") for p in opened]
    bars = cz_history("ohlcv-history", [x for x in czs if x], "1hour", min(p["t"] for p in opened) / 1000 - 3600, now)
    keep, closed = [], []
    for p, czsym in zip(opened, czs):
        res, price = None, None
        tr, best, hold = p.get("trail"), p["px"], p.get("hold", TRAIL_H) if p.get("trail") else HOLD_H
        for b in bars.get(czsym, []):
            bt = b["t"] * 1000
            if bt < p["t"] or bt + H > now * 1000:
                continue
            tstop = best * (1 - TRAIL_CB / 100) if tr and best >= p["px"] * (1 + TRAIL_ACT / 100) else None
            if tstop and b["l"] <= tstop:                     # максимум берём по прошлым часам — внутри часа порядок неизвестен
                res, price = "подвижный стоп", min(tstop, b["o"])
            elif b["l"] <= p["sl"]:
                res, price = "стоп", p["sl"]
            elif not tr and b["h"] >= p["tp"]:
                res, price = "тейк", p["tp"]
            if res:
                break
            best = max(best, b["h"])
        if not res and now * 1000 >= p["t"] + hold * H:
            last = [b for b in bars.get(czsym, []) if b["t"] * 1000 + H <= now * 1000]
            if last:
                res, price = "время", last[-1]["c"]
        if not res:
            keep.append(p)
            continue
        closed.append((p, res, price))
    st["open"] = keep
    for p, res, price in closed:
        pnl = (price / p["px"] - 1) * 100 - 0.1
        icon = {"тейк": "✅", "подвижный стоп": "✅", "стоп": "🛑", "время": "⏱"}[res]
        what = {"тейк": f"тейк +{p.get('take', TAKE):g}%", "стоп": f"стоп −{STOP:g}%",
                "подвижный стоп": f"подвижный стоп (откат {TRAIL_CB:g}% от максимума)",
                "время": f"прошло {p.get('hold', TRAIL_H) // 24 if p.get('trail') else 7} дней — закрыть по рынку"}[res]
        tg(f"{icon} L3 · {p['sym']} — {what}\n"
           f"Вход {kyiv(p['t'])} по {fmt_price(p['px'])} → {fmt_price(price)}: {pnl:+.1f}% (с комиссией)\n"
           f"Слот освободился. Открыто сделок L3: {len(keep)}")
        journal({"время (Киев)": kyiv(now * 1000), "событие": res, "монета": p["sym"], "цена": fmt_price(price),
                 "итог %": round(pnl, 2)})


# ---------------- главный проход ----------------
SHORT_UP, SHORT_LS, SHORT_MAX = 1.0, 1.0, 15   # короткий список: сверху ≥1% и L/S < 1,0, до 15 монет (l3_shortlist: ловит 74% сигналов сразу против 67% при 1,5%)
SCAN_LS = 1.0                      # полная проверка считает карту по монетам с L/S < 1,0 (сигнал всё равно только < 0,8)
PUSH = os.environ.get("PUSH_STATE") == "1"


def new_state():
    st = load_json(STATE_FILE, {})
    for k_, v in (("open", []), ("last_on", {}), ("sent", [])):
        st.setdefault(k_, v)
    return st


def persist(st, msg="l3: state"):
    """Сохранить состояние и журнал и сразу отправить в репозиторий (бот теперь работает часами)."""
    st["last_run"] = dt.datetime.now(KYIV).strftime("%d.%m.%Y %H:%M")
    save_json(STATE_FILE, st)
    if TEST or not PUSH:
        return
    import subprocess
    files = [f for f in (STATE_FILE, SIGNALS_FILE, UNI_FILE) if os.path.exists(f)]
    sh = lambda *c: subprocess.run(list(c), capture_output=True, text=True)
    sh("git", "config", "user.name", "delta-bot")
    sh("git", "config", "user.email", "delta-bot@users.noreply.github.com")
    sh("git", "add", *files)
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        return
    sh("git", "commit", "-m", msg)
    for i in range(4):
        if sh("git", "pull", "--rebase", "-X", "theirs").returncode == 0 and sh("git", "push").returncode == 0:
            return
        sh("git", "rebase", "--abort")
        time.sleep(5 * (i + 1))
    log("не удалось отправить состояние в репозиторий")
    tg("⚠️ L3 бот: не удалось сохранить журнал в репозиторий (сигналы при этом приходят)")


def seen_log(s, ser, last_n, force=False):
    """Что бот видел по монете, близкой к сигналу (для разбора пропусков): сверху / снизу % капы, L/S, по последним часам."""
    if not ser:
        return
    tail = ser[-last_n:]
    if not force and not any(np.isfinite(r["up"]) and r["up"] >= 2.0 and np.isfinite(r["ls"]) and r["ls"] < 0.9 for r in tail):
        return
    parts = [f"{kyiv(int(r['t']))[-5:]} {r['up']:.2f}/{r['dn']:.2f}/{r['ls']:.3f}{' ✔' if is_on(r) else ''}" for r in tail]
    log(f"  видел {s} (сверху/снизу/L/S): " + " · ".join(parts))


def fresh_hits(ser, last_n):
    """Свежие срабатывания L3 в последних last_n закрытых часах ряда."""
    out = []
    for j in range(len(ser) - last_n, len(ser)):
        if j < 24 or not is_on(ser[j]):
            continue
        if any(is_on(ser[x]) for x in range(j - 24, j)):
            continue
        out.append(ser[j])
        break
    return out


def send_signals(st, coins, hits, source):
    """hits: [(монета, строка ряда)]. Отправка, журнал, слоты. Повторов нет (ключ монета@свеча)."""
    busy = {p["sym"] for p in st["open"]}
    btc_low, n = None, 0
    for s, r in sorted(hits, key=lambda x: -x[1]["up"]):
        key = f"{s}@{int(r['t'])}"
        if key in st["sent"]:
            continue
        if btc_low is None:
            btc_low = btc_below_ma50()
        spot = has_spot(s)
        late_min = int((time.time() * 1000 - r["t"]) / 60000)
        nfl = flashes_30d(s, coins[s]["cz"], r["t"])
        flash = nfl is not None and nfl >= FLASH_N
        hold = FLASH_H if flash else TRAIL_H
        px, act, sl = r["px"], r["px"] * (1 + TRAIL_ACT / 100), r["px"] * (1 - STOP / 100)
        taken = s not in busy
        if s in busy:
            head, note = "⚪️", "По монете уже открыта сделка L3 — по правилам пропускаем."
        else:
            head, note = "🟢", (f"На сделку ¼ депозита (целый слот из {SLOTS})" if flash else "На сделку ⅛ депозита (полслота)") + ". 🤖 Торгующий бот входит сам через ~1,5 мин."
        late_txt = ""
        if late_min > 15:
            late_txt = (f" (С ОПОЗДАНИЕМ — свеча закрылась {late_min // 60} ч {late_min % 60} мин назад, проверь цену)"
                        if late_min >= 60 else f" (С ОПОЗДАНИЕМ — свеча закрылась {late_min} мин назад, проверь цену)")
        flash_line = ([f"⚡️⚡️⚡️ Вспышек фандинга за 30д: {nfl} — сильный сигнал, целый слот"] if flash else
                      [f"Вспышек фандинга за 30д: {nfl}" if nfl is not None else "Вспышки фандинга: нет данных (считаем обычным)"])
        lines = [f"{head} L3 ЛОНГ · {s}" + (" ⚡️⚡️⚡️" if flash else "") + late_txt,
                 f"Свеча закрылась: {kyiv(r['t'])} (Киев)",
                 f"Цена закрытия: {fmt_price(px)} — вход по рынку",
                 f"Стоп −{STOP:g}%: {fmt_price(sl)}",
                 f"Тейка нет. Подвижный стоп: после {fmt_price(act)} (+{TRAIL_ACT:g}%) — откат {TRAIL_CB:g}% от максимума",
                 f"Не сработало до {kyiv(r['t'] + hold * H)} — закрыть по рынку",
                 f"(если вошла по другой цене — считай от своей: стоп −{STOP:g}%, включение +{TRAIL_ACT:g}%)",
                 "",
                 f"Шортовых ликвидаций до +10%: {r['up']:.1f}% капы, лонговых до −10%: {r['dn']:.1f}%",
                 f"Толпа (все аккаунты) L/S: {r['ls']:.2f} · капа ~${r['mcap'] / 1e6:.0f}M",
                 *([f"Крупные счета L/S: {r['top']:.2f}" + (f" · покупки/продажи по рынку: {r['taker']:.2f}" if r.get('taker') else "")]
                   if r.get("top") is not None else []),
                 f"Спот на Binance: {'есть' if spot else 'нет' if spot is not None else '?'}"]
        lines += flash_line
        if btc_low is not None:
            lines.append("BTC ниже MA50" if btc_low else "BTC выше MA50")
        lines += ["", note]
        if tg("\n".join(lines)):
            n += 1
            st["sent"] = (st["sent"] + [key])[-500:]
            if taken:
                st["open"].append({"sym": s, "cz": coins[s]["cz"], "t": int(r["t"]), "px": px, "tp": act, "sl": sl, "trail": True, "flash": flash, "hold": hold})
                if MODE == "live":
                    TQ.emit("L3", s, "BUY", ref=r["px"], sl_pct=STOP, flash=flash,
                            trail={"activate_pct": TRAIL_ACT, "callback": TRAIL_CB}, close_at=int(r["t"] / 1000) + hold * 3600,
                            candle=int(r["t"] / 1000), note=source)
                busy.add(s)
            journal({"время (Киев)": kyiv(r["t"]), "событие": "сигнал" if taken else "пропуск", "монета": s,
                     "цена": fmt_price(px), "тейк": f"подв. {fmt_price(act)}", "стоп": fmt_price(sl),
                     "сверху %капы": round(r["up"], 2), "снизу %капы": round(r["dn"], 2), "L/S все": round(r["ls"], 3),
                     "капа $M": round(r["mcap"] / 1e6, 1), "слоты заняты": len(st["open"]),
                     "BTC ниже MA50": btc_low, "спот": spot, "проверка": source, "пришёл через, мин": late_min})
    return n


def full_check(st):
    """Полная (страховочная) проверка всех монет за последние 4 закрытых часа + сопровождение сделок.
    Возвращает короткий список для быстрой проверки после закрытия следующей свечи."""
    coins = universe()
    follow(st, coins)
    # предфильтр «вчерашняя толпа < 1,3» убран 30.11: после пампа толпа переворачивается в шорты внутри дня
    # (BULLA, PORTAL, EVAA 27–29.11 были пропущены). Отбор — только по текущему L/S из Coinalyze (< 1,0).
    cand = sorted(coins)
    now = int(time.time())
    cz_ls = cz_history("long-short-ratio-history", [coins[s]["cz"] for s in cand], "1hour", now - 30 * 3600, now)
    fin = []
    for s in cand:
        h_ = cz_ls.get(coins[s]["cz"], [])                 # последний бар = L/S на начало текущего часа (самый свежий)
        if h_ and h_[-1].get("r") is not None and h_[-1]["r"] < SCAN_LS:
            fin.append(s)
    czf = [coins[s]["cz"] for s in fin]
    cz_ohlcv = cz_history("ohlcv-history", czf, "1hour", now - 3 * 86400, now)
    cz_oi = cz_history("open-interest-history", czf, "1hour", now - 3 * 86400, now, convert_to_usd="false")

    def work(s):
        try:
            k, met = load_coin(s, coins[s]["cz"], cz_ohlcv, cz_oi, cz_ls)
            return s, condition_series(k, met, coins[s]["cap"])
        except Exception as e:  # noqa: BLE001
            log(s, "ошибка:", repr(e))
            return s, []

    with ThreadPoolExecutor(3) as ex:
        res = dict(ex.map(work, fin))
    hits, near = [], []
    for s, ser in res.items():
        if ser:
            near.append((s, ser[-1]))
            hits += [(s, r) for r in fresh_hits(ser, 4)]
            seen_log(s, ser, 4)
    n = send_signals(st, coins, hits, "страховка")
    short = [s for s, r in sorted(near, key=lambda x: -(x[1]["up"] if np.isfinite(x[1]["up"]) else -1))
             if np.isfinite(r["up"]) and r["up"] >= SHORT_UP and np.isfinite(r["ls"]) and r["ls"] < SHORT_LS][:SHORT_MAX]
    log(f"полная проверка: монет {len(cand)}, L/S<{SCAN_LS} сейчас {len(fin)}, "
        f"сигналов {n}, короткий список: {' '.join(short) or '—'}")
    persist(st, "l3: state (полная проверка)")
    return coins, short, near, len(fin)


def fast_check(st, coins, short, close_ms, deadline):
    """Сразу после закрытия свечи: только монеты короткого списка. Ждём, пока Coinalyze отдаст закрытый час."""
    if not short:
        return
    czs = {coins[s]["cz"]: s for s in short if s in coins}
    want = close_ms // 1000 - 3600              # бар закрывшегося часа (время начала часа)
    while True:
        now = int(time.time())
        oh = cz_history("ohlcv-history", list(czs), "1hour", now - 3 * 86400, now)
        oi = cz_history("open-interest-history", list(czs), "1hour", now - 3 * 86400, now, convert_to_usd="false")
        ls = cz_history("long-short-ratio-history", list(czs), "1hour", now - 30 * 3600, now)
        ready = [c for c in czs if all(any(b["t"] == want for b in d.get(c, [])) for d in (oh, oi, ls))]
        fresh_ls = [c for c in ready if any(b["t"] == want + 3600 for b in ls.get(c, []))]   # L/S на момент закрытия
        if len(fresh_ls) == len(czs) or time.time() > deadline:
            break
        log(f"Coinalyze ещё не отдал закрытый час / свежий L/S по {len(czs) - len(fresh_ls)} монетам — жду")
        time.sleep(60)
    if len(fresh_ls) < len(ready):
        log(f"свежего L/S нет по {len(ready) - len(fresh_ls)} монетам — для них L/S на час старше")
    hits = []
    for c in ready:
        s = czs[c]
        try:
            k, met = load_coin(s, c, oh, oi, ls)
            ser = condition_series(k, met, coins[s]["cap"])
            seen_log(s, ser, 1, force=True)
            if ser and int(ser[-1]["t"]) == close_ms:
                hits += [(s, r) for r in fresh_hits(ser, 1)]
        except Exception as e:  # noqa: BLE001
            log(s, "ошибка:", repr(e))
    n = send_signals(st, coins, hits, "быстрая")
    log(f"быстрая проверка свечи {kyiv(close_ms)}: монет {len(ready)} из {len(czs)}, сигналов {n}")
    if n:
        persist(st)


def sleep_until(ts):
    while time.time() < ts:
        time.sleep(min(30, max(1, ts - time.time())))


def main():
    st = new_state()
    if TEST:
        coins, short, near, nfin = full_check(st)
        near.sort(key=lambda x: -x[1]["up"])
        txt = [f"L3 бот работает. Проверено монет: {len(coins)}, с L/S < {SCAN_LS} сейчас: {nfin}.",
               f"Открытых сделок по журналу: {len(st['open'])}.",
               f"Короткий список для быстрой проверки: {', '.join(short) or 'пусто'}", "",
               "Ближе всего к сигналу (нужно сверху ≥3% капы, больше, чем снизу, и L/S < 0,8):"]
        for s, r in near[:8]:
            txt.append(f"• {s}: сверху {r['up']:.1f}%, снизу {r['dn']:.1f}%, L/S {r['ls']:.2f}")
        tg("\n".join(txt))
        return
    started = time.time()
    run_for = float(os.environ.get("RUN_HOURS", "5.0")) * 3600
    if BN:
        bn_check(st)                                           # при старте: заполнить кэш и проверить последние часы
        while time.time() - started < run_for:
            close = (int(time.time() // 3600) + 1) * 3600
            sleep_until(close + 75)                            # свеча закрыта, точки OI и L/S на закрытии появились
            bn_check(st)
            sleep_until(close + 600)                           # 10.12 IOTX: Binance иногда публикует точки OI/L/S часа
            bn_check(st)                                       # с задержкой — сигнал пришёл через час; повтор через 10 мин
        persist(st)
        return
    coins, short, _, _ = full_check(st)                      # при старте: страховка и короткий список
    last_close = None
    while time.time() - started < run_for:
        nxt = (int(time.time() // 3600) + 1) * 3600            # ближайшее закрытие часовой свечи
        close = nxt
        # если полная проверка затянулась за закрытие часа — не пропускаем этот час, проверяем его сразу
        if last_close is not None and last_close + 3600 < nxt and time.time() < last_close + 3600 + 40 * 60:
            close = last_close + 3600
        last_close = close
        four = (close // 3600) % 4 == 0                        # закрывается и 4h-свеча: дельта-бот работает :00–:15
        at = close + (17 if four else 3) * 60
        sleep_until(at)
        fast_check(st, coins, short, close * 1000, deadline=at + 8 * 60)   # короткий список
        coins, short, _, _ = full_check(st)                    # сразу за ней — все монеты (страховка)
    persist(st)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        tg("⚠️ L3 бот: ошибка запуска\n" + traceback.format_exc()[-800:])
        sys.exit(1)
