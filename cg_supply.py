"""Монет в обращении (CoinGecko) → капа на любой момент = обращение × цена тогда. 23.12.2026.
Прежний способ (капа сейчас × цена тогда / ПОСЛЕДНЯЯ цена на бирже) врёт у делистнутых: последняя цена на бирже — не сегодняшняя."""
import sys, time
import history as Hst, pump_life as PL
MULT = ("1000000", "1M", "100000", "10000", "1000")


def fetch():
    out = {}
    for page in range(1, 21):
        r = None
        for _ in range(6):
            r = Hst.get("https://api.coingecko.com/api/v3/coins/markets", params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": page})
            if r is not None and r.status_code == 200: break
            time.sleep(20)
        if r is None or r.status_code != 200: print("CoinGecko page", page, "failed", file=sys.stderr); continue
        for c in r.json():
            s, m, p = (c.get("symbol") or "").upper(), c.get("market_cap") or 0, c.get("current_price") or 0
            if not m: m = (c.get("circulating_supply") or 0) * p
            if m and p and m > out.get(s, {}).get("cap", 0): out[s] = {"cap": m, "px": p, "sup": m / p, "id": c.get("id")}
        time.sleep(7)
    return out


def mult(sym):
    b = sym[:-4]
    for p in MULT:
        if b.startswith(p) and len(b) > len(p) and Hst.base_asset(sym) != b: return 1e6 if p == "1M" else float(p)
    return 1.


def unit_supply(sym, rec, day="2026-12-20"):
    """(обращение в единицах контракта, статус). Торгуется, но цена не сходится с CoinGecko → чужая монета с тем же тикером → None."""
    if not rec: return None, "нет на CoinGecko"
    f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1d/{sym}-1d-{day}.zip"); k = mult(sym)
    if f is None: return rec["sup"] / k, "делист"
    px = float(f.iloc[-1, 4]) / k; q = rec["px"] / px if px else 0
    return (rec["sup"] / k, "торгуется") if 0.4 < q < 2.5 else (None, "тикер не тот")
