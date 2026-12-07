#!/usr/bin/env bash
# Установка сервера для delta-bot (Ubuntu 24.04, Vultr Tokyo).
# Запуск (под root, один раз):
#   curl -fsSL https://raw.githubusercontent.com/HelaPataki/delta-bot/main/setup_server.sh | bash -s -- <ТОКЕН_РАННЕРА>
# Токен берётся на GitHub: репозиторий → Settings → Actions → Runners → New self-hosted runner
# (строка "./config.sh --url ... --token XXXXX", нужен только XXXXX; живёт 1 час).
set -euo pipefail

TOKEN="${1:-}"
if [ -z "$TOKEN" ]; then
  echo "Нужен токен раннера: bash -s -- <ТОКЕН>"; exit 1
fi
REPO_URL="https://github.com/HelaPataki/delta-bot"

echo "== 1/5 Обновление системы и Python"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-pip python3-venv git curl jq tar chrony
systemctl enable --now chrony || true          # точное время — важно для входа в секунду выплаты

echo "== 2/5 Пользователь runner"
id runner >/dev/null 2>&1 || useradd -m -s /bin/bash runner

echo "== 3/5 Скачиваю GitHub Actions runner"
VER=$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name | sed 's/^v//')
cd /home/runner
mkdir -p actions-runner && cd actions-runner
curl -fsSL -o runner.tgz "https://github.com/actions/runner/releases/download/v${VER}/actions-runner-linux-x64-${VER}.tar.gz"
tar xzf runner.tgz && rm runner.tgz
chown -R runner:runner /home/runner
./bin/installdependencies.sh

echo "== 4/5 Подключаю к репозиторию"
sudo -u runner ./config.sh --unattended --url "$REPO_URL" --token "$TOKEN" \
  --name tokyo --labels tokyo --work _work --replace

echo "== 5/5 Запускаю как службу (переживает перезагрузку)"
./svc.sh install runner
./svc.sh start

echo
echo "ГОТОВО. Сервер подключён к $REPO_URL как раннер 'tokyo'."
echo "IP сервера: $(curl -fsSL https://api.ipify.org || echo '?')"
timedatectl | grep -i "synchronized" || true
