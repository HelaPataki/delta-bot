#!/usr/bin/env bash
# Шаг 2 настройки сервера (под root, один раз): разрешить раннеру ставить и перезапускать службы delta-bot.
#   curl -fsSL https://raw.githubusercontent.com/HelaPataki/delta-bot/main/setup_server2.sh | bash
set -euo pipefail
curl -fsSL https://raw.githubusercontent.com/HelaPataki/delta-bot/main/server/install_units.sh -o /usr/local/bin/delta-install-units
chmod 755 /usr/local/bin/delta-install-units
chown root:root /usr/local/bin/delta-install-units
echo 'runner ALL=(root) NOPASSWD: /usr/local/bin/delta-install-units, /usr/bin/systemctl status delta-*, /usr/bin/journalctl -u delta-*' > /etc/sudoers.d/delta-runner
chmod 440 /etc/sudoers.d/delta-runner
visudo -cf /etc/sudoers.d/delta-runner
mkdir -p /home/runner/delta-data /home/runner/delta-app
chown -R runner:runner /home/runner/delta-data /home/runner/delta-app
timedatectl set-timezone UTC || true
echo "ГОТОВО: раннер может ставить службы delta-bot."
