"""Шорт корейского пампа («памп», в бою с 23.12.2026, решение Анастасии). Полслота, не больше 2 сразу.
Правило (upbit_more.py → «сутки ×5, доля ≥50%», рост ≥15%): на закрытии часа ВПЕРВЫЕ выполнилось —
  оборот KRW-рынка Upbit за 24 ч ≥ 5 × медианы за 30 дней (окно закончилось сутки назад), ≥ $5M и ≥ половины от (Upbit + фьючерс Binance);
  пауза между всплесками монеты 7 дней. Если в этот же час цена фьючерса за 24 ч выросла на ≥ 15% → шорт, стоп 30%, без тейка, 3 дня.
История 2023–26: 105 сделок, +6,2% на сделку; если всплеск объёма начался раньше — только +2,7% (поэтому свежесть обязательна).
Предохранитель: 3 стопа в первых 10 сделках → новые сигналы не отправляем и пишем Анастасии.
Быстрый отсев — по тикерам Upbit и Binance (2–4 запроса в час), точный расчёт — по часовым свечам только для подходящих монет.
Сверка с историей — tools/korea_replay.py (сделок не делает, в очередь не пишет)."""
import calendar
import csv
import json
import os
import sys
import time
import traceback

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import korea_open as KO  # noqa: E402
import trade_queue as TQ  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402
from upbit_watch import perps, up  # noqa: E402

STATE, LOG = os.path.join(DATA, "korea_pump_state.json"), os.path.join(DATA, "korea_pump.csv")
JOURNAL = os.path.join(DATA, "trader_trades.csv")
H, WIN = 3600, 1500                       # окно расчёта, ч (предел одного запроса свечей Binance)
MULT, SHARE, MIN_USD, RISE = 5, .5, 5e6, 15
STOP, HOLD_H, LATE_S = 30.0, 72, 900
STRAT = "памп"


def upbit_hours(market, a, b):
    """{час (с): (закрытие ₩, оборот ₩)} за [a, b) и время первой свечи рынка, если оно попало в окно."""
    out, to = {}, b
    while True:
        c = None
        for i in range(4):
            c = up("/candles/minutes/60", market=market, count=200, to=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(to)))
            time.sleep(0.13)
            if c is not None:
                break
            time.sleep(1 + i)
        if c is None:
            return None, None
        for x in c:
            t = calendar.timegm(time.strptime(x["candle_date_time_utc"], "%Y-%m-%dT%H:%M:%S"))
            if a <= t < b:
                out[t] = (x["trade_price"], x["candle_acc_trade_price"])
        if len(c) < 200:
            return out, (min(out) if out else None)
        to = calendar.timegm(time.strptime(c[-1]["candle_date_time_utc"], "%Y-%m-%dT%H:%M:%S"))
        if to <= a:
            return out, None


def klines(sym, a, b):
    """Закрытые часовые свечи Binance за [a, b): t (с), open, high, close, оборот $."""
    j = get("/fapi/v1/klines", {"symbol": sym, "interval": "1h", "startTime": int(a * 1000), "endTime": int(b * 1000) - 1, "limit": 1500})
    if not j:
        return None
    k = np.array([[x[0] / 1000, x[1], x[2], x[4], x[7]] for x in j], dtype=float)
    return k[k[:, 0] < b]


def events(k, uv, fx, t0):
    """Индексы свечей, на закрытии которых начался всплеск (с паузой 7 дней), и ряды u24, доля, медиана, рост за 24 ч."""
    t = k[:, 0].astype("int64")
    n = len(t)
    f, last = np.empty(n), np.nan
    for i, x in enumerate(t):
        last = fx.get(int(x), last)
        f[i] = last
    u = np.array([uv.get(int(x), (0, 0))[1] for x in t]) / f
    r24 = lambda v: np.r_[np.full(23, np.nan), np.convolve(v, np.ones(24), "valid")]  # noqa: E731
    u24, b24 = r24(u), r24(k[:, 4])
    med = np.full(n, np.nan)
    if n > 743:
        m = np.median(np.lib.stride_tricks.sliding_window_view(u24, 720), axis=1)     # m[j] — окно, конец в j+719
        med[743:] = m[:n - 743]                                                       # медиана сдвинута на сутки назад
    share = u24 / (u24 + b24)
    rise = np.r_[np.full(24, np.nan), (k[24:, 3] / k[:-24, 3] - 1) * 100]
    with np.errstate(invalid="ignore"):
        z = (u24 >= MULT * med) & (share >= SHARE) & (u24 >= MIN_USD) & (t > (t0 or 0) + 31 * 24 * H)
    ev, prev = [], -10 ** 9
    for i in np.flatnonzero(z & ~np.r_[False, z[:-1]]):
        if i - prev >= 168:
            ev.append(int(i))
            prev = i
    return ev, u24, share, med, rise


def fx_series(a, b):
    kr, _ = upbit_hours("KRW-BTC", a, b)
    bb = klines("BTCUSDT", a, b)
    if not kr or bb is None:
        return None
    c = {int(x[0]): x[3] for x in bb}
    return {t: v[0] / c[t] for t, v in kr.items() if c.get(t)}


def check(market, sym, end, fx):
    a = end - WIN * H
    k = klines(sym, a, end)
    if k is None or not len(k):
        return None
    uv, t0 = upbit_hours(market, a, end)
    if uv is None:
        return None
    return (k, *events(k, uv, fx, t0))


