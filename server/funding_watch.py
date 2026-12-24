"""
Наблюдатель за выплатами фандинга (сервер в Токио, ТИХИЙ режим — без сделок).

Перед каждой выплатой (за ~90 с) берёт с Binance все монеты, ставку, интервал выплат и оборот за сутки.
Кандидаты: интервал 4 или 8 ч, оборот ≥ $20M, и
  ШОРТ — фандинг ≤ −1% в пересчёте на 8 ч (платят шорты), ЛОНГ — ≥ +0,3% (платят лонги).
Через ~5,5 мин после выплаты скачивает ВСЕ сделки (aggTrades) этих монет от T−60 с до T+305 с и считает:
  итог входа через 0 / 0,1 / 0,25 / 0,5 / 1 / 2 / 3 / 5 с, выход через 5 мин, комиссия 0,1%, стоп 3%;
  сколько $ прошло в первые 5 с. Пишет в delta-data/funding_watch.csv.
Сообщение в Telegram — по каждой ДНЕВНОЙ выплате (07:00–23:00 Киев) с кандидатами; ночные — одним итогом в 09:00.
Раз в сутки в 09:00 Киев — «сервер жив» + точность часов. Ничего не торгует.
"""

import csv
import datetime as dt
import json
import os
import time
import traceback

from common import DATA, KYIV, get, kyiv, log, restarted_cleanly, server_time, tg

FEE, STOP = 0.1, 3.0
DELAYS = (0, 0.1, 0.25, 0.5, 1, 2, 3, 5)
EXIT_S = 300
TH_SHORT, TH_LONG, MIN_TURN = -1.0, 0.3, 20e6
OUT = os.path.join(DATA, "funding_watch.csv")
COLS = (["время выплаты (Киев)", "t", "монета", "сторона", "фандинг за выплату %", "фандинг на 8ч %", "интервал ч",
         "оборот 24ч $", "цена до", "выход 5м", "$ первые 5с", "сделок в окне", "переворот выплаты мс"]
        + [f"+{d}с" for d in DELAYS] + [f"+{d}с стоп" for d in DELAYS])


def snapshot():
    """Монеты-кандидаты к ближайшей выплате: {T: [dict]}."""
    pi = get("/fapi/v1/premiumIndex") or []
    info = {x["symbol"]: int(x.get("fundingIntervalHours") or 8) for x in (get("/fapi/v1/fundingInfo") or [])}
    tick = {x["symbol"]: float(x.get("quoteVolume") or 0) for x in (get("/fapi/v1/ticker/24hr") or [])}
    out = {}
    for x in pi:
        s = x["symbol"]
        if not s.endswith("USDT"):
            continue
        try:
            rate = float(x["lastFundingRate"]) * 100
            T = int(x["nextFundingTime"])
        except (KeyError, ValueError, TypeError):
            continue
        h = info.get(s, 8)
        r8 = rate * 8 / h
        side = "шорт" if r8 <= TH_SHORT else "лонг" if r8 >= TH_LONG else None
        if side and h in (4, 8) and tick.get(s, 0) >= MIN_TURN and T > 0:
            out.setdefault(T, []).append({"монета": s, "сторона": side, "rate": rate, "r8": r8, "h": h,
                                          "turn": tick.get(s, 0)})
    return out


ROLL = {}          # T -> {монета: мс после выплаты, когда premiumIndex.nextFundingTime стал > T}


def watch_roll(T, syms):
    """10.12: ловим, на какой миллисекунде Binance «переворачивает» выплату по каждой монете-кандидату
    (публичный premiumIndex, по одному запросу на монету раз в 0,2 с, с T−0,5 с до T+5 с; не больше 6 монет)."""
    import threading

    def run():
        res = ROLL.setdefault(T, {})
        while time.time() * 1000 < T - 500:
            time.sleep(0.05)
        left = list(syms)[:6]
        while left and time.time() * 1000 < T + 5000:
            for s in list(left):
                p = get("/fapi/v1/premiumIndex", {"symbol": s}, tries=1)
                if p and int(p.get("nextFundingTime") or 0) > T:
                    res[s] = int(p.get("time") or 0) - T
                    left.remove(s)
            time.sleep(0.2)
        for s in left:
            res.setdefault(s, None)
    threading.Thread(target=run, daemon=True).start()


