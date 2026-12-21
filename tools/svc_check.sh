for u in delta-upbit delta-spotlist delta-bsignals delta-book delta-selfcheck delta-funding delta-latency; do echo "== $u $(systemctl is-active $u) restarts=$(systemctl show $u -p NRestarts --value)"; journalctl -u $u --since "-48h" --no-pager 2>/dev/null | grep -v "^-- " | tail -6 | cut -c1-230; done
ls -la /home/runner/delta-data/ | grep -i upbit
