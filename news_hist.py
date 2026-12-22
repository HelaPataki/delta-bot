"""Новости по монетам на истории 2026: было ли что-то ДО сильного движения (±20% за день) и что было потом (19.12.2026).

ИСТОЧНИКИ (бесплатно, без ключей):
  • карты сайтов (sitemap) крипто-СМИ: заголовок из адреса/тега, дата — из адреса или lastmod (точность ~день);
  • архивы публичных Telegram-каналов новостей (t.me/s/...): точное время поста — главное для «до или после».
ШАГИ:  python news_hist.py collect  → results/news_hist/articles.csv.gz, tg.csv.gz
       python news_hist.py analyze  → results/news_hist/summary.md, events.csv
ПРИВЯЗКА К МОНЕТЕ: $TICKER, (TICKER), TICKERUSDT, тикер ≥3 букв словом в ВЕРХНЕМ регистре (кроме обычных слов),
  либо полное имя проекта (CoinGecko) от 5 букв, не обычное английское слово.
ВРЕМЯ ДВИЖЕНИЯ: по часовым свечам — час, когда монета прошла половину дневного хода. Новость «до» — за 24 ч до этого часа.
ТИП НОВОСТИ — по словам (взлом, листинг, делистинг, партнёрство, разблокировка, обновление/мейннет, ETF, выкуп/сжигание,
  суд/регулятор, эирдроп, кит/перевод); «обзор цены» (surge/soar/plunge/rally/…) — это реакция, не причина.
Живых ботов не трогает.
"""
import datetime as dt
import html
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

YR = int(os.environ.get("NEWS_YEAR", 2026))              # 22.12: тот же прогон за другой год (NEWS_YEAR=2025)
os.environ.setdefault("START", f"{YR - 1}-12-01")
import round_break as RB  # noqa: E402

RB.START = dt.date(YR - 1, 12, 1)
OUT = "results/news_hist" if YR == 2026 else f"results/news_{YR}"
MOVES = "results/news_moves/moves.csv" if YR == 2026 else f"results/news_{YR}/moves.csv"
if os.environ.get("NEWS_OUT"):                                 # другой набор источников (например, только TG)
    OUT = os.environ["NEWS_OUT"]; MOVES = f"{OUT}/moves.csv"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
SINCE = pd.Timestamp(f"{YR - 1}-12-20", tz="UTC")
UNTIL = pd.Timestamp(f"{YR + 1}-01-08", tz="UTC")
H = 3_600_000
D = 86_400_000

SITES = {  # индекс карты сайта
    "theblock": "https://www.theblock.co/sitemap_tbco_index.xml",
    "decrypt": "https://decrypt.co/sitemap_index.xml",
    "cointelegraph": "https://cointelegraph.com/sitemap.xml",
    "blockworks": "https://blockworks.com/news-sitemap-index.xml",
    "cryptoslate": "https://cryptoslate.com/sitemap_index.xml",
    "dlnews": "https://www.dlnews.com/arc/outboundfeeds/sitemap-archive-index/",
    "crypto.news": "https://crypto.news/sitemap_index.xml",
    "beincrypto": "https://beincrypto.com/sitemaps/sitemap_index.xml",
    "cryptopotato": "https://cryptopotato.com/sitemap_index.xml",
    "bitcoinist": "https://bitcoinist.com/sitemap_index.xml",
    "newsbtc": "https://www.newsbtc.com/sitemap_index.xml",
    "coinpedia": "https://coinpedia.org/sitemap_index.xml",
    "thedefiant": "https://thedefiant.io/sitemap/index.xml",
    "cryptobriefing": "https://cryptobriefing.com/sitemap_index.xml",
    "coingape": "https://coingape.com/sitemap_index.xml",
    "ambcrypto": "https://ambcrypto.com/sitemap_index.xml",
    "zycrypto": "https://zycrypto.com/sitemap_index.xml",
    "cryptonews": "https://cryptonews.com/sitemap_index.xml",
    "protos": "https://protos.com/sitemap_index.xml",
}
SKIP_SM = re.compile(r"author|categor|tag|page-|video|predict|price|event|glossary|learn|guide|review|coin-pred|exchange|"
                     r"people|press|sponsor|web-stor|local|hashtag|content_type|editor|ad-group|top\.xml|wiki|course", re.I)
