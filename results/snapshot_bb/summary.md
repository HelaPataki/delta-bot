# Голосования за выкуп / сжигание (Snapshot)

Голосования Snapshot за выкуп / сжигание токенов / включение комиссий (fee switch) и цена токена (идея 21.12.2026).
ДАННЫЕ: hub.snapshot.org/graphql — закрытые предложения 2021–2026 с этими словами в заголовке; токен — symbol
  пространства (space) Snapshot; берём только те, у кого есть USDT-перп Binance. «Прошло» — первый вариант
  (обычно «For/Yes») набрал больше всех голосов.
ВХОД: открытие первого часа после окончания голосования (результат уже известен) — лонг; держим 1 / 3 / 7 / 14 дней,
  стоп 15%; комиссия 0,1%. Отдельно — ход за 7 дней ДО конца голосования (успели ли «отыграть» заранее) и BTC.

Предложений со словами: 1556; с перпом Binance: 152; с ценой: 99

## По все

| все   |   7д до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д с15 |   лонг 7д с15 |   лонг 14д с15 |   n |   лонг 7д в плюсе % |
|:------|----------:|---------:|---------:|---------:|----------:|--------------:|--------------:|---------------:|----:|--------------------:|
| все   |      1.71 |    -1.06 |    -1.43 |     -0.6 |     -0.15 |         -2.42 |         -3.62 |          -3.35 |  99 |                  29 |

## По прошло

| прошло   |   7д до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д с15 |   лонг 7д с15 |   лонг 14д с15 |   n |   лонг 7д в плюсе % |
|:---------|----------:|---------:|---------:|---------:|----------:|--------------:|--------------:|---------------:|----:|--------------------:|
| False    |      4.77 |     0.2  |    -3.67 |    -2.89 |      2.45 |         -3.97 |         -5.68 |           0.06 |  20 |                  30 |
| True     |      0.94 |    -1.38 |    -0.87 |    -0.02 |     -0.81 |         -2.03 |         -3.1  |          -4.21 |  79 |                  29 |

## По тип × прошло

|                           |   7д до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д с15 |   лонг 7д с15 |   лонг 14д с15 |   n |   лонг 7д в плюсе % |
|:--------------------------|----------:|---------:|---------:|---------:|----------:|--------------:|--------------:|---------------:|----:|--------------------:|
| ('выкуп/комиссии', False) |      0.6  |     0.45 |    -1.83 |     0.68 |     14.4  |         -3.34 |         -2.19 |          13.63 |   6 |                  50 |
| ('выкуп/комиссии', True)  |     -0.13 |     0.09 |    -0.83 |     1.15 |      2.88 |         -1.24 |         -0.2  |          -2.73 |  28 |                  36 |
| ('сжигание', False)       |      6.56 |     0.08 |    -4.46 |    -4.42 |     -2.67 |         -4.24 |         -7.18 |          -5.75 |  14 |                  21 |
| ('сжигание', True)        |      1.53 |    -2.18 |    -0.89 |    -0.66 |     -2.83 |         -2.47 |         -4.69 |          -5.02 |  51 |                  25 |

## По год × прошло

