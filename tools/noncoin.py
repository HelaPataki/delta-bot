import os, sys, tempfile
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path.insert(0, "server")
from common import get
j = get("/fapi/v1/exchangeInfo"); print("OK", " ".join(s["symbol"] for s in j["symbols"] if s["symbol"].endswith("USDT") and s.get("underlyingType") != "COIN"))
