"""Шорт по новостям (19.12.2026 в бою; 20.12 размер уменьшен до четверти слота = 1/16 депозита).

Правило: монета-фьючерс за прошлые сутки (свеча 1d UTC, закрытие к закрытию) упала на 20% и больше, и о ней писали
новости (Telegram-каналы и новостные карты сайтов СМИ) с начала прошлых суток минус 24 ч до закрытия дня →
шорт в 00:00 UTC (02:00/03:00 Киев), стоп 40%, без тейка, выход через 5 суток. Четверть обычного залога (SIZE_K в trader.py).
Не берём: общий обвал рынка (BTC или медиана монет за день ≤ −5%, а монета упала не больше чем в 3 раза сильнее),
монеты с новостью о делистинге (их ведёт делистинг-шорт), акции/фонды (tradfi).
Исследование: news_hist.py, results/news_hist/strat.md — 2026: 157 сделок, +8,8% в среднем, 64% в плюсе;
контроль (такие же падения без новостей) ≈ −1%.

Как ловим новости: каждые 2 мин последние посты публичных Telegram-каналов (t.me/s/...), каждые 10 мин —
новостные карты сайтов СМИ (google-news sitemap). Храним 3 суток в DATA/news_posts.jsonl.
Привязка к монете: $TICKER, (TICKER), TICKERUSDT, тикер ≥3 букв словом в ВЕРХНЕМ регистре (кроме обычных слов),
полное имя проекта (CoinGecko, обновляется раз в сутки) от 5 букв.
"""
import calendar
import html
import json
import os
import re
import sys
import time
import traceback

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hayes_paper  # noqa: E402
import trade_queue as TQ  # noqa: E402
from common import DATA, get, kyiv, log, tg  # noqa: E402

try:
    from tradfi import TRADFI  # noqa: E402
except Exception:  # noqa: BLE001
    TRADFI = set()

STATE = os.path.join(DATA, "news_state.json")
POSTS = os.path.join(DATA, "news_posts.jsonl")
NAMES = os.path.join(DATA, "cg_names.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
H, D = 3600, 86400
DROP, STOP, HOLD_D, LATE_H = -20.0, 40.0, 5, 2
TG = ["wublockchainenglish", "WatcherGuru", "BWEnews", "TreeNewsFeed", "binance_announcements", "cointelegraph",
      "CryptoRankNews", "unfolded", "foresightnews", "odaily_news", "theblockbeats"]
SITEMAPS = ["https://cointelegraph.com/sitemap/google-news.xml", "https://www.theblock.co/sitemap_tbco_news.xml",
            "https://decrypt.co/news-sitemap.xml", "https://cryptoslate.com/news-sitemap.xml",
            "https://crypto.news/news-sitemap.xml", "https://beincrypto.com/sitemaps/sitemap_news.xml",
            "https://coingape.com/news-sitemap.xml", "https://coinpedia.org/news-sitemap.xml",
            "https://thedefiant.io/sitemap/news.xml", "https://protos.com/sitemap-news.xml",
            "https://www.newsbtc.com/news-sitemap.xml", "https://cryptonews.com/news-sitemap.xml",
            "https://ambcrypto.com/news-sitemap.xml", "https://cryptopotato.com/news-sitemap.xml",
            "https://zycrypto.com/news-sitemap.xml", "https://cryptobriefing.com/news-sitemap.xml",
            "https://bitcoinist.com/news-sitemap.xml", "https://www.dlnews.com/arc/outboundfeeds/sitemap-news/",
            "https://blockworks.com/news-sitemap/1"]
COMMON = set("""APR USD ETF NEW ALL TOP VIP NFT AI ON RE OK FOR THE AND PUMP LINK MOVE SAFE TRUMP WAL EARN LOAN ALPHA SEED
SPOT MARGIN FUTURES POOL CEO SEC FED CPI GDP USA BTC ETH IPO API DEX CEX TVL ATH OTC DAO KYC AML NOT ONE TWO BIG HOT
GAS RED KEY JOB WIN CAT DOG ACE ART BOND FUN NEAR SUN FLOW OPEN HIGH LOW DATA COMP MASK BAND BLUR ID HOOK CYBER
MAGIC PEOPLE WOO GALA DOGS BANANA PORTAL SIGN STORY PLUME RARE SAND AUCTION ENJ ZK BOME TOKEN COIN GOAT SWARMS""".split())
WORDS = set("""bitcoin ethereum crypto market token tokens price people story magic world power solana chain sign render
portal maker theta music space phoenix kernel origin nexus fusion matrix shell bonk hyper prime super""".split())
DELIST = re.compile(r"delist|下架", re.I)
# 21.12 (Анастасия): БУМАГА — лонг после новости об эирдропе Binance (results/ideas3/airdrop_long_summary.md).
# Только запись в файл, без Telegram и без сделок. Итог (вход через 1 ч, стоп 20%, 3 дня, с фандингом) считаем по архиву
# при разборе ≈ 21.01.2027.
AIR, AIRBIN = re.compile(r"airdrop|空投|hodler", re.I), re.compile(r"binance|币安|alpha", re.I)
AIR_CSV = os.path.join(DATA, "airdrop_paper.csv")
S = requests.Session(); S.headers.update(UA)


def load(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def save_state(st):
    st["alive"] = int(time.time())
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, STATE)


def fetch(url, **p):
    try:
        r = S.get(url, params=p or None, timeout=(8, 15))
        return r.text if r.status_code == 200 else None
    except requests.RequestException:
        return None


def add_posts(rows):
    if rows:
        with open(POSTS, "a") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_posts(since):
    out = []
    try:
        for line in open(POSTS):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r["t"] >= since:
                out.append(r)
    except OSError:
        pass
    return out


def prune():
    keep = read_posts(time.time() - 3 * D)
    tmp = POSTS + ".tmp"
    with open(tmp, "w") as f:
        for r in keep:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, POSTS)


