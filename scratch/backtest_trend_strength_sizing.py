#!/usr/bin/env python3
"""
Research only: scale the Donchian entry size by trend strength (idea from SSRN 2949379).

VERDICT: REJECTED on 2026-12-19. The size_mult support this needs in backtest/portfolio_engine.py was
removed again, so the script stops with an error until the patch in the results file is re-applied.

new size = current size x m, m = clip(side * signal, 0.25, 1.0), fixed at entry.
Results, pre-registered choices and verdict: scratch/trend_strength_sizing_results.md

Usage (from the repo root; prints markdown tables):
    venv/bin/python scratch/backtest_trend_strength_sizing.py             # check + 10 live coins
    venv/bin/python scratch/backtest_trend_strength_sizing.py --heldout   # also held-out + verdict
"""

import argparse
import copy
import inspect
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT.parent / "backtest-data"
SNAPSHOT = DATA / "crypto-futures-snapshot-2026-12-11"
FULL = DATA / "crypto-futures"
# One 2h row has a non-positive price, which would create fake fills. Excluded before any result.
BAD_DATA = {"ORDERUSD"}
PAIRS = ((8, 24), (16, 48), (32, 96))
SQRT2 = np.sqrt(2.0)
ARMS = ("Baseline", "A", "cA", "B", "cB")
COMMISSION, SLIPPAGE, LOSS_CAP = 0.0005, 0.0010, 0.05


# ── Signal (pure: numpy/pandas only) ─────────────────────────────────────────
def u_full(z):
    return z * np.exp(-(z**2) / 4) / (SQRT2 * np.exp(-0.5))


def u_no_cut(z):
    return np.where(np.abs(z) > SQRT2, np.sign(z), u_full(z))


def trend_signal(close) -> dict:
    """Signals A and B plus the three z series for every bar, from raw closes up to that bar."""
    close = pd.Series(np.asarray(close, dtype=float))
    zs = []
    for short, long in PAIRS:
        x = close.ewm(alpha=1 / short, adjust=False).mean() - close.ewm(alpha=1 / long, adjust=False).mean()
        y = x / close.rolling(63).std()
        zs.append((y / y.rolling(252).std()).to_numpy())
    z = np.array(zs)
    return {"z": z, "A": u_full(z).mean(axis=0), "B": u_no_cut(z).mean(axis=0)}


def multiplier(side, signal):
    return np.clip(side * signal, 0.25, 1.0)


# ── Loading and trade generation (same flow as run_stress_test.py) ───────────
def bar_key(ts) -> str:
    return datetime.fromtimestamp(float(ts)).strftime("%d-%m-%y %H:%M")


def collect(root: Path, coins: list) -> list:
    """Donchian on HA candles, fills mapped to raw OHLC. No date cutoff."""
    from backtest.candle_transform import apply_heikin_ashi
    from backtest.data_loader import DataLoader
    from backtest.engine import map_ha_trades_to_raw_ohlc
    from run_portfolio_backtest import find_csv
    from strategies.donchian_strategy import DonchianChannelStrategy

    batches = []
    for coin in coins:
        path = find_csv(str(root), coin["symbol"], coin["timeframe"])
        if path is None:
            sys.exit(f"No data for {coin['symbol']} {coin['timeframe']} in {root}")
        df = DataLoader(str(path.parent)).load_data(path)
        strategy = DonchianChannelStrategy()
        strategy._update_bars_per_day(coin["timeframe"])
        strategy.leverage = coin["leverage"]
        strategy.run_backtest(apply_heikin_ashi(df))

        # Sensitivity copy: fixed-stop exits (the only ones left as plain CLOSED) fill at the stop.
        # The normal flow fills them at the raw close because the strategy never stores `reason`.
        stop_trades = copy.deepcopy(strategy.trades)
        for t in stop_trades:
            if t["status"] == "CLOSED":
                t["reason"] = "Fixed SL Hit"
        map_ha_trades_to_raw_ohlc(strategy.trades, df)
        map_ha_trades_to_raw_ohlc(stop_trades, df)

        sig = trend_signal(df["close"])
        ready = np.isfinite(sig["z"]).all(axis=0)
        index = {bar_key(ts): i for i, ts in enumerate(df["time"])}
        for t in strategy.trades + stop_trades:
            i = index[t["entry_time"]]
            side = 1 if t["type"] == "LONG" else -1
            t["ready"] = bool(ready[i])
            if t["ready"]:
                t["sA"], t["sB"] = side * sig["A"][i], side * sig["B"][i]
                t["mA"], t["mB"] = multiplier(side, sig["A"][i]), multiplier(side, sig["B"][i])
                t["stretched"] = bool((side * sig["z"][:, i] > SQRT2).any())
        batches.append({
            "symbol": coin["symbol"],
            "timeframe": coin["timeframe"],
            "leverage": coin["leverage"],
            "enable_partial_tp": strategy.enable_partial_tp,
            "stop_loss_pct": strategy.stop_loss_pct,
            "raw_trades": strategy.trades,
            "stop_trades": stop_trades,
            "start": pd.to_datetime(df["time"].iloc[0], unit="s"),
            "ready_from": pd.to_datetime(df["time"].iloc[int(ready.argmax())], unit="s"),
            "end": pd.to_datetime(df["time"].iloc[-1], unit="s"),
        })
    return batches


