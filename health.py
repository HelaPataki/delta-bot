"""
Проверка здоровья стратегий: раз в месяц (и по кнопке) — как живые сигналы за последние 30 дней выглядят на фоне истории.

Источники:
  L3            — l3_signals.csv (тейк / стоп / время с итогом %);
  разблокировки, листинги — calendar_signals.csv (строки с результатом);
  шорт и лонг   — live_signals.csv (выбранные сигналы); результат досчитывается по часовым свечам архива Binance
                  по правилам бота: шорт — вход по закрытию свечи, стоп +4,3%, тейк −7,74%, выход через 24 ч;
                  лонг — условный ордер по «цене ордера» живёт 4 ч, стоп −4,3%, тейк +17,2%, до 10 дней.
                  Если в одном часе стоп и тейк — стоп. Фандинг и комиссия не учтены.
Считаются все сигналы бота, а не только сделки, которые взяты руками.

Рамки истории (2025–2026, сделки бэктестов с теми же правилами, что у ботов; L3 — с 24.12 подвижный стоп 20/10, 14 дней, 411 сигналов):
  win30_p5 / p25 — доля тейков в скользящем окне 30 дней: хуже, чем в 5% / 25% окон истории;
  avg30_p5 / p25 — средний результат сделки в окне 30 дней, так же;
  streak_max     — самая длинная серия минусов подряд в истории; streak_p95 — серия, длиннее которой бывает в 5% случаев.
Статус: 🔴 вышла за рамки (хуже 5% окон или серия длиннее исторической) — пауза и разбор;
        🟡 хуже обычного (хуже 25% окон или длинная серия) — следить; 🟢 в норме; ⚪️ сделок < 5 — рано судить.
MODE=test — только напечатать.
"""

import datetime as dt
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

import history as Hst
import pump_life as PL

KYIV = ZoneInfo("Europe/Kyiv")
H = 3600 * 1000
TOKEN, CHAT = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
TEST = os.environ.get("MODE") == "test"
WINDOW_D = 30

BENCH = {
    "L3": dict(n_month=17.8, win=40, avg=2.44, win30_p5=11, win30_p25=29, avg30_p5=-7.66, avg30_p25=-1.59, streak_max=10, streak_p95=5),
    "шорт": dict(n_month=17.3, win=47, avg=0.85, win30_p5=27, win30_p25=40, avg30_p5=-1.76, avg30_p25=0.17, streak_max=7, streak_p95=4),
    "лонг": dict(n_month=4.0, win=38, avg=2.44, win30_p5=12, win30_p25=20, avg30_p5=-1.99, avg30_p25=-0.21, streak_max=7, streak_p95=6),
    "разблокировка": dict(n_month=7.9, win=73, avg=3.47, win30_p5=33, win30_p25=60, avg30_p5=-6.05, avg30_p25=1.55, streak_max=5, streak_p95=3),
    "листинг": dict(n_month=3.8, win=62, avg=5.82, win30_p5=50, win30_p25=60, avg30_p5=4.54, avg30_p25=6.58, streak_max=4, streak_p95=3),
}
SHORT_STOP, SHORT_TAKE, SHORT_HOLD = 4.3, 4.3 * 1.8, 24
LONG_STOP, LONG_TAKE, LONG_HOLD, LONG_TTL = 4.3, 4.3 * 4, 240, 4


def tg(text):
    if TEST or not TOKEN:
        print(text)
        return
    for _ in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                              data={"chat_id": CHAT, "text": text[:4000]}, timeout=30)
            if r.status_code == 200:
                return
        except Exception as e:  # noqa: BLE001
            print("telegram", e)


def ms(ts):
    return int(ts.timestamp() * 1000)


