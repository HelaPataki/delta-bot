"""Позиции и стоп-заявки на счёте бота (только чтение)."""
import sys
sys.path.insert(0, "server")
import trader as T
pos = T.positions()
print("POS", pos)
print("ACC", T.account())