# ── Shared wallet ────────────────────────────────────────────────────────────
def run_wallet(batches, arm=None, c=None, slip=1.0, window=None, trades_key="raw_trades") -> dict:
    """arm=None keeps every trade (reproduction check); otherwise only signal-ready trades."""
    from backtest.portfolio_engine import SharedWalletPortfolioEngine, _parse_dt
    from core.config import get_config

    prepared = []
    for b in batches:
        kept = []
        for t in b[trades_key]:
            if arm is not None and not t["ready"]:
                continue
            if window and not window[0] <= _parse_dt(t["entry_time"]) < window[1]:
                continue
            t = copy.copy(t)
            if arm in ("A", "B"):
                t["size_mult"] = t["m" + arm]
            elif arm in ("cA", "cB"):
                t["size_mult"] = c[arm[1]]
            kept.append(t)
        prepared.append({**b, "raw_trades": kept})

    bt = get_config().backtesting
    original = bt.slippage_base, bt.slippage_impact_rate
    try:
        bt.slippage_base, bt.slippage_impact_rate = original[0] * slip, original[1] * slip
        res = SharedWalletPortfolioEngine(initial_wallet=1000.0).run(prepared)
    finally:
        bt.slippage_base, bt.slippage_impact_rate = original
    res["ret_dd"] = res["return_pct"] / res["max_dd_pct"] if res["max_dd_pct"] else float("inf")
    return res


# ── Per-trade test ───────────────────────────────────────────────────────────
def trade_return(side, entry, exits) -> float:
    """Net price return of a whole trade. exits = [(exit price, share of the original size)]."""
    eff_in = entry * (1 + side * SLIPPAGE)
    total = 0.0
    for price, share in exits:
        gross = max(side * (price * (1 - side * SLIPPAGE) - eff_in) / eff_in, -LOSS_CAP)
        total += share * (gross - COMMISSION * (2 + side * gross))  # fee on entry + exit notional
    return total


def trade_table(batches, trades_key="raw_trades") -> tuple:
    """One row per finished, signal-ready trade. Returns (table, trades still open at data end)."""
    from backtest.portfolio_engine import _parse_dt

    rows, unfinished = [], 0
    for b in batches:
        groups = {}
        for t in b[trades_key]:
            if t["ready"]:
                groups.setdefault(t["entry_time"], []).append(t)
        for legs in groups.values():
            final = legs[-1]
            if final["status"] == "PARTIAL":
                unfinished += 1
                continue
            left, exits = 1.0, []
            for leg in legs:
                share = left * leg.get("exit_pct", 1.0) if leg["status"] == "PARTIAL" else left
                exits.append((float(leg["exit_price"]), share))
                left -= share
            entry, atr = float(final["entry_price"]), float(final["entry_atr"])
            rows.append({
                "symbol": b["symbol"],
                "entry": _parse_dt(final["entry_time"]),
                "exit": _parse_dt(final["exit_time"]),
                "r": trade_return(1 if final["type"] == "LONG" else -1, entry, exits),
                "w": min(0.35, 0.0075 / (atr / entry)) if atr > 0 else 0.35,
                **{k: final[k] for k in ("mA", "mB", "sA", "sB", "stretched")},
            })
    return pd.DataFrame(rows), unfinished


