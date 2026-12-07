#!/usr/bin/env bash
# Шаг 3 (под root, один раз): сервер обновляется и отправляет статистику сам, без GitHub Actions.
#   curl -fsSL https://raw.githubusercontent.com/HelaPataki/delta-bot/main/setup_server3.sh | bash
set -euo pipefail
SRC=/home/runner/delta-src
[ -d "$SRC/.git" ] || sudo -u runner git clone -q https://github.com/HelaPataki/delta-bot.git "$SRC"
sudo -u runner git -C "$SRC" pull -q
sudo -u runner mkdir -p /home/runner/.ssh
chmod 700 /home/runner/.ssh
[ -f /home/runner/.ssh/delta_deploy ] || sudo -u runner ssh-keygen -q -t ed25519 -N "" -C "delta-bot-tokyo" -f /home/runner/.ssh/delta_deploy
# свежая установка программы обновления служб (в ней ничего не поменялось, но на всякий случай)
install -m 755 -o root -g root "$SRC/server/install_units.sh" /usr/local/bin/delta-install-units
sudo -u runner bash "$SRC/server/selfupdate.sh" --once
echo
echo "================ ГОТОВО ================"
echo "Скопируй строку ниже целиком (это ОТКРЫТЫЙ ключ, его можно показывать):"
echo
cat /home/runner/.ssh/delta_deploy.pub
echo
echo "========================================"