def tg_text(t):
    t = re.sub(r"<br\s*/?>", " ", t)
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def poll_channel(ch, st):
    last = st["last_id"].get(ch, 0)
    rows, before, pages = [], None, 0
    back = last == 0                       # первый запуск: дочитать назад 48 ч
    while pages < (150 if back else 15):
        t = fetch(f"https://t.me/s/{ch}", **({"before": before} if before else {}))
        pages += 1
        if not t:
            st["errors"][ch] = st["errors"].get(ch, 0) + 1
            break
        ids = []
        for p in re.split(r'<div class="tgme_widget_message_wrap', t)[1:]:
            m = re.search(r'data-post="[^/]+/(\d+)"', p)
            d = re.search(r'datetime="([^"]+)"', p)
            if not m or not d:
                continue
            i = int(m.group(1)); ids.append(i)
            if i <= last:
                continue
            tx = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', p, re.S)
            ts = calendar.timegm(time.strptime(d.group(1)[:19], "%Y-%m-%dT%H:%M:%S"))
            if tx:
                rows.append({"t": ts, "src": "tg:" + ch, "id": i, "text": tg_text(tx.group(1))[:600]})
        if not ids or min(ids) <= last or (back and rows and min(r["t"] for r in rows) < time.time() - 2 * D):
            break
        before = min(ids); time.sleep(0.5)
    if rows:
        st["last_id"][ch] = max(r["id"] for r in rows)
    elif ch not in st["last_id"]:
        st["last_id"][ch] = 0
    return rows