TG = ["wublockchainenglish", "WatcherGuru", "BWEnews", "TreeNewsFeed", "binance_announcements", "cointelegraph",
      "CryptoRankNews", "unfolded", "theblockbeats", "foresightnews", "odaily_news", "whale_alert_io_SKIP"]
TG = [c for c in TG if not c.endswith("_SKIP")]


def get(u, tries=4, **k):
    for i in range(tries):
        try:
            r = requests.get(u, headers=UA, timeout=40, **k)
            if r.status_code == 429:
                time.sleep(10 * (i + 1)); continue
            return r
        except Exception:  # noqa: BLE001
            time.sleep(3 * (i + 1))
    return None


def parse_urlset(t):
    out = []
    for blk in re.findall(r"<url>(.*?)</url>", t, re.S):
        loc = re.search(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>", blk)
        if not loc:
            continue
        lm = re.search(r"<(?:news:publication_date|lastmod)>\s*([^<]+?)\s*<", blk)
        ti = re.search(r"<news:title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</news:title>", blk, re.S)
        out.append((loc.group(1), lm.group(1) if lm else None, html.unescape(ti.group(1)).strip() if ti else None))
    return out


def site(name, idx):
    r = get(idx)
    if r is None or r.status_code != 200:
        return name, [], f"индекс {getattr(r, 'status_code', 'нет ответа')}"
    t = r.text
    sms = re.findall(r"<sitemap>(.*?)</sitemap>", t, re.S)
    cand = []
    for s in sms:
        loc = re.search(r"<loc>\s*([^<]+?)\s*</loc>", s).group(1).replace("http://", "https://")
        lm = re.search(r"<lastmod>\s*([^<]+?)\s*</lastmod>", s)
        if SKIP_SM.search(loc.rsplit("/", 1)[-1]) and "news" not in loc.rsplit("/", 1)[-1]:
            continue
        if name == "dlnews":
            m = re.search(r"/(\d{4})-(\d{2})/", loc)
            if not m or (m.group(1), m.group(2)) < (str(YR - 1), "12"):
                continue
        lmv = pd.to_datetime(lm.group(1), utc=True, errors="coerce") if lm else None
        if lmv is not None and lmv is not pd.NaT and lmv < SINCE:
            continue
        cand.append((loc, lmv))
    # без lastmod — идём с конца (у WordPress новые карты в конце), пока даты не уйдут раньше 2026
    rows, used, old_streak = [], 0, 0
    order = [c for c in cand if c[1] is not None] + [c for c in reversed(cand) if c[1] is None]
    for loc, lmv in order:
        if used >= (160 if YR == 2026 else 700):
            break
        r = get(loc); used += 1
        if r is None or r.status_code != 200:
            continue
        got = parse_urlset(r.text)
        fresh = 0
        for u, d, ti in got:
            m = re.search(r"/(20\d\d)-(\d\d)-(\d\d)-", u)
            ts = pd.Timestamp(f"{m.group(1)}-{m.group(2)}-{m.group(3)}", tz="UTC") if m else \
                pd.to_datetime(d, utc=True, errors="coerce") if d else pd.NaT
            if ts is pd.NaT or ts < SINCE:
                continue
            fresh += 1
            if ts >= UNTIL:
                continue
            slug = u.rstrip("/").rsplit("/", 1)[-1]
            slug = re.sub(r"^20\d\d-\d\d-\d\d-|-\d{5,}$|^\d{5,}-?", "", slug)
            rows.append((name, ts, ti or slug.replace("-", " "), u, bool(m) or bool(ti)))
        if lmv is None:
            old_streak = old_streak + 1 if fresh == 0 and got else 0
            if old_streak >= 2:
                break
        time.sleep(0.4)
    return name, rows, f"карт {used}, статей {len(rows)}"


def tg_text(t):
    t = re.sub(r"<br\s*/?>", " ", t)
    return html.unescape(re.sub(r"<[^>]+>", "", t)).strip()


def channel(ch):
    rows, before, pages, stop = [], None, 0, False
    t_start = time.time()
    while not stop and pages < 4000 and time.time() - t_start < 150 * 60:
        r = get(f"https://t.me/s/{ch}", params={"before": before} if before else None)
        pages += 1
        if pages % 100 == 0:
            print(ch, pages, rows[-1][1] if rows else "-", flush=True)
            pd.DataFrame(rows, columns=["src", "ts", "title", "url", "exact"]).to_csv(f"{OUT}/tg_{ch}.csv.gz", index=False)
        if r is None or r.status_code != 200:
            break
        posts = re.split(r'<div class="tgme_widget_message_wrap', r.text)[1:]
        ids = []
        for p in posts:
            m = re.search(r'data-post="[^/]+/(\d+)"', p)
            d = re.search(r'datetime="([^"]+)"', p)
            if not m or not d:
                continue
            ids.append(int(m.group(1)))
            ts = pd.Timestamp(d.group(1)).tz_convert("UTC")
            if ts < SINCE:
                stop = True; continue
            tx = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', p, re.S)
            if tx:
                rows.append(("tg:" + ch, ts, tg_text(tx.group(1))[:600], f"https://t.me/{ch}/{m.group(1)}", True))
        if not ids:
            break
        nb = min(ids)
        if before is not None and nb >= before:
            break
        before = nb
        time.sleep(0.3)
    os.makedirs(OUT, exist_ok=True)
    pd.DataFrame(rows, columns=["src", "ts", "title", "url", "exact"]).to_csv(f"{OUT}/tg_{ch}.csv.gz", index=False)
    open(f"{OUT}/log_tg_{ch}.txt", "w").write(f"tg {ch}: страниц {pages}, постов {len(rows)}, до {rows[-1][1] if rows else '-'}")
    return ch, rows, f"страниц {pages}, постов {len(rows)}"


def collect_sites():
    os.makedirs(OUT, exist_ok=True)
    log = []
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda kv: site(*kv), SITES.items()))
    arts = []
    for n, rows, msg in res:
        log.append(f"{n}: {msg}"); arts += rows
    print("\n".join(log), flush=True)
    a = pd.DataFrame(arts, columns=["src", "ts", "title", "url", "exact"]).drop_duplicates("url")
    a.to_csv(f"{OUT}/articles.csv.gz", index=False)
    open(f"{OUT}/log_sites.txt", "w").write("\n".join(log))