def trades(sym, a, b):
    """Все aggTrades в [a, b) мс: [(t, цена, $)]."""
    res, start = [], a
    for _ in range(60):
        j = get("/fapi/v1/aggTrades", {"symbol": sym, "startTime": start, "endTime": b, "limit": 1000})
        if not j:
            break
        res += [(int(x["T"]), float(x["p"]), float(x["p"]) * float(x["q"])) for x in j]
        if len(j) < 1000:
            break
        start = int(j[-1]["T"]) + 1
        if start >= b:
            break
    return res


def analyse(T, c):
    tr = trades(c["монета"], T - 60_000, T + (EXIT_S + 5) * 1000)
    pre = [p for t, p, _ in tr if t < T]
    post = [(t, p) for t, p, _ in tr if T <= t < T + EXIT_S * 1000]
    if not pre or not post:
        return None
    side = -1 if c["сторона"] == "шорт" else 1
    ex = post[-1][1]
    row = {"время выплаты (Киев)": kyiv(T), "t": T, "монета": c["монета"], "сторона": c["сторона"],
           "фандинг за выплату %": round(c["rate"], 4), "фандинг на 8ч %": round(c["r8"], 3), "интервал ч": c["h"],
           "оборот 24ч $": round(c["turn"]), "цена до": pre[-1], "выход 5м": ex,
           "$ первые 5с": round(sum(v for t, _, v in tr if T <= t < T + 5000)), "сделок в окне": len(tr),
           "переворот выплаты мс": ROLL.get(T, {}).get(c["монета"], "")}
    for d in DELAYS:
        j = next((k for k, (t, _) in enumerate(post) if t >= T + d * 1000), None)
        if j is None:
            row[f"+{d}с"] = row[f"+{d}с стоп"] = ""
            continue
        e = post[j][1]
        r = side * (ex / e - 1) * 100 - FEE
        seg = [p for _, p in post[j:]]
        hit = (max(seg) >= e * (1 + STOP / 100)) if side < 0 else (min(seg) <= e * (1 - STOP / 100))
        row[f"+{d}с"] = round(r, 3)
        row[f"+{d}с стоп"] = round(-STOP - FEE if hit else r, 3)
    return row