def poll_sitemaps(st):
    rows = []
    seen = set(st.get("seen_urls", []))
    for u in SITEMAPS:
        t = fetch(u)
        if not t:
            continue
        for blk in re.findall(r"<url>(.*?)</url>", t, re.S):
            loc = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>", blk)
            if not loc or loc.group(1) in seen:
                continue
            lm = re.search(r"<(?:news:publication_date|lastmod)>\s*([^<]+?)\s*<", blk)
            tsx = time.time()
            if lm:
                try:
                    v = lm.group(1).strip().replace("Z", "+00:00")
                    tsx = min(tsx, calendar.timegm(time.strptime(v[:19], "%Y-%m-%dT%H:%M:%S"))
                              - (int(v[20:22]) * 3600 + int(v[23:25]) * 60) * (1 if v[19] == "+" else -1) if len(v) >= 25 else
                              calendar.timegm(time.strptime(v[:19], "%Y-%m-%dT%H:%M:%S")))
                except (ValueError, IndexError):
                    pass
            ti = re.search(r"<news:title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</news:title>", blk, re.S)
            slug = loc.group(1).rstrip("/").rsplit("/", 1)[-1]
            title = html.unescape(ti.group(1)).strip() if ti else re.sub(r"^\d+-|-\d{5,}$", "", slug).replace("-", " ")
            seen.add(loc.group(1))
            rows.append({"t": tsx, "src": u.split("/")[2], "id": loc.group(1), "text": title[:300]})
    st["seen_urls"] = list(seen)[-6000:]
    return rows


def names(st):
    if time.time() - st.get("names_t", 0) < D and os.path.exists(NAMES):
        return load(NAMES, {})
    out = {}
    for p in range(1, 9):
        try:
            r = S.get("https://api.coingecko.com/api/v3/coins/markets",
                      params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": p}, timeout=30)
            if r.status_code != 200:
                break
            for c in r.json():
                out.setdefault(c["symbol"].upper(), c["name"])
        except (requests.RequestException, ValueError):
            break
        time.sleep(6)
    if len(out) > 500:
        json.dump(out, open(NAMES, "w"), ensure_ascii=False)
        st["names_t"] = time.time()
        return out
    return load(NAMES, {})


def base(sym):
    b = sym[:-4]
    for p in ("1000000", "10000", "1000"):
        if b.startswith(p) and len(b) > len(p):
            return b[len(p):]
    return b


def pattern(b, nm):
    ps = [rf"\({re.escape(b)}\)", rf"\b{re.escape(b)}USDT\b"]
    if not b.isdigit():
        ps.append(rf"\${re.escape(b)}\b")
    if len(b) >= 3 and b not in COMMON:
        ps.append(rf"(?<![A-Za-z0-9$]){re.escape(b)}(?![A-Za-z0-9])")
    n = nm.get(b)
    if n and len(n) >= 5 and n.lower() not in WORDS and n.upper() not in COMMON:
        ps.append(rf"(?i:\b{re.escape(n)}\b)")
    return re.compile("|".join(ps))


def perps(st):
    if time.time() - st.get("perps_t", 0) > 6 * H or not st.get("perps"):
        info = get("/fapi/v1/exchangeInfo")
        if info:
            st["perps"] = sorted(x["symbol"] for x in info["symbols"] if x.get("status") == "TRADING"
                                 and x.get("contractType") == "PERPETUAL" and x["symbol"].endswith("USDT")
                                 and x["symbol"] not in TRADFI)
            st["perps_t"] = time.time()
    return set(st.get("perps", []))


def airdrop_paper(st, rows):
    P = None
    seen = st.setdefault("air_seen", {})
    for r in rows:
        if not str(r.get("src", "")).startswith("tg:"):
            continue
        tx = r["text"]
        if not (AIR.search(tx) and AIRBIN.search(tx)):
            continue
        P = P if P is not None else perps(st)
        for tk in set(re.findall(r"[\(（]\s*([A-Za-z0-9]{1,15})\s*[\)）]", tx)):
            sym = next((p_ + tk.upper() + "USDT" for p_ in ("", "1000", "1000000") if p_ + tk.upper() + "USDT" in P), None)
            if not sym or time.time() - seen.get(sym, 0) < 3 * D:
                continue
            seen[sym] = time.time()
            j = get("/fapi/v1/premiumIndex", {"symbol": sym}) or {}
            new = not os.path.exists(AIR_CSV)
            with open(AIR_CSV, "a") as f:
                if new:
                    f.write("пост (UTC),заметил (UTC),монета,цена сейчас,ставка фандинга %,канал,пост\n")
                txt = tx[:200].replace('"', "'").replace("\n", " ")
                f.write(f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(r['t']))},{time.strftime('%Y-%m-%d %H:%M', time.gmtime())},"
                        f"{sym},{j.get('markPrice', '')},{float(j.get('lastFundingRate') or 0) * 100:.4f},{r['src']},\"{txt}\"\n")
            log("новости: эирдроп (бумага)", sym, txt[:80])
    for k_ in [k_ for k_, v in seen.items() if time.time() - v > 7 * D]:
        seen.pop(k_)


