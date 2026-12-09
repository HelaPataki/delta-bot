"""Общее для серверных ботов delta-bot (Vultr Tokyo): Telegram, Binance REST, время, пути."""
import datetime as dt
import os
import signal
import sys
import time
from zoneinfo import ZoneInfo

import requests

KYIV = ZoneInfo("Europe/Kyiv")
FAPI = "https://fapi.binance.com"
DATA = os.environ.get("DELTA_DATA", os.path.expanduser("~/delta-data"))
TOKEN = os.environ.get("TG_TOKEN", "")
CHAT = os.environ.get("TG_CHAT", "")
S = requests.Session()
os.makedirs(DATA, exist_ok=True)


def log(*a):
    print(dt.datetime.now(KYIV).strftime("%d.%m %H:%M:%S"), *a, flush=True)


def kyiv(ms, fmt="%d.%m %H:%M"):
    return dt.datetime.fromtimestamp(ms / 1000, KYIV).strftime(fmt)


def tg(text):
    if not TOKEN:
        print("---- TELEGRAM ----\n" + text + "\n------------------", flush=True)
        return True
    for attempt in range(3):
        try:
            r = S.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                       data={"chat_id": CHAT, "text": text[:4000]}, timeout=20)
            if r.status_code == 200:
                return True
            log("telegram:", r.status_code, r.text[:150])
            if r.status_code != 429 and 400 <= r.status_code < 500:
                return False
        except requests.RequestException as e:
            log("telegram ошибка:", e)
        time.sleep(3 * (attempt + 1))
    return False


def get(path, params=None, tries=4):
    for i in range(tries):
        try:
            r = S.get(FAPI + path, params=params, timeout=15)
            if r.status_code == 200:
                return r.json()
            log("binance", path, r.status_code, r.text[:200])
            if r.status_code in (418, 429):
                time.sleep(30 * (i + 1))
                continue
            if r.status_code == 451:
                tg("⚠️ Binance отвечает «restricted location» (451) — сервер в Токио заблокирован? Проверь.")
                time.sleep(600)
        except requests.RequestException as e:
            log("binance ошибка", path, e)
        time.sleep(2 * (i + 1))
    return None


def server_time():
    """(время Binance мс, отклонение наших часов мс, задержка туда-обратно мс)."""
    t0 = time.time()
    j = get("/fapi/v1/time")
    t1 = time.time()
    if not j:
        return None, None, None
    st = j["serverTime"]
    return st, round(st - (t0 + t1) / 2 * 1000), round((t1 - t0) * 1000)


def restarted_cleanly(name):
    """Сообщение «запущен» нужно только после сбоя или перезагрузки сервера, а не после каждого обновления кода.
    Ставит обработчик штатной остановки (systemd шлёт SIGTERM при обновлении) и говорит, была ли прошлая остановка штатной."""
    flag = os.path.join(DATA, f".clean_stop_{name}")
    clean = os.path.exists(flag)
    if clean:
        os.remove(flag)

    def stop(*_):
        try:
            open(flag, "w").close()
        finally:
            sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    return clean


def clock_offset():
    """Отклонение наших часов от Binance, мс — надёжно: 5 замеров, берём самый быстрый. Один медленный ответ
    (у выплаты Binance отвечает и по 2 с) давал ошибку в секунду → «Timestamp ... ahead» (09.12 18:00, IOTX).
    Часы сервера синхронизированы (NTP), поэтому отклонение меньше 300 мс считаем нулём."""
    best = None
    for _ in range(5):
        st, off, rtt = server_time()
        if st is not None and (best is None or rtt < best[1]):
            best = (off, rtt)
        time.sleep(0.05)
    if not best or best[1] > 300 or abs(best[0]) < 300:
        return 0
    return best[0]
