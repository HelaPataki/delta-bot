"""Только L3 за декабрь 2026: реальные сигналы журнала, целый слот на сделку, 4 слота, x2. Вход — минута прихода сигнала. −0,2%, фандинг настоящий. Только чтение."""
import datetime as dt, os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path[:0] = ["server", "."]
import pandas as pd
from common import KYIV, get, kyiv
S = pd.read_csv("l3_signals.csv"); S = S[S["событие"].isin(["сигнал", "пропуск"]) & S["время (Киев)"].str.contains(r"\.12,")]; NOW = int(time.time()) // 60 * 60000
E = []
for x in S.itertuples(index=False):
    t = dt.datetime.strptime("2026." + x[0], "%Y.%d.%m, %H:%M").replace(tzinfo=KYIV); d = x[15]; t0 = int(t.timestamp() + (0 if pd.isna(d) else d) * 60 + 60) * 1000
    try: tk = float(x[4]) / x[3] - 1
    except ValueError: tk = .2
    E.append(dict(s=x[2], t=t0, flash=tk > .25 or (x[2] in ("MAGMAUSDT", "SKYAIUSDT") and t.day >= 26), ev=x[1]))
def path(s, t0, days):
    k, a = [], t0
    while a < min(NOW, t0 + days * 864 * 10**5):
        r = get("/fapi/v1/klines", {"symbol": s, "interval": "1m", "startTime": a, "limit": 1500})
        if not r: break
        k += r; a = int(r[-1][0]) + 60000; time.sleep(1.2)
        if len(r) < 1500: break
    f = get("/fapi/v1/fundingRate", {"symbol": s, "startTime": t0, "limit": 1000}) or []
    return [(int(z[0]), *(float(z[i]) for i in (1, 2, 3, 4))) for z in k], [(int(z["fundingTime"]), float(z["fundingRate"]) * 100) for z in f]
def ex(e, k, rule):
    p = k[0][1]; hd = (5 if e["flash"] else 14) if rule == "нов" else 7; tk = None if rule == "нов" else p * (1.3 if e["flash"] else 1.2); pk = p
    for t, o, h, l, c in k:
        if t >= e["t"] + hd * 864 * 10**5: return o, t, "время"
        tr = pk * .9 if rule == "нов" and pk >= p * 1.2 else 0; st = max(p * .9, tr)
        if l <= st: return min(o, st), t, "подв. стоп" if tr else "стоп"
        if tk and h >= tk: return max(tk, o), t, "тейк"
        pk = max(pk, h)
    return k[-1][4], NOW, "открыта"
D = {}
for i, e in enumerate(E): D[i] = path(e["s"], e["t"], 14)
for rule in ("нов", "стар"):
    R = []
    for i, e in enumerate(E):
        k, f = D[i]
        if not k: print("нет свечей", e); continue
        x, tx, why = ex(e, k, rule); p = k[0][1]; fu = sum(v for t, v in f if e["t"] < t <= tx); R.append({**e, "p": p, "x": x, "tx": tx, "why": why, "r": (x / p - 1) * 100 - fu - .2, "fu": fu})
    for nm, a, eq in (("с 1 декабря, $100", "2026-12-01", 100.), ("с 10 декабря (старт бота), $114.7", "2026-12-10", 114.7)):
        t0 = dt.datetime.fromisoformat(a).replace(tzinfo=KYIV).timestamp() * 1000; op, Q, s0, top, dd = [], [], eq, eq, 0
        def close(until):
            global eq, top, dd
            for o in sorted([o for o in op if o["tx"] <= until], key=lambda o: o["tx"]): eq += o["g"]; op.remove(o); top = max(top, eq); dd = max(dd, 1 - eq / top)
        for q in sorted(R, key=lambda z: z["t"]):
            if q["t"] < t0: continue
            close(q["t"])
            if any(o["s"] == q["s"] for o in op): Q.append((q, "уже открыта", 0)); continue
            if len(op) >= 4: Q.append((q, "нет слота", 0)); continue
            m = min((eq - 10) / 4, 500); o = {**q, "g": 2 * m * q["r"] / 100}; op.append(o); Q.append((q, "", o["g"]))
        fl = sum(o["g"] for o in op if o["why"] == "открыта"); close(10**14); T = [z for z in Q if not z[1]]
        print(f"\n=== {rule} | {nm}: ${s0:.1f} → ${eq:.1f} ({(eq/s0-1)*100:+.0f}%), из них открытые {fl:+.1f} | сделок {len(T)}, плюс {sum(z[2]>0 for z in T)}, средняя {sum(z[0]['r'] for z in T)/len(T):+.1f}%, просадка {dd:.0%}")
        for q, w, g in Q: print(f"{kyiv(q['t'])} {q['s']:13}{'⚡' if q['flash'] else ' '} {q['p']:<10.6g} → {q['x']:<10.6g} {kyiv(q['tx'])} {q['why']:11} {q['r']:+6.1f}% фанд {-q['fu']:+.1f} {w or f'{g:+.2f}$'}")
