"""Проверка server/squeeze.py на заглушках: сигнал, толпа, повтор после перезапуска, нет L/S, опоздание, предохранитель, обрыв связи."""
import csv, os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); os.environ["TG_TOKEN"] = ""; sys.path[:0] = ["server", "."]
import squeeze as Q
E, M = [], []; Q.TQ.emit = lambda *a, **k: E.append((a, k)); Q.tg = M.append; Q.time.sleep = lambda s: None
D = 86400; end = 20000 * D; NOW = [end + 300]; Q.time.time = lambda: NOW[0]
def k(vol=20, brk=3.5, close=1.2, mid=None):                      # 30 обычных дней, свеча ×vol (тело 1,00–1,10), при mid — день между, день пробоя
    r = [[0, 1, 1.02, .98, 1, 1e6] for _ in range(30)] + [[0, 1, 1.5, .9, 1.1, vol * 1e6]] + ([[0, 1.1, 1.3, .9, mid, 2e6]] if mid else []) + [[0, 1.1, 1.3, 1, close, brk * 1e6]]
    return [[end - (len(r) - i) * D, *x[1:]] for i, x in enumerate(r)]
assert Q.setup(k(), end); assert not Q.setup(k(vol=9), end); assert not Q.setup(k(brk=2.9), end); assert not Q.setup(k(close=1.1), end); assert not Q.setup(k(close=.9), end)
assert Q.setup(k(mid=1.05), end); assert not Q.setup(k(mid=1.15), end) and not Q.setup(k(mid=.95), end)       # тени не в счёт; уже закрывались за телом — не первый раз
assert not Q.setup(k(), end + D)                                                                             # нет свежей свечи
K = {"A": k(), "B": k(vol=50), "C": k(brk=1), "N": k()}; LS = {"A": .4, "B": .6, "N": None}
Q.coins = lambda: list(K); Q.days = lambda s, e, n=45: K[s]; Q.crowd = lambda s, e: LS[s]
st = {"last": 0}; assert Q.day(st, end) is False and [e[0][1] for e in E] == ["A"], E                          # N ждёт L/S
kw = E[0][1]; assert E[0][0] == ("сквиз", "A", "BUY") and kw["sl_pct"] == 15 and kw["trail"] == {"activate_pct": 50.0, "callback": 10.0} and kw["close_at"] == end + 14 * D and "tp_pct" not in kw
import json; st = json.load(open(Q.STATE)); assert Q.day(st, end) is False and len(E) == 1                     # перезапуск — без повтора
LS["N"] = .3; assert Q.day(st, end) is True and len(E) == 2; print(M[0], "\n")
NOW[0] = end + 5 * 3600; st = {}; assert Q.day(st, end) and len(E) == 2                                        # опоздали — не входим
NOW[0] = end + 300; csv.writer(open(Q.JOURNAL, "w")).writerows([["стратегия", "режим", "причина"]] + [["сквиз", "live", "стоп"]] * 8 + [["сквиз", "live", "подвижный стоп"]] * 2)
assert Q.tripped(); st = {}; assert Q.day(st, end) and len(E) == 2 and "8 стопов" in M[-1]
Q.days = lambda s, e, n=45: None; assert Q.day({}, end) is False; Q.coins = lambda: None; assert Q.day({}, end) is False
# бумага «возврат после огромного объёма»
V = Q.VP; ds = lambda *c: [[0, 1, 1.02, .98, 1, 1e6] for _ in range(25)] + [[0, 1, 1.5, .9, 1.1, 20e6]] + [[0, 1, 1.2, .8, a, b * 1e6] for a, b in c]
fx = lambda r: [[end - (len(r) - i) * D, *x[1:]] for i, x in enumerate(r)]
assert V.setup(fx(ds((.95, 2), (1.0, 2), (1.1, 5))), end)["ждали"] == 2                                       # закрытие ровно НА верхе тела
assert not V.setup(fx(ds((.95, 3), (1.1, 2))), end) and not V.setup(fx(ds((1.2, 2), (.9, 2), (1.2, 2))), end)   # пробой на объёме; сначала вышли вверх
assert not V.setup(fx(ds((.95, 2), (1.2, 2), (1.2, 2))), end) and not V.setup(fx(ds((.95, 2), *[(1.0, 1)] * 8, (1.2, 2))), end)   # уже возвращались; ждали 9 дней
z = ds((.95, 2), (1.2, 2)); z[20][5] = 30e6; assert not V.setup(fx(z), end)                                     # не рекорд объёма (случай FHE)
assert V.outcome([[1, 1.1, .9, 1], [1, 1.6, 1, 1.5], [1.5, 1.5, 1.3, 1.3]], 1) == (1.5, "тейк", 1.6 * .9) and V.outcome([[1, 1, .79, .8]], 1) == (.8, "стоп", .85)
V.get = lambda p, q: [[0, "1.0", "1.1", "0.95", "1.05"]] * 3; V.LOG = os.path.join(Q.DATA, "vp.csv"); sp = {}; n0 = len(E)
V.step(sp, {"A": V.setup(fx(ds((.95, 2), (1.1, 5))), end)}, end, lambda s, e: .6); assert len(sp["paper"]) == 1; V.step(sp, {}, end + 13 * D, None); assert len(sp["paper"]) == 1
V.step(sp, {}, end + 14 * D, None); L_ = list(csv.DictReader(open(V.LOG))); assert not sp["paper"] and [r["событие"] for r in L_] == ["вход", "итог"] and L_[1]["итог 20/50 %"] == "4.8" and len(E) == n0
Q.coins = lambda: ["X"]; Q.days = lambda s, e, n=45: fx(ds((.95, 2), (1.1, 5))); V.setup = lambda *a: 1 / 0; NOW[0] = end + 300; assert Q.day({}, end) is True   # сбой бумаги не мешает бою
print("OK, все проверки прошли")
