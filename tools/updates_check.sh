#!/bin/bash
# Когда и чем обновляется сервер (только чтение)
echo "UPD $(date)"; systemctl list-timers --all --no-pager | grep -iE "NEXT|apt|needrestart|fwupd|motd" | sed 's/^/UPD /'
systemctl cat apt-daily-upgrade.timer apt-daily.timer --no-pager | sed 's/^/UPD /'
tail -30 /var/log/apt/history.log | sed 's/^/HIST /'
apt-config dump | grep -iE "Automatic-Reboot|Periodic|Remove-Unused" | sed 's/^/UPD /'
ls /etc/needrestart/conf.d /etc/apt/apt.conf.d | sed 's/^/UPD /'; [ -f /var/run/reboot-required ] && echo "UPD нужен перезапуск: $(cat /var/run/reboot-required.pkgs | sort -u | tr '\n' ' ')"
grep -vE '^\s*#|^\s*$' /etc/needrestart/needrestart.conf | head -40 | sed 's/^/NR /'
