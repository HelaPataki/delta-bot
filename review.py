import subprocess, numpy as np, pandas as pd
T = pd.read_csv("results/review/trades.csv.gz"); N = sorted(T.st.unique()); IX = {s: i for i, s in enumerate(N)}; CO = {s: i for i, s in enumerate(T.s.unique())}
with open("/tmp/rv.txt", "w") as f:
    f.write(f"{len(T)} {len(N)} {IX['новости']}\n" + " ".join(str(int(s in ("листинг", "разблокировка"))) for s in N) + "\n")
    for x in T.itertuples(): f.write(f"{IX[x.st]} {CO[x.s]} {x.a} {x.b} {x.r} {x.p}\n")
NOW = {"L3f": (1, 99, 0), "листинг": (1, 99, 1), "разблокировка": (.5, 99, 2), "upbit": (1, 99, 2.5), "ФРС": (1, 99, 2.6), "делистинг": (.5, 2, 2.7), "новости": (.25, 99, 2.8), "лонг": (1, 99, 3), "L3": (.5, 99, 3.5), "кп": (.5, 2, 5.5), "кс": (.5, 2, 5.6)}
def run(cf, slip=.5, drop=.15, S=200, cap=1e9, full=0, hrs=12):
    """cf — список словарей; ответ: массив [конфиг, период, (медиана, 5%, худший, просадка)]"""
    inp = "\n".join(f"{c.get('hrs', hrs)} " + " ".join(f"{c.get(s, (0, 99, 9))[0]} {c.get(s, (0, 99, 9))[1]} {c.get(s, (0, 99, 9))[2]}" for s in N) for c in cf) + "\n"
    h = len(cf) // 2 + 1; ps = [subprocess.Popen(["/tmp/rs", "/tmp/rv.txt", str(slip), str(drop), str(S), str(cap), str(full)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for _ in range(2)]; L = inp.strip().split("\n"); import threading; o = [None, None]
    def go(k): o[k] = ps[k].communicate("\n".join(L[:h] if k == 0 else L[h:]) + "\n")[0]
    t = [threading.Thread(target=go, args=(k,)) for k in (0, 1)]; [x.start() for x in t]; [x.join() for x in t]; r = [[float(z) for z in l.split()] for l in (o[0] + o[1]).strip().split("\n") if l]; return np.array(r)[:, :(2 if full else 4) * 4].reshape(len(cf), -1, 4)
if __name__ == "__main__":
    import time; t = time.time(); r = run([NOW] * 2, full=1, S=400); print("годы сейчас (C):", r[0].round(1).tolist(), "| Python: 2025 $8 223, 2026 $11 549"); print(run([NOW])[0].round(1).tolist(), round(time.time() - t, 2)); t = time.time(); run([NOW] * 40); print("40 конфигураций, с", round(time.time() - t, 2))