def save(rows):
    if os.path.exists(OUT):                           # 10.12: новая колонка — переписать заголовок старого файла
        with open(OUT, newline="") as f:
            old = list(csv.DictReader(f))
        if old and list(old[0].keys()) != COLS:
            with open(OUT, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
                w.writeheader()
                w.writerows(old)
    new = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def line(r):
    def f(k):
        v = r.get(k)
        return f"{v:+.2f}%" if isinstance(v, (int, float)) else "—"
    return (f"{'🔴 ШОРТ' if r['сторона'] == 'шорт' else '🟢 ЛОНГ'} {r['монета']} "
            f"(ф. {r['фандинг на 8ч %']:+.2f}%/8ч): 0с {f('+0с стоп')} · 0,25с {f('+0.25с стоп')} · 1с {f('+1с стоп')}"
            + (f" · переворот {r['переворот выплаты мс'] / 1000:.2f} с".replace(".", ",")
               if isinstance(r.get("переворот выплаты мс"), int) else ""))


SILENT = True   # 19.12 (Анастасия): наблюдение за фандингом — без сообщений в Telegram, только файл (docs/observations.md)


def report(T, rows, n_cand, night):
    if SILENT:
        return
    h = dt.datetime.fromtimestamp(T / 1000, KYIV).hour
    if rows and not (7 <= h < 23):            # ночью не будим — итог ночи придёт в 09:00
        night += [dict(r, выплата=kyiv(T, "%H:%M")) for r in rows]
        return
    if not rows:
        return
    lines = [f"👁 НАБЛЮДЕНИЕ (без сделок) · выплата {kyiv(T, '%H:%M')}", f"Монет-кандидатов: {n_cand}"]
    best = sorted(rows, key=lambda r: -abs(r["фандинг на 8ч %"]))[:6]
    for r in best:
        lines.append(line(r))
    lines.append("Итог сделки на 5 мин, % цены, с комиссией и стопом 3%.")
    tg("\n".join(lines))


def daily(stats, night):
    """Итог в 09:00: берём из файла (переживает перезапуски сервера), а не из памяти."""
    st, off, rtt = server_time()
    now = int(time.time() * 1000)
    rows = []
    try:
        with open(OUT) as f:
            for r in csv.DictReader(f):
                try:
                    t = int(r["t"])
                except (KeyError, ValueError):
                    continue
                if now - 24 * 3_600_000 <= t <= now:
                    for k in list(r):
                        if k.startswith("+") or k.startswith("фандинг"):
                            try:
                                r[k] = float(r[k])
                            except (TypeError, ValueError):
                                pass
                    r["_t"] = t
                    rows.append(r)
    except OSError:
        pass
    pays = len({r["_t"] for r in rows})
    txt = (f"🟢 Сервер жив ({kyiv(now)}).\n"
           f"За сутки: выплат с кандидатами {pays}, монет записано {len(rows)}.\n"
           f"Часы сервера: отклонение от Binance {off} мс, отклик Binance {rtt} мс.")
    bad = [f"{n} (молчит {m:.0f} мин)" for n, m, b in parts_status() if b]
    txt += "\n" + ("Все части сервера работают ✅" if not bad else "⚠️ Не отвечают: " + "; ".join(bad))
    txt += book_line()
    txt += parity_line()
    nt = [r for r in rows if not (7 <= dt.datetime.fromtimestamp(r["_t"] / 1000, KYIV).hour < 23)]
    if nt and not SILENT:
        txt += f"\n\n🌙 Ночные выплаты (23:00–07:00), {len(nt)} монет:"
        for r in sorted(nt, key=lambda r: -abs(r["фандинг на 8ч %"]))[:12]:
            txt += f"\n{kyiv(r['_t'], '%H:%M')} " + line(r)
        v = [r.get("+0.25с стоп") for r in nt if isinstance(r.get("+0.25с стоп"), float)]
        if v:
            txt += f"\nВ среднем при входе через 0,25 с: {sum(v) / len(v):+.2f}% (в плюсе {sum(x > 0 for x in v)} из {len(v)})."
    night.clear()
    tg(txt)
    stats.update(pay=0, rows=0)


APP = os.path.expanduser("~/delta-app")
# сторож: файл, который часть сервера обновляет при каждой работе, и сколько он может молчать
PARTS = [("Торгующий бот", os.path.join(DATA, "trader_state.json"), 10 * 60),
         ("Поиск шорта и дельта-лонга (Binance)", os.path.join(DATA, "bsignals.csv"), 4 * 3600 + 15 * 60),
         ("L3", os.path.join(DATA, "l3_status.csv"), 80 * 60),
         ("Календарь (листинг, разблокировка)", os.path.join(APP, "calendar_state.json"), 2 * 3600 + 10 * 60),
         ("Замер скорости Binance", os.path.join(DATA, "latency.csv"), 80 * 60),
         ("Сбор стакана и ликвидаций", os.path.join(DATA, "book_state.json"), 15 * 60),
         ("Ежемесячная самопроверка", os.path.join(DATA, "selfcheck_alive.txt"), 40 * 60),
         ("Бумажный спот-листинг", os.path.join(DATA, "spotlist_state.json"), 40 * 60),
         ("Upbit-шорт", os.path.join(DATA, "upbit_state.json"), 10 * 60),
         ("Делистинг-шорт", os.path.join(DATA, "delist_state.json"), 10 * 60),
         ("Шорт корейского пампа", os.path.join(DATA, "korea_pump_state.json"), 15 * 60),
         ("Лонг «сквиз»", os.path.join(DATA, "squeeze_state.json"), 15 * 60),
         ("Сделка по ФРС", os.path.join(DATA, "fomc_state.json"), 10 * 60),
         ("Шорт по новостям", os.path.join(DATA, "news_state.json"), 15 * 60)]


def parity_line():
    """Сверка за прошлые сутки: сигналы шорта/лонга сервера (bsignals.csv) и старого бота (live_signals.csv, тихо)."""
    try:
        import csv as _csv
        day = (dt.datetime.now(KYIV) - dt.timedelta(days=1)).strftime("%d.%m")
        a = {(r["сторона"], r["монета"], r["свеча (Киев)"][6:]) for r in _csv.DictReader(open(os.path.join(DATA, "bsignals.csv")))
             if r["свеча (Киев)"].startswith(day) and r["сторона"] != "—"}
        d2 = (dt.datetime.now(KYIV) - dt.timedelta(days=1)).strftime("%Y-%m-%d")
        b = {(r["сторона"], r["монета"], r["свеча закрылась (Киев)"][11:]) for r in
             _csv.DictReader(open(os.path.join(os.path.expanduser("~/delta-app"), "live_signals.csv")))
             if r["свеча закрылась (Киев)"].startswith(d2)}
    except (OSError, KeyError, ValueError):
        return ""
    fmt = lambda xs: ", ".join(f"{x[2]} {x[0]} {x[1]}" for x in sorted(xs, key=lambda x: x[2])) or "—"
    if a == b:
        return f"\n🔁 Сверка шорт/лонг за {day}: совпадает ✅ ({len(a)} сигн.)"
    return (f"\n🔁 Сверка шорт/лонг за {day}: только сервер — {fmt(a - b)}; только старый бот — {fmt(b - a)}"
            " (обычно монета на границе капитализации $10M/$400M)")


def book_line():
    try:
        b = json.load(open(os.path.join(DATA, "book_state.json")))
    except (OSError, ValueError):
        return ""
    return (f"\n📚 Сбор стакана: монет {b.get('wide_coins')}, горячих {len(b.get('hot') or [])}, "
            f"ликвидаций сегодня {b.get('liq_today')}, событий стен {b.get('walls_today')}, пампов ≥30% {b.get('pumps_today', 0)}; "
            f"занято {b.get('book_mb')} МБ, на диске свободно {b.get('disk_free_gb')} ГБ.")


def parts_status():
    """[(название, сколько молчит мин, молчит ли дольше нормы)]"""
    out = []
    for name, path, limit in PARTS:
        try:
            age = time.time() - os.path.getmtime(path)
        except OSError:
            age = 1e9
        out.append((name, age / 60, age > limit))
    return out


def watchdog(alarm):
    """Раз в 5 мин: если часть сервера замолчала дольше нормы — сообщение (одно на случай), и когда ожила."""
    for name, mins, bad in parts_status():
        if bad and name not in alarm:
            alarm[name] = time.time()
            tg(f"🚨 Сервер: «{name}» молчит {mins:.0f} мин (норма — меньше {[x[2] for x in PARTS if x[0] == name][0] // 60} мин).\n"
               "Сервер сам перезапускает упавшие части; если через час не оживёт — напиши Claude.")
        elif not bad and name in alarm:
            alarm.pop(name)
            tg(f"✅ Сервер: «{name}» снова работает.")


def main():
    st, off, rtt = server_time()
    say = log if restarted_cleanly("watch") else tg              # после обновления кода — молча
    say(f"🚀 Сервер delta-bot запущен (Токио). Режим: наблюдение за фандингом, без сделок.\n"
       f"Отклик Binance: {rtt} мс, отклонение часов: {off} мс.")
    planned, done = {}, set()
    stats = {"pay": 0, "rows": 0}
    last_day = None
    last_err = 0
    night = []
    alarm, last_wd = {}, time.time()           # сторож начинает через 15 мин после старта (части успеют запуститься)
    while True:
        try:
            now_ms = int(time.time() * 1000)
            with open(os.path.join(DATA, "heartbeat.txt"), "w") as hb:      # для GitHub: «сервер жив»
                hb.write(str(int(time.time())))
            # 1) за 90 с до ближайшей выплаты — снимок кандидатов
            # выплаты бывают каждый час (у монет с часовым интервалом) — смотрим ближайший час
            T_next = ((now_ms // 3_600_000) + 1) * 3_600_000
            if T_next - now_ms <= 90_000 and T_next not in planned:
                snap = snapshot()
                planned[T_next] = snap.get(T_next, [])
                if planned[T_next]:
                    watch_roll(T_next, [c["монета"] for c in sorted(planned[T_next], key=lambda c: c["r8"])])
                log("снимок", kyiv(T_next), "кандидатов:", len(planned[T_next]))
            # 2) через 5,5 мин после выплаты — анализ
            for T in list(planned):
                if T in done or now_ms < T + (EXIT_S + 30) * 1000:
                    continue
                cands = planned[T]
                rows = [r for r in (analyse(T, c) for c in cands) if r]
                if rows:
                    save(rows)
                    stats["pay"] += 1
                    stats["rows"] += len(rows)
                report(T, rows, len(cands), night)
                done.add(T)
                ROLL.pop(T, None)
                log("выплата", kyiv(T), "записано", len(rows))
            for T in list(planned):
                if T < now_ms - 6 * 3_600_000:
                    planned.pop(T, None)
                    done.discard(T)
            if time.time() - last_wd > 900 and int(time.time()) % 300 < 15:
                watchdog(alarm)
            # 3) раз в сутки в 09:00 Киев
            k = dt.datetime.now(KYIV)
            if k.hour == 9 and last_day != k.date():
                last_day = k.date()
                daily(stats, night)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
            if time.time() - last_err > 3600:
                last_err = time.time()
                tg("⚠️ Ошибка в наблюдателе фандинга (сервер продолжает работать):\n" + traceback.format_exc()[-600:])
        time.sleep(15)


if __name__ == "__main__":
    main()
