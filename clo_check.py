"""CLO 16.12.2026: 5-минутки вокруг 13:35/13:40 (Киев) — объём, покупки, OI, ликвидации против нормы за 7 дней (Coinalyze)."""
import os, time
import pandas as pd, requests
KEY = os.environ["COINALYZE_KEY"]; SYM = "CLOUSDT_PERP.A"
FRM = int(pd.Timestamp("2026-12-08", tz="UTC").timestamp()); TO = int(time.time())
def cz(ep, extra=None):
    p = {"symbols": SYM, "interval": "5min", "from": FRM, "to": TO}; p.update(extra or {})
    for _ in range(6):
        r = requests.get(f"https://api.coinalyze.net/v1/{ep}", headers={"api_key": KEY}, params=p, timeout=60)
        if r.status_code == 200:
            j = r.json(); return pd.DataFrame(j[0]["history"]) if j else pd.DataFrame()
        time.sleep(20)
    print(ep, r.status_code, r.text[:200]); return pd.DataFrame()
o = cz("ohlcv-history"); oi = cz("open-interest-history", {"convert_to_usd": "true"}); lq = cz("liquidation-history", {"convert_to_usd": "true"})
d = o.set_index("t")
d["qv$"] = d.v * d.c
if "bv" in d: d["покупки %"] = d.bv / d.v * 100
if len(oi): d["OI $"] = oi.set_index("t").c
if len(lq): d = d.join(lq.set_index("t").rename(columns={"l": "ликв лонгов $", "s": "ликв шортов $"}))
d = d.fillna({"ликв лонгов $": 0, "ликв шортов $": 0})
d["OI изм %"] = d["OI $"].pct_change() * 100 if "OI $" in d else None
d.index = pd.to_datetime(d.index, unit="s", utc=True).tz_convert("Europe/Kyiv")
t0 = pd.Timestamp("2026-12-16 13:35", tz="Europe/Kyiv")
base = d[(d.index < t0 - pd.Timedelta(hours=1)) & (d.index >= t0 - pd.Timedelta(days=7))]
win = d[(d.index >= t0 - pd.Timedelta(minutes=60)) & (d.index <= t0 + pd.Timedelta(minutes=40))].copy()
win["объём ×норма"] = win["qv$"] / base["qv$"].median()
cols = [c for c in ["o", "h", "l", "c", "qv$", "объём ×норма", "покупки %", "OI $", "OI изм %", "ликв лонгов $", "ликв шортов $"] if c in win]
out = ["Норма (медиана 5-минутки за 7 дней): объём $%.0f, |OI изм| %.2f%%, ликвидации $%.0f за 5 мин в среднем" % (
    base["qv$"].median(), base["OI изм %"].abs().median() if "OI изм %" in base else 0,
    (base["ликв лонгов $"] + base["ликв шортов $"]).mean()), "", win[cols].round(5).to_markdown()]
os.makedirs("results/clo", exist_ok=True); open("results/clo/clo_1335.md", "w").write("\n".join(out)); print("\n".join(out))
