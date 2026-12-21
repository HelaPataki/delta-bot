# Миграции и переименования

Миграции, обмены и переименования токенов (идея 21.12.2026).
ДАННЫЕ: анонсы Binance (results/levtier/migr.json, собраны с сервера levtier_fetch.py): заголовки со словами
  swap / rebrand / migration / redenomination / rename / ticker change / token split / contract address.
МОНЕТА: первый тикер в скобках в заголовке; берём только те, у кого в момент анонса торговался USDT-перп Binance.
ТИП: «ребрендинг» (rebrand / rename / ticker), «деноминация» (redenomination / split), «миграция» (swap / migration / contract).
ВХОД: открытие первого часа после публикации. Ход за 24 ч до анонса; после: 1 / 3 / 7 / 14 дней;
  лонг и шорт со стопом 20%, комиссия 0,1%; BTC за то же время.

Анонсов со словами: 345; событий с перпом и ценой: 25

## По все

| все   |   24ч до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д |   лонг 7д |   шорт 3д |   шорт 7д |   шорт 14д |   n |   шорт 7д >0 % |
|:------|-----------:|---------:|---------:|---------:|----------:|----------:|----------:|----------:|----------:|-----------:|----:|---------------:|
| все   |       1.05 |     0.23 |     0.62 |     4.83 |       2.9 |     -1.64 |      1.88 |      1.44 |      3.16 |       3.32 |  25 |             60 |

## По тип

| тип         |   24ч до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д |   лонг 7д |   шорт 3д |   шорт 7д |   шорт 14д |   n |   шорт 7д >0 % |
|:------------|-----------:|---------:|---------:|---------:|----------:|----------:|----------:|----------:|----------:|-----------:|----:|---------------:|
| деноминация |       1.23 |    -8.54 |    -9.98 |    -9.98 |     -9.98 |    -10.08 |    -10.08 |      9.88 |      9.88 |       9.88 |   2 |            100 |
| миграция    |      -0.98 |     2.07 |    -2.13 |    -3.48 |     -2.49 |     -5.42 |     -7.32 |      2.6  |      5.05 |       5.68 |  17 |             65 |
| ребрендинг  |       6.76 |    -2.04 |    11.96 |    33.31 |     22.48 |     11.86 |     31.92 |     -4.65 |     -4.43 |      -5.56 |   6 |             33 |

## По год

|   год |   24ч до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д |   лонг 7д |   шорт 3д |   шорт 7д |   шорт 14д |   n |   шорт 7д >0 % |
|------:|-----------:|---------:|---------:|---------:|----------:|----------:|----------:|----------:|----------:|-----------:|----:|---------------:|
|  2020 |      11.65 |    -5.03 |   -14.95 |   -10.36 |    -10.36 |    -15.05 |    -20.1  |     14.85 |     10.26 |      10.26 |   1 |            100 |
|  2021 |      -3.35 |     5.81 |     3.66 |     5.18 |      9.75 |     -6.03 |     -4.08 |     -2.15 |     -0.56 |       1.71 |   6 |             50 |
|  2022 |       0.26 |    -0.15 |    -1.39 |     0.17 |      7.4  |     -1.49 |     -3.98 |      1.29 |     -0.27 |     -10.83 |   4 |             50 |
|  2023 |       2.39 |    -0.33 |     5.63 |    22.09 |      8.78 |      6.02 |     22.87 |      1.52 |      3.09 |       6.16 |   7 |             57 |
|  2024 |       2.43 |    -3.01 |    -3.61 |    -7.91 |     -9.51 |     -3.71 |     -7.52 |      2.62 |      7.36 |       8.96 |   7 |             71 |

## Все события

