#!/usr/bin/env bash
# Ставит/перезапускает службы delta-bot из /home/runner/delta-app/server/units. Запускается раннером через sudo.
set -euo pipefail
SRC=/home/runner/delta-app/server/units
for f in "$SRC"/delta-*.service; do
  install -m 644 "$f" /etc/systemd/system/
done
systemctl daemon-reload
for f in "$SRC"/delta-*.service; do
  u=$(basename "$f")
  systemctl enable "$u" >/dev/null 2>&1 || true
  systemctl restart "$u"
done
# службы, которых больше нет в репозитории, — остановить
for f in /etc/systemd/system/delta-*.service; do
  [ -e "$SRC/$(basename "$f")" ] || { systemctl disable --now "$(basename "$f")" || true; rm -f "$f"; }
done
systemctl daemon-reload
systemctl --no-pager --plain list-units 'delta-*'