# ----------------------------------------------------------------- анализ
COMMON = set("""APR USD ETF NEW ALL TOP VIP NFT AI ON RE OK FOR THE AND PUMP LINK MOVE SAFE TRUMP WAL EARN LOAN ALPHA SEED
SPOT MARGIN FUTURES POOL CEO SEC FED CPI GDP USA BTC ETH IPO API DEX CEX TVL ATH OTC DAO KYC AML NOT ONE TWO BIG HOT
GAS RED KEY JOB WIN CAT DOG ACE ART BOND FUN NEAR SUN FLOW OPEN HIGH LOW DATA COMP MASK BAND BLUR ID HOOK CYBER
MAGIC PEOPLE WOO GALA DOGS BANANA PORTAL SIGN STORY PLUME RARE SAND AUCTION ENJ ZK BOME TOKEN COIN GOAT SWARMS""".split())
WORDS = set("""bitcoin ethereum crypto market token tokens price people story magic world power solana chain sign render
portal maker theta music space phoenix kernel origin nexus fusion matrix shell bonk hyper prime super""".split())
KIND = [("взлом", r"hack|exploit|drain|stolen|attack|breach|vulnerab"),
        ("делистинг", r"delist|remove .*trading|monitoring tag|seed tag"),
        ("листинг", r"\blist(s|ed|ing)?\b|launch(es|ed)? .*(perp|futures|spot|trading)|will add|adds? .*(perp|futures|trading)"),
        ("разблокировка", r"unlock|vesting"),
        ("ETF", r"\betf\b|etp\b"),
        ("выкуп/сжигание", r"buyback|buy back|burn"),
        ("эирдроп", r"airdrop"),
        ("партнёрство/интеграция", r"partner|integrat|collaborat|acqui|invest(s|ed|ment) in|raise[sd]? |funding round"),
        ("обновление/мейннет", r"mainnet|upgrade|launch|v2|v3|roadmap|tokenomics"),
        ("суд/регулятор", r"\bsec\b|lawsuit|court|regulat|ban\b|charged|probe|investigat"),
        ("кит/перевод", r"whale|transferred|deposit(ed)? .*(binance|exchange)|moved .* to|withdr"),
        ("обзор цены", r"surge|soar|rall(y|ies)|plunge|crash|jump|spike|tumble|slump|skyrocket|dump|pump|rocket|"
                       r"price (analysis|prediction)|gain|drop|falls?|rises?|climb|sink|plummet|%")]


