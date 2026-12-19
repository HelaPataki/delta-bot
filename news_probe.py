"""Проверка: какие бесплатные источники новостей (карты сайтов СМИ, публичные Telegram-каналы) доступны с GitHub."""
import os, re, requests, time
os.makedirs("results/news_hist", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
SITES = ["www.coindesk.com", "cointelegraph.com", "www.theblock.co", "decrypt.co", "blockworks.co", "cryptoslate.com",
         "www.dlnews.com", "crypto.news", "beincrypto.com", "u.today", "cryptopotato.com", "bitcoinist.com",
         "www.newsbtc.com", "coinpedia.org", "thedefiant.io", "cryptobriefing.com", "coingape.com", "ambcrypto.com",
         "www.coinlive.com", "bitcoinethereumnews.com", "zycrypto.com", "cryptonews.com", "watcher.guru", "protos.com"]
TG = ["wublockchainenglish", "WatcherGuru", "tree_news", "TreeNewsFeed", "PhoenixNewsCrypto", "cointelegraph", "coindesk",
      "binance_announcements", "BWEnews", "bwe_news", "whale_alert_io", "db_news", "solidintel_x", "WalterBloomberg",
      "unfolded", "CryptoRankNews", "theblockbeats", "foresightnews", "odaily_news", "PANewsLab", "cryptoquant_official",
      "lookonchain", "spotonchain", "MLM_news", "AggrNews", "aggr_news", "Cryptopanic_news", "cryptopanicnews"]
out = []
def get(u, **k):
    try:
        r = requests.get(u, headers=UA, timeout=25, **k); return r.status_code, r.text
    except Exception as e:  # noqa: BLE001
        return "ERR " + type(e).__name__, ""
for s in SITES:
    c, t = get(f"https://{s}/robots.txt")
    sm = re.findall(r"(?im)^sitemap:\s*(\S+)", t) if c == 200 else []
    out.append(f"## {s} robots {c} sitemaps {sm[:8]}")
    for u in (sm or [f"https://{s}/sitemap.xml", f"https://{s}/sitemap_index.xml"])[:4]:
        c2, t2 = get(u)
        locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", t2)
        out.append(f"   {u} -> {c2} len {len(t2)} locs {len(locs)} sample {locs[:3]} last {locs[-2:]}")
        time.sleep(0.5)
for ch in TG:
    c, t = get(f"https://t.me/s/{ch}")
    n = len(re.findall(r'data-post="', t)); ids = re.findall(r'data-post="[^/]+/(\d+)"', t)
    dates = re.findall(r'datetime="([^"]+)"', t)
    out.append(f"TG {ch}: {c} posts {n} ids {ids[:1]}..{ids[-1:]} dates {dates[:1]}..{dates[-1:]}")
    if ids:
        c3, t3 = get(f"https://t.me/s/{ch}", params={"before": max(1, int(ids[0]) - 20000)})
        d3 = re.findall(r'datetime="([^"]+)"', t3)
        out.append(f"   back 20000: {c3} dates {d3[:1]}..{d3[-1:]}")
    time.sleep(1)
open("results/news_hist/probe.txt", "w").write("\n".join(out)); print("\n".join(out))
