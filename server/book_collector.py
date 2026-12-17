"""
Сбор живого стакана и ликвидаций Binance (сервер в Токио). СДЕЛОК НЕ ДЕЛАЕТ, ключ не нужен (только публичные данные).

Зачем: в архиве Binance стакан есть только суммами (±1…5%), стен там не видно. Копим свою историю, чтобы через 2–4 недели
проверить: ставят/снимают ли стены перед пампом и дампом, что происходит с ликвидациями во время каскадов.

Три слоя:
  1) «широкий»: все USDT-фьючерсы, снимок стакана (500 уровней) раз в ~15 мин → суммы заявок до 0,5/1/2/5/10 %,
     самая крупная заявка с каждой стороны. Делается REST-запросами, медленно, вне окна :59–:02 (там работают боты);
  2) «горячий»: до 40 монет с аномальным оборотом (сутки ≥ 1,8× обычного дня или цена ±15 %), живой стакан 20 уровней
     каждые 0,5 с через websocket. Пишем снимок раз в 10 с и каждое событие «стена появилась / сняли / съели»;
     монета остаётся горячей 24 ч после последней аномалии;
  3) ликвидации: поток всех принудительных ликвидаций (Binance отдаёт по каждой монете не больше одной в секунду —
     крупнейшую за эту секунду).
Файлы: delta-data/book/ГГГГ-ММ-ДД_{wide,hot,walls,liq}.csv.gz (дата UTC). Следит за диском: старые дни удаляются,
если свободно меньше 4 ГБ или папка больше 10 ГБ. Состояние — delta-data/book_state.json (его проверяет сторож).
"""

import collections
import csv
import gzip
import io
import json
import os
import shutil
import statistics
import threading
import time
import traceback

import websocket

import common
from common import DATA, FAPI, S, tg

ERRS = collections.deque(maxlen=8)


def log(*a):
    common.log(*a)
    ERRS.append(time.strftime("%d %H:%M:%S ") + " ".join(str(x) for x in a)[:300])

BOOK = os.path.join(DATA, "book")
STATE = os.path.join(DATA, "book_state.json")
os.makedirs(BOOK, exist_ok=True)
WS_URL = "wss://fstream.binance.com/stream"

WIDE_CYCLE = 15 * 60          # полный круг по всем монетам, с
HOT_MAX = 40
HOT_RATIO, HOT_MOVE, HOT_KEEP = 1.8, 15.0, 24 * 3600
THIN_MAX, THIN_ASK, THIN_WALL, THIN_HIST = 20, 0.8, 0.7, 288   # 17.12: тонкий стакан — отдельные 20 мест
THIN_FILE = os.path.join(DATA, "thin_watch.csv")
_thin_hist = collections.defaultdict(lambda: collections.deque(maxlen=THIN_HIST))   # sym -> (ask2, стена/медиана)
_thin_until, _thin_score = {}, {}
HOT_SNAP = 10                 # снимок горячего стакана раз в 10 с
WALL_X, WALL_MIN, WALL_NEAR = 5.0, 3000.0, 3.0   # стена: ≥5× медианного уровня, ≥$3000, в пределах 3 % от цены
DISK_FREE_MIN_GB, BOOK_MAX_GB = 4.0, 10.0

COLS = {
    "wide": ["t", "sym", "mid", "spread_bp", "bid_reach_pct", "ask_reach_pct"]
            + [f"{s}{d}" for d in ("0.5", "1", "2", "5", "10") for s in ("bid", "ask")]
            + ["bid_wall", "bid_wall_pct", "bid_med", "ask_wall", "ask_wall_pct", "ask_med"],
    "hot": ["t", "sym", "mid", "bids", "asks"],
    "walls": ["t", "sym", "side", "event", "price", "dist_pct", "notional", "life_s", "mid"],
    "liq": ["t", "sym", "side", "price", "avg_price", "qty", "notional", "status"],
}