def names():
    out = {}
    for p in range(1, 9):
        r = get("https://api.coingecko.com/api/v3/coins/markets",
                params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": p})
        if r is None or r.status_code != 200:
            time.sleep(30); continue
        for c in r.json():
            out.setdefault(c["symbol"].upper(), c["name"])
        time.sleep(8)
    return out


def kind_of(t):
    tl = t.lower()
    ks = [k for k, rx in KIND if re.search(rx, tl)]
    cause = [k for k in ks if k != "обзор цены"]
    return (cause[0] if cause else ("обзор цены" if ks else "прочее")), ks


def move_hour(sym, day, v):
    try:
        k = KL.get(sym)
        if k is None:
            return None
        t0 = int(pd.Timestamp(day, tz="UTC").timestamp() * 1000)
        prev = k[k.open_time < t0].tail(1)
        if prev.empty:
            return None
        base = float(prev.close.iloc[0])
        d = k[(k.open_time >= t0) & (k.open_time < t0 + D)]
        ch = (d.close.astype(float) / base - 1) * 100
        hit = d[(ch >= v / 2) if v > 0 else (ch <= v / 2)]
        return int(hit.open_time.iloc[0]) if len(hit) else t0 + 12 * H
    except Exception:  # noqa: BLE001
        return None


KL = {}


def analyze():
    from news_moves import base
    ev = pd.read_csv(MOVES)
    import glob
    a = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{OUT}/articles.csv.gz")) + sorted(glob.glob(f"{OUT}/tg_*.csv.gz"))])
    a["ts"] = pd.to_datetime(a.ts, utc=True, format="mixed")
    a["ms"] = a.ts.map(lambda x: int(x.timestamp() * 1000))
    a["title"] = a.title.fillna("").astype(str)
    a["tg"] = a.src.str.startswith("tg:")
    nm = names()
    print("имён CoinGecko", len(nm), flush=True)
    syms = sorted(ev["монета"].unique())

    def kl(s):
        try:
            k = RB.klines(s, "1h")
            return s, None if k is None else k[["open_time", "close"]]
        except Exception:  # noqa: BLE001
            return s, None
    with ThreadPoolExecutor(8) as ex:
        KL.update(dict(ex.map(kl, syms)))
    print("часовых свечей", sum(v is not None for v in KL.values()), "/", len(syms), flush=True)

    titles = a.title.to_numpy(); ms = a.ms.to_numpy(); tgf = a.tg.to_numpy(); srcs = a.src.to_numpy(); urls = a.url.to_numpy()
    order = np.argsort(ms); ms_s = ms[order]
    pats = {}
    rows = []
    for _, e in ev.iterrows():
        s, v = e["монета"], float(e["ход дня %"])
        b = base(s)
        if b not in pats:
            ps = [rf"\${re.escape(b)}\b", rf"\({re.escape(b)}\)", rf"\b{re.escape(b)}USDT\b"]
            if len(b) >= 3 and b not in COMMON:
                ps.append(rf"(?<![A-Za-z0-9$]){re.escape(b)}(?![A-Za-z0-9])")
            n = nm.get(b)
            if n and len(n) >= 5 and n.lower() not in WORDS and n.upper() not in COMMON:
                ps.append(rf"(?i:\b{re.escape(n)}\b)")
            pats[b] = re.compile("|".join(ps))
        mh = move_hour(s, e["дата"], v)
        t0 = int(pd.Timestamp(e["дата"], tz="UTC").timestamp() * 1000)
        ref = mh if mh is not None else t0 + 12 * H
        lo, hi = np.searchsorted(ms_s, ref - 48 * H), np.searchsorted(ms_s, ref + 24 * H)
        hits = []
        for j in order[lo:hi]:
            if pats[b].search(titles[j]):
                hits.append(j)
        before = [j for j in hits if ref - 24 * H <= ms[j] < ref and (tgf[j] or ms[j] < ref - 0)]
        # статьи СМИ с датой без времени: «до» только если дата раньше дня движения
        before = [j for j in before if tgf[j] or ms[j] < t0]
        after = [j for j in hits if ms[j] >= ref and ms[j] < ref + 24 * H]
        kb = [kind_of(titles[j]) for j in before]
        cause = [k for k, _ in kb if k not in ("обзор цены", "прочее")]
        grp = ("до движения: " + pd.Series(cause).mode().iloc[0]) if cause else \
            ("до: только обзоры/прочее" if before else ("новости только после" if after else "новостей нет"))
        if e["тип"] == "весь рынок":
            grp = "весь рынок"
        cov = sorted(ms[j] for j in hits if ref - 24 * H <= ms[j] < ref + 24 * H)
        rows.append({**e.to_dict(), "первая новость ms": cov[0] if cov else None,
                     "новостей к закрытию дня": sum(1 for x in cov if x < t0 + D),
                     "делистинг рядом": any(re.search(r"delist|下架", titles[j], re.I) for j in hits),
                     "час движения": pd.to_datetime(ref, unit="ms").strftime("%m-%d %H:%M") if mh else "",
                     "группа": grp, "новостей до": len(before), "после": len(after),
                     "пример до": " || ".join(f"[{srcs[j]}] {titles[j][:120]}" for j in before[:2]),
                     "пример после": " || ".join(f"[{srcs[j]}] {titles[j][:120]}" for j in after[:2])})
    r = pd.DataFrame(rows)
    r.to_csv(f"{OUT}/events.csv", index=False)

    def tab(df):
        g = df.groupby("группа")
        t = pd.DataFrame({"n": g.size()})
        for c in ("+1д %", "+3д %", "+7д %"):
            t[c + " медиана"] = g[c].median().round(1)
            t[c + " >0"] = (g[c].apply(lambda x: (x > 0).mean() * 100)).round(0)
        t["+7д % среднее"] = g["+7д %"].mean().round(1)
        return t.sort_values("n", ascending=False)

    ins = sum((open(f).read().splitlines() for f in sorted(glob.glob(f"{OUT}/log_*.txt"))), [])
    L = ["# Новости до/после сильных движений 2026", "",
         f"Новостей собрано: СМИ {int((~a.tg).sum())}, Telegram {int(a.tg.sum())}. Событий: {len(r)}.", "",
         "Источники: " + "; ".join(ins), ""]
    for d in ("рост", "падение"):
        L += [f"## {d}", "", tab(r[r["направление"] == d]).to_markdown(), ""]
        L += [f"### {d}, топ-200 по обороту", "", tab(r[(r["направление"] == d) & (r["место по обороту"] < 200)]).to_markdown(), ""]
    L += ["## Примеры «до движения»", "",
          r[r["группа"].str.startswith("до движения")].sort_values("ход дня %", key=abs, ascending=False)
          .head(30)[["дата", "монета", "ход дня %", "час движения", "группа", "пример до", "+3д %", "+7д %"]].to_markdown(index=False), ""]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:60]))


