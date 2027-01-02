"""БУМАГА (без денег и без Telegram): посты Артура Хейса, с 02.01.2027 (Анастасия). Вызывает news_watch.py на каждых новых постах и заголовках.
В тексте есть Hayes и монета с фьючерсом → запись: «за» (купил, хвалит, цель), «продал» или «неясно» — и цена сейчас. Монету с тем же видом записи — не чаще раза в 7 дней.
Через 14 дней — «итог»: лонг через 1/3/7/14 дней и с выходом как у L3 (стоп 15%, после +20% подвижный 10%), −0,1%, без фандинга. Биткоин не пишем.
Файл hayes_paper.csv. История (hayes.py): «за» +2,5% за день, +3,4% с подвижным стопом (64 монеты, 2025–26); «продал» — дальше чаще растёт. Вид записи ставит простое правило по словам: при разборе перечитать заголовки глазами."""
import csv
import os
import re
import time

from common import DATA, get, kyiv, log

LOG = os.path.join(DATA, "hayes_paper.csv")
H, D = 3600, 86400
STOP, ACT, CB, HOLD, FRESH = .85, 1.2, .9, 14, 6 * 3600
HEAD = ["время (Киев)", "событие", "монета", "цена", "рост за сутки до %", "новость вышла (Киев)", "источник", "текст", "1 день %", "3 дня %", "7 дней %", "14 дней %", "как L3 %", "как закрылась"]
WHO = re.compile(r"\bhayes|cryptohayes|海耶斯", re.I)
NAMES = {"zcash": "ZEC", "hyperliquid": "HYPE", "ethena": "ENA", "ethereum": "ETH", "ether": "ETH", "uniswap": "UNI", "venice": "VVV", "pendle": "PENDLE", "lido": "LDO", "aerodrome": "AERO",
         "worldcoin": "WLD", "synapse": "SYN", "aave": "AAVE", "ondo": "ONDO", "ether.fi": "ETHFI", "etherfi": "ETHFI", "ether fi": "ETHFI", "near protocol": "NEAR", "solana": "SOL", "monad": "MON", "zama": "ZAMA",
         "bio protocol": "BIO", "cardano": "ADA", "ripple": "XRP", "dogecoin": "DOGE", "aptos": "APT", "starknet": "STRK", "lighter": "LIT", "aster": "ASTER", "pepe": "PEPE", "chainlink": "LINK", "bittensor": "TAO", "monero": "XMR"}
LOW = {"ZEC", "HYPE", "ENA", "ETH", "UNI", "VVV", "PENDLE", "LDO", "AERO", "WLD", "AAVE", "ONDO", "ETHFI", "SOL", "NEAR", "SYN", "XRP", "ADA", "DOGE", "PEPE", "XMR", "TAO", "STRK"}   # тикеры, которые ловим и строчными (заголовок из ссылки)
NOTLOW = {"HYPE", "NEAR", "LINK"}                                       # строчными это обычные слова: нужны рядом имя проекта или другой тикер
SELL = re.compile(r"\b(sell(s|ing|off)?|sold|dump(s|ed|ing)?|exit(s|ed|ing)?|offload\w*|liquidat\w*|unload\w*|trim(s|med)?|cash(es|ed)? out|clos(es|ed) (his|all|entire)|abandons?)\b|清仓|卖出|抛售", re.I)
BUY = re.compile(r"\b(buy(s|ing)?|bought|add(s|ed)|accumulat\w*|stack(s|ed)?|scoop\w*|load(s|ed|ing)|doubl(es|ed|ing)|bull(ish)?|predict\w*|target\w*|picks?|bets?|betting|long|backs?|adds|surge\w*|rall(y|ies)|moon|re ?-?enter\w*|favorites?|holdings?|recommends?|expects?|altcoins?)\b|买入|增持|看好", re.I)
BACK = re.compile(r"\b(buys? back|bought back|re-?buys?|re ?-?enters?|weeks? after selling|after selling|resum\w+ buying)\b", re.I)
BAD = re.compile(r"\b(warn\w*|bearish|zero|nothing|lawsuit|sued|court|scam|overvalued|dog ?shit|price prediction|veto|accus\w*|zachxbt|exit liquidity)\b", re.I)


def kind(t):
    if BAD.search(t) and not SELL.search(t):
        return "неясно"
    if SELL.search(t) and not BACK.search(t):
        return "продал"
    return "за" if BUY.search(t) or BACK.search(t) else "неясно"


