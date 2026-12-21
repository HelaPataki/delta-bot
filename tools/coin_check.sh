B=https://fapi.binance.com
curl -s "$B/fapi/v1/premiumIndex?symbol=${SYM:-OUSDT}"; echo
curl -s "$B/fapi/v1/fundingRate?symbol=${SYM:-OUSDT}&limit=14" | python3 -c "import sys,json,datetime as d;[print(d.datetime.utcfromtimestamp(x['fundingTime']/1000).strftime('%d %H:%M'),x['fundingRate']) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/openInterestHist?symbol=${SYM:-OUSDT}&period=4h&limit=24" | python3 -c "import sys,json,datetime as d;[print('OI',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),round(float(x['sumOpenInterestValue'])/1e6,1)) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/globalLongShortAccountRatio?symbol=${SYM:-OUSDT}&period=4h&limit=8" | python3 -c "import sys,json,datetime as d;[print('LS',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),x['longShortRatio']) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/takerlongshortRatio?symbol=${SYM:-OUSDT}&period=1h&limit=8" | python3 -c "import sys,json,datetime as d;[print('taker',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),x['buySellRatio']) for x in json.load(sys.stdin)]"
curl -s "$B/fapi/v1/ticker/24hr?symbol=${SYM:-OUSDT}" | python3 -c "import sys,json;x=json.load(sys.stdin);print('24h',x['priceChangePercent'],x['lastPrice'],x['lowPrice'],round(float(x['quoteVolume'])/1e6,1))"
curl -s "https://api.binance.com/api/v3/ticker/24hr?symbol=${SYM:-OUSDT}" | head -c 300; echo