def strat():
    """Шорт после падения ≥20% за день, о котором пишут новости (не делистинг). Контроль — такие же падения без новостей."""
    r = pd.read_csv(f"{OUT}/events.csv")
    r = r[r["направление"] == "падение"].copy()
    r["t0"] = pd.to_datetime(r["дата"], utc=True).map(lambda x: int(x.timestamp() * 1000))
    deli = r["делистинг рядом"].astype(bool) | r["тип"].astype(str).str.contains("делистинг")
    news_any = r["группа"].isin(["новости только после", "до: только обзоры/прочее"]) | r["группа"].str.startswith("до движения")
    groups = {
        "A: новости к закрытию дня (вход в 00:00 UTC)": (r, news_any & ~deli & (r["новостей к закрытию дня"] > 0) & (r["тип"] != "весь рынок"), 0),
        "B: новости за сутки (вход через день)": (r, news_any & ~deli & (r["тип"] != "весь рынок"), 1),
        "контроль: без новостей (вход в 00:00)": (r, (r["группа"] == "новостей нет") & ~deli, 0),
        "контроль: без новостей (вход через день)": (r, (r["группа"] == "новостей нет") & ~deli, 1),
        "все падения кроме рынка/делистинга (00:00)": (r, ~deli & (r["тип"] != "весь рынок"), 0)}
    syms = sorted(r["монета"].unique())

    def kd(s_):
        try:
            k = RB.klines(s_, "1d")
            return s_, None if k is None else k[["open_time", "open", "high", "low", "close"]].astype(float)
        except Exception:  # noqa: BLE001
            return s_, None
    with ThreadPoolExecutor(8) as ex:
        K = dict(ex.map(kd, syms))
    FEE = 0.1  # % туда-обратно с проскальзыванием

    def trade(e, delay, sl, hold):
        k = K.get(e["монета"])
        if k is None:
            return None
        i0 = k.index[k.open_time == e["t0"] + (1 + delay) * D]
        if not len(i0):
            return None
        i0 = i0[0]
        entry = k.open[i0]
        for i in range(i0, min(i0 + hold, len(k))):
            if k.high[i] >= entry * (1 + sl / 100):
                return -sl - FEE, int(k.open_time[i])
        last = min(i0 + hold, len(k)) - 1
        return (1 - k.close[last] / entry) * 100 - FEE, int(k.open_time[last])

    L = ["# Шорт после падения ≥20% с новостями (2026)", "",
         "Вход: открытие следующего дня (00:00 UTC = 02:00 Киев) или днём позже. Стоп по максимуму дня (если стоп и выход "
         "в один день — считаем стоп). Комиссия+проскальзывание 0.1%. Фандинг не учтён (у падающих монет шортисты часто платят).", ""]
    best = None
    for name, (df, mask, delay) in groups.items():
        sub = df[mask]
        L += [f"## {name} — событий {len(sub)}", "", "| стоп % | держим дн | сделок | среднее % | медиана % | win % | стопов % | худший месяц (сумма %) | сумма % |",
              "|---|---|---|---|---|---|---|---|---|"]
        for sl in (15, 25, 40, 1000):
            for hold in (3, 5, 7):
                res = [(e["дата"], *x) for _, e in sub.iterrows() if (x := trade(e, delay, sl, hold)) is not None]
                if name.startswith("A") and hold == 5 and sl in (25, 40):
                    pd.DataFrame([(e["монета"], int(e["t0"]) + D, *x) for _, e in sub.iterrows()
                                  if (x := trade(e, delay, sl, hold)) is not None],
                                 columns=["монета", "вход", "r", "выход_день"]).to_csv(
                                 f"{OUT}/news_short_trades.csv" if sl == 40 else f"{OUT}/news_short_trades_sl{sl}.csv", index=False)
                if not res:
                    continue
                t = pd.DataFrame(res, columns=["d", "p", "exit"])
                mon = t.groupby(t.d.str[:7]).p.sum()
                L.append(f"| {sl if sl < 1000 else 'нет'} | {hold} | {len(t)} | {t.p.mean():+.1f} | {t.p.median():+.1f} | "
                         f"{(t.p > 0).mean()*100:.0f} | {(t.p <= -sl - FEE + 1e-9).mean()*100:.0f} | {mon.min():+.0f} ({mon.idxmin()}) | {t.p.sum():+.0f} |")
                if name.startswith("A") and (sl, hold) in ((25, 5), (40, 5), (40, 3), (1000, 5)):
                    best = (best or []) + [(sl, hold, t)]
        L.append("")
    for sl, hold, t in (best or []):
        t = t.sort_values("d")
        for k_ in (1, 0.5, 0.25):
            eq, peak, dd, open_ = 100.0, 100.0, 0.0, []
            for _, x in t.iterrows():
                now = pd.Timestamp(x.d, tz="UTC").value // 10**6 + D
                open_ = [o for o in open_ if o > now]
                if len(open_) >= 4:
                    continue
                eq += eq / 4 * 2 * k_ * x.p / 100
                open_.append(x.exit)
                peak = max(peak, eq); dd = max(dd, 1 - eq / peak)
            L.append(f"A, стоп {sl if sl < 1000 else 'нет'}%, {hold} дн, размер {k_:g} от обычного: $100 → **${eq:,.0f}**, просадка {dd*100:.0f}%")
        mon = t.groupby(t.d.str[:7]).p.agg(["size", "sum"]).round(0)
        L += ["", "по месяцам: " + ", ".join(f"{m[5:]}: {int(r_['sum']):+d} ({int(r_['size'])})" for m, r_ in mon.iterrows()), ""]
    open(f"{OUT}/strat.md", "w").write("\n".join(L))
    print("\n".join(L))