buf = {k: [] for k in COLS}
lock = threading.Lock()
st = {"wide_coins": 0, "wide_last_cycle_min": None, "hot": [], "ws_ok": False, "ws_msgs": 0,
      "liq_today": 0, "walls_today": 0, "day": None, "book_mb": 0, "disk_free_gb": None, "started": time.time()}


def rows(kind, rs):
    with lock:
        buf[kind].extend(rs)


def utc_day(t=None):
    return time.strftime("%Y-%m-%d", time.gmtime(t or time.time()))


def flush():
    with lock:
        data = {k: v for k, v in buf.items() if v}
        for k in data:
            buf[k] = []
    for kind, rs in data.items():
        path = os.path.join(BOOK, f"{utc_day()}_{kind}.csv.gz")
        new = not os.path.exists(path)
        s = io.StringIO()
        w = csv.writer(s)
        if new:
            w.writerow(COLS[kind])
        w.writerows(rs)
        with gzip.open(path, "at", compresslevel=6) as f:      # каждый сброс — отдельный кусок gzip, читается целиком
            f.write(s.getvalue())


def disk_guard():
    files = sorted(os.listdir(BOOK))
    total = sum(os.path.getsize(os.path.join(BOOK, f)) for f in files)
    free = shutil.disk_usage(BOOK).free
    today = utc_day()
    # сначала удаляем самые тяжёлые (горячий стакан) старых дней, потом остальное
    order = [f for f in files if "_hot" in f] + [f for f in files if "_hot" not in f]
    for f in order:
        if free / 1e9 >= DISK_FREE_MIN_GB and total / 1e9 <= BOOK_MAX_GB:
            break
        if f.startswith(today):
            continue
        p = os.path.join(BOOK, f)
        sz = os.path.getsize(p)
        os.remove(p)
        total -= sz
        free += sz
        log("стакан: удалён старый файл", f)
    st.update(book_mb=round(total / 1e6), disk_free_gb=round(free / 1e9, 1))


def save_state():
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(dict(st, hot=sorted(st["hot"]), log=list(ERRS)), f, ensure_ascii=False)
    os.replace(tmp, STATE)


# ---------------------------------------------------------------- REST (широкий слой и выбор горячих)

def rest(path, params=None):
    """Медленный вежливый запрос: если вес за минуту большой — ждём (торгующим ботам вес нужнее)."""
    for i in range(3):
        try:
            r = S.get(FAPI + path, params=params, timeout=15)
            used = int(r.headers.get("X-MBX-USED-WEIGHT-1M", 0) or 0)
            if used > 700:                           # лимит IP 2400/мин общий с ботами — уступаем им с запасом
                time.sleep(30)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (418, 429):
                log("стакан: Binance просит притормозить", r.status_code)
                time.sleep(120 * (i + 1))
                continue
            return None
        except Exception as e:                       # noqa: BLE001
            log("стакан: ошибка запроса", path, e)
            time.sleep(5)
    return None


def busy_window():
    """:59:00–:03:30 — выплаты фандинга, L3, поиск сигналов, вход сделок; :09:30–:13:00 — повторная проверка L3
    (10.12: в это время ловили 429 «слишком много запросов» — общий лимит IP с торгующим ботом). REST не трогаем."""
    t = time.gmtime()
    s = t.tm_min * 60 + t.tm_sec
    return s >= 59 * 60 or s < 210 or 570 <= s < 780


def pace(sec):
    end = time.time() + sec
    while time.time() < end or busy_window():
        time.sleep(0.5)