|               |   7д до % |   ход 1д |   ход 3д |   ход 7д |   ход 14д |   лонг 3д с15 |   лонг 7д с15 |   лонг 14д с15 |   n |   лонг 7д в плюсе % |
|:--------------|----------:|---------:|---------:|---------:|----------:|--------------:|--------------:|---------------:|----:|--------------------:|
| (2020, False) |     -4.5  |    -6.91 |   -22.74 |    -3.75 |     32.73 |        -13.83 |          2.88 |          47.17 |   2 |                  50 |
| (2021, False) |     -9.08 |     1.66 |    -0.22 |    -1.12 |      1.56 |         -0.32 |         -5.04 |           3.72 |   4 |                  25 |
| (2021, True)  |     -5.26 |    -6.7  |    -2.22 |    -2.72 |     -2.28 |         -7.48 |         -7.43 |          -5.05 |   7 |                  14 |
| (2022, False) |     29.3  |    -3.06 |    -7.66 |     4    |     -7.34 |        -15.1  |        -15.1  |         -15.1  |   3 |                   0 |
| (2022, True)  |     -5    |    -5.52 |    -5.38 |    -5.61 |    -10.18 |         -7.31 |         -6.07 |          -8.16 |  18 |                  22 |
| (2023, False) |      2.74 |    -1.25 |    -1.5  |     0.4  |      5.17 |         -1.6  |          0.3  |           5.07 |   4 |                  50 |
| (2023, True)  |      0.98 |     0.11 |    -1.61 |    -0.15 |     -1.33 |         -1.56 |         -1.01 |          -1.28 |  11 |                  45 |
| (2024, False) |      7.15 |     3.44 |    -2.77 |   -12.86 |     -3.01 |         -2.87 |        -11.97 |         -15.1  |   5 |                  20 |
| (2024, True)  |     14.68 |     1.15 |     2.67 |     9.38 |      8.08 |          2.09 |         -0.48 |           1.06 |  15 |                  40 |
| (2025, True)  |     -1.45 |    -0.19 |     0.11 |    -0.94 |      4.52 |         -0.57 |         -3.01 |          -6.57 |  16 |                  25 |
| (2026, False) |      3.1  |     4.03 |     7.92 |     2.48 |     -3.16 |          7.82 |          2.38 |          -3.73 |   2 |                  50 |
| (2026, True)  |     -0.56 |     1.84 |     1.63 |    -0.45 |     -3.63 |          1.53 |         -1.43 |          -3.92 |  12 |                  25 |

## Все события