def coins(t, P):
    """Фьючерсы, названные в тексте. P — множество торгуемых символов."""
    b = set()
    low = t.lower()
    for n, k in NAMES.items():
        if re.search(rf"(?<![a-z]){re.escape(n)}(?![a-z.])", low):
            b.add(k)
    b |= {x.upper() for x in re.findall(r"\$([A-Za-z][A-Za-z0-9]{1,11})\b", t)}
    b |= {x for x in re.findall(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{2,9}(?![A-Za-z0-9])", t) if x in LOW}
    b |= {x.upper() for x in re.findall(r"[\(（]\s*\$?([A-Z0-9]{2,12})\s*[\)）]", t)}
    if t == low:                                                        # заголовок восстановлен из ссылки: всё строчными
        w = {x.upper() for x in re.findall(r"[a-z0-9]+", low)}
        b |= (w & LOW) - NOTLOW
        if b - {"ETH"} or {"UNI", "ENA", "ZEC"} & w or re.search(r"\b(hype token|entire hype|sold hype|sells hype|buys hype|hype price|dumps hype)\b", low):
            b |= w & (NOTLOW - {"LINK"})
    b -= {"BTC", "USD", "USDT", "USDC"}
    return sorted(s for s in (next((p + x + "USDT" for p in ("", "1000", "1000000") if p + x + "USDT" in P), None) for x in b) if s)


def write(**r):
    first = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, HEAD)
        if first:
            w.writeheader()
        w.writerow(r)


def outcome(k, e):
    """k — часовые свечи биржи за 14 дней; итоги лонга от цены e."""
    o = {}
    t0 = int(k[0][0])
    for d, n in ((1, "1 день %"), (3, "3 дня %"), (7, "7 дней %"), (14, "14 дней %")):
        z = [x for x in k if int(x[0]) < t0 + d * D * 1000]
        o[n] = round((float(z[-1][4]) / e - 1) * 100 - .1, 2)
    pk, r, how = 1.0, float(k[-1][4]) / e, "время"
    for x in k:
        hi, lo, op = float(x[2]) / e, float(x[3]) / e, float(x[1]) / e
        s = max(STOP, pk * CB if pk >= ACT else 0)
        if lo <= s:
            r, how = min(s, op), "подвижный стоп" if s > STOP else "стоп"
            break
        pk = max(pk, hi)
    o["как L3 %"], o["как закрылась"] = round((r - 1) * 100 - .1, 2), how
    return o


def close_done(st, now):
    for p in list(st["op"]):
        if now < p["t"] + HOLD * D + 120:
            continue
        k = get("/fapi/v1/klines", {"symbol": p["s"], "interval": "1h", "startTime": int(p["t"] * 1000), "endTime": int((p["t"] + HOLD * D) * 1000), "limit": 400}, tries=2)
        if not k:
            if now > p["t"] + (HOLD + 4) * D:
                st["op"].remove(p)                                      # монеты больше нет
            continue
        write(**{"время (Киев)": kyiv(int(p["t"] * 1000)), "событие": "итог " + p["k"], "монета": p["s"], "цена": p["e"], **outcome(k, p["e"])})
        st["op"].remove(p)


def step(state, rows, perps, now=None):
    """state — общее состояние новостей; rows — новые посты; perps() — множество фьючерсов (зовём, только если есть Хейс)."""
    now = now or time.time()
    st = state.setdefault("hayes", {"op": [], "seen": {}})
    P = None
    for r in rows:
        t = r.get("text") or ""
        if not WHO.search(t) or now - r["t"] > FRESH:
            continue
        P = P if P is not None else perps()
        k = kind(t)
        for s in coins(t, P):
            key = f"{s} {k}"
            if now - st["seen"].get(key, 0) < 7 * D:
                continue
            c = get("/fapi/v1/klines", {"symbol": s, "interval": "1h", "limit": 25}, tries=2)
            b = get("/fapi/v1/ticker/bookTicker", {"symbol": s}, tries=2)
            if not c or not b or float(b["askPrice"]) <= 0:
                continue
            e = float(b["askPrice"])
            st["seen"][key] = now
            st["op"].append({"s": s, "t": now, "e": e, "k": k})
            write(**{"время (Киев)": kyiv(int(now * 1000)), "событие": k, "монета": s, "цена": e, "рост за сутки до %": round((e / float(c[0][1]) - 1) * 100, 1),
                     "новость вышла (Киев)": kyiv(int(r["t"] * 1000)), "источник": r.get("src", ""), "текст": t[:300].replace("\n", " ")})
            log("бумага Хейс:", k, s, t[:80])
    if st["op"]:
        close_done(st, now)
    st["seen"] = {a: b for a, b in st["seen"].items() if now - b < 8 * D}
