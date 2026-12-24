import io, contextlib
s_ = open("total_2026.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('print("ШАГИ")')])
raw = b0[b0["стратегия"] != "кп"]; new = old()[lambda z: z["стратегия"] != "кп"]
a = raw[raw.L][["стратегия", "монета", "вход", "выход", "r"]]; m = a.assign(r2=new.loc[a.index, "r"], v2=new.loc[a.index, "выход"]); m["d"] = m.r2 - m.r; m["dt"] = (m.v2 - m["выход"]) / 3.6e6
print("L3: сделок", len(m), "среднее старое/5мин", m.groupby("стратегия")[["r", "r2"]].mean().round(2).to_dict(), "разные по знаку", ((m.r > 0) != (m.r2 > 0)).sum(), "|разница|>3:", (m.d.abs() > 3).sum(), "выход сдвинут >1ч:", (m["dt"].abs() > 1).sum(), "медиана сдвига ч", m["dt"].median(), "среднее", m["dt"].mean().round(1))
go("L3 по старым данным", raw); go("L3 по 5-минуткам", new)
z = raw.copy(); z.loc[a.index, "выход"] = m.v2; go("старый итог, новое время выхода", z); z = raw.copy(); z.loc[a.index, "r"] = m.r2; go("новый итог, старое время выхода", z); go("совсем без L3", raw[~raw.L])
print(m[m.d.abs() > 3].sort_values("вход").assign(в=lambda q: pd.to_datetime(q["вход"], unit="ms").dt.strftime("%d.%m"))[["монета", "в", "стратегия", "r", "r2", "dt"]].round(1).to_string())
