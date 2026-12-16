import os
os.environ.setdefault("START", "2026-11-25")
import pandas as pd
import history as Hst
k = Hst.load_klines("TRUSTUSDT", "1h"); k["Киев"] = pd.to_datetime(k.open_time, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv")
w = k[(k["Киев"] >= pd.Timestamp("2026-12-07 10:00", tz="Europe/Kyiv")) & (k["Киев"] <= pd.Timestamp("2026-12-08 15:00", tz="Europe/Kyiv"))].copy()
w["Киев"] = w["Киев"].dt.strftime("%d.%m %H:%M"); w["$"] = w.quote_volume.round(0)
out = w[["Киев", "open", "high", "low", "close", "$"]].to_markdown(index=False)
os.makedirs("results/pump_start", exist_ok=True); open("results/pump_start/cases.md", "w").write(out); print(out)