def constants(tt) -> dict:
    return {v: float((tt.w * tt["m" + v]).sum() / tt.w.sum()) for v in "AB"}


def weekly_d(tt, variant, c, start, end) -> pd.Series:
    """Weekly (Mon-Sun, by final exit) sum of w * (m - c) * r, zero weeks included."""
    value = tt.w * (tt["m" + variant] - c) * tt.r
    weeks = pd.period_range(start, end, freq="W-SUN")
    return value.groupby(tt.exit.dt.to_period("W-SUN")).sum().reindex(weeks, fill_value=0.0)


def t_stat(d) -> float:
    return d.mean() / d.std() * np.sqrt(len(d))


def yearly_sharpe(tt, m, start, end) -> tuple:
    days = pd.period_range(start, end, freq="D")
    daily = (tt.w * m * tt.r).groupby(tt.exit.dt.to_period("D")).sum().reindex(days, fill_value=0.0)
    sharpe = daily.mean() / daily.std() * np.sqrt(365)
    return sharpe, sharpe * np.sqrt(len(days) / 365)


# ── Output ───────────────────────────────────────────────────────────────────
def inr(value, decimals=0) -> str:
    """Indian digit grouping (house rule for every amount shown)."""
    whole, _, frac = f"{abs(value):.{decimals}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if value < 0 else "") + ",".join(groups + [tail]) + (f".{frac}" if frac else "")


def table(headers, rows) -> None:
    print("\n| " + " | ".join(headers) + " |\n|" + " :--- |" + " ---: |" * (len(headers) - 1))
    for row in rows:
        print("| " + " | ".join(str(x) for x in row) + " |")


def wallet_table(title, batches, c, **kw) -> dict:
    res = {arm: run_wallet(batches, arm, c, **kw) for arm in ARMS}
    print(f"\n**{title}**")
    table(
        ["Arm", "Final wallet", "Return", "Max DD", "Return / max DD", "Profit factor", "Entries", "Skipped"],
        [[a, "$" + inr(r["final_wallet"], 2), inr(r["return_pct"], 2) + "%", f"{r['max_dd_pct']:.2f}%",
          f"{r['ret_dd']:.2f}", f"{r['profit_factor']:.3f}", r["total_entries"], r["skipped_entries"]]
         for a, r in res.items()],
    )
    return res