| symbol    | тип         | title                                                                                                       |   24ч до % |   ход 1д |   ход 7д |   ход 14д |
|:----------|:------------|:------------------------------------------------------------------------------------------------------------|-----------:|---------:|---------:|----------:|
| LENDUSDT  | миграция    | Aave (LEND) Token Swap to AAVE Will Be Supported on Binance With Various Service Updates & Settlements      |       11.6 |     -5   |    -10.4 |     -10.4 |
| BTCSTUSDT | деноминация | Binance Will Support the BTC Standard Hashrate Token (BTCST) 1:10 Redenomination Plan                       |        0.8 |     -4.9 |     -4.9 |      -4.9 |
| TRBUSDT   | миграция    | Binance Has Completed the Tellor Tributes (TRB) Contract Swap                                               |        5.5 |      5.6 |     27.7 |      72   |
| IOTAUSDT  | миграция    | Binance Will Support the IOTA (IOTA) Token Migration to the Chrysalis Network                               |       14.4 |      8.7 |      8.5 |      10.1 |
| KNCUSDT   | миграция    | Binance Will Support the Kyber Network (KNC) Contract Swap                                                  |       10.5 |    -14   |    -25.7 |     -50.9 |
| AXSUSDT   | миграция    | Binance Will Support the Axie Infinity (AXS) & Smooth Love Potion (SLP) Contract Swap                       |      -53   |     51.6 |     40.7 |      47.2 |
| BZRXUSDT  | деноминация | Binance Will Support the bZx Protocol Token (BZRX) Token Swap & Redenomination Plan to OokiDAO Token (OOKI) |        1.7 |    -12.1 |    -15   |     -15   |
| BTTUSDT   | ребрендинг  | Binance Will Support the BitTorrent (BTT) Token Migration, Redenomination and Renaming Plan                 |        4.5 |     -5.9 |      1.7 |       1.7 |
| RSRUSDT   | миграция    | Binance Will Support the Reserve Rights (RSR) Contract Swap                                                 |       -2.7 |     -5   |     -4.4 |      15.2 |
| RUNEUSDT  | миграция    | Binance Has Completed the Mainnet Swap of BEP2 THORChain (RUNE)                                             |       -1.4 |      9.5 |     -3.8 |       6.7 |
| STMXUSDT  | миграция    | Binance Will Support the StormX (STMX) Contract Swap                                                        |        0.6 |      0.8 |      7.2 |       6   |
| TRXUSDT   | миграция    | Binance Will Support the TRON (TRX) Contract Swap                                                           |       -4.1 |      4.1 |      2.6 |      -0.8 |
| STGUSDT   | миграция    | Binance Will Support the Stargate Finance (STG) Contract Swap                                               |        4.2 |    -13.8 |    -33.9 |     -29.5 |
| SXPUSDT   | ребрендинг  | Binance Will Support the Swipe (SXP) Mainnet Swap & Rebranding Plan to Solar (SXP)                          |        5.4 |     10.3 |    197   |     125.3 |
| GALAUSDT  | миграция    | Binance Will Support the Gala (GALA) Contract Swap                                                          |        4.3 |      2.7 |     18.5 |       0   |
| CHZUSDT   | миграция    | Binance Will Support the Chiliz (CHZ) 2.0 Mainnet Integration and Swap                                      |        4.3 |     -1   |     -5.3 |     -12.2 |
| TOMOUSDT  | ребрендинг  | Binance Will Support the TomoChain (TOMO) Rebranding to Viction (VIC)                                       |        3.7 |     -5.7 |    -12.3 |      -5.5 |
| ENJUSDT   | миграция    | Binance Has Completed the Enjin Coin (ENJ) Mainnet Swap                                                     |       -1   |      1.1 |    -12   |     -15.8 |
| NFPUSDT   | миграция    | Binance Will Support the NFPrompt (NFP) Contract Swap                                                       |        5.9 |     -6.5 |    -23.4 |     -26.1 |
| LSKUSDT   | миграция    | Binance Will Support the Lisk (LSK) Contract Swap                                                           |       -3.7 |      1   |    -13   |     -16.5 |
| MTLUSDT   | миграция    | Binance Has Completed the Metal DAO (MTL) Mainnet Swap                                                      |       -3.3 |      1.3 |    -15.8 |     -20.9 |
| RNDRUSDT  | ребрендинг  | Binance Will Support the Render (RNDR) Token Swap and Rebranding to Render (RENDER)                         |        6.7 |     -7.3 |     -3.5 |      -3.5 |
| GALUSDT   | ребрендинг  | Binance Has Completed the Galxe (GAL) Token Swap, Redenomination, and Rebranding to Gravity (G)             |        0   |      0   |      0   |       0   |
| FRONTUSDT | ребрендинг  | Binance Will Support the Frontier (FRONT) Token Swap and Rebranding to Self Chain (SLF)                     |       20.3 |     -3.5 |     16.8 |      16.8 |
| MATICUSDT | миграция    | Binance Will Support the Polygon (MATIC) Token Swap to Polygon (POL)                                        |       -8.8 |     -6   |    -16.5 |     -16.5 |