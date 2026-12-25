"""Compare Double-Dip RSI entry rules and the short filter, offline (no Firestore, no API).

Run: venv/bin/python scratch/double_dip_rsi_rule_comparison.py
Results: scratch/double_dip_rsi_rule_comparison.csv (one row per coin, timeframe, rule and period)
"""

import itertools
import logging
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import structlog
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))
logging.disable(logging.CRITICAL)

SETTINGS = yaml.safe_load((ROOT / "config/settings.yaml").read_text())
FAKE = SimpleNamespace(
    settings=SETTINGS,
    risk_management=SimpleNamespace(**SETTINGS["risk_management"]),
    backtesting=SimpleNamespace(**SETTINGS["backtesting"]),
)
import core.config  # noqa: E402

core.config.get_config = lambda *a, **k: FAKE  # before any module copies the real one

import backtest.engine as engine_mod  # noqa: E402
import strategies.base_strategy as base_mod  # noqa: E402
import strategies.double_dip_rsi as dd_mod  # noqa: E402
from backtest.candle_transform import apply_heikin_ashi  # noqa: E402
from backtest.data_loader import DataLoader  # noqa: E402
from backtest.market_costs import MarketCosts  # noqa: E402
from core.trading import get_contract_value, get_product_metadata  # noqa: E402

for mod in (engine_mod, base_mod, dd_mod):
    assert mod.get_config() is FAKE
base_mod.load_strategy_state = lambda *a, **k: None  # never read live state files
base_mod.save_strategy_state = base_mod.clear_strategy_state = lambda *a, **k: None
# The strategy already fills at market prices; the mapping would undo the same-candle re-entries
engine_mod.map_ha_trades_to_raw_ohlc = lambda trades, raw: trades

DATA = ROOT.parent / "backtest-data/crypto-futures"
WARMUP = 200
FUNDING_8H = 0.0001  # assumed where no history is saved: longs pay 0.01% per 8 hours


class ImmediateReentry(dd_mod.DoubleDipRSIStrategy):
    """Old behaviour: re-open in the same candle while the last closed RSI is still beyond the level.

    shortcut: one re-entry per candle, live could do several; 1-minute candles would show them all.
    """

    def _exit_inside_bar(self, bar, closed):
        super()._exit_inside_bar(bar, closed)
        if self.current_position != 0:
            return
        price = self.trades[-1]["exit_price"]
        rsi, long = closed["rsi"], closed["rsi"] > self.long_entry_level
        if not long and not rsi < self.short_entry_level:
            return
        if not long and self.require_prev_long_min_duration and 0 < self.last_long_duration < 2 * 86_400_000:
            return
        self.last_atr, self.trailing_stop_level = closed["atr"], None
        self.reset_milestones()
        self.update_position_state("ENTRY_LONG" if long else "ENTRY_SHORT", bar["time"] * 1000.0, rsi, price, "re-entry")
        # The rest of the candle: from the exit price to its close, extreme on the losing side kept
        lo, hi = sorted((price, bar["raw_close"]))
        lo, hi = (bar["raw_low"], hi) if long else (lo, bar["raw_high"])
        rest = dict(bar, open=price, high=hi, low=lo, raw_open=price * (1 + 1e-9), raw_high=hi, raw_low=lo)
        super()._exit_inside_bar(rest, closed)


RULES = {
    "above 70, re-enter at once": (ImmediateReentry, False),
    "above 70, wait for candle": (dd_mod.DoubleDipRSIStrategy, False),
    "crosses 70": (dd_mod.DoubleDipRSIStrategy, True),
}


def load(symbol, tf):
    path = DATA / f"delta_crypto_data_{tf.upper()}" / f"{symbol}_{tf}.csv"
    return DataLoader(str(path.parent)).load_data(path) if path.exists() else None


def run(symbol, tf, raw, ha, costs, rule, short_filter, start, end):
    cls, cross = RULES[rule]
    s = cls(symbol=symbol)
    s.entry_on_cross, s.require_prev_long_min_duration = cross, short_filter
    return summarise(*trade(s, symbol, tf, raw, ha, costs, start, end))


def trade(s, symbol, tf, raw, candles, costs, start, end, free=False):
    """Run strategy `s` on `candles` and return (trades, starting capital). `free` drops all costs."""
    s.timeframe, s.leverage = tf, 5
    lo = max(0, int(np.searchsorted(raw["time"], start)) - WARMUP)
    hi = int(np.searchsorted(raw["time"], end))
    simulate = s.run_backtest

    def from_start(df):
        simulate(df)  # warm-up trades are not part of the period
        s.trades = [t for t in s.trades if pd.to_datetime(t["entry_time"], format="%d-%m-%y %H:%M").to_pydatetime().timestamp() >= start]

    s.run_backtest = from_start
    eng = engine_mod.BacktestEngine(s, symbol, tf, "research", leverage=5)
    eng.market_costs = costs
    if free:
        eng.commission = eng.slippage_base = eng.slippage_impact_rate = 0.0
        eng.funding_enabled = False
    eng._build_candle_equity_curve = lambda df: []  # slow; drawdown is taken from closed trades
    eng.run(candles.iloc[lo:hi].reset_index(drop=True), raw_df=raw.iloc[lo:hi].reset_index(drop=True))
    return pd.DataFrame(eng.processed_trades), eng.initial_capital


