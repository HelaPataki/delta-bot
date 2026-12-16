"""Разбор 5 «пустых» сигналов (16.12.2026): 5-минутки вокруг сигнала (UTC и Киев) и насколько монета была «мёртвой»."""
import os
os.environ.setdefault("START", "2026-09-01")
import pandas as pd
import history as Hst
CASES = [("SANTOSUSDT", "2026-12-12 15:15"), ("MIRAUSDT", "2026-12-11 16:45"), ("DRIFTUSDT", "2026-12-11 10:35"),
         ("SPELLUSDT", "2026-12-02 12:50"), ("HMSTRUSDT", "2026-11-28 22:05")]
out = []
for sym, kyiv in CASES:
    t = pd.Timestamp(kyiv, tz="Europe/Kyiv").tz_convert("UTC")
    k = Hst.load_klines(sym, "5m")
    k["ts"] = pd.to_datetime(k.open_time, unit="ms", utc=True)
    w = k[(k.ts >= t - pd.Timedelta(minutes=30)) & (k.ts <= t + pd.Timedelta(minutes=60))].copy()
    w["Киев"] = w.ts.dt.tz_convert("Europe/Kyiv").dt.strftime("%d.%m %H:%M")
    w["$"] = w.quote_volume.round(0)
    d = Hst.load_klines(sym, "1d"); d["ts"] = pd.to_datetime(d.open_time, unit="ms", utc=True)
    d30 = d[(d.ts < t.normalize()) & (d.ts >= t.normalize() - pd.Timedelta(days=30))]
    after = k[(k.ts > t) & (k.ts <= t + pd.Timedelta(days=4))]
    out.append(f"\n## {sym} — сигнал {kyiv} Киев ({t:%d.%m %H:%M} UTC)\n")
    out.append(f"30 дней до: средний оборот ${d30.quote_volume.mean():,.0f}/день, средний размах дня "
               f"{((d30.high / d30.low - 1) * 100).mean():.1f}%, ход за 30 дн {(d30.close.iloc[-1] / d30.open.iloc[0] - 1) * 100:+.1f}%\n")
    e = k[k.ts > t].open.iloc[0]
    for hrs in (1, 4, 24, 48, 72, 96):
        a = k[(k.ts > t) & (k.ts <= t + pd.Timedelta(hours=hrs))]
        out.append(f"после входа {e:g}: макс за {hrs} ч {(a.high.max() / e - 1) * 100:+.1f}%, мин {(a.low.min() / e - 1) * 100:+.1f}%")
    out.append("\n" + w[["Киев", "open", "high", "low", "close", "$"]].to_markdown(index=False))
os.makedirs("results/pump_start", exist_ok=True)
open("results/pump_start/cases.md", "w").write("\n".join(out)); print("\n".join(out))
