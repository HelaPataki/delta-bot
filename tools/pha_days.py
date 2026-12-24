"""Разовый разбор: что DefiLlama показывает по разблокировкам одной монеты (сейчас ZRO)."""
import datetime as dt, json, re, urllib.request as u
U = [l.split("=", 1)[1].strip().strip('"') for l in open("calendar_live.py") if l.startswith("LLAMA")][0]
j = json.loads(u.urlopen(u.Request(f"{U}/emissions/layerzero", headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()); print("верхний уровень", list(j)[:20])
for path in (("documentedData", "data"), ("data",), ("realTimeData", "data")):
    x = j
    for p in path: x = x.get(p) if isinstance(x, dict) else None
    if not isinstance(x, list): print(path, type(x)); continue
    print("==", path, [c.get("label") for c in x])
    for c in x:
        m = {dt.datetime.fromtimestamp(int(p["timestamp"]), dt.timezone.utc).date(): float(p.get("unlocked") or 0) for p in c["data"] if "timestamp" in p}; ds = sorted(m)
        print(c.get("label"), "последний день", ds[-1], round(m[ds[-1]] / 1e6, 1), "| скачки с 10.2026:", [(str(b), round((m[b] - m[a]) / 1e6, 2)) for a, b in zip(ds, ds[1:]) if b >= dt.date(2026, 10, 1) and m[b] - m[a] > 1e5][:10])
print("meta", json.dumps(j.get("metadata"))[:900])