def grid():
    """Сетка выходов для шорта по новостям (группа A): срок 1–10 дн × тейк × стоп; по дневным свечам, и по часовым для точности."""
    r = pd.read_csv(f"{OUT}/events.csv")
    r = r[r["направление"] == "падение"].copy()
    r["t0"] = pd.to_datetime(r["дата"], utc=True).map(lambda x: int(x.timestamp() * 1000))
    deli = r["делистинг рядом"].astype(bool) | r["тип"].astype(str).str.contains("делистинг")
    news_any = r["группа"].isin(["новости только после", "до: только обзоры/прочее"]) | r["группа"].str.startswith("до движения")
    A = r[news_any & ~deli & (r["новостей к закрытию дня"] > 0) & (r["тип"] != "весь рынок")]
    C = r[(r["группа"] == "новостей нет") & ~deli]

    def kh(s_):
        try:
            k = RB.klines(s_, "1h")
            return s_, None if k is None else k[["open_time", "open", "high", "low", "close"]].astype(float).reset_index(drop=True)
        except Exception:  # noqa: BLE001
            return s_, None
    with ThreadPoolExecutor(8) as ex:
        K = dict(ex.map(kh, sorted(set(A["монета"]) | set(C["монета"]))))
    FEE = 0.1

    def path(e):
        k = K.get(e["монета"])
        if k is None:
            return None
        t = e["t0"] + D
        i0 = k.index[k.open_time == t]
        if not len(i0):
            return None
        i0 = i0[0]
        return k.iloc[i0:i0 + 10 * 24], k.open[i0]

    def sim(P, sl, tp, hold_h, trail=None):
        out = []
        for seg, entry in P:
            seg = seg.iloc[:hold_h]
            res, best = None, entry
            for o, h, l, c in zip(seg.open, seg.high, seg.low, seg.close):
                if h >= entry * (1 + sl / 100):
                    res = -sl; break
                if tp and l <= entry * (1 - tp / 100):
                    res = tp; break
                best = min(best, l)
                if trail and best <= entry * (1 - trail[0] / 100) and h >= best * (1 + trail[1] / 100):
                    res = (1 - best * (1 + trail[1] / 100) / entry) * 100; break
            if res is None:
                res = (1 - seg.close.iloc[-1] / entry) * 100
            out.append(res - FEE)
        return np.array(out)
    PA = [x for _, e in A.iterrows() if (x := path(e)) is not None]
    PC = [x for _, e in C.iterrows() if (x := path(e)) is not None]
    months = [pd.to_datetime(e["t0"], unit="ms").strftime("%m") for _, e in A.iterrows() if path(e) is not None]
    L = ["# Шорт по новостям: когда выходить (часовые свечи, 2026)", "",
         f"Сделок {len(PA)} (контроль без новостей {len(PC)}). Вход 00:00 UTC после дня падения. Комиссия 0,1%.", "",
         "## Срок × стоп (без тейка): средняя сделка % / доля в плюсе / худший месяц (сумма)", ""]
    hdr = "| стоп \\ дней | " + " | ".join(str(d) for d in (1, 2, 3, 4, 5, 6, 7, 10)) + " |"
    for name, P in (("с новостями", PA), ("контроль", PC)):
        L += [f"### {name}", "", hdr, "|---" * 9 + "|"]
        for sl in (25, 40, 60):
            cells = []
            for d in (1, 2, 3, 4, 5, 6, 7, 10):
                x = sim(P, sl, None, d * 24)
                if name == "с новостями":
                    mm = pd.Series(x).groupby(months).sum().min()
                    cells.append(f"{x.mean():+.1f} / {(x > 0).mean()*100:.0f}% / {mm:+.0f}")
                else:
                    cells.append(f"{x.mean():+.1f}")
            L.append(f"| {sl} | " + " | ".join(cells) + " |")
        L.append("")
    L += ["## Тейк (стоп 40%): средняя сделка % при сроке 3 / 5 / 7 дней", "", "| тейк % | 3 дн | 5 дн | 7 дн | в плюсе (5 дн) |", "|---|---|---|---|---|"]
    for tp in (10, 15, 20, 25, 30, 40, 50):
        xs = [sim(PA, 40, tp, d * 24) for d in (3, 5, 7)]
        L.append(f"| {tp} | {xs[0].mean():+.1f} | {xs[1].mean():+.1f} | {xs[2].mean():+.1f} | {(xs[1] > 0).mean()*100:.0f}% |")
    L += ["", "## Трейлинг (стоп 40%, срок 7 дн): включается после падения на X%, выход при отскоке на Y% от минимума", "",
          "| X % | Y % | средняя % | в плюсе |", "|---|---|---|---|"]
    for a_ in (10, 20, 30):
        for b_ in (10, 15, 20):
            x = sim(PA, 40, None, 7 * 24, (a_, b_))
            L.append(f"| {a_} | {b_} | {x.mean():+.1f} | {(x > 0).mean()*100:.0f}% |")
    x5 = sim(PA, 40, None, 5 * 24)
    L += ["", f"Для сравнения текущее правило (стоп 40%, 5 дней, по часовым свечам): {x5.mean():+.1f}% в среднем, в плюсе {(x5 > 0).mean()*100:.0f}%."]
    open(f"{OUT}/exit_grid.md", "w").write("\n".join(L))
    print("\n".join(L))


