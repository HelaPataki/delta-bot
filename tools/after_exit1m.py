import os, sys, tempfile
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path.insert(0, "server")
from common import get, kyiv
import datetime as dt
s, a = os.environ["SYM"], int(os.environ["FROM"]) * 1000
k = get("/fapi/v1/klines", {"symbol": s, "interval": "1m", "startTime": a, "limit": 1000}); print("OK сейчас", k[-1][4], "макс", max((float(x[2]), kyiv(int(x[0]))) for x in k), "мин", min((float(x[3]), kyiv(int(x[0]))) for x in k))
for i in range(0, len(k), 5): z = k[i:i + 5]; print("OK", kyiv(int(z[0][0])), z[0][1], max(float(x[2]) for x in z), min(float(x[3]) for x in z), z[-1][4])
