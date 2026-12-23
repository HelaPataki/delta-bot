"""Снимки defillama.com/unlocks из web.archive.org: какие даты разблокировок сайт показывал ТОГДА. 23.12.2026."""
import gzip, json, os, re, time, urllib.request
OUT = "results/audit23"; os.makedirs(OUT, exist_ok=True)


def get(u, n=4):
    for k in range(n):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()
        except Exception as e: print(u[:110], repr(e)[:90]); time.sleep(8 + 10 * k)  # noqa: BLE001


def prune(x, now, d=0):
    """убираем графики; из списков событий оставляем ближайшие (−10…+70 дней от снимка)"""
    if isinstance(x, dict):
        t = x.get("timestamp")
        return {k: prune(v, now, d + 1) for k, v in x.items() if k not in ("description", "chart", "chartData", "logo", "sources", "notes")}
    if isinstance(x, list):
        if x and isinstance(x[0], dict) and "timestamp" in x[0]:
            f = lambda e: isinstance(e.get("timestamp"), (int, float)) and now - 10 * 86400 <= (e["timestamp"] / (1000 if e["timestamp"] > 1e11 else 1)) <= now + 70 * 86400
            return [prune({k: v for k, v in e.items() if k != "description"}, now, d + 1) for e in x if isinstance(e, dict) and f(e)]
        if len(x) > 40 and not isinstance(x[0], dict): return []
        return [prune(e, now, d + 1) for e in x]
    return x[:120] if isinstance(x, str) else x


R = {}; last = {}
for url, frm in (("defillama.com/unlocks", "2023"), ("api.llama.fi/emissions", "2023"), ("defillama-datasets.llama.fi/emissionsIndex", "2023")):
    c = get(f"http://web.archive.org/cdx/search/cdx?url={url}&fl=timestamp,original&filter=statuscode:200&collapse=timestamp:8&from={frm}&limit=400") or b""
    for ln in c.decode().split("\n"):
        if not ln.strip(): continue
        ts, orig = ln.split(" ")[:2]; q = time.mktime(time.strptime(ts, "%Y%m%d%H%M%S"))
        if q - last.get(url, 0) < 6 * 86400: continue
        last[url] = q; b = get(f"http://web.archive.org/web/{ts}id_/{orig}")
        if not b: continue
        if b[:2] == b"\x1f\x8b": b = gzip.decompress(b)
        t = b.decode("utf8", "ignore"); m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
        try: R[f"{ts} {url}"] = prune(json.loads(m.group(1) if m else t), q)
        except Exception as e: print(ts, "не JSON", len(t), repr(e)[:80])  # noqa: BLE001
        time.sleep(3)
json.dump(R, gzip.open(f"{OUT}/unlock_pages.json.gz", "wt")); print("снимков", len(R))