def pairs():
    on, out = perps(), {}
    for m in up("/market/all") or []:
        if m["market"].startswith("KRW-") and m["market"][4:] not in ("BTC", "ETH"):
            s = next((s for s in (m["market"][4:] + "USDT", "1000" + m["market"][4:] + "USDT") if s in on), None)
            if s:
                out[m["market"]] = s
    return out


def prefilter(pr):
    """Монеты, у которых по тикерам «сейчас» условия близки к нужным (пороги чуть мягче)."""
    tk = {}
    ms = sorted(pr) + ["KRW-BTC"]
    for i in range(0, len(ms), 100):
        for x in up("/ticker", markets=",".join(ms[i:i + 100])) or []:
            tk[x["market"]] = x
    bn = {x["symbol"]: x for x in get("/fapi/v1/ticker/24hr") or []}
    if "KRW-BTC" not in tk or "BTCUSDT" not in bn:
        return None
    fx = tk["KRW-BTC"]["trade_price"] / float(bn["BTCUSDT"]["lastPrice"])
    out = []
    for m, s in pr.items():
        if m in tk and s in bn:
            u, b = tk[m]["acc_trade_price_24h"] / fx, float(bn[s]["quoteVolume"])
            if u >= .85 * MIN_USD and u / (u + b) >= SHARE - .06 and float(bn[s]["priceChangePercent"]) >= RISE - 4:
                out.append((m, s))
    return out


def tripped():
    """Предохранитель: в первых 10 закрытых сделках 3 стопа."""
    try:
        r = [x for x in csv.DictReader(open(JOURNAL)) if x["стратегия"] == STRAT and x["режим"] == "live"][:10]
    except (OSError, KeyError):
        return False
    return sum(x["причина"] == "стоп" for x in r) >= 3


def write(row):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f)
        if first:
            w.writerow(["час закрылся (Киев)", "рынок", "монета", "оборот Upbit 24ч $", "доля Upbit", "× медианы", "рост 24ч %", "решение"])
        w.writerow(row)


def hour(st, end):
    """end — граница часа (с): последняя закрытая свеча началась в end − 1 ч."""
    cand = prefilter(pairs())
    if cand is None:
        return False
    if not cand:
        return True
    fx = fx_series(end - WIN * H, end)
    if not fx:
        return False
    for m, s in cand:
        if st["done"].get(s) == end:
            continue
        r = check(m, s, end, fx)
        if r is None or int(r[0][-1, 0]) != end - H:
            log("памп: нет свежей свечи", s)
            return False
        k, ev, u24, sh, med, rise = r
        i = len(k) - 1
        ok = bool(ev) and ev[-1] == i and rise[i] >= RISE
        why = "СИГНАЛ" if ok else "рост мал" if ev and ev[-1] == i else "всплеск не свежий или объём мал"
        if ok and time.time() > end + LATE_S:
            ok, why = False, "опоздал"
        if ok and tripped():
            ok, why = False, "предохранитель"
            if not st.get("tripped"):
                st["tripped"] = True
                tg("🛑 Шорт корейского пампа: 3 стопа в первых 10 сделках — новые сделки больше не открываю. Напиши Claude, разберёмся.")
        st["done"][s] = end
        write([kyiv(end * 1000), m, s, round(u24[i]), round(sh[i], 3), round(u24[i] / med[i], 1) if med[i] else "", round(rise[i], 1), why])
        log("памп:", m, s, why)
        if ok:
            close = end + HOLD_H * H
            TQ.emit(STRAT, s, "SELL", sl_pct=STOP, tp_pct=None, close_at=close, candle=end, note=f"корейский памп {m}")
            tg(f"🔴 ШОРТ корейский памп · {s}\n🇰🇷 За сутки цена {rise[i]:+.0f}%, на Upbit наторговали ${u24[i] / 1e6:.0f}M — "
               f"{sh[i]:.0%} всего оборота, в {u24[i] / med[i]:.0f} раз больше обычного.\n"
               f"Стоп +{STOP:g}% · без тейка · закрыть через 3 дня ({kyiv(close * 1000)})\nНа сделку полслота. 🤖 Торгующий бот входит сам.")
    return True


def main():
    try:
        st = json.load(open(STATE))
    except (OSError, ValueError):
        st = {"last": 0, "done": {}}
        tg("🇰🇷 Шорт корейского пампа включён: раз в час смотрю, не разогнали ли корейцы монету на Upbit. "
           "Стоп 30%, выход через 3 дня, полслота, не больше 2 сделок сразу.")
    while True:
        try:
            now = time.time()
            end = int(now // H * H)
            if st["last"] != end and now >= end + 4:
                if now > end + LATE_S or hour(st, end):
                    st["last"] = end
                    st["done"] = {k: v for k, v in st["done"].items() if v >= end - 24 * H}
            if end % 86400 == H and st["last"] == end and st.get("open_day") != end and now < end + 1800:
                try:                                       # 26.12: бумажный шорт «корейское открытие»; его ошибки не мешают основной работе
                    if KO.day(sys.modules[__name__], st, end):
                        st["open_day"] = end
                except Exception:  # noqa: BLE001
                    log("корейское открытие (бумага):", traceback.format_exc())
                    st["open_day"] = end
            st["alive"] = int(now)
            json.dump(st, open(STATE + ".tmp", "w"))
            os.replace(STATE + ".tmp", STATE)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(10)


if __name__ == "__main__":
    main()
