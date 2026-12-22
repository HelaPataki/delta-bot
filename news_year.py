"""Сбор новостей за NEWS_YEAR (22.12.2026): sitemap СМИ по одному сайту и TG-каналы кусками по датам (правила — news_hist.py)."""
import os, re, sys, time
import pandas as pd
import news_hist as N
COLS = ["src", "ts", "title", "url", "exact"]
os.makedirs(N.OUT, exist_ok=True)


def page(ch, before):
    r = N.get(f"https://t.me/s/{ch}", params={"before": before} if before else None)
    if r is None or r.status_code != 200: return None
    out = []
    for p in re.split(r'<div class="tgme_widget_message_wrap', r.text)[1:]:
        m = re.search(r'data-post="[^/]+/(\d+)"', p); d = re.search(r'datetime="([^"]+)"', p)
        if not m or not d: continue
        tx = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', p, re.S)
        out.append((int(m.group(1)), pd.Timestamp(d.group(1)).tz_convert("UTC"), N.tg_text(tx.group(1))[:600] if tx else None))
    return out


def find(ch, ts, hi):
    """Номер поста, раньше которого всё старше ts (двоичный поиск)."""
    lo = 1
    while hi - lo > 40:
        mid = (lo + hi) // 2; g = page(ch, mid); time.sleep(0.3)
        if g and min(x[1] for x in g) >= ts: hi = mid
        else: lo = mid
    return hi


def tg(ch, i, n):
    g = page(ch, None); top = max(x[0] for x in g) + 1
    a = N.SINCE + (N.UNTIL - N.SINCE) * i / n; b = N.SINCE + (N.UNTIL - N.SINCE) * (i + 1) / n
    before = min(find(ch, b, top) + 60, top); rows = []; pages = 0
    while pages < 3500:
        g = page(ch, before); pages += 1
        if not g: break
        rows += [("tg:" + ch, t, x, f"https://t.me/{ch}/{k}", True) for k, t, x in g if x and a <= t < b]
        nb = min(x[0] for x in g)
        if nb >= before or max(x[1] for x in g) < a: break
        before = nb; time.sleep(0.3)
        if pages % 100 == 0: print(ch, pages, g[0][1], len(rows), flush=True)
    d = pd.DataFrame(rows, columns=COLS).drop_duplicates("url"); d.to_csv(f"{N.OUT}/tg_{ch}_{i}.csv.gz", index=False)
    print("ИТОГ", ch, i, "страниц", pages, "постов", len(d), d.ts.min(), d.ts.max())


def site(name):
    _, rows, msg = N.site(name, N.SITES[name])
    d = pd.DataFrame(rows, columns=COLS).drop_duplicates("url"); d.to_csv(f"{N.OUT}/site_{name}.csv.gz", index=False)
    print("ИТОГ", name, msg, d.ts.min(), d.ts.max())


a = sys.argv[1].split(":")
if a[0] == "site": site(a[1])
elif a[0] == "tg": tg(a[1], int(a[2]), int(a[3]))
elif a[0] == "merge":
    import glob
    d = pd.concat([pd.read_csv(f) for f in glob.glob(f"{N.OUT}/site_*.csv.gz")]).drop_duplicates("url")
    d.to_csv(f"{N.OUT}/articles.csv.gz", index=False)
    T = pd.concat([pd.read_csv(f) for f in glob.glob(f"{N.OUT}/tg_*.csv.gz")])
    A = pd.concat([d, T]); A["м"] = pd.to_datetime(A.ts, utc=True, format="mixed").dt.strftime("%Y-%m")
    t = A.groupby(["src", "м"]).size().unstack(fill_value=0); open(f"{N.OUT}/coverage.md", "w").write(t.to_markdown()); print(t.to_string())
