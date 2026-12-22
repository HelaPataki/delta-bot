set +e
echo "UPD"; journalctl -u delta-update --since "-40min" --no-pager 2>&1 | tail -8 | cut -c1-200
ls -la --time-style=+%H:%M /home/runner/delta-app/server/trader.py /home/runner/delta-app/server/adopt.json 2>&1
grep -c "def adopt" /home/runner/delta-app/server/trader.py
cat /home/runner/delta-data/version.txt 2>/dev/null; ls /home/runner/delta-data | grep -i "rev\|deploy"
echo "TRADER"; journalctl -u delta-trader --since "-30min" --no-pager 2>&1 | tail -6 | cut -c1-250
systemctl show delta-trader -p ActiveEnterTimestamp
