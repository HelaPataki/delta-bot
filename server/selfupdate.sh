#!/usr/bin/env bash
# Сервер сам себя обновляет и сам отправляет статистику — без GitHub Actions.
#  - каждые 5 мин: забирает свежий код из публичного репозитория; если поменялись файлы ботов — ставит и перезапускает;
#  - каждые 30 мин (и сразу после обновления): отправляет статистику и журналы ботов в репозиторий (ключ развёртывания).
# Работает под пользователем runner как служба delta-update.
set -uo pipefail
SRC=/home/runner/delta-src
APP=/home/runner/delta-app
DATA=/home/runner/delta-data
REPO_HTTPS=https://github.com/HelaPataki/delta-bot.git
REPO_SSH=git@github.com:HelaPataki/delta-bot.git
STATE="live_state.json live_signals.csv live_universe.csv live_results.csv l3_state.json l3_signals.csv l3_universe.json calendar_state.json calendar_signals.csv tradfi_auto.json"
CODE_RE='^(server/|live\.py|live_l3\.py|bn_data\.py|calendar_live\.py|history\.py|liq_cap\.py|liq_map\.py|pump_life\.py|tradfi\.py|trade_queue\.py|requirements\.txt|caps_manual\.json)'
export GIT_SSH_COMMAND="ssh -i /home/runner/.ssh/delta_deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

log() { echo "$(date -u '+%F %T') $*"; }

deploy() {
  cd "$SRC" || return 1
  mkdir -p "$APP" "$DATA"
  for f in $STATE; do [ -f "$f" ] && [ ! -f "$APP/$f" ] && cp "$f" "$APP/$f"; done
  for f in *.py requirements.txt caps_manual.json; do [ -f "$f" ] && cp "$f" "$APP/$f"; done
  rm -rf "$APP/server" && cp -a server "$APP/"
  [ -x /home/runner/venv/bin/python ] || python3 -m venv /home/runner/venv
  /home/runner/venv/bin/pip install -q -r requirements.txt -r server/requirements.txt || log "pip: ошибка"
  git log -1 --format='%h %ad %s' --date=format:'%d.%m %H:%M' > "$DATA/version.txt"
  git rev-parse HEAD > "$DATA/deployed_rev"
  (cd "$APP" && timeout 120 /home/runner/venv/bin/python bn_data.py > "$DATA/bn_selftest.txt" 2>&1) || true   # до перезапуска служб (он перезапускает и этот скрипт)
  sudo /usr/local/bin/delta-install-units >/dev/null && log "службы обновлены до $(git rev-parse --short HEAD)"
}

push_stats() {
  [ -f /home/runner/.ssh/delta_deploy ] || return 0
  cd "$SRC" || return 1
  mkdir -p server_data
  cp "$DATA"/*.csv "$DATA"/heartbeat.txt "$DATA"/version.txt "$DATA"/funding_test_state.json "$DATA"/bn_selftest.txt "$DATA"/delist_state.json "$DATA"/news_state.json server_data/ 2>/dev/null || true
  cp "$DATA"/book_state.json server_data/ 2>/dev/null || true
  ls -l "$DATA"/book > server_data/book_files.txt 2>/dev/null || true
  mkdir -p server_data/book; for f in "$DATA"/book/*_liq.csv.gz "$DATA"/book/*_walls.csv.gz "$DATA"/book/*_wide.csv.gz; do b=$(basename "$f"); case "$b" in *_liq.csv.gz) cp "$f" server_data/book/; continue;; "$(date -u +%F)"*) continue;; esac; [ -f "server_data/book/$b" ] || cp "$f" server_data/book/; done 2>/dev/null || true   # ликвидации, стены, широкий стакан
  journalctl -u delta-book -n 60 --no-pager > server_data/book_log.txt 2>/dev/null || true
  { for u in delta-fundtest delta-trader delta-update delta-calendar delta-live delta-l3 delta-delist delta-fomc delta-news delta-upbit delta-koreapump delta-squeeze delta-spotlist delta-bsignals delta-candle15; do echo "== $u"; systemctl show "$u" -p NRestarts,ExecMainStatus,ExecMainStartTimestamp,MemoryCurrent 2>/dev/null
      journalctl -u "$u" --since "-3h" --no-pager 2>/dev/null | tail -n 80; done
    echo "== kernel (oom)"; journalctl -k --since "-6h" --no-pager 2>/dev/null | grep -iE "oom|killed process" | tail -n 20
    echo "== memory"; free -m; } > server_data/services_log.txt 2>&1 || true
  for f in $STATE; do [ -f "$APP/$f" ] && cp "$APP/$f" "$f"; done
  git add server_data $STATE 2>/dev/null
  git diff --cached --quiet && return 0
  git -c user.name=delta-bot -c user.email=delta-bot@users.noreply.github.com commit -qm "server: статистика"
  for i in 1 2 3 4; do
    if git pull -q --rebase -X theirs "$REPO_SSH" main && git push -q "$REPO_SSH" HEAD:main; then log "статистика отправлена"; return 0; fi
    git rebase --abort 2>/dev/null || true
    sleep $((i * 5))
  done
  log "статистику отправить не удалось"
}

[ -d "$SRC/.git" ] || git clone -q "$REPO_HTTPS" "$SRC"
cd "$SRC"
git config user.name delta-bot; git config user.email delta-bot@users.noreply.github.com   # для pull --rebase
if [ "${1:-}" = "--once" ]; then deploy; exit 0; fi
last_push=0
while true; do
  cd "$SRC"
  old=$(git rev-parse HEAD)
  # локальные коммиты статистики не мешают: берём состояние GitHub как есть
  if git fetch -q "$REPO_HTTPS" main 2>/dev/null; then
    new=$(git rev-parse FETCH_HEAD)
    m=$((10#$(date +%M)))
    # с :39 до :25 — Календарь (:40, ждёт входа до :00), live (:45 → проверка после :00), сделки и замеры у выплаты. 18.12: окно сужено с :25–:55, перезапуск в 15:51 оборвал live и проверку 16:00
    # 18.12: сравниваем с тем, что РАЗВЁРНУТО (метка в delta-data), а не с HEAD: push_stats подтягивает чужие коммиты
    # в HEAD, и раньше из-за этого новый код мог так и не развернуться (Coinalyze-фикс утром 18.12).
    dep=$(cat "$DATA/deployed_rev" 2>/dev/null || echo "$old")
    if [ "$dep" != "$new" ] && [ $m -ge 25 ] && [ $m -lt 39 ]; then
      if git cat-file -e "$dep^{commit}" 2>/dev/null; then
        changed=$(git diff --name-only "$dep" "$new" | grep -E "$CODE_RE" || true)
      else
        changed="всё"
      fi
      git reset -q --hard "$new"
      if [ -n "$changed" ]; then deploy; push_stats; last_push=$(date +%s); fi
      echo "$new" > "$DATA/deployed_rev"
    fi
  fi
  if [ $(( $(date +%s) - last_push )) -ge 1800 ]; then push_stats; last_push=$(date +%s); fi
  sleep 300
done