MIN_TURN = 10e6          # 22.12 (Анастасия): медиана дневного оборота за 7 дней ДО дня падения ≥ $10M …
MIN_DAYS = 3             # … и хотя бы 3 дневные свечи до него (первые дни после листинга не шортим). История: news_filter.py


def turn_ok(k, t0):
    """k — дневные свечи Binance, t0 — начало дня падения (сек). → (берём?, медиана оборота $, дней истории)."""
    q = sorted(float(x[7]) for x in [x for x in k if int(x[0]) < t0 * 1000][-7:])
    if len(q) < MIN_DAYS:
        return False, 0.0, len(q)
    n = len(q); m = q[n // 2] if n % 2 else (q[n // 2 - 1] + q[n // 2]) / 2
    return m >= MIN_TURN, m, n


def log_filtered(day_end, s, v, price, m, n, text):
    """Отсеянные фильтром сигналы — в файл, без Telegram: потом проверить, не зря ли пропускаем."""
    p = os.path.join(DATA, "news_filtered.csv"); new = not os.path.exists(p)
    with open(p, "a", encoding="utf-8") as f:
        if new:
            f.write("вход был бы (UTC),монета,падение %,цена,медиана оборота $M,дней истории,пост\n")
        t = text[:120].replace('"', "'").replace("\n", " ")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(day_end))},{s},{v:.1f},{price},{m / 1e6:.2f},{n},\"{t}\"\n")