def symbols():
    info = rest("/fapi/v1/exchangeInfo") or {}
    return [s["symbol"] for s in info.get("symbols", [])
            if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"]


def summarize(sym, j, t):
    bids = [(float(p), float(q)) for p, q in j.get("bids", [])]
    asks = [(float(p), float(q)) for p, q in j.get("asks", [])]
    if not bids or not asks:
        return None
    bb, ba = bids[0][0], asks[0][0]
    mid = (bb + ba) / 2
    row = [t, sym, f"{mid:.8g}", round((ba - bb) / mid * 1e4, 2),
           round((mid - bids[-1][0]) / mid * 100, 2), round((asks[-1][0] - mid) / mid * 100, 2)]
    for d in (0.5, 1, 2, 5, 10):
        nb = sum(p * q for p, q in bids if p >= mid * (1 - d / 100))
        na = sum(p * q for p, q in asks if p <= mid * (1 + d / 100))
        row += [round(nb), round(na)]
    for side in (bids, asks):
        near = [(p, p * q) for p, q in side if abs(p - mid) / mid <= 0.05]
        if near:
            p, n = max(near, key=lambda x: x[1])
            row += [round(n), round(abs(p - mid) / mid * 100, 2), round(statistics.median(x[1] for x in near))]
        else:
            row += ["", "", ""]
    return row


def baselines(syms):
    """Обычный дневной оборот монеты: медиана 7 прошлых суток (дневные свечи)."""
    out = {}
    for s in syms:
        pace(0.4)
        k = rest("/fapi/v1/klines", {"symbol": s, "interval": "1d", "limit": 8}) or []
        qv = [float(x[7]) for x in k[:-1]]
        if len(qv) >= 3:
            out[s] = statistics.median(qv)
    return out


PUMPS = os.path.join(DATA, "pumps.csv")
_pumped = {}
try:                                             # после перезапуска не записывать те же пампы повторно
    import datetime as _dt
    for _r in csv.reader(open(PUMPS)):
        try:
            _pumped[_r[1]] = _dt.datetime.strptime(_r[0], "%d.%m.%Y %H:%M").replace(tzinfo=common.KYIV).timestamp()
        except (ValueError, IndexError):
            pass
except OSError:
    pass


def pump_journal(tk, base):
    """Журнал пампов (10.12): монета выросла на ≥30% от минимума последних 24 ч — записываем один раз в 48 ч.
    Это база для поиска признаков пампа по НАШИМ живым данным (стакан, стены, ликвидации), которых нет в архивах."""
    now = time.time()
    new = []
    for x in tk:
        s = x["symbol"]
        try:
            lo, last, hi = float(x["lowPrice"]), float(x["lastPrice"]), float(x["highPrice"])
        except (KeyError, ValueError):
            continue
        if lo <= 0 or hi / lo < 1.30 or now - _pumped.get(s, 0) < 48 * 3600:
            continue
        _pumped[s] = now
        new.append([common.kyiv(int(now * 1000), "%d.%m.%Y %H:%M"), s, f"{lo:g}", f"{hi:g}", f"{last:g}",
                    round((hi / lo - 1) * 100, 1), round(float(x.get("priceChangePercent") or 0), 1),
                    round(float(x.get("quoteVolume") or 0)), round(float(x.get("quoteVolume") or 0) / base[s], 2)
                    if base.get(s) else ""])
    if new:
        first = not os.path.exists(PUMPS)
        with open(PUMPS, "a", newline="") as f:
            w = csv.writer(f)
            if first:
                w.writerow(["замечен (Киев)", "монета", "мин 24ч", "макс 24ч", "цена", "от мин до макс %",
                            "за 24ч %", "оборот 24ч $", "оборот к обычному дню"])
            w.writerows(new)
        st["pumps_today"] = st.get("pumps_today", 0) + len(new)


def thin_check(r):
    """17.12 (разбор пампов по своему стакану): перед пампом продаж до +2% на ~20% меньше обычного для монеты,
    а стены продавца на ~30% меньше. Такие монеты тоже пишем «горячими» (стены по заявкам) 24 ч — чтобы видеть,
    съедают ли стены или их снимают ДО старта. Обычное для монеты — медиана последних ~3 суток широкого среза."""
    try:
        sym, ask2 = r[1], float(r[11])
        wall = float(r[19]) / float(r[21]) if r[19] != "" and r[21] not in ("", 0) and float(r[21]) > 0 else None
    except (ValueError, IndexError, ZeroDivisionError):
        return
    h = _thin_hist[sym]
    if len(h) >= 48 and wall is not None:
        a_med = statistics.median(x[0] for x in h)
        w_med = statistics.median(x[1] for x in h if x[1] is not None) if any(x[1] is not None for x in h) else None
        if a_med > 0 and w_med and ask2 < THIN_ASK * a_med and wall < THIN_WALL * w_med:
            now = time.time()
            if _thin_until.get(sym, 0) < now:
                first = not os.path.exists(THIN_FILE)
                with open(THIN_FILE, "a", newline="") as f:
                    w = csv.writer(f)
                    if first:
                        w.writerow(["замечен (Киев)", "t", "монета", "цена", "продажи до +2% к обычному",
                                    "стена продавца к обычной"])
                    w.writerow([common.kyiv(int(now * 1000), "%d.%m.%Y %H:%M"), int(now * 1000), sym, r[2],
                                round(ask2 / a_med, 2), round(wall / w_med, 2)])
            _thin_until[sym] = now + HOT_KEEP
            _thin_score[sym] = ask2 / a_med
    h.append((ask2, wall))


def pick_hot(base, hot_until, syms):
    tk = rest("/fapi/v1/ticker/24hr") or []
    try:
        pump_journal(tk, base)
    except Exception:                                    # noqa: BLE001
        log("журнал пампов: ошибка\n" + traceback.format_exc()[-300:])
    now = time.time()
    cand = []
    for x in tk:
        s = x["symbol"]
        if s not in base or s not in syms or base[s] <= 0:
            continue
        ratio = float(x["quoteVolume"]) / base[s]
        move = abs(float(x["priceChangePercent"]))
        if ratio >= HOT_RATIO or move >= HOT_MOVE:
            hot_until[s] = now + HOT_KEEP
            cand.append((ratio, s))
    for s in [s for s, u in hot_until.items() if u < now]:
        hot_until.pop(s)
    ratio_of = dict((s, r) for r, s in cand)
    live = sorted(hot_until, key=lambda s: -ratio_of.get(s, 0))
    out = set(live[:HOT_MAX])
    for s in [s for s, u in _thin_until.items() if u < now]:
        _thin_until.pop(s)
        _thin_score.pop(s, None)
    thin = sorted((s for s in _thin_until if s in syms and s not in out), key=lambda s: _thin_score.get(s, 1))
    st["thin"] = thin[:THIN_MAX]
    return out | set(thin[:THIN_MAX])


def rest_loop(ws):
    time.sleep(180)                  # после обновления кода L3 заполняет кэш — не мешаем ему (429 при старте 10.12)
    syms, base, hot_until = [], {}, {}
    sym_t = base_day = 0
    last_hot = 0
    while True:
        try:
            if time.time() - sym_t > 6 * 3600 or not syms:
                syms = symbols() or syms
                sym_t = time.time()
            if base_day != utc_day() or not base:
                base = baselines(syms) or base
                base_day = utc_day()
            c0 = time.time()
            gap = WIDE_CYCLE * 0.75 / max(len(syms), 1)
            for s in list(syms):
                pace(gap)
                j = rest("/fapi/v1/depth", {"symbol": s, "limit": 500})
                if j:
                    r = summarize(s, j, int(time.time() * 1000))
                    if r:
                        rows("wide", [r])
                        thin_check(r)
                if time.time() - last_hot > 300:
                    ws.set_hot(pick_hot(base, hot_until, set(syms)))
                    last_hot = time.time()
            st.update(wide_coins=len(syms), wide_last_cycle_min=round((time.time() - c0) / 60, 1))
            pace(max(0, WIDE_CYCLE - (time.time() - c0)))
        except Exception:                                # noqa: BLE001
            log("стакан: ошибка широкого слоя\n" + traceback.format_exc())
            time.sleep(60)


# ---------------------------------------------------------------- websocket (горячий стакан и ликвидации)

class Live:
    def __init__(self):
        self.want, self.subbed = set(), set()
        self.book = {}                 # sym -> (t, bids, asks)
        self.walls = collections.defaultdict(dict)    # (sym, side) -> {price: (notional, first_t)}
        self.app = None
        self.mlock = threading.Lock()
        self.slock = threading.Lock()

    def set_hot(self, syms):
        with self.mlock:
            self.want = set(syms)
        st["hot"] = list(syms)
        self.sync()

    def send(self, method, streams):
        for i in range(0, len(streams), 50):
            try:
                self.app.send(json.dumps({"method": method, "params": streams[i:i + 50], "id": int(time.time())}))
            except Exception as e:                       # noqa: BLE001
                log("стакан: websocket send", e)
                return False
            time.sleep(0.3)
        return True

    def sync(self):
        with self.slock:
            self._sync()

    def _sync(self):
        if not self.app or not st["ws_ok"]:
            return
        with self.mlock:
            add = sorted(self.want - self.subbed)
            rem = sorted(self.subbed - self.want)
        if rem and self.send("UNSUBSCRIBE", [f"{s.lower()}@depth20@500ms" for s in rem]):
            self.subbed -= set(rem)
            for s in rem:
                self.book.pop(s, None)
                self.walls.pop((s, "bid"), None)
                self.walls.pop((s, "ask"), None)
        if add and self.send("SUBSCRIBE", [f"{s.lower()}@depth20@500ms" for s in add]):
            self.subbed |= set(add)

    def on_open(self, app):
        st["ws_ok"] = True
        self.subbed = set()
        threading.Thread(target=self.sync, daemon=True).start()
        log("стакан: websocket подключён")

    def on_close(self, app, *a):
        st["ws_ok"] = False

    def on_message(self, app, msg):
        st["ws_msgs"] += 1
        try:
            m = json.loads(msg)
        except ValueError:
            return
        d = m.get("data")
        if not d:
            return
        if d.get("e") == "forceOrder":
            o = d["o"]
            q = float(o.get("z") or o.get("q") or 0)
            ap = float(o.get("ap") or o.get("p") or 0)
            # SELL = принудительно закрыли лонг, BUY = шорт
            rows("liq", [[int(o.get("T") or d.get("E")), o["s"], o["S"], o["p"], o.get("ap"), q, round(q * ap), o.get("X")]])
            st["liq_today"] += 1
        elif d.get("e") == "depthUpdate":
            self.on_depth(d)

    def on_depth(self, d):
        s, t = d["s"], int(d["E"])
        bids = [(float(p), float(q)) for p, q in d.get("b", []) if float(q) > 0]
        asks = [(float(p), float(q)) for p, q in d.get("a", []) if float(q) > 0]
        if not bids or not asks:
            return
        mid = (bids[0][0] + asks[0][0]) / 2
        prev = self.book.get(s)
        self.book[s] = (t, bids, asks)
        if not prev or t // (HOT_SNAP * 1000) != prev[0] // (HOT_SNAP * 1000):
            rows("hot", [[t, s, f"{mid:.8g}", ";".join(f"{p:g}:{q:g}" for p, q in bids),
                          ";".join(f"{p:g}:{q:g}" for p, q in asks)]])
        for side, lv in (("bid", bids), ("ask", asks)):
            self.walls_step(s, side, lv, mid, t, bids[0][0], asks[0][0])

    def walls_step(self, s, side, lv, mid, t, bb, ba):
        med = statistics.median(p * q for p, q in lv)
        edge = lv[-1][0]                     # дальний видимый уровень
        cur = {p: p * q for p, q in lv}
        big = {p: n for p, n in cur.items() if n >= WALL_X * med and n >= WALL_MIN and abs(p - mid) / mid * 100 <= WALL_NEAR}
        known = self.walls[(s, side)]
        out = []
        for p, (n0, t0) in list(known.items()):
            n = cur.get(p, 0)
            if n >= 0.3 * n0:
                continue
            if (side == "bid" and bb < p) or (side == "ask" and ba > p):
                ev = "съели"                 # цена прошла сквозь стену
            elif (side == "bid" and p < edge) or (side == "ask" and p > edge):
                ev = "вне видимости"         # цена ушла, стена дальше 20 уровней
            else:
                ev = "сняли"
            out.append([t, s, side, ev, f"{p:g}", round((p - mid) / mid * 100, 3), round(n0), round((t - t0) / 1000, 1), f"{mid:.8g}"])
            known.pop(p)
        for p, n in big.items():
            if p not in known:
                known[p] = (n, t)
                out.append([t, s, side, "появилась", f"{p:g}", round((p - mid) / mid * 100, 3), round(n), 0, f"{mid:.8g}"])
        if out:
            rows("walls", out)
            st["walls_today"] += len(out)

    def run(self):
        while True:
            try:
                self.app = websocket.WebSocketApp(WS_URL, on_open=self.on_open, on_message=self.on_message,
                                                  on_close=self.on_close,
                                                  on_error=lambda a, e: log("стакан: websocket ошибка", e))
                self.app.run_forever(ping_interval=120, ping_timeout=30)
            except Exception:                            # noqa: BLE001
                log("стакан: websocket упал\n" + traceback.format_exc())
            st["ws_ok"] = False
            time.sleep(5)


LIQ_URLS = ["wss://fstream.binance.com/market/ws/!forceOrder@arr",      # новые адреса Binance (public/market/private)
            "wss://fstream.binance.com/ws/!forceOrder@arr",
            "wss://fstream.binance.com/stream?streams=!forceOrder@arr"]


def liq_loop(live):
    """Ликвидации — отдельное соединение. 10.12: в общем соединении за сутки не пришло ни одной — значит Binance отдаёт
    их по другому адресу. Если 15 мин тишина — пробуем следующий адрес (ликвидации на рынке идут каждую минуту)."""
    i = 0
    while True:
        url = LIQ_URLS[i % len(LIQ_URLS)]
        last = {"t": time.time()}

        def on_msg(app, msg):
            last["t"] = time.time()
            try:
                m = json.loads(msg)
            except ValueError:
                return
            d = m.get("data", m)
            if isinstance(d, dict) and d.get("e") == "forceOrder":
                st["liq_url"] = url
                live.on_message(app, json.dumps({"data": d}))

        app = websocket.WebSocketApp(url, on_message=on_msg, on_error=lambda a, e: log("ликвидации: ошибка", url, e))

        def watchdog():
            while not last.get("done"):
                time.sleep(30)
                if time.time() - last["t"] > 900:
                    log("ликвидации: 15 мин тишина на", url, "— пробую другой адрес")
                    app.close()
                    return
        threading.Thread(target=watchdog, daemon=True).start()
        try:
            app.run_forever(ping_interval=120, ping_timeout=30)
        except Exception:                                # noqa: BLE001
            log("ликвидации: упал\n" + traceback.format_exc()[-300:])
        last["done"] = True
        if time.time() - last["t"] > 900 or not st.get("liq_url"):
            i += 1
        time.sleep(5)


def main():
    first = not os.path.exists(STATE)
    ws = Live()
    threading.Thread(target=ws.run, daemon=True).start()
    threading.Thread(target=liq_loop, args=(ws,), daemon=True).start()
    threading.Thread(target=rest_loop, args=(ws,), daemon=True).start()
    if first:
        tg("📚 Сервер: запущен сбор живого стакана и ликвидаций Binance (без сделок).\n"
           "Копим историю 2–4 недели, потом проверим стены перед пампами и каскады ликвидаций.")
    last_guard = 0
    while True:
        time.sleep(60)
        try:
            if st["day"] != utc_day():
                st.update(day=utc_day(), liq_today=0, walls_today=0, pumps_today=0)
            flush()
            if time.time() - last_guard > 3600:
                disk_guard()
                last_guard = time.time()
            if not st["ws_ok"]:
                log("стакан: websocket не подключён")
            save_state()
        except Exception:                                # noqa: BLE001
            log("стакан: ошибка записи\n" + traceback.format_exc())


if __name__ == "__main__":
    main()
