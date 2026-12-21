B=https://fapi.binance.com
curl -s "$B/fapi/v1/premiumIndex?symbol=${SYM:-OUSDT}"; echo
curl -s "$B/fapi/v1/fundingRate?symbol=${SYM:-OUSDT}&limit=60" | python3 -c "import sys,json,datetime as d;[print(d.datetime.utcfromtimestamp(x['fundingTime']/1000).strftime('%d %H:%M'),x['fundingRate']) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/openInterestHist?symbol=${SYM:-OUSDT}&period=4h&limit=24" | python3 -c "import sys,json,datetime as d;[print('OI',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),round(float(x['sumOpenInterestValue'])/1e6,1)) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/globalLongShortAccountRatio?symbol=${SYM:-OUSDT}&period=4h&limit=8" | python3 -c "import sys,json,datetime as d;[print('LS',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),x['longShortRatio']) for x in json.load(sys.stdin)]"
curl -s "$B/futures/data/takerlongshortRatio?symbol=${SYM:-OUSDT}&period=1h&limit=8" | python3 -c "import sys,json,datetime as d;[print('taker',d.datetime.utcfromtimestamp(x['timestamp']/1000).strftime('%d %H'),x['buySellRatio']) for x in json.load(sys.stdin)]"
curl -s "$B/fapi/v1/ticker/24hr?symbol=${SYM:-OUSDT}" | python3 -c "import sys,json;x=json.load(sys.stdin);print('24h',x['priceChangePercent'],x['lastPrice'],x['lowPrice'],round(float(x['quoteVolume'])/1e6,1))"
curl -s "https://api.binance.com/api/v3/ticker/24hr?symbol=${SYM:-OUSDT}" | head -c 300; echo
echo "--- делистинги (последние 6)"
curl -s -o /tmp/dl.json -w "DL http %{http_code}\n" -H "User-Agent: Mozilla/5.0" -H "lang: en" "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query?type=1&pageNo=1&pageSize=6&catalogId=161"
python3 -c "import json,datetime as d;[print('DL',a['id'],d.datetime.utcfromtimestamp(a['releaseDate']/1000).strftime('%d.%m %H:%M UTC'),a['title'][:90]) for a in json.load(open('/tmp/dl.json'))['data']['catalogs'][0]['articles']]" || head -c 300 /tmp/dl.json
journalctl -u delta-delist --since "-4h" --no-pager 2>/dev/null | tail -15 || true
