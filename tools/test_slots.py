"""Проверка раздачи слотов трейдера на заглушках (биржа не нужна)."""
import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path[:0] = ["server", "."]
import trader as T
MSG = []; ORD = []; PX = {}; RES = [0]; EQ = 170.0
T.tg = lambda x: MSG.append(x); T.event = lambda *a, **k: None; T.save = lambda st: None; T.cal_reserved = lambda now: RES[0]
T.positions = lambda: {p["sym"]: 1 for p in ST["pos"]}; T.price = lambda s: PX.get(s, 100.0); T.dual = lambda: False
T.account = lambda: (EQ, EQ - sum(p["margin"] for p in ST["pos"])); T.L.rules = lambda s: (0.01, 0.001, 5.0)
T.fund_hours = lambda *a, **k: 8; T.fund_last_ph = lambda *a: None
T.market = lambda sym, side, q, **k: (200, {"avgPrice": "100", "executedQty": q}, 0, 0); T.algo = lambda *a, **k: (1, "")
def signed(m, path, p):
    ORD.append((m, path, p)); return 200, {"orderId": len(ORD), "status": "NEW", "executedQty": "0", "avgPrice": "0"}, 0, 0
T.L.signed = signed; T.STOPFILE = "/nonexistent"
n = [0]
def sig(strat, sym, entry="market", tp_pct=10, **k):
    n[0] += 1; return {"id": f"{strat}:{sym}:{n[0]}", "strat": strat, "sym": sym, "side": "SELL", "t": time.time(), "entry": entry, "sl_pct": 10, "tp_pct": tp_pct, "hold_h": 24, "expires": time.time() + 9999, **k}
def new():
    global ST; ST = {"pos": [], "touch": [], "wait": [], "pending": [], "seen": []}; MSG.clear(); ORD.clear(); RES[0] = 0; return ST
