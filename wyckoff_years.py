"""По годам: два живых кандидата (шорт «тест выноса», лонг «спринг») с фильтрами: рынок по BTC (Вайкофф: торгуй с рынком), оборот верх 30%, контекст."""
exec(open("wyckoff_an.py").read().split("if __name__")[0]); import alts_down as AD
D_ = 86400000; A["btc50"] = ((A.t//D_)*D_-D_).map(pd.Series(AD.X["BTC к MA50 %"].to_numpy(), np.asarray(AD.ix)))
ctx = A["ход до"] >= .30; a_ = A["ранг"] >= .7
if __name__ == "__main__":
    for sd, s, bt in ((-1, "тест выноса", A.btc50 < 0), (1, "вынос", A.btc50 >= 0), (1, "тест выноса", A.btc50 >= 0), (-1, "случайно", A.btc50 < 0), (1, "случайно", A.btc50 >= 0)):
        m = (A["напр"] == sd) & (A["сетап"] == s); nm = ("ШОРТ " if sd < 0 else "ЛОНГ ") + s; print()
        for f, q in (("", m), (" + BTC по пути", m & bt), (" + BTC против", m & ~bt), (" + BTC по пути + оборот верх 30%", m & bt & a_), (" + BTC по пути + классика", m & bt & ctx), (" + BTC по пути + без хода до", m & bt & ~ctx)):
            for x in "AECF": yr(nm + f, uniq(A[q]), x)
