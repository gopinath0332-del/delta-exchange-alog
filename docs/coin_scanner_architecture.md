# New Coin Scanner Architecture

The scanner runs inside the master service (strategy ID `20`) once a day at 10:00 local time, and at startup if it has not
run that day. It **only sends alerts** (Discord, email): it never places orders, changes settings or adds coins.
Code: `core/coin_scanner.py`, messages: `core/runner.py`, limits: `config/coin_scanner.yaml`.

```mermaid
flowchart TD
    A[run_master_terminal] -->|background thread| B[Daily scan]
    B --> T[All tickers in one request\nprice, open interest, contract size, tags]
    T --> C[Listings 7 to 30 days old]
    C --> F{All entry filters?}
    F -->|yes, not alerted or traded yet| H[Alert: new listing to look at]
    T --> J[Listings found earlier] --> L{Any removal rule?}
    L -->|yes| M[Alert: no longer watched]
    T --> V[Coins the bot trades\nmulti_coin in settings.yaml] --> W{Typical volume below the limit?}
    W -->|newly thin| X[Alert: live coin getting thin]
    B --> S[Every 7 days: weekly summary]
```

## Measures

All from closed 2h candles of up to 90 days; days are counted back from the scan. Volume is in dollars.

| Measure | Meaning |
| :--- | :--- |
| Average volume | Mean a day over the last 15 days, or since listing |
| Typical volume | Median day of the same 15 days, so one busy day does not hide a thin coin |
| RVOL | Last 24 hours / average of the last 7 days |
| Daily range | (high - low) / close of each day, average of 7 days |
| Trend | Heikin Ashi close above or below EMA 20. Shown, not a filter: the bot also trades shorts |
| Smallest order | 2 contracts, compared with the bot's margin cap at 5x |

## Alerts

- **New listing:** once per coin, top 3 a day, not for coins already traded. Filters: average volume $5,00,000, RVOL 2, ADX 25,
  daily range 8%, open interest rising. In backtests these filters did not pick winners
  ([results](../scratch/scanner_filters_results.md)), so it is a reason to look, not a trade signal.
- **Live coin getting thin:** once, when the typical volume falls below $2,00,000 a day; again only after it recovered.
- **No longer watched:** a listing found earlier fell below a removal limit.
- **Weekly summary:** scans done, listings watched, thin live coins, and what could not be checked. Sent after the first scan
  and then every 7 days. If it stops coming, the scanner is not running.

State is kept in `data/scanner_state.json`, open-interest history in `data/oi_snapshots.json`.

## Non-Interference with Live Trading

1. **Exceptions** stay inside the scanner's own thread.
2. **Rate limit:** it shares the `DeltaRestClient` limiter, makes one candle request per coin and waits 5 seconds between coins.
3. **No lock:** it does not take the global `cycle_lock`.