def go(*s): T.decide(ST, list(s), "live")
w = lambda: [(p["strat"], p["w"]) for p in ST["pos"]]
new(); go(*[sig("новости", f"N{i}") for i in range(5)]); assert len(ST["pos"]) == 4 and T.used(ST) == 1, w()          # новостей не больше 4
go(*[sig("L3", f"A{i}", tp_pct=30) for i in range(4)]); assert T.used(ST) == 4 and len(ST["wait"]) == 1, w()
new(); go(sig("новости", "N")); go(*[sig("L3", f"A{i}", tp_pct=30) for i in range(4)]); assert w()[-1] == ("L3", .75) and T.used(ST) == 4, w()
assert abs(ST["pos"][-1]["margin"] - (EQ - 10) / 4 * .75) < .5, ST["pos"][-1]; assert "остатком 0.75" in MSG[-1]
new(); go(*[sig("новости", f"N{i}") for i in range(3)]); go(*[sig("upbit", f"A{i}") for i in range(4)]); assert len(ST["pos"]) == 6 and T.used(ST) == 3.75, w()   # остаток 0,25 — мало
go(sig("делистинг", "D")); assert len(ST["pos"]) == 6                                                                 # половинную не дробим
new(); RES[0] = 1; go(*[sig("L3", f"A{i}", tp_pct=30) for i in range(4)]); assert T.used(ST) == 3                                    # резерв календаря цел
go(sig("листинг", "C")); assert T.used(ST) == 4
new(); ST["pos"] = [{"strat": "новости", "sym": "TAC", "margin": 10}, {"strat": "L3", "sym": "WOO", "margin": 38}]; assert T.used(ST) == 1.25   # старые сделки без w
new(); go(*[sig("L3", f"A{i}", tp_pct=30) for i in range(3)]); go(sig("лонг", "Z", entry="touch", level=99.0, side="BUY")); assert ST["touch"][0].get("oid") and ST["touch"][0]["w"] == 1
q1 = [float(o[2]["quantity"]) for o in ORD if o[2].get("type") == "LIMIT"][-1]
go(sig("новости", "N")); assert ST["touch"][0].get("refit") == .75, ST["touch"]
T.manage(ST, "live"); q2 = [float(o[2]["quantity"]) for o in ORD if o[2].get("type") == "LIMIT"][-1]
assert abs(q2 / q1 - .75) < .01 and ST["touch"][0]["w"] == .75 and "refit" not in ST["touch"][0], (q1, q2, ST["touch"])
go(sig("новости", "M"), sig("новости", "K")); assert ST["touch"][0].get("slots_full"); T.manage(ST, "live"); assert not ST["touch"]
new(); go(sig("L3", "P", tp_pct=20), sig("L3", "F", tp_pct=30)); assert w() == [("L3", 1.0), ("L3", .5)] and T.used(ST) == 1.5, w()   # 23.12: ⚡ целый и первым, обычный — полслота
assert abs(ST["pos"][1]["margin"] / ST["pos"][0]["margin"] - .5) < .02, ST["pos"]
new(); go(*[sig("памп", f"K{i}", tp_pct=None) for i in range(3)]); assert w() == [("памп", .5)] * 2 and T.used(ST) == 1 and not ST["wait"], w()   # 23.12: корейский памп — полслота, не больше 2
new(); go(sig("памп", "K", tp_pct=None), *[sig("upbit", f"A{i}") for i in range(4)]); assert T.used(ST) == 4 and len(ST["pos"]) == 4 and ST["wait"][0]["strat"] == "памп" and ST["wait"][0]["wait_until"] - time.time() < 3601, (w(), ST["wait"])
# 24.12: подвижный стоп L3 — вес и приоритет по метке flash, ордер биржи, запасной выход своими силами
TR = {"activate_pct": 20.0, "callback": 10.0}; AL = []
T.algo = lambda *a, **k: (AL.append((a, k)), (7, ""))[1]
new(); go(sig("L3", "P", tp_pct=None, trail=TR, flash=False, side="BUY"), sig("L3", "F", tp_pct=None, trail=TR, flash=True, side="BUY")); assert w() == [("L3", 1.0), ("L3", .5)] and ST["pos"][0]["sym"] == "F", w()
a = [x for x in AL if x[0][2] == "TRAILING_STOP_MARKET"]; assert len(a) == 2 and abs(a[0][1]["activate"] - 120) < 1e-6 and a[0][1]["callback"] == 10.0, a
assert "подвижный стоп: после +20.0% — откат 10%" in MSG[-1] and ST["pos"][0]["tp"] is None, MSG[-1]
CL = []; fin = T.finish; T.finish = lambda st, p, why, px=None: (CL.append((p["sym"], why)), st["pos"].remove(p)); T.cancel_algos = lambda s: None
PX.update(F=130.0, P=130.0); T.manage(ST, "live"); PX.update(F=116.0, P=116.0); ST["pos"][0]["tp_id"] = None; T.manage(ST, "live"); assert CL == [("F", "подвижный стоп")], CL   # P ведёт биржа, F — сами
P0 = ST["pos"][0]; P0["open_ts"] = 0; T.positions = lambda: {}; T.time.sleep = lambda s: None
T.L.signed = lambda m, path, p: (200, {"algoStatus": "FINISHED"}, 0, 0); T.manage(ST, "live"); assert CL[-1] == ("P", "подвижный стоп"), CL
# 24.12: лонг «сквиз» — полслота, не больше 2, стоп 15, подвижный 20/10; монета, где уже есть шорт, — пропуск; после целых сделок в ту же пачку
T.positions = lambda: {p["sym"]: 1 for p in ST["pos"]}; T.finish = fin; PX.clear(); AL.clear(); T.L.signed = signed
sq = lambda sym: {**sig("сквиз", sym, tp_pct=None, trail=TR, side="BUY"), "sl_pct": 15.0, "hold_h": None, "close_at": time.time() + 14 * 86400}
new(); go(sig("новости", "INIT")); go(*[sq(f"Q{i}") for i in range(3)], sq("INIT")); assert w() == [("новости", .25)] + [("сквиз", .5)] * 2 and not ST["wait"], (w(), ST["wait"])
p = ST["pos"][1]; assert p["side"] == "BUY" and abs(p["sl"] - 85) < 1e-6 and p["tp"] is None and p["trail"] == TR and p["close_at"] - time.time() > 13.9 * 86400, p
a = [x for x in AL if x[0][2] == "TRAILING_STOP_MARKET"]; b = [x for x in AL if x[0][2] == "STOP_MARKET"]; assert len(a) == 2 and abs(a[0][1]["activate"] - 120) < 1e-6 and abs(b[-1][1]["trigger"] - 85) < 1e-6
new(); go(sq("Q"), *[sig("upbit", f"A{i}") for i in range(4)]); assert T.used(ST) == 4 and all(p["strat"] == "upbit" for p in ST["pos"]) and ST["wait"][0]["strat"] == "сквиз", w()
print("OK, все проверки прошли")
