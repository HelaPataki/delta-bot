import os, sys, tempfile, time
os.environ["DELTA_DATA"] = tempfile.mkdtemp(); sys.path.insert(0, "server")
from common import get
for s in os.environ["SYM"].split(","): print("OK", s, get("/fapi/v1/ticker/price", {"symbol": s})["price"]); time.sleep(.3)