def per_trade_report(name, batches, trades_key="raw_trades") -> dict:
    tt, unfinished = trade_table(batches, trades_key)
    c = constants(tt)
    start, end = min(b["ready_from"] for b in batches), max(b["end"] for b in batches)
    mid = start + (end - start) / 2
    dropped = sum(len({t["entry_time"] for t in b[trades_key] if not t["ready"]}) for b in batches)

    print(f"\n### {name}\n")
    print(f"- Signal-ready period: {start:%Y-%m-%d} to {end:%Y-%m-%d}, {len(batches)} coins, midpoint {mid:%Y-%m-%d}")
    print(f"- Trades used: {inr(len(tt))}; dropped before the signal was ready: {inr(dropped)}; "
          f"still open at the end after a partial exit (left out): {unfinished}")
    print(f"- Constant multipliers: cA = {c['A']:.4f}, cB = {c['B']:.4f}")

    out, rows = {"c": c, "mid": mid, "start": start, "end": end, "tt": tt}, []
    for v in "AB":
        d = weekly_d(tt, v, c[v], start, end)
        first = d.index.start_time < mid
        assert abs((tt.w * (tt["m" + v] - c[v])).sum()) < 1e-9
        out[v] = {"t": t_stat(d), "mean": d.mean(), "h1": d[first].mean(), "h2": d[~first].mean()}
        rows.append([f"{v} vs c{v}", len(d), f"{d.mean() * 1e4:.3f}", f"{out[v]['h1'] * 1e4:.3f}",
                     f"{out[v]['h2'] * 1e4:.3f}", f"{out[v]['t']:.2f}"])
    table(["Comparison", "Weeks", "Mean weekly d (bps of equity)", "First half", "Second half", "t"], rows)

    arm_m = {"Baseline": 1.0, "A": tt.mA, "cA": c["A"], "B": tt.mB, "cB": c["B"]}
    sharpe = {a: yearly_sharpe(tt, m, start, end) for a, m in arm_m.items()}
    assert np.isclose(sharpe["cA"][0], sharpe["Baseline"][0]) and np.isclose(sharpe["cB"][0], sharpe["Baseline"][0])
    table(["Arm", "Yearly Sharpe", "t"], [[a, f"{s:.2f}", f"{t:.2f}"] for a, (s, t) in sharpe.items()])

    rows = []
    for v in "AB":
        s = tt["s" + v]
        for label, mask in ((f"side x signal {v} <= 0", s <= 0), (f"side x signal {v} 0 to 0.5", (s > 0) & (s <= 0.5)),
                            (f"side x signal {v} > 0.5", s > 0.5)):
            rows.append((label, tt.r[mask]))
    rows += [("any side x z > 1.414 (stretched)", tt.r[tt.stretched]), ("not stretched", tt.r[~tt.stretched]), ("all", tt.r)]
    table(["Group", "Trades", "Average r", "Std error"],
          [[n, inr(len(r)), f"{r.mean() * 100:.3f}%", f"{r.sem() * 100:.3f}%"] for n, r in rows])
    return out


def coin_table(batches) -> None:
    table(["Coin", "Timeframe", "Data from", "Signal ready", "Data to", "Trades used"],
          [[b["symbol"], b["timeframe"], f"{b['start']:%Y-%m-%d}", f"{b['ready_from']:%Y-%m-%d}", f"{b['end']:%Y-%m-%d}",
            len({t["entry_time"] for t in b["raw_trades"] if t["ready"]})] for b in batches])


def heldout_coins(live: list) -> list:
    skip = {c["symbol"] for c in live} | BAD_DATA
    coins = []
    for path in sorted((FULL / "delta_crypto_data_2H").glob("*_2h.csv")):
        symbol = path.stem.rsplit("_", 1)[0]
        if symbol not in skip and len(pd.read_csv(path, usecols=["time"])) >= 2500:
            coins.append({"symbol": symbol, "timeframe": "2h", "leverage": 5})
    return coins