def summarise(t, capital):
    if t.empty:
        return dict(ret=0.0, dd=0.0, trades=0, win=0.0, loss=0.0, longs=0.0, shorts=0.0, fixed_sl=0, fees=0.0)
    pnl = t["Profit/Loss"]
    eq = np.r_[capital, capital + pnl.cumsum()]
    peak = np.maximum.accumulate(eq)
    side = pnl.groupby(t["Position Type"]).sum()
    return dict(
        ret=pnl.sum() / capital * 100,
        dd=((peak - eq) / peak).max() * 100,
        trades=int((~t["Exit Type"].str.contains("PARTIAL|MILESTONE")).sum()),
        win=pnl[pnl > 0].sum(),
        loss=-pnl[pnl < 0].sum(),
        longs=side.get("LONG", 0.0) / 10,
        shorts=side.get("SHORT", 0.0) / 10,
        fixed_sl=int((t["Exit Type"] == "FIXED SL").sum()),
        fees=t["Fee"].sum(),
    )


def periods():
    """(first candle, start, middle, end) as Unix seconds; coins are picked on first..start."""
    t = load("BTCUSD", "1h")["time"]
    first, last = int(t.iloc[0]), int(t.iloc[-1])
    start = first + 90 * 86_400
    return first, start, (start + last) // 2, last


def pick_basket(start):
    """Coins with a median daily volume of $1,00,000 or more in the 90 days before the test."""
    basket = []
    for path in sorted((DATA / "delta_crypto_data_1H").glob("*_1h.csv")):
        symbol = path.stem[:-3]
        if not get_product_metadata(symbol):
            continue  # unknown contract size
        df = load(symbol, "1h")
        pre = df[df["time"] < start]
        if len(pre) < 85 * 24:
            continue
        usd = (pre["volume"] * pre["close"] * get_contract_value(symbol)).groupby(pre["time"] // 86_400).sum()
        if usd.median() >= 100_000:
            basket.append(symbol)
    return basket


def costs_for(symbol, raw, first, last):
    """Volume limits plus funding: saved history, or the assumed constant rate."""
    costs = MarketCosts.build(symbol, raw, str(DATA), get_contract_value(symbol))
    if not costs.has_funding:
        hours = np.arange(first, last + 7200, 3600, dtype=float)
        costs = MarketCosts(hours, np.full(len(hours), FUNDING_8H / 8), costs.dollar_volume)
    return costs


def run_coin(job):
    symbol, tf, in_basket = job
    first, start, mid, last = periods()
    raw = load(symbol, tf)
    if raw is None:
        return []
    ha, costs = apply_heikin_ashi(raw), costs_for(symbol, raw, first, last)
    return [
        dict(symbol=symbol, tf=tf, rule=rule, short_filter=short_filter, period=period, basket=in_basket,
             **run(symbol, tf, raw, ha, costs, rule, short_filter, a, b))
        for rule, short_filter, (period, a, b) in itertools.product(
            RULES, (False, True), (("full", start, last), ("H1", start, mid), ("H2", mid, last)))
    ]


def main():
    first, start, mid, last = periods()
    basket = pick_basket(start)
    fmt = lambda ts: pd.Timestamp(ts, unit="s").strftime("%d %b %Y")
    print(f"{fmt(start)} - {fmt(mid)} - {fmt(last)} | {len(basket)} liquid coins: {', '.join(basket)}")

    jobs = [(s, tf, s in basket) for s in sorted(set(basket) | {"BTCUSD", "ETHUSD"}) for tf in ("1h", "2h")]
    with ProcessPoolExecutor(6) as pool:
        rows = [row for part in pool.map(run_coin, jobs) for row in part]
    out = pd.DataFrame(rows)
    out.to_csv(Path(__file__).with_suffix(".csv"), index=False)

    pd.set_option("display.width", 220, "display.max_columns", 30)
    out["pf"] = out["win"] / out["loss"].replace(0, np.nan)
    for symbol in ("BTCUSD", "ETHUSD"):
        print(f"\n== {symbol}")
        d = out[out["symbol"] == symbol]
        halves = d.pivot_table(index=["tf", "rule", "short_filter"], columns="period", values="ret")[["H1", "H2"]]
        print(d[d["period"] == "full"].set_index(["tf", "rule", "short_filter"])[
            ["ret", "dd", "trades", "pf", "longs", "shorts", "fixed_sl", "fees"]].join(halves).round(2).to_string())
    print("\n== basket: average coin return, share of coins in profit, pooled profit factor")
    g = out[out["basket"]].groupby(["tf", "rule", "short_filter", "period"])
    agg = pd.DataFrame(dict(avg=g["ret"].mean(), median=g["ret"].median(), in_profit=g["ret"].apply(lambda r: (r > 0).mean() * 100),
                            pf=g["win"].sum() / g["loss"].sum(), trades=g["trades"].sum(), longs=g["longs"].mean(), shorts=g["shorts"].mean()))
    print(agg.round(2).to_string())


if __name__ == "__main__":
    main()
