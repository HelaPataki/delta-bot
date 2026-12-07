"""
Запуск скрипта по расписанию (UTC) на сервере — вместо cron GitHub, без опозданий.
  python scheduler.py --hours 1,5,9,13,17,21 --minute 45 -- live.py
  python scheduler.py --minute 40 -- calendar_live.py          (каждый час)
Скрипт запускается из рабочей папки (корень delta-app). Если прошлый запуск ещё идёт — новый не стартует.
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time

from common import log, tg

ap = argparse.ArgumentParser()
ap.add_argument("--hours", default="")
ap.add_argument("--minute", type=int, required=True)
ap.add_argument("cmd", nargs=argparse.REMAINDER)
a = ap.parse_args()
cmd = [c for c in a.cmd if c != "--"]
hours = {int(h) for h in a.hours.split(",") if h.strip()} or set(range(24))
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def next_run(now):
    t = now.replace(second=0, microsecond=0, minute=a.minute)
    for _ in range(50):
        if t > now and t.hour in hours:
            return t
        t += dt.timedelta(hours=1)
        t = t.replace(minute=a.minute)
    raise RuntimeError("нет времени запуска")


proc = None
log("расписание:", sorted(hours), f":{a.minute:02d} UTC →", " ".join(cmd))
while True:
    now = dt.datetime.now(dt.timezone.utc)
    t = next_run(now)
    while dt.datetime.now(dt.timezone.utc) < t:
        time.sleep(min(20, max(0.5, (t - dt.datetime.now(dt.timezone.utc)).total_seconds())))
    if proc is not None and proc.poll() is None:
        log("прошлый запуск ещё идёт — пропускаю", t)
        continue
    log("старт", " ".join(cmd))
    proc = subprocess.Popen([sys.executable, "-u", *cmd], cwd=root)
    # не ждём окончания: следующий цикл просто проверит, жив ли процесс
    time.sleep(61)
    if proc.poll() not in (None, 0):
        log("скрипт упал с кодом", proc.returncode)
        tg(f"⚠️ Сервер: {' '.join(cmd)} завершился с ошибкой (код {proc.returncode}).")
