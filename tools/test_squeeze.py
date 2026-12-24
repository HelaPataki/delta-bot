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
kw = E[0][1]; assert E[0][0] == ("сквиз", "A", "BUY") and kw["sl_pct"] == 15 and kw["trail"] == {"activate_pct": 20.0, "callback": 10.0} and kw["close_at"] == end + 14 * D and "tp_pct" not in kw
import json; st = json.load(open(Q.STATE)); assert Q.day(st, end) is False and len(E) == 1                     # перезапуск — без повтора
LS["N"] = .3; assert Q.day(st, end) is True and len(E) == 2; print(M[0], "\n")
NOW[0] = end + 5 * 3600; st = {}; assert Q.day(st, end) and len(E) == 2                                        # опоздали — не входим
NOW[0] = end + 300; csv.writer(open(Q.JOURNAL, "w")).writerows([["стратегия", "режим", "причина"]] + [["сквиз", "live", "стоп"]] * 6 + [["сквиз", "live", "подвижный стоп"]] * 2)
st = {}; assert Q.day(st, end) and len(E) == 2 and "6 стопов" in M[-1]
Q.days = lambda s, e, n=45: None; assert Q.day({}, end) is False; Q.coins = lambda: None; assert Q.day({}, end) is False
print("OK, все проверки прошли")