def l3_trades(now):
    d = pd.read_csv("l3_signals.csv").drop_duplicates()
    d = d[d["событие"].isin(["тейк", "подвижный стоп", "стоп", "время"])].copy()
    out = []
    for r in d.itertuples(index=False):
        s = str(r[0])
        t = dt.datetime.strptime(f"{s}, {now.year}", "%d.%m, %H:%M, %Y").replace(tzinfo=KYIV)
        if t > now + dt.timedelta(days=1):
            t = t.replace(year=now.year - 1)
        out.append({"t": t, "монета": r[2], "pnl": float(r[6])})
    return pd.DataFrame(out, columns=["t", "монета", "pnl"])


def calendar_trades():
    d = pd.read_csv("calendar_signals.csv")
    d = d[d["результат % цены"].notna()].copy()
    d["t"] = pd.to_datetime(d["время (Киев)"], format="%d.%m.%Y %H:%M").dt.tz_localize(KYIV)
    return {k: pd.DataFrame({"t": g.t, "монета": g["монета"], "pnl": g["результат % цены"].astype(float)})
            for k, g in d.groupby("вид")}


def kl_window(sym, d0, d1):
    """1h-свечи за d0..d1. Месячный архив за прошлый месяц Binance выкладывает с опозданием,
    поэтому если его нет — берём дневные файлы."""
    k = PL.klines_any("um", sym, d0, d1)
    today = dt.datetime.now(dt.timezone.utc).date()
    need = min(d1, today - dt.timedelta(days=1))
    if k is not None and len(k) and k.open_time.max() >= pd.Timestamp(need).value // 10**6:
        return k
    urls, d = [], d0
    while d <= need:
        urls.append(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip")
        d += dt.timedelta(days=1)
    fr = [f for f in map(PL.zip_csv, urls) if f is not None]
    if not fr:
        return k
    x = pd.concat(fr)
    x = x[pd.to_numeric(x.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float)
    x.columns = Hst.COLS
    return x.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def sim(sym, t0, side, entry, now):
    """Результат сделки по 1h-свечам архива; None — ещё не закрыта или нет данных."""
    hold = SHORT_HOLD if side == "шорт" else LONG_HOLD
    d0 = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
    k = kl_window(sym, d0, d0 + dt.timedelta(days=hold // 24 + 2))
    if k is None or not len(k):
        return None
    k = k[k.open_time >= t0].reset_index(drop=True)
    if side == "лонг":
        w = k[k.open_time < t0 + LONG_TTL * H]
        hit = np.flatnonzero(w.low.to_numpy() <= entry)
        if not len(hit):
            return ("не исполнен", None) if len(w) >= LONG_TTL else None
        k = k.iloc[int(hit[0]):].reset_index(drop=True)
        t0 = int(k.open_time.iloc[0])
    k = k[k.open_time < t0 + hold * H]
    if not len(k):
        return None
    hi, lo = k.high.to_numpy() / entry * 100 - 100, k.low.to_numpy() / entry * 100 - 100
    if side == "шорт":
        st, tk = np.flatnonzero(hi >= SHORT_STOP), np.flatnonzero(lo <= -SHORT_TAKE)
        s_, t_ = (st[0] if len(st) else 10**9), (tk[0] if len(tk) else 10**9)
        if s_ <= t_ and s_ < 10**9:
            return ("стоп", -SHORT_STOP)
        if t_ < 10**9:
            return ("тейк", SHORT_TAKE)
    else:
        st, tk = np.flatnonzero(lo <= -LONG_STOP), np.flatnonzero(hi >= LONG_TAKE)
        s_, t_ = (st[0] if len(st) else 10**9), (tk[0] if len(tk) else 10**9)
        if s_ <= t_ and s_ < 10**9:
            return ("стоп", -LONG_STOP)
        if t_ < 10**9:
            return ("тейк", LONG_TAKE)
    if len(k) < hold:
        return None
    c = k.close.to_numpy()[-1] / entry * 100 - 100
    return ("время", -c if side == "шорт" else c)


def live_trades(now):
    d = pd.read_csv("live_signals.csv")
    d = d[d["выбрана"] == "да"].drop_duplicates(["свеча закрылась (Киев)", "монета", "сторона"])
    res = {"шорт": [], "лонг": []}
    pending = {"шорт": 0, "лонг": 0}
    for r in d.itertuples(index=False):
        t = pd.Timestamp(r[0]).tz_localize(KYIV)
        side, sym = r[1], r[2]
        entry = float(r[5]) if side == "шорт" else float(r[10])
        try:
            x = sim(sym, ms(t), side, entry, now)
        except Exception as e:  # noqa: BLE001
            print(sym, e)
            x = None
        if x is None:
            pending[side] += 1
        elif x[1] is not None:
            res[side].append({"t": t, "монета": sym, "pnl": x[1]})
    return {k: pd.DataFrame(v, columns=["t", "монета", "pnl"]) for k, v in res.items()}, pending


def streak(p):
    mx = cur = 0
    for v in p:
        cur = cur + 1 if v < 0 else 0
        mx = max(mx, cur)
    return mx, cur


def verdict(name, d, now, pend=0):
    b = BENCH[name]
    d = d.sort_values("t")
    w = d[d.t >= now - dt.timedelta(days=WINDOW_D)]
    mx_all, cur = streak(d.pnl.to_numpy())
    mx30, _ = streak(w.pnl.to_numpy())
    n = len(w)
    lines = []
    if n:
        win, avg = (w.pnl > 0).mean() * 100, w.pnl.mean()
        lines.append(f"   30 дн.: сделок {n}, в плюсе {win:.0f}% (в истории {b['win']}%), в среднем {avg:+.1f}% (в истории {b['avg']:+.1f}%)")
    else:
        win = avg = None
        lines.append("   30 дн.: закрытых сделок нет")
    lines.append(f"   серия минусов: сейчас {cur}, самая длинная за 30 дн. {mx30} (в истории максимум {b['streak_max']})")
    if pend:
        lines.append(f"   ещё не закрыто / нет данных в архиве: {pend}")
    exp = b["n_month"] * WINDOW_D / 30.4
    if n < exp * 0.3:
        lines.append(f"   ⚠️ сигналов меньше обычного: в истории ~{exp:.0f} за 30 дней")
    red = (cur > b["streak_max"] or mx30 > b["streak_max"]
           or (n >= 5 and (win < b["win30_p5"] or avg < b["avg30_p5"])))
    yellow = (cur > b["streak_p95"] or mx30 > b["streak_p95"]
              or (n >= 5 and (win < b["win30_p25"] or avg < b["avg30_p25"])))
    if red:
        st = "🔴 вышла за рамки истории — лучше пауза и разбор"
    elif n < 5:
        st = "⚪️ мало сделок — судить рано" + (" (но серия длинная — следи)" if yellow else "")
    elif yellow:
        st = "🟡 хуже обычного, но в рамках истории — следить"
    else:
        st = "🟢 в норме"
    return [f"{name}: {st}"] + lines


def main():
    now = dt.datetime.now(KYIV)
    blocks = [f"🩺 Проверка стратегий · {now:%d.%m.%Y} (последние {WINDOW_D} дней, все сигналы ботов)", ""]
    try:
        blocks += verdict("L3", l3_trades(now), now) + [""]
    except Exception as e:  # noqa: BLE001
        blocks += [f"L3: ошибка чтения журнала ({e})", ""]
    try:
        lv, pend = live_trades(now)
        for k in ("шорт", "лонг"):
            blocks += verdict(k, lv[k], now, pend[k]) + [""]
    except Exception as e:  # noqa: BLE001
        blocks += [f"шорт / лонг: ошибка ({e})", ""]
    try:
        cal = calendar_trades()
        for k in ("разблокировка", "листинг"):
            blocks += verdict(k, cal.get(k, pd.DataFrame(columns=["t", "монета", "pnl"])), now) + [""]
    except Exception as e:  # noqa: BLE001
        blocks += [f"календарь: ошибка ({e})", ""]
    blocks.append("Результат — % цены на сделку без плеча; шорт и лонг досчитаны по архиву Binance.")
    tg("\n".join(blocks))


if __name__ == "__main__":
    main()
