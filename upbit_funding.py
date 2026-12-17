"""Upbit-шорт: сколько съедает фандинг и стоит ли закрываться перед выплатой (17.12.2026, вопрос Анастасии по NOT).

Сделки — вариант бота «с30 т0 7д» из results/upbit_listing/upbit_grid.csv.gz (там фандинг уже учтён в итоге).
Для каждой выплаты внутри сделки: ставка (архив fundingRate) и движение цены через выплату по минутным свечам:
закрытие минуты перед выплатой → открытие минуты выплаты. Вариант «пропустить выплату»: закрыть перед ней и открыть
шорт снова сразу после — не платим фандинг, но платим 0,1% комиссии и теряем ход цены в момент выплаты.
Пороги: пропускаем только выплаты со ставкой ≤ −0,1 / −0,2 / −0,3 / −0,5 / −1%. Живых ботов не трогает.
"""
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import history as Hst
from spot_listing2 import funding

OUT = "results/upbit_listing"
V = "с30 т0 7д"
FEE_RT = 0.1
THS = (0.1, 0.2, 0.3, 0.5, 1.0)


def jump(sym, t):
    """% хода цены через выплату: закрытие минуты до t → открытие минуты t."""
    d = pd.to_datetime(t, unit="ms")
    r = Hst.get(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{d:%Y-%m-%d}.zip")
    if r is None or r.status_code != 200:
        return None
    k = Hst.read_zip(r.content).set_index("open_time")
    t0 = t // 60000 * 60000
    if t0 not in k.index or t0 - 60000 not in k.index:
        return None
    return (k.open[t0] / k.close[t0 - 60000] - 1) * 100


def main():
    g = pd.read_csv(f"{OUT}/upbit_grid.csv.gz", usecols=["монета", "год", "вход", V, V + " выход"]).dropna()

    def one(r):
        f = funding(r["монета"], r["вход"], r[V + " выход"])
        if f is None:
            return []
        f = f[(f.t >= r["вход"]) & (f.t < r[V + " выход"])]
        out = []
        for t, rate in zip(f.t, f.r):
            t = int(round(t / 60000) * 60000)
            j = jump(r["монета"], t) if rate * 100 <= -0.1 else None
            out.append({"монета": r["монета"], "год": r["год"], "вход": r["вход"], "выплата": t, "ставка %": rate * 100,
                        "ход через выплату %": j})
        return out
    with ThreadPoolExecutor(8) as ex:
        rows = [x for part in ex.map(one, g.to_dict("records")) for x in part]
    p = pd.DataFrame(rows)
    p.to_csv(f"{OUT}/upbit_funding_payments.csv.gz", index=False)
    # по сделкам
    tr = g.copy()
    s = p.groupby(["монета", "вход"])["ставка %"].sum().rename("фандинг %")   # шорт получает ставку (минус — платит)
    tr = tr.merge(s, left_on=["монета", "вход"], right_index=True, how="left").fillna({"фандинг %": 0})
    for th in THS:
        q = p[(p["ставка %"] <= -th) & p["ход через выплату %"].notna()]
        # пропуск выплаты: +|ставка| (не заплатили), −0,1 комиссии, + ход цены (шорт, которого нет в момент выплаты,
        # не получает падение; рост — не теряет): эффект = −ставка − 0,1 + ход
        eff = (-q["ставка %"] - FEE_RT + q["ход через выплату %"]).groupby([q["монета"], q["вход"]]).sum()
        tr[f"пропуск ≤ −{th}%"] = tr[V] + tr.set_index(["монета", "вход"]).index.map(eff).fillna(0).to_numpy()
    L = ["# Upbit-шорт и фандинг", "", __doc__.strip(), ""]
    L += ["## Выплаты со ставкой ≤ −0,1% внутри сделок", ""]
    q = p[p["ставка %"] <= -0.1]
    L += [f"Выплат: {len(q)}, средняя ставка {q['ставка %'].mean():+.3f}%, средний ход цены через выплату "
          f"{q['ход через выплату %'].mean():+.3f}% (есть минутки: {q['ход через выплату %'].notna().sum()})", ""]
    b = pd.cut(q["ставка %"], [-10, -1, -0.5, -0.3, -0.2, -0.1])
    L += [q.groupby(b, observed=True).agg(выплат=("ставка %", "size"), ставка=("ставка %", "mean"),
                                         ход=("ход через выплату %", "mean")).round(3).to_markdown(), ""]
    L += ["## Сделки: итог % (фандинг уже внутри) и варианты с пропуском выплат", ""]
    cols = [V, "фандинг %"] + [f"пропуск ≤ −{th}%" for th in THS]
    t = tr.groupby("год")[cols].mean().round(2)
    t.loc["все"] = tr[cols].mean().round(2)
    t["сделок"] = list(tr.groupby("год").size()) + [len(tr)]
    L += [t.to_markdown(), ""]
    L += ["Худшие по фандингу сделки:", "", tr.nsmallest(10, "фандинг %")[["монета", "год", V, "фандинг %"]].round(2)
          .to_markdown(index=False), ""]
    open(f"{OUT}/upbit_funding_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
