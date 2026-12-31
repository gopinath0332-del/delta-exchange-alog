# Monthly SIP of ₹5,000 into the trading account (31 December 2026)

Rules, data and measures were fixed before the run; see `sip_test.py`. Example start wallet $1,000 = ₹85,000.
₹85 = $1 is assumed (Delta India uses a fixed rate; the figure was not confirmed by a source).
₹5,000 is added on the 1st of each month. Deposits are never counted as profit.

## Live strategies, 25 December 2025 to 25 December 2026 (coins picked with hindsight)

| | Without SIP | With SIP |
|---|---|---|
| Money put in | ₹85,000 | ₹1,45,000 |
| Final wallet | ₹5,67,030 | ₹7,49,183 |
| Profit after costs | +₹4,82,030 | +₹6,04,183 |
| Profit, % of money put in | +567% | +417% |
| Yearly return on the money while invested (XIRR) | +564% | +558% |
| Worst fall, % (deposits ignored) | 20.2% | 20.0% |
| Worst fall, rupees | ₹37,961 | ₹45,814 |
| Trades, win rate | 1,277, 35.0% | 1,277, 35.0% |
| Average trade | +₹377 | +₹473 |
| Longs (522) / shorts (755) | +₹1,56,642 / +₹3,25,388 | +₹1,94,317 / +₹4,09,866 |
| Without the best 2 trades | +₹4,14,682 | +₹5,21,304 |
| Entries cut by the 5% of volume limit | 538 | 586 |

Extra profit from ₹60,000 of deposits: +₹1,22,153.
First half alone: +₹35,052 on ₹30,000. Second half alone: +₹16,724 on ₹25,000 (each half restarts at ₹85,000).
t of the average trade 3.65, under the bar of about 3.8 for the roughly 500 variants tried.

| Start wallet | Profit without | Profit with | Extra |
|---|---|---|---|
| ₹42,500 | +₹2,79,628 | +₹4,18,850 | +₹1,39,222 |
| ₹85,000 | +₹4,82,030 | +₹6,04,183 | +₹1,22,153 |
| ₹2,12,500 | +₹9,22,552 | +₹9,84,760 | +₹62,208 |
| ₹4,25,000 | +₹13,16,578 | +₹13,66,249 | +₹49,671 |

## Random ten-coin portfolios, 100 a year (Donchian only, coins not picked with hindsight)

| | 2025 | 2026 |
|---|---|---|
| Average profit without SIP | -₹62,873 | -₹56,489 |
| Average profit with SIP | -₹84,168 | -₹71,885 |
| Deposits | ₹55,000 | ₹55,000 |
| Average extra result of the deposits | -₹21,295 | -₹15,396 |
| Portfolios where the deposits gained | 6% | 5% |

## Limits

One year of live data; worst falls are on closed trades; no tax; no liquidation in the engine.
The SIP changes no trade, only its size: it adds to whatever the strategy earns or loses.
The live bot has no volume limit, so it would place bigger orders than tested in thin coins.
