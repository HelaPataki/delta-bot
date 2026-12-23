"""Проверки 23.12.2026: 1) L3 ⚡ (3+ одиночных вспышек фандинга за 30 д) на всех монетах — тейк 20 против 30; 2) разблокировки: был ли график DefiLlama
известен ДО входа (история файлов адаптеров в git) и меняли ли его после события."""
import datetime as dt, glob, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL
H, D = 3_600_000, 86_400_000; OUT = "results/audit23"; os.makedirs(OUT, exist_ok=True)


def fund(s, a, b):
    P = []
    for m in Hst.months(a, b):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip")
        if f is not None: P.append(f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :3].astype(float).set_axis(["t", "h", "r"], axis=1))
    return pd.concat(P).sort_values("t") if P else None


def hours(s, a, b):
    P = []
    for m in Hst.months(a, b):
        if m == dt.date(2026, 12, 1): P += [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/1h/{s}-1h-2026-12-{q:02d}.zip") for q in range(1, 22)]
        else: P.append(PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{s}/1h/{s}-1h-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    k = pd.concat(P); return k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, :5].astype(float).drop_duplicates(subset=[k.columns[0]]).sort_values(k.columns[0]).to_numpy()


def l3(r):
    try:
        s, t = r["монета"], int(r["t"]); d = dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date(); f = fund(s, d - dt.timedelta(days=32), d + dt.timedelta(days=8)); n = np.nan
        if f is not None:
            p = f[f.t <= t + 60_000]; v = (p.r * 800 / p.h.replace(0, 8)).to_numpy(); tt = p.t.to_numpy()
            n = sum(v[i] >= .019 and v[i - 1] < .015 and v[i + 1] < .015 and tt[i + 1] > t - 30 * D for i in range(1, len(v) - 1))
        k = hours(s, d, d + dt.timedelta(days=8)); x = k[(k[:, 0] >= t) & (k[:, 0] < t + 168 * H)]; e = x[0, 1]; o = {"вспышек": n, "без хвоста": bool(d >= dt.date(2026, 12, 1))}
        for tk in (20, 30):
            q, te = None, x[-1, 0]
            for b in x:
                if b[3] <= e * .9: q = -10; te = b[0]; break
                if b[2] >= e * (1 + tk / 100): q = tk; te = b[0]; break
            o[f"т{tk}"] = (q if q is not None else (x[-1, 4] / e - 1) * 100) - .1 - (f[(f.t > t) & (f.t <= te + H)].r.sum() * 100 if f is not None else 0)
        return {**r, **o}
    except Exception as ex: print(r["монета"], repr(ex)); return None  # noqa: BLE001


A = pd.read_csv("results/l3_pit/events_feat_in.csv"); A = A[A.s == "L3"]
with ThreadPoolExecutor(12) as ex: R = [x for x in ex.map(l3, A.to_dict("records")) if x]
pd.DataFrame(R).to_csv(f"{OUT}/l3_flash.csv", index=False); print("L3", len(R), "из", len(A))

ok = False
for name in ("emissions-adapters", "defillama-emissions", "emissions"):
    if subprocess.run(["git", "clone", "-q", f"https://github.com/DefiLlama/{name}.git", "/tmp/em"], env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).returncode == 0: ok = True; print("репо", name); break
if not ok: print("репо адаптеров не найден"); sys.exit(0)
E = pd.read_csv("results/unlocks_study/events.csv.gz"); E = E[(E["вид"] == "инсайдеры") & (E["размер, %"] >= 3)][["protocol", "symbol", "дата", "размер, %"]]
files = subprocess.run(["git", "-C", "/tmp/em", "ls-files"], capture_output=True, text=True).stdout.split("\n"); idx = {}
for f in files:
    b = f.split("/")
    if "protocols" in b and f.endswith((".ts", ".js")): idx.setdefault(b[b.index("protocols") + 1].replace(".ts", "").replace(".js", "").lower(), f)
rows = []
for p, g in E.groupby("protocol"):
    f = idx.get(p.lower())
    if not f: print("нет файла", p); rows += [{**r, "файл": None} for r in g.to_dict("records")]; continue
    log = subprocess.run(["git", "-C", "/tmp/em", "log", "--follow", "--format=%cs %h", "--", f], capture_output=True, text=True).stdout.split("\n"); ds = sorted(x[:10] for x in log if x)
    for r in g.to_dict("records"):
        e0 = str(pd.Timestamp(r["дата"]).date() - dt.timedelta(days=5)); rows.append({**r, "файл": f, "первый": ds[0], "правок до входа": sum(d <= e0 for d in ds), "правок после": sum(d > e0 for d in ds), "последняя": ds[-1]})
pd.DataFrame(rows).to_csv(f"{OUT}/unlock_known.csv", index=False); print("разблокировок", len(rows))