def daily_check(st, day_end):
    """day_end — 00:00 UTC (unix-сек) только что закрывшихся суток."""
    t0 = day_end - D
    info = get("/fapi/v1/exchangeInfo")
    if not info:
        tg("📰⚠️ Шорт по новостям: Binance не ответил (список монет) — сегодня пропуск"); return
    syms = [s["symbol"] for s in info["symbols"] if s.get("status") == "TRADING" and s.get("contractType") == "PERPETUAL"
            and s["symbol"].endswith("USDT") and s["symbol"] not in TRADFI]
    ch = {}
    for s in syms:
        k = get("/fapi/v1/klines", {"symbol": s, "interval": "1d", "endTime": day_end * 1000 - 1, "limit": 2})
        if k and len(k) == 2 and int(k[-1][0]) == t0 * 1000 and float(k[0][4]) > 0:
            ch[s] = (float(k[-1][4]) / float(k[0][4]) - 1) * 100
        time.sleep(0.03)
    if not ch:
        tg("📰⚠️ Шорт по новостям: нет дневных свечей — пропуск"); return
    vals = sorted(ch.values()); med = vals[len(vals) // 2]; btc = ch.get("BTCUSDT", 0.0)
    mkt = min(btc, med)
    cands = sorted([(v, s) for s, v in ch.items() if v <= DROP])
    st["last_day"] = {"day": time.strftime("%Y-%m-%d", time.gmtime(t0)), "coins": len(ch), "btc": round(btc, 2),
                      "median": round(med, 2), "drops": [(s, round(v, 1)) for v, s in cands]}
    if not cands:
        log("новости: падений ≥20% нет", st["last_day"]); return
    posts = read_posts(t0 - D)
    posts = [p for p in posts if p["t"] < day_end]
    nm = names(st)
    took, notes = [], []
    for v, s in cands:
        if mkt <= -5 and v > 3 * mkt:
            notes.append(f"{s} {v:+.0f}% — общий обвал (BTC {btc:+.1f}%, медиана {med:+.1f}%), пропуск"); continue
        rx = pattern(base(s), nm)
        hits = [p for p in posts if rx.search(p["text"])]
        if not hits:
            notes.append(f"{s} {v:+.0f}% — новостей нет, пропуск"); continue
        if any(DELIST.search(p["text"]) for p in hits):
            notes.append(f"{s} {v:+.0f}% — новость о делистинге (это делистинг-шорт), пропуск"); continue
        h = sorted(hits, key=lambda p: p["t"])[0]
        k = get("/fapi/v1/klines", {"symbol": s, "interval": "1d", "endTime": day_end * 1000 - 1, "limit": 8})
        if not k:
            notes.append(f"{s} {v:+.0f}% — не смог проверить оборот, пропуск"); continue
        ok, m, n = turn_ok(k, t0)
        if not ok:
            notes.append(f"{s} {v:+.0f}% — фильтр: оборот ${m / 1e6:.1f}M, дней истории {n}, пропуск")
            log_filtered(day_end, s, v, k[-1][4], m, n, h["text"]); continue
        TQ.emit("новости", s, "SELL", sl_pct=STOP, tp_pct=None, close_at=int(day_end + HOLD_D * D), candle=t0,
                note=h["text"][:80])
        took.append(s)
        tg(f"🔴 ШОРТ по новостям · {s}\n📰 За сутки {v:+.1f}%, о монете пишут ({len(hits)} упом.): "
           f"«{h['text'][:140]}» [{h['src']}]\n"
           f"Стоп +{STOP:g}% · без тейка · закрыть {kyiv(int((day_end + HOLD_D * D) * 1000))}\n"
           f"Четверть обычного залога (1/16 депозита). 🤖 Торгующий бот входит сам.")
    log("новости:", st["last_day"]["day"], "взял", took, "|", "; ".join(notes))
    st["last_day"]["took"] = took; st["last_day"]["notes"] = notes


def main():
    st = load(STATE, {})
    st.setdefault("last_id", {}); st.setdefault("errors", {})
    first = not st.get("started")
    if first:
        st["started"] = int(time.time())
        tg("📰 Шорт по новостям включён: монета упала за сутки на 20%+ и о ней пишут новости → шорт в 02:00 по Киеву "
           f"(00:00 UTC), стоп {STOP:g}%, без тейка, выход через {HOLD_D} дней, половина залога. "
           "Общие обвалы рынка и делистинги не берём.")
    st["warm"] = False
    log("новости: старт, каналов", len(TG), "сайтов", len(SITEMAPS))
    save_state(st)
    t_sm = 0
    while True:
        try:
            now = time.time()
            rows = []
            for ch in TG:
                t1 = time.time(); got = poll_channel(ch, st)
                if st.get("warm"):
                    rows += got
                else:
                    log(f"новости: {ch} — постов {len(got)}, {time.time() - t1:.0f} с, ошибок {st['errors'].get(ch, 0)}")
                    add_posts(got); save_state(st)
            if now - t_sm > 600:
                t1 = time.time(); sm = poll_sitemaps(st); rows += sm; t_sm = now
                if not st.get("warm"):
                    log(f"новости: сайты СМИ — статей {len(sm)}, {time.time() - t1:.0f} с")
            st["warm"] = True
            add_posts(rows)
            try:
                airdrop_paper(st, rows)
            except Exception:  # noqa: BLE001
                log(traceback.format_exc())
            try:                                                     # 02.01.2027: посты Артура Хейса — бумага, без денег и Telegram
                hayes_paper.step(st, rows, lambda: perps(st))
            except Exception:  # noqa: BLE001
                log(traceback.format_exc())
            day_end = int(now // D * D)
            if st.get("done_day") != day_end and now - day_end >= 20:
                if now - day_end <= LATE_H * H:
                    daily_check(st, day_end)
                else:
                    log("новости: проверка за сутки пропущена — опоздание", kyiv(day_end * 1000))
                st["done_day"] = day_end
                prune()
            save_state(st)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        time.sleep(10 if time.time() % D < 180 else 120 - time.time() % 120 + 1)


if __name__ == "__main__":
    main()
