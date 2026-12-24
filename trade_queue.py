"""
Очередь сигналов для торгующего бота на сервере (server/trader.py).
Боты сигналов (live.py, live_l3.py, calendar_live.py) после отправки сигнала в Telegram зовут emit(...):
одна строка JSON в delta-data/trade_queue.jsonl. На GitHub (запасной запуск) папки delta-data нет — ничего не пишется.
"""

import json
import os
import time

DATA = os.environ.get("DELTA_DATA") or os.path.expanduser("~/delta-data")
QUEUE = os.path.join(DATA, "trade_queue.jsonl")


def emit(strat, sym, side, *, entry="market", level=None, expires=None, sl_pct, tp_pct=None, trail=None,
         hold_h=None, close_at=None, be_pct=None, candle=None, note="", ref=None, flash=False):
    """strat: шорт / лонг / L3 / листинг / разблокировка; side: SELL (шорт) или BUY (лонг).
    entry: market — сразу по рынку; touch — когда цена коснётся level (до expires, unix-сек).
    hold_h — держать N часов от входа; close_at — закрыть в это время (unix-сек), что раньше.
    trail: {"activate_pct": 17.2, "callback": 12.9} — подвижный стоп вместо тейка.
    flash — L3 с молнией ⚡ (целый слот и первый приоритет; раньше узнавали по тейку 30)."""
    if not os.path.isdir(DATA):
        return False
    rec = {"id": f"{strat}:{sym}:{int(candle or time.time())}", "t": time.time(), "strat": strat, "sym": sym,
           "side": side, "entry": entry, "level": level, "expires": expires, "sl_pct": sl_pct, "tp_pct": tp_pct,
           "trail": trail, "hold_h": hold_h, "close_at": close_at, "be_pct": be_pct, "candle": candle, "note": note,
           "ref": ref, "flash": flash}                    # ref — цена закрытия свечи сигнала (для опоздавших L3)
    try:
        with open(QUEUE, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False