| end        | perp          | title                                                                                      | прошло   |   7д до % |   ход 7д |
|:-----------|:--------------|:-------------------------------------------------------------------------------------------|:---------|----------:|---------:|
| 2020-09-14 | CRVUSDT       | CIP#14 - Buy and burn vs. distribution to veCRV holders                                    | False    |      -9.5 |    -28.4 |
| 2020-11-02 | CRVUSDT       | sCIP#9 - Create a CRV Buyback Machine                                                      | False    |       0.5 |     21   |
| 2021-01-19 | YFIUSDT       | BABY: Buyback and Build Yearn                                                              | True     |      18.1 |    -17.9 |
| 2021-01-29 | SNXUSDT       | SCCP-74 Time lock on burning after minting Adjustment                                      | False    |      20.2 |     25.2 |
| 2021-02-27 | COMPUSDT      | Burning comp tokens.                                                                       | True     |     -15.8 |     20.5 |
| 2021-05-21 | DODOUSDT      | DIP-2: Burning of 50% of Future vDODO Membership Exit Fee Tokens                           | True     |     -47.9 |    -15.3 |
| 2021-07-25 | UNIUSDT       | Turning on the fee switch for V2                                                           | True     |       7.2 |     23.5 |
| 2021-11-18 | SUSHIUSDT     | NounsDAO Prop 393 - Gift Noun 542 to Bob Burnquist                                         | False    |     -18.8 |     -9.9 |
| 2021-11-18 | SUSHIUSDT     | NounsDAO Prop 393 - Gift Noun 542 to Bob Burnquist                                         | False    |     -18.8 |     -9.9 |
| 2021-11-18 | SUSHIUSDT     | NounsDAO Prop 393 - Gift Noun 542 to Bob Burnquist                                         | False    |     -18.8 |     -9.9 |
| 2021-11-25 | SNXUSDT       | SCCP-150: On L2 - Decrease Cap on DAI Wrappr to 0 / Decrease DAI Wrappr Burn Fee to 0 / De | True     |      -2   |    -10.8 |
| 2021-11-25 | SNXUSDT       | SCCP-150: On L2 - Decrease Cap on DAI Wrappr to 0 / Decrease DAI Wrappr Burn Fee to 0 / De | True     |      -2   |    -10.8 |
| 2021-12-31 | CRVUSDT       | Should Curve burn some CRVs?                                                               | True     |       5.7 |     -8.2 |
| 2022-01-05 | BNBUSDT       | Will BNB auto-burn boost the price of BNB?                                                 | True     |      -4.5 |    -10.5 |
| 2022-02-01 | MATICUSDT     | Do you want to see Polygon Games for matic token usage and burning mechanizm?              | True     |      11.5 |     19.3 |
| 2022-02-02 | MATICUSDT     | CIP010 - APY adjustment and buyback                                                        | True     |       1.7 |     17.9 |
| 2022-02-06 | SNXUSDT       | SCCP-164: Extend burn lock to seven days                                                   | True     |       4.9 |    -19   |
| 2022-02-21 | UNIUSDT       | Funding the Fee Switch Activation                                                          | False    |     -13.7 |     11.4 |
| 2022-03-06 | ALPHAUSDT     | We should have an Alpha Token buyback                                                      | True     |      -5.3 |     -8.9 |
| 2022-05-08 | SNXUSDT       | SCCP-193: Lower LUSD Wrapper Burn Fee                                                      | True     |      -7.7 |    -35.8 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -28.3 |     -9.9 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -29.9 |    -12.8 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -29.9 |    -12.8 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -29.9 |    -12.8 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -29.9 |    -12.8 |
| 2022-05-13 | MATICUSDT     | I proposal it cost a small amount of cake that is then burned to create a proposal. I thin | True     |     -29.9 |    -12.8 |
| 2022-06-22 | SNXUSDT       | SCCP-203: Increase ETH Wrappr Burn Fee Rate to 5%                                          | True     |      68   |    -17.3 |
| 2022-06-25 | OPUSDT        | 5-Buying Back ICE in order to burn it2                                                     | False    |      16.5 |    -13.4 |
| 2022-07-21 | UNIUSDT       | Temp Check: "Fee switch" activation for ETH/USDC & USDC/USDT                               | True     |      12.8 |     27.3 |
| 2022-07-28 | SNXUSDT       | SIP-255: Burn fees instead of distributing them                                            | True     |      32   |     -2.6 |
| 2022-07-31 | OPUSDT        | C578-Common Card burn mechanism2                                                           | False    |      85   |     14   |
| 2022-08-09 | UNIUSDT       | [Consensus Check] "Fee switch" Pilot for Three Pairs                                       | True     |       0.3 |     -1.4 |
| 2022-08-25 | SNXUSDT       | SIP-255: Burn fees instead of distributing them  (Revote)                                  | True     |     -12.5 |     -1.8 |
| 2022-09-19 | IOTXUSDT      | Burn-Drop Tokenomics Update                                                                | True     |     -13.4 |      6   |
| 2023-01-17 | ENSUSDT       | APY adjustment and buyback                                                                 | False    |      17.7 |      3.5 |
| 2023-04-04 | CVXUSDT       | [Frax] [FIP - 207] Authorize matching FRAX from the FXS buyback fund with Frax's ARB airdr | True     |       4.9 |      3.9 |
| 2023-06-26 | IDUSDT        | [IDP3] Proposed Purchase and Burn of ID Tokens                                             | True     |      12.7 |    -11.1 |
| 2023-06-28 | MATICUSDT     | Burn Gorman                                                                                | False    |      -1.2 |      7.1 |
| 2023-07-16 | MATICUSDT     | Should teams buy back $ARB tokens?                                                         | True     |      14   |     -5.1 |
| 2023-08-02 | CTKUSDT       | Token burn                                                                                 | False    |      -1.9 |     -3.1 |
| 2023-08-07 | BNBUSDT       | Should Binance burn part of its BNB?                                                       | True     |      -0.8 |      0.1 |
| 2023-08-12 | SNXUSDT       | SIP-332: Mint and Burn with Account Balance                                                | True     |       1   |    -11.8 |
| 2023-09-13 | LDOUSDT       | Proposal to burn 30% of the LDO supply                                                     | True     |      -6.7 |      4.9 |
| 2023-10-07 | SUSHIUSDT     | NounsDAO Prop 393 - Gift Noun 542 to Bob Burnquist                                         | False    |      -3.6 |     -5.9 |
| 2023-10-15 | MATICUSDT     | Proposal to Redirect Multichain Warchest to CAKE Burn                                      | True     |      -8.2 |     10.1 |
| 2023-10-19 | MATICUSDT     | Proposal to Redirect Multichain Warchest to CAKE Burn                                      | True     |       1.5 |     20.9 |
| 2023-11-17 | TWTUSDT       | Proposal to Burn Locked TWTs for Enhanced Capitalization                                   | True     |     -11   |      0.2 |
| 2023-11-22 | USDCUSDT      | Burn Power                                                                                 | True     |       0   |     -0   |
| 2023-12-12 | SNXUSDT       | SIP-345: Buyback and burn SNX on Base                                                      | True     |       3.4 |    -13.8 |
| 2024-02-09 | USDCUSDT      | sypply burn 20%                                                                            | True     |      -0.1 |     -0   |
| 2024-02-10 | MATICUSDT     | Is burning tokens a good or bad idea?                                                      | True     |       6.7 |     11.6 |
| 2024-02-17 | AMBUSDT       | Burn Schedule vote                                                                         | True     |       4.5 |     18.6 |
| 2024-02-28 | USDCUSDT      | burn                                                                                       | True     |      -0.1 |     -0   |
| 2024-03-01 | MATICUSDT     | Should 100% of QuickSwap's Bonds Revenue Go To the Dragon's Lair or Be Burned?             | True     |       3.2 |     14.2 |
| 2024-03-02 | 1000FLOKIUSDT | PROPOSAL: BURN 190,918,585,431.84 FLOKI TOKENS                                             | True     |     239.4 |    118.4 |
| 2024-03-17 | SNXUSDT       | SIP-365: Remove Core Fee Switch                                                            | True     |      -4.8 |     14.5 |
| 2024-04-08 | LDOUSDT       | Activate Lido Protocol Governance with Revenue Share Staking                               | False    |      -1.2 |    -23.9 |
| 2024-04-23 | MATICUSDT     | maticburn                                                                                  | True     |       5.8 |    -10.2 |
| 2024-04-30 | MEMEUSDT      | Are we gonna buy back the alts?                                                            | True     |     -24.5 |      8.5 |
| 2024-05-01 | SNXUSDT       | SCCP-2102: Update burnFeeRate                                                              | True     |     -12.9 |      1.5 |
| 2024-05-15 | 1000FLOKIUSDT | PROPOSAL: BURN 15,246,000,000 $FLOKI TOKENS                                                | True     |      24.6 |      7.2 |
| 2024-06-20 | SNXUSDT       | SIP-385: Arbitrum perps v3 fee model & SNX buy back and burn                               | True     |     -11.5 |      0.1 |
| 2024-06-24 | ETHFIUSDT     | ETHFI DAO Proposal: ETHFI Buyback and Liquidity Pool Seeding                               | True     |     -11.4 |     -5   |
| 2024-07-19 | AMBUSDT       | Vote on the next steps for utilizing profits and a new burning strategy                    | False    |      14.7 |     -3.6 |
| 2024-07-28 | GMXUSDT       | Buyback GMX and Distribute GMX                                                             | False    |     -14.2 |    -15.8 |
| 2024-08-12 | ETHFIUSDT     | ETHFI DAO Proposal: Increase to Buyback and LP Seeding Allocation                          | True     |      17.3 |     -7.2 |
| 2024-08-24 | SNXUSDT       | SIP-385: Arbitrum perps v3 fee model & SNX buy back and burn                               | False    |      27.9 |    -21.6 |
| 2024-12-10 | ONEUSDT       | Establish burning program                                                                  | False    |       8.6 |      0.7 |
| 2024-12-13 | SYNUSDT       | [SIP - 41] – Buyback 3.5 million USD worth of $SYN over 3 months                           | True     |     -16.1 |    -31.4 |
| 2025-01-08 | QUICKUSDT     | Extending the 100% QUICK Burn From the 'Trial of Fire'                                     | True     |      -5.2 |      1.4 |
| 2025-02-08 | CVXUSDT       | [FXN] FIP 09 - bFXN Buyback and Lock Program                                               | True     |       0   |      0   |
| 2025-02-13 | GHSTUSDT      | FAST TRACK SIGPROP TO BUYBACK GHST DUE TO ALL TIME LOW PRICE EVENT                         | True     |      10.7 |     -9.4 |
| 2025-03-17 | AMBUSDT       | Price Protection & OTC Buyback                                                             | True     |       0   |      0   |
| 2025-04-08 | QUICKUSDT     | Additional Extension of the 100% QUICK Burn 'Trial of Fire'                                | True     |      -3.8 |     -4.2 |
| 2025-04-29 | ETHFIUSDT     | #11 Ether.fi DAO Proposal - Withdrawal Revenue Buyback Program                             | True     |       6.7 |    -12.8 |
| 2025-05-03 | AEVOUSDT      | AGP-2: Surplus Revenue Buyback Policy                                                      | True     |     -10.8 |     35.8 |
| 2025-06-14 | XVSUSDT       | Proposal: BNB Afterburn – Allocating 25% of Venus BNB Chain Revenue to BNB Burn.           | True     |      -1.9 |     -5.5 |
| 2025-08-14 | LISTAUSDT     | LIP 021 - LISTA Deflationary Initiative: 20% Token Burn & Tokenomics Optimization          | True     |       8.2 |    -11   |
| 2025-09-01 | SOONUSDT      | [SIP-1, SOON Improvement Proposal] Token Burn and Buyback Program in Response to July 5 Po | True     |       5   |     21.8 |
| 2025-09-18 | WLFIUSDT      | Proposal: Use 100% of WLFI Treasury Liquidity Fees for Buyback & Burn                      | True     |      14.4 |    -11.8 |
| 2025-10-25 | REZUSDT       | RP-6(A): REZ Buyback Program - Targeting 10% of Total Supply Over 6 Months                 | True     |     -10.1 |    -15.7 |
| 2025-10-31 | REZUSDT       | RP-6(B): REZ Burn, HODL or Distribution Proposal                                           | True     |     -18.2 |    -12.6 |
| 2025-10-31 | AAVEUSDT      | [ARFC] AAVE Buybacks program: An update                                                    | True     |      -5.4 |     -7.8 |
| 2025-11-03 | ETHFIUSDT     | Ether.Fi DAO Proposal: Treasury Deployment for ETHFI Buy-Back Program                      | True     |     -12.7 |     16.7 |
| 2025-12-27 | UXLINKUSDT    | Governance Proposal: Unlocking UXLINK’s True Value & Monthly Buyback                       | True     |       0   |      0   |
| 2026-01-21 | SKLUSDT       | SIP-4: SKL Burning & SKALE Expand Economics                                                | True     |     -10.9 |     -1.8 |
| 2026-01-23 | GMXUSDT       | PROPOSAL of BURNING                                                                        | False    |      -8.3 |     -3.1 |
| 2026-02-13 | REZUSDT       | RP-8: REZ Buyback & Burn Program - 3 Month Review and Recommendations                      | True     |      -6.8 |     -0.5 |
| 2026-03-15 | AAVEUSDT      | [ARFC] Buyback Program - Budget Adjustment                                                 | True     |       5.6 |     -5.3 |
| 2026-05-01 | AAVEUSDT      | [ARFC] Pause AAVE Buybacks                                                                 | True     |      -1   |      0   |
| 2026-05-18 | LDOUSDT       | NEST: Automated LDO Buyback and Liquidity Provisioning                                     | True     |     -13.6 |      1.6 |
| 2026-07-03 | QUICKUSDT     | Burn 20M QUICK from QuickSwap’s Community Treasury                                         | True     |       0   |      0   |
| 2026-09-02 | ENAUSDT       | ENA Fee Switch                                                                             | True     |       8.8 |      7.1 |
| 2026-09-03 | ETHFIUSDT     | ether.fi DAO Proposal: Programmatic ETHFI Buybacks & Ecosystem Growth                      | True     |      -1.9 |      7.8 |
| 2026-09-09 | UMAUSDT       | Request to refund 37,875 USDC.e burned by self-disputing 86 poisoned requests              | True     |       7.2 |     -9.9 |
| 2026-09-24 | LDOUSDT       | Proposal for Comprehensive Expense Optimization and NEST/stETH Buyback Parameter Restructu | False    |      14.5 |      8   |
| 2026-09-24 | SYNUSDT       | Proposal: SYN Buybacks, SLP Fee Allocation, and SYN Staking Discounts                      | True     |       5.9 |     -4.4 |
| 2026-10-27 | BALUSDT       | [BIP-934] Burn the 10M BEETS held by the Balancer DAO on Sonic                             | True     |       0   |      0   |
| 2026-11-18 | ORBSUSDT      | OIP-10: Season 1 of Tokenomics - Token Burn                                                | True     |       0   |      0   |