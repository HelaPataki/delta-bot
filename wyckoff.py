"""Метод Вайкоффа на 4h, 2021–2026: распределение → шорт, накопление → лонг. 23.12.2026. ПРАВИЛА ЗАФИКСИРОВАНЫ ДО ЗАПУСКА. Данные как в ta_short.py (все фьючерсы, и делистнутые).
Лонг — зеркало шорта: та же функция на −ln(цены). Ниже описан шорт.
Боковик: окно W свечей (84=14 дн, 168=28 дн, 270=45 дн); T/B — max/min закрытий; ln-ширина 8%…(25/35/45%); |ход за окно| ≤ половины ширины; верхняя и нижняя треть посещались в обеих половинах окна.
Контекст «ход до»: ln-рост от минимума 180 свечей до начала окна к середине боковика; распределение = ≥0,30. Боковик действует ещё W свечей; отменён, если закрытие выше T на 1/3 ширины.
События: вынос (UTAD) — тень выше T, закрытие ниже T; тест выноса — после выноса (3–40 свечей) подход в верхнюю треть, ниже вершины выноса, красная свеча, объём ниже медианы боковика;
слабость (SOW) — первое закрытие ниже B; + объём — свеча ≥1,5 медианы боковика; слабый отскок (LPSY) — после SOW (3–40 свечей) тень до B−10% ширины и выше, закрытие ниже середины, красная, средний объём отскока ≤60% объёма SOW.
СХЕМА: вынос → SOW → LPSY; СХЕМА+: то же, SOW с объёмом. Вход — открытие следующей свечи.
Выходы: A — стоп за структуру (3–20%), тейк 2 риска, 17 дн; E — тот же стоп, цель: из боковика — другой край, после слома — ширина боковика; C 10/20/14 дн; D стоп 20/14 дн; F — стоп за структуру, 28 дней без тейка."""
import os, glob, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import ta_short as T
Hst, S = T.Hst, T.S; OUT = "results/wyckoff"; WS = {84: .25, 168: .35, 270: .45}


def setups(o, h, l, c, q, W, mx):
    """всё в ln-ценах; возвращает (i, имя, верх структуры, цель, ход до, ширина, продажи/покупки)."""
    n = len(c); C = pd.Series(c); Q = pd.Series(q); hf = W // 2
    T_, B_ = C.rolling(W).max().to_numpy(), C.rolling(W).min().to_numpy(); wd = T_ - B_; h1, l1 = C.rolling(hf).max(), C.rolling(hf).min(); m = Q.rolling(W).median().to_numpy(); lo = pd.Series(l).rolling(180).min().shift(W).to_numpy()
    red = Q.where(c < o, 0).rolling(W).sum().to_numpy() / np.maximum(Q.where(c > o, 0).rolling(W).sum().to_numpy(), 1); mv = np.abs(c - C.shift(W - 1).to_numpy())
    up, dn = T_ - wd / 3, B_ + wd / 3; ok = (wd >= .08) & (wd <= mx) & (mv <= wd / 2) & (h1 >= up) & (h1.shift(hf) >= up) & (l1 <= dn) & (l1.shift(hf) <= dn); ok = np.asarray(ok); E = []; r = None
    for i in range(W + 200, n - 1):
        if r and (i - r["i"] > W or c[i] > r["T"] + r["w"] / 3): r = None
        if r:
            t, b, w = r["T"], r["B"], r["w"]; r["hi"] = max(r["hi"], h[i]); add = lambda nm, top, tgt: E.append((i, nm, top, tgt, r["pre"], w, r["rs"]))  # noqa: E731
            if r["sow"] is None:
                if h[i] > t and c[i] < t: add("вынос", h[i], b); r["ut"] = (i, max(h[i], r["ut"][1] if r["ut"] else -9e9))
                elif r["ut"] and 3 <= i - r["ut"][0] <= 40 and h[i] >= t - w / 3 and h[i] < r["ut"][1] and c[i] < o[i] and q[i] < r["m"]: add("тест выноса", r["ut"][1], b)
                if c[i] < b:
                    v = q[i] >= 1.5 * r["m"]; r["sow"] = (i, q[i], v); add("слабость", b + w / 2, b - w)
                    if v: add("слабость + объём", b + w / 2, b - w)
                    if r["ut"]: add("вынос → слабость", b + w / 2, b - w)
            else:
                j, qs, v = r["sow"]
                if i - j > 40: r = None
                elif i - j >= 3 and h[i] >= b - .1 * w and c[i] < b + w / 2 and c[i] < o[i] and q[j + 1:i + 1].mean() <= .6 * qs:
                    top = max(h[j:i + 1].max(), b + w * .25); add("слабый отскок", top, b - w)
                    if r["ut"]: add("СХЕМА: вынос → слабость → отскок", top, b - w)
                    if r["ut"] and v: add("СХЕМА+: с объёмом на сломе", top, b - w)
                    r = None
        if r is None and ok[i]: r = {"i": i, "T": T_[i], "B": B_[i], "w": wd[i], "m": m[i], "hi": T_[i], "ut": None, "sow": None, "pre": (T_[i] + B_[i]) / 2 - lo[i], "rs": red[i]}
    return E