def self_check() -> None:
    assert np.isclose(u_full(SQRT2), 1) and np.isclose(u_no_cut(SQRT2), 1) and u_no_cut(-5.0) == -1
    assert inr(2398494) == "23,98,494" and inr(-123456.5, 2) == "-1,23,456.50" and inr(999) == "999"
    # long +10% on half, then a stop-out on the rest; short is the mirror
    assert np.isclose(trade_return(1, 100, [(50, 1.0)]), -0.05 - 0.0005 * 1.95)
    assert np.isclose(trade_return(-1, 100, [(200, 1.0)]), -0.05 - 0.0005 * 2.05)
    assert np.isclose(trade_return(1, 100, [(110, 0.5), (50, 0.5)]),
                      0.5 * (109.89 / 100.1 - 1 - 0.0005 * (1 + 109.89 / 100.1)) + 0.5 * (-0.05 - 0.0005 * 1.95))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--heldout", action="store_true", help="also run the held-out coins and print the verdict")
    args = parser.parse_args()

    os.environ["TZ"] = "UTC"
    if hasattr(time, "tzset"):
        time.tzset()
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)  # product_metadata.json is read relative to the repo root

    from backtest.portfolio_engine import SharedWalletPortfolioEngine
    from core.config import get_config
    from core.logger import setup_logging
    from run_portfolio_backtest import load_portfolio_from_settings

    if "size_mult" not in inspect.getsource(SharedWalletPortfolioEngine.run):
        sys.exit("backtest/portfolio_engine.py has no size_mult support, so every arm would equal the baseline. "
                 "Re-apply the patch in scratch/trend_strength_sizing_results.md first.")
    setup_logging(log_level="WARNING")
    self_check()
    live = load_portfolio_from_settings(get_config(), "donchian_channel")

    check = run_wallet(collect(SNAPSHOT, live))
    print(f"Reproduction check: ${inr(check['final_wallet'], 2)}, max drawdown {check['max_dd_pct']:.2f}%")
    if round(check["final_wallet"], 2) != 19024.93 or round(check["max_dd_pct"], 2) != 14.58:
        sys.exit("Does not match Bugs.md ($19,024.93 and 14.58%). Stopping.")

    print("\n## Main test: 10 live coins")
    batches = collect(FULL, live)
    coin_table(batches)
    main_res = per_trade_report("Per-trade test, live coins", batches)
    c, mid = main_res["c"], main_res["mid"]
    late = datetime(2100, 1, 1)
    print("\n### Shared wallet, $1,000 start")
    wallets = {s: wallet_table(f"Full period, {s}x slippage", batches, c, slip=s) for s in (1, 2, 3)}
    wallet_table(f"First half (entries before {mid:%Y-%m-%d}), 1x slippage", batches, c, window=(datetime(2000, 1, 1), mid))
    wallet_table(f"Second half (entries from {mid:%Y-%m-%d}), 1x slippage", batches, c, window=(mid, late))

    print("\n## Sensitivity, not part of the verdict: fixed stops filled at the stop price")
    sens = per_trade_report("Per-trade test, live coins, stop-price fills", batches, "stop_trades")
    wallet_table("Full period, 1x slippage, stop-price fills", batches, sens["c"], trades_key="stop_trades")

    if not args.heldout:
        return

    print("\n## Held-out test")
    held = collect(FULL, heldout_coins(live))
    print("\nCoins: " + ", ".join(b["symbol"][:-3] for b in held))
    held_res = per_trade_report("Per-trade test, held-out coins", held)
    per_trade_report("Sensitivity: held-out coins, stop-price fills", held, "stop_trades")

    print("\n## Pass mark")
    rows = []
    for v in "AB":
        rd = {s: {a: wallets[s][a]["ret_dd"] for a in ARMS} for s in (1, 2)}
        tests = [
            ("t of d, live coins, at least 2.24", main_res[v]["t"] >= 2.24, f"{main_res[v]['t']:.2f}"),
            ("t of d, held-out, at least 1.96", held_res[v]["t"] >= 1.96, f"{held_res[v]['t']:.2f}"),
            ("Mean d positive in both halves", main_res[v]["h1"] > 0 and main_res[v]["h2"] > 0,
             f"{main_res[v]['h1'] * 1e4:.3f} / {main_res[v]['h2'] * 1e4:.3f} bps"),
        ] + [(f"Return / max DD beats baseline and c{v}, {s}x slippage",
              rd[s][v] > rd[s]["Baseline"] and rd[s][v] > rd[s]["c" + v],
              f"{rd[s][v]:.2f} vs {rd[s]['Baseline']:.2f} and {rd[s]['c' + v]:.2f}") for s in (1, 2)]
        rows += [[v, n, val, "yes" if ok else "**no**"] for n, ok, val in tests]
        rows.append([v, "**Overall**", "", "**PASS**" if all(ok for _, ok, _ in tests) else "**REJECT**"])
    table(["Variant", "Condition", "Value", "Met"], rows)
    a_beats_b = all(r["A"]["t"] > r["B"]["t"] for r in (main_res, held_res))
    print(f"\nA has a higher t than B on both datasets: {'yes' if a_beats_b else 'no'} "
          "(the stretch cut is worth having only if A also passes)")


if __name__ == "__main__":
    main()
