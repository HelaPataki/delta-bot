"""Проверка server/hayes_paper.py без биржи: разбор заголовков архива, повторы, итог, старые статьи."""
import os, sys, tempfile, types, csv
d = tempfile.mkdtemp(); os.environ["DELTA_DATA"] = d; sys.path.insert(0, "server"); sys.path.insert(0, ".")
import hayes_paper as X
P = {x + "USDT" for x in "ETH ZEC HYPE ENA UNI VVV NEAR PENDLE LDO AERO WLD SYN AAVE ONDO ETHFI SOL MON ZAMA BIO ADA XRP 1000PEPE LINK BTC".split()}
T = [("arthur hayes predicts eth zec near and vvv rally before ai bubble bursts", "за", "ETH NEAR VVV ZEC"), ("arthur hayes dumps entire zcash zec position after major flaw emerges", "продал", "ZEC"), ("arthur hayes sells entire hyperliquid position hype price drops 4", "продал", "HYPE"),
     ("arthur hayes sells hype and near days after bold 100k wager", "продал", "HYPE NEAR"), ("Arthur Hayes Loads Up On UNI, HYPE, ENA And ZEC After Fed's $10B Treasury Bill Move", "за", "ENA HYPE UNI ZEC"), ("hyperliquid etfs record 36 mln inflows arthur hayes adds to the hype", "за", "HYPE"),
     ("arthur hayes buys eth above 1900 weeks after selling at 1700", "за", "ETH"), ("US-Iran War Pushes Arthur Hayes to Dump His Entire Portfolio, Moves to T-Bills", "продал", ""), ("Arthur Hayes Sells HYPE, ENA, UNI & VVV Holdings Amid Escalating Iran War", "продал", "ENA HYPE UNI VVV"),
     ("arthur hayes buys 72k ethfi 5 hours before upbit listing market takes note", "за", "ETHFI"), ("arthur hayes flips on monad hours after aping in send this dogshit to zero", "неясно", "MON"), ("Arthur Hayes Bitcoin to $500k", "неясно", ""), ("arthur hayes sells 13 million ethereum pepe ethena", "продал", "1000PEPE ENA ETH"),
     ("arthur hayes 2 m ldo pendle tokens defi bet", "за", "LDO PENDLE"), ("crypto hype fades near support arthur hayes says", "неясно", ""), ("bitmex founder arthur hayes dumps entire hype bag for a ferrari", "продал", "HYPE")]
bad = 0
for t, k, c in T:
    k1, c1 = X.kind(t), " ".join(s[:-4] for s in X.coins(t, P))
    if (k1, c1) != (k, " ".join(sorted(c.split()))): bad += 1; print("НЕ ТАК", t, "→", k1, c1)
px = {"v": 1.0}; now = 1_800_000_000
def get(path, a=None, tries=5):
    if "bookTicker" in path: return {"askPrice": "1.0", "bidPrice": "0.99"}
    if a.get("limit") == 25: return [[0, "0.8", "1", "1", "1", "1", 0]] * 25
    t0 = a["startTime"]; z = []
    for i in range(336): p = 1 + min(i, 100) * .004 - max(0, i - 100) * .004; z.append([t0 + i * 3600000, str(p), str(p + .001), str(p - .001), str(p), "1", 0])
    return z
X.get = get; st = {}; calls = []
pf = lambda: calls.append(1) or P
X.step(st, [{"t": now - 60, "src": "a", "text": "no such person"}], pf, now); assert not calls and not os.path.exists(X.LOG)
X.step(st, [{"t": now - 60, "src": "a", "text": T[4][0]}, {"t": now - 30, "src": "b", "text": T[4][0]}], pf, now); assert len(st["hayes"]["op"]) == 4
X.step(st, [{"t": now - 30 * 3600, "src": "b", "text": T[1][0]}], pf, now); assert len(st["hayes"]["op"]) == 4          # старая статья
X.step(st, [], pf, now + 13 * 86400); assert len(st["hayes"]["op"]) == 4
X.step(st, [], pf, now + 14 * 86400 + 200); assert not st["hayes"]["op"]
R = list(csv.DictReader(open(X.LOG))); print(len(R), R[0], R[-1]); assert len(R) == 8 and R[-1]["как закрылась"] == "подвижный стоп" and R[0]["рост за сутки до %"] == "25.0"
import json; json.dumps(st); print("плохих разборов", bad); assert not bad; print("OK")