def exits(sd, o, h, l, c, fc, i, st, tk):
    """sd=−1 шорт, +1 лонг"""
    n = len(c); e = o[i + 1]; r = {}
    for lab, sp, tp, mx in (("A", st, 2 * st, 102), ("E", st, tk, 84), ("C", .1, .2, 84), ("D", .2, None, 84), ("F", st, None, 168)):
        z = min(i + 1 + mx, n); hh, ll = h[i + 1:z], l[i + 1:z]; S_, P_ = e * (1 - sd * sp), e * (1 + sd * tp) if tp else None
        w = np.flatnonzero(hh >= S_ if sd < 0 else ll <= S_); js = w[0] if len(w) else 10 ** 6; jt = 10 ** 6; px, j = c[z - 1], z - i - 2
        if tp: w = np.flatnonzero(ll <= P_ if sd < 0 else hh >= P_); jt = w[0] if len(w) else jt
        if js <= jt and js < 10 ** 6: g = o[i + 1 + js]; px, j = (max(S_, g) if sd < 0 else min(S_, g)), js
        elif jt < 10 ** 6: px, j = P_, jt
        r[lab] = sd * (min(px / e, 3) - 1) * 100 - sd * (fc[i + 1 + j] - fc[i + 1]) - .3; r[lab + "дн"] = (j + 1) / 6
    return r


def calc(s, k, fc):
    t, o, h, l, c, q = (k[z].to_numpy() for z in ("t", "o", "h", "l", "c", "q")); n = len(k); L = np.log; g = np.random.default_rng(zlib.crc32(s.encode())); sq = k.q.rolling(180).median().to_numpy() * 6 / 1e6; ma = k.c.rolling(300, min_periods=200).mean().to_numpy(); R = []
    for sd in (-1, 1):
        a = (L(o), L(h), L(l), L(c)) if sd < 0 else (-L(o), -L(l), -L(h), -L(c)); E = [(W,) + x for W, mx in WS.items() for x in setups(*a, q, W, mx)]
        rh = pd.Series(a[1]).rolling(20).max().to_numpy(); rl = pd.Series(a[2]).rolling(40).min().to_numpy(); E += [(0, int(i), "случайно", rh[i], rl[i], np.nan, np.nan, np.nan) for i in g.integers(300, n - 1, max(1, n // 40))]; last = {}
        for W, i, nm, top, tgt, pre, w, rs in sorted(E, key=lambda x: (x[0], x[1])):
            if i - last.get((W, nm), -99) < 18 or i < 300 or not sq[i] >= 1 or i + 2 >= n: continue
            last[W, nm] = i; le = -sd * L(o[i + 1]); st = float(np.clip(np.exp(max(top + .005 - le, 0)) - 1, .03, .2)); tk = float(np.clip(1 - np.exp(min(tgt - le, 0)) if sd < 0 else np.exp(max(le - tgt, 0)) - 1, st, .6))
            R.append({"s": s, "t": int(t[i + 1]), "напр": sd, "W": W, "сетап": nm, "стоп%": st * 100, "тейк%": tk * 100, "ход до": pre, "ширина": w, "прод/пок": rs, "выше MA50д": bool(c[i] > ma[i]), "оборот": sq[i], **exits(sd, o, h, l, c, fc, i, st, tk)})
    return R


def one(s):
    try: x = T.load(s); return calc(s, *x) if x is not None and len(x[0]) > 320 else []
    except Exception as e: print(s, repr(e), flush=True); return []  # noqa: BLE001


if __name__ == "__main__":
    if os.environ["MODE"] == "shard":
        a, b = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s not in ("SNDKUSDT", "BTCUSDT", "ETHUSDT")]
        with ProcessPoolExecutor(4) as ex: R = [x for y in ex.map(one, sorted(U)[a::b]) for x in y]
        os.makedirs(f"{OUT}/parts", exist_ok=True); pd.DataFrame(R).to_csv(f"{OUT}/parts/p{a}.csv", index=False, float_format="%.4f"); print(len(R))
    else:
        A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv")]); A.to_csv(f"{OUT}/daily.csv.gz", index=False); print(len(A))