def fund():
    """20.12 (OUSDT платил −0,41%/ч): фандинг в шорте по новостям и делистинг-шорте. Архив fundingRate (помесячный, текущего
    месяца в архиве нет). Шорт получает ставку (минус — платит). Пропуск выплат ≤ −0,3%: +|ставка| − 0,1% комиссии
    (ход цены через выплату ≈ 0, как в исследовании Upbit). Выход по стопу внутри дня не известен по часу → выплаты
    считаем до конца срока/дня стопа (чуть завышает фандинг)."""
    from spot_listing2 import funding
    n = pd.read_csv(f"{OUT}/news_short_trades.csv")
    N = pd.DataFrame({"стратегия": "новости", "монета": n["монета"], "вход": n["вход"], "выход": n["выход_день"] + D, "r": n["r"]})
    t = pd.read_csv("results/delist_short/trades.csv").merge(pd.read_csv("results/delist_short/profile.csv"), on=["монета", "тип", "год"])
    t = t[t["падение 1-й час %"] <= -3]
    ann = pd.to_datetime(t["объявление (UTC)"], utc=True).map(lambda x: int(x.timestamp() * 1000))
    DL = pd.DataFrame({"стратегия": "делистинг", "монета": t["монета"].values, "вход": (ann + H).values,
                       "выход": (ann + (t["дней до делиста"] * D).astype("int64") - H).values, "r": t["+1ч до делиста стоп 25"].values,
                       "год": t["год"].values})
    N["год"] = pd.to_datetime(N["вход"], unit="ms").dt.year
    A = pd.concat([N, DL], ignore_index=True)

    def one(r):
        f = funding(r["монета"], int(r["вход"]), int(r["выход"]))
        if f is None:
            return None
        f = f[(f.t >= r["вход"]) & (f.t < r["выход"])]
        rr = f.r * 100
        return rr.sum(), rr[rr <= -0.3].sum(), int((rr <= -0.3).sum()), len(f), rr.min() if len(rr) else 0.0, \
            int(pd.to_datetime(r["вход"], unit="ms").strftime("%Y%m") < pd.Timestamp.utcnow().strftime("%Y%m"))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, A.to_dict("records")))
    A["есть"] = [x is not None for x in res]
    for i, c in enumerate(["фандинг %", "плохие %", "плохих", "выплат", "худшая %", "архив"]):
        A[c] = [x[i] if x is not None else np.nan for x in res]
    A = A[A["есть"] & (A["архив"] == 1)].copy()
    A["с фандингом"] = A["r"] + A["фандинг %"]
    A["с пропуском"] = A["с фандингом"] - A["плохие %"] - 0.1 * A["плохих"]
    A.to_csv(f"{OUT}/funding_news_delist.csv", index=False)
    L = ["# Фандинг в шорте по новостям и делистинг-шорте", "", fund.__doc__.strip(), ""]
    for st_ in ("новости", "делистинг"):
        X = A[A["стратегия"] == st_]
        g = X.groupby("год")
        tb = pd.DataFrame({"сделок": g.size(), "без фандинга %": g["r"].mean(), "фандинг %": g["фандинг %"].mean(),
                           "с фандингом %": g["с фандингом"].mean(), "с пропуском ≤−0,3% %": g["с пропуском"].mean(),
                           "сделок с плохими выплатами": g["плохих"].apply(lambda x: (x > 0).sum())}).round(2)
        tb.loc["все"] = [len(X), X["r"].mean(), X["фандинг %"].mean(), X["с фандингом"].mean(), X["с пропуском"].mean(), (X["плохих"] > 0).sum()]
        L += [f"## {st_}", "", tb.round(2).to_markdown(), "", "Худшие по фандингу:", "",
              X.nsmallest(8, "фандинг %")[["монета", "год", "r", "фандинг %", "выплат", "худшая %", "с пропуском"]].round(2).to_markdown(index=False), ""]
    open(f"{OUT}/funding_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step == "sites":
        collect_sites()
    if step == "strat":
        strat()
    if step == "grid":
        grid()
    if step == "fund":
        fund()
    if step.startswith("tg:"):
        channel(step[3:])
    if step in ("analyze", "all"):
        analyze()
