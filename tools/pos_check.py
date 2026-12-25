"""Позиции и стоп-заявки на счёте бота (только чтение)."""
import sys
sys.path.insert(0, "server")
import trader as T
pos = T.positions()
print("POS", pos)
print("ACC", T.account())

import trader as _T   # защитные ордера по всем открытым позициям
for _s in _T.positions():
    _c, _j, _, _ = _T.L.signed("GET", "/fapi/v1/openAlgoOrders", {"symbol": _s})
    for _x in (_j if isinstance(_j, list) else (_j or {}).get("orders", [])): print("ORD", _s, _x.get("orderType") or _x.get("type"), _x.get("side"), _x.get("triggerPrice"), _x.get("algoStatus")); (print("ORD   подробно", _x) if "TRAIL" in str(_x.get("orderType")) else None)
import subprocess as _p; print("ORD uptime", _p.run("uptime -s; last reboot | head -3", shell=True, capture_output=True, text=True).stdout.replace("\n", " | "))
_c, _j, _, _ = _T.L.signed("GET", "/fapi/v1/ticker/price", {"symbol": "HOMEUSDT"}); print("ORD цена", _j)
