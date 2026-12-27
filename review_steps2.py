import numpy as np, review as R, review_an as A
from review_an import v, NOW, J, show
z = lambda c, *a: v(c, *a)
off = lambda c, s: v(c, s, 0)
S50 = lambda sz, m, pr=5.6: off(v(NOW, "кс50", sz, m, pr), "кс")
h = S50(.5, 2); u = v(h, "разблокировка", pr=9)
C = {"сейчас": NOW, "разблокировка последней (одно это)": v(NOW, "разблокировка", pr=9), "сквиз50 ½": h, "сквиз50 ½ + разбл. последней": u, "то же + делистинг целый": v(u, "делистинг", 1., 2), "сквиз50 ½ + дельта на паузе": off(h, "лонг"), "сквиз50 ½ + L3 обычный на паузе": off(h, "L3"), "сквиз50 ½ макс1": S50(.5, 1), "сквиз50 ½ макс3": S50(.5, 3), "сквиз50 ½ вторым": S50(.5, 2, .5), "сквиз50 ½ + набор20 ¼": v(h, "набор20", .25, 2, 8), "сквиз50 ½ + свеча15 ¼": v(h, "свеча15", .25, 2, 8)}
for n, x in C.items(): show(n, x)
b = J([NOW], 300)[0]; q = J(list(C.values()), 300); print("\nпо полугодиям относительно «сейчас»"); [print(f"{n:42} ×{np.exp((a-b).mean()):.2f} | " + " ".join(f"×{k:.2f}" for k in np.exp(a - b))) for n, a in zip(C, q)]
# стресс: сквиз заработал вдвое меньше; без 5 лучших сделок сквиза каждого года
T0 = R.T.copy()
def stress(nm, f):
    T = f(T0.copy()); 
    with open("/tmp/rv.txt", "w") as h:
        h.write(f"{len(T)} {len(R.N)} {R.IX['новости']}\n" + " ".join(str(int(s in ("листинг", "разблокировка"))) for s in R.N) + "\n")
        for x in T.itertuples(): h.write(f"{R.IX[x.st]} {R.CO[x.s]} {x.a} {x.b} {x.r} {x.p}\n")
    K = list(C)[:7]; r = R.run([C[k] for k in K], full=1, S=300); print("\n" + nm); [print(f"  {k:40} 2025 ${x[0,0]:7,.0f} 2026 ${x[1,0]:7,.0f}") for k, x in zip(K, r)]
SQ = ("кс", "кс50")
def half(T): w = T.st.isin(SQ) & (T.r > 0); T.loc[w, "r"] /= 2; return T
def top(T):
    for s in SQ:
        for y in (0, 1): i = T[(T.st == s) & (T.p // 2 == y)].r.nlargest(8).index; T = T.drop(i)
    return T
def topd(T): 
    for y in (0, 1): T = T.drop(T[(T.st == "делистинг") & (T.p // 2 == y)].r.nlargest(4).index)
    return T
stress("прибыльные сделки сквиза вдвое меньше", half); stress("без 8 лучших сделок сквиза в каждом году", top); stress("без 4 лучших делистингов в году", topd)
