"""Позиции и стоп-заявки на счёте бота (только чтение)."""
import sys
sys.path.insert(0, "server")
import trader as T
pos = T.positions()
print("POS", pos)
for s in (pos or {}):
    o = T.ask("/fapi/v1/openAlgoOrders", {"symbol": s}) if hasattr(T, "ask") else None
    o2 = T.ask("/fapi/v1/openOrders", {"symbol": s})
    print("ORD", s, "algo:", [(x.get("orderType") or x.get("type"), x.get("triggerPrice") or x.get("stopPrice"), x.get("side")) for x in (o or []) if isinstance(x, dict)],
          "open:", [(x.get("type"), x.get("stopPrice"), x.get("side")) for x in (o2 or [])])
print("ACC", T.account())
