#!/usr/bin/env python3
"""Momentum rotation backtest: baseline, benchmarks, controls and experiments. Research only.

Reads config/momentum_rotation.yaml and the hourly history made by scripts/fetch_hourly_history.py;
never loads config/.env or talks to the exchange. Run from the repo root:
    venv/bin/python run_momentum_rotation.py
    venv/bin/python run_momentum_rotation.py --version short_weakest   (one of VERSIONS in the engine)
    venv/bin/python run_momentum_rotation.py --compare                 (table and chart of all versions)

PASS MARKS, fixed 2026-12-26 before the first run (all needed; experiments cannot rescue the baseline)
  1 net profit in both halves of the period (split at its middle day)
  2 weekly t of net returns >= 2.4
  3 beats the average coin in both halves: higher mean daily net return AND a positive intercept in the
    regression on it. Average coin = every eligible coin, re-equalised daily, funding but no trading costs
  4 before costs and size limits, beats 95% of portfolios that pick eligible coins at random
  5 still profitable without its best coin
  6 profitable at more than half of the 24 possible ranking hours
SHORT VERSIONS, fixed before their full run (a quick check on the same data had already lost about 95%)
  Same marks. Mark 3 compares a short version with shorting the average coin, and a two-sided one with
  zero (its intercept against the average coin must be positive). The data has been seen, so even a
  full pass would only be a lead.
"""

import argparse
import json
import multiprocessing
import os
from dataclasses import asdict, replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

from backtest.metrics import calculate_metrics
from backtest.rotation_engine import (
    HOUR,
    NOT_CRYPTO,
    VERSIONS,
    Market,
    RotationBacktest,
    RotationConfig,
    build_signals,
    buy_and_hold,
    first_day,
)
from strategies.momentum_rotation import rank_coins

DATA = Path(os.environ.get("BACKTEST_DATA_ROOT", "../backtest-data/crypto-futures"))
SHORTS = Path("reports/momentum_rotation_short")
LONG = "long_strongest"
NAMES = {
    LONG: "Long the strongest",
    "short_weakest": "Short the weakest",
    "short_strongest": "Short the strongest",
    "long_strongest_short_weakest": "Long strongest, short weakest",
    "long_weakest_short_strongest": "Long weakest, short strongest",
}
FREE = {
    "fee_rate": 0.0,
    "slippage_base": 0.0,
    "slippage_impact_rate": 0.0,
    "funding_enabled": False,
    "volume_participation_max": None,
    "round_contracts": False,
}
BLUE, ORANGE, AQUA, YELLOW, INK, MUTED, GRID = (
    "#257de0", "#f47230", "#00b894", "#f2a600", "#191919", "#666666", "#e4e4e4",
)  # fmt: skip


def usd(value: float, decimals: int = 0) -> str:
    """Dollars with Indian digit grouping: 1234567 -> $12,34,567."""
    text = f"{abs(float(value)):.{decimals}f}"
    whole, _, frac = text.partition(".")
    if len(whole) > 3:
        head, groups = whole[:-3], [whole[-3:]]
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(groups)
    sign = "-" if value < 0 and float(text) != 0 else ""
    return f"{sign}${whole}" + (f".{frac}" if frac else "")


def num(value: float) -> str:
    return usd(value).replace("$", "")


def daily_equity(result: dict, capital: float) -> pd.Series:
    """Equity at each 00:00 UTC, starting with the capital."""
    e = result["hourly"].equity
    out = e.resample("D").last()
    out.index += pd.Timedelta(days=1)
    return pd.concat([pd.Series([capital], index=[out.index[0] - pd.Timedelta(days=1)]), out])


def weekly_t(daily_returns: pd.Series) -> float:
    w = np.log1p(daily_returns.clip(lower=-0.999)).resample("W").sum()
    return float(w.mean() / w.std() * np.sqrt(len(w))) if w.std() > 0 else 0.0


def longest_run(flags) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def summarise(result: dict, cfg: RotationConfig) -> dict:
    hourly, trades, stats = result["hourly"], result["trades"], result["stats"]
    eq = daily_equity(result, cfg.initial_capital)
    ret = eq.pct_change().dropna()
    days, final = len(ret), float(eq.iloc[-1])
    rows = [
        {"Profit/Loss": t.net_pnl, "Return %": t.net_return_pct, "Fee": t.fees}
        for t in trades.itertuples()
    ]
    full = pd.concat(
        [pd.Series([cfg.initial_capital], index=[hourly.index[0] - HOUR]), hourly.equity]
    )
    m = calculate_metrics(
        "momentum_rotation", cfg.initial_capital, final, rows,
        pd.DataFrame({"time": full.index, "equity": full.to_numpy()}),
    )  # fmt: skip
    peak = full.cummax()
    under = full < peak
    spell = (~under).cumsum()[under]
    cagr = ((final / cfg.initial_capital) ** (365 / days) - 1) * 100 if final > 0 else -100.0
    turnover = hourly.traded.resample("D").sum() / 2 / hourly.equity.resample("D").mean()
    by_coin = trades.groupby("symbol").net_pnl.sum().sort_values()
    closed = trades.sort_values("exit_time")
    return {
        "start": str(hourly.index[0]), "end": str(hourly.index[-1] + HOUR), "days": days,
        "initial_capital": cfg.initial_capital, "final_capital": final, "net_return_pct": m["Total Return %"],
        "cagr_pct": cagr, "max_drawdown_pct": m["Max Drawdown %"], "sharpe": m["Sharpe Ratio"],
        "sortino": m["Sortino Ratio"], "calmar": cagr / m["Max Drawdown %"] if m["Max Drawdown %"] else 0.0,
        "profit_factor": m["Profit Factor"], "volatility_pct": float(ret.std() * np.sqrt(365) * 100),
        "weekly_t": weekly_t(ret), "longest_drawdown_days": float(spell.value_counts().max() / 24) if len(spell) else 0,
        "trades": len(trades), "winners": int((trades.net_pnl > 0).sum()), "losers": int((trades.net_pnl < 0).sum()),
        "win_rate_pct": m["Win Rate %"], "avg_win": m["Average Win"], "avg_loss": m["Average Loss"],
        "avg_win_pct": m["Average Win %"], "avg_loss_pct": m["Average Loss %"],
        "avg_holding_hours": float(trades.hours.mean()), "max_consecutive_losses": longest_run(closed.net_pnl < 0),
        "avg_positions": float(hourly.positions.mean()), "avg_exposure_pct": float(hourly.exposure.mean() * 100),
        "max_exposure_pct": float(hourly.exposure.max() * 100), "daily_turnover_pct": float(turnover.mean() * 100),
        "replacements": int((trades.entry_time > trades.entry_time.min()).sum()),
        "avg_entry_score_pct": float(trades.entry_score.mean()),
        "gross_pnl": trades.gross_pnl.sum(), "slippage": trades.slippage.sum(), "fees": trades.fees.sum(),
        "funding": trades.funding.sum(), "net_pnl": trades.net_pnl.sum(),
        **{f"trade_{k}_pct": float((trades[k] / trades.notional).mean() * 100) for k in ("gross_pnl", "slippage", "fees", "funding", "net_pnl")},
        "avg_day_pct": float(ret.mean() * 100),
        "worst_day": f"{ret.idxmin() - pd.Timedelta(days=1):%Y-%m-%d}", "worst_day_pct": ret.min() * 100,
        "best_day": f"{ret.idxmax() - pd.Timedelta(days=1):%Y-%m-%d}", "best_day_pct": ret.max() * 100,
        "liquidations": int((trades.exit_reason == "liquidated").sum()),
        "best_coin": by_coin.index[-1], "best_coin_pnl": by_coin.iloc[-1],
        "worst_coin": by_coin.index[0], "worst_coin_pnl": by_coin.iloc[0],
        **stats,
    }  # fmt: skip


def save(
    result: dict, cfg: RotationConfig, name: str, out: Path, market: Market, signals=None
) -> dict:
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.yaml").write_text(yaml.safe_dump(asdict(cfg), sort_keys=False))
    trades, hourly = result["trades"], result["hourly"]
    trades.to_csv(folder / "trades.csv", index=False, float_format="%.8g")
    eq = daily_equity(result, cfg.initial_capital)
    # a trade stamped 00:00 belongs to the new day, so it is not yet in the value at that 00:00
    done = trades.groupby(trades.exit_time.dt.floor("D") + pd.Timedelta(days=1)).net_pnl.sum()
    daily = pd.DataFrame({"equity": eq, "return_pct": eq.pct_change() * 100})
    daily["realized_pnl"] = done.reindex(eq.index[1:]).fillna(0).cumsum()
    daily.loc[daily.index[-1], "realized_pnl"] = trades.net_pnl.sum()
    daily["realized_pnl"] = daily.realized_pnl.fillna(0)
    daily["unrealized_pnl"] = daily.equity - cfg.initial_capital - daily.realized_pnl
    daily["drawdown_pct"] = (eq / eq.cummax() - 1) * 100
    traded = hourly.traded.resample("D").sum()
    daily["traded_usd"] = traded.set_axis(traded.index + pd.Timedelta(days=1))
    daily.round(6).to_csv(folder / "daily.csv", index_label="time_utc")
    summary = summarise(result, cfg)
    (folder / "summary.json").write_text(json.dumps(summary, indent=1, default=float))
    if signals is not None:
        names = market.close.columns
        history, held = [], []
        for t, ranked, kept, exits, entries in result["history"]:
            now = market.index[t]
            history += [
                (now, r + 1, names[c], signals.score[t, c], c in kept, c in entries, len(ranked))
                for r, c in enumerate(ranked)
                if r < 20 or (cfg.version != LONG and r >= len(ranked) - 20)
            ]
            held.append(
                (now, " ".join(names[kept]), " ".join(names[exits]), " ".join(names[entries]))
            )
        cols = ["time_utc", "rank", "symbol", "score_pct", "kept", "bought", "coins_ranked"]
        pd.DataFrame(history, columns=cols).to_csv(
            folder / "rankings.csv", index=False, float_format="%.4f"
        )
        cols = ["time_utc", "kept", "sold", "bought"]
        pd.DataFrame(held, columns=cols).to_csv(folder / "composition.csv", index=False)
    return summary


def availability(cfg: RotationConfig, out: Path) -> pd.DataFrame:
    """One row per contract, including those without any candles."""
    products = pd.read_csv(DATA / "delta_crypto_data_1H_from_2024/_products.csv")
    end = pd.Timestamp(cfg.end)
    rows = []
    for p in products.itertuples():
        listed = pd.Timestamp(p.launch_time).tz_localize(None).floor("h")
        gone = (
            pd.Timestamp(p.settlement_time).tz_localize(None).floor("h")
            if isinstance(p.settlement_time, str)
            else None
        )
        last_due = min(gone, end - HOUR) if gone is not None else end - HOUR
        row = {
            "symbol": p.symbol, "state": p.state, "crypto": not pd.Series([str(p.description)]).str.contains(NOT_CRYPTO, case=False)[0],
            "listed": listed, "delisted": gone, "expected_hours": int((last_due - listed) / HOUR) + 1,
        }  # fmt: skip
        paths = [
            DATA / f / f"{p.symbol}_1h.csv"
            for f in ("delta_crypto_data_1H_from_2024", "delta_funding_1H_from_2024")
        ]
        if paths[0].exists():
            d = pd.read_csv(paths[0])
            d.index = pd.to_datetime(d.time, unit="s")
            move = d.close.pct_change().abs()
            span = int((d.index[-1] - d.index[0]) / HOUR) + 1
            row |= {
                "first_candle": d.index[0], "last_candle": d.index[-1], "hours": len(d),
                "gaps_inside": span - d.index.nunique(), "duplicates": int(d.index.duplicated().sum()),
                "off_the_hour": int((d.time % 3600 != 0).sum()),
                "bad_prices": int(((d.high < d[["open", "close"]].max(axis=1)) | (d.low > d[["open", "close"]].min(axis=1)) | (d.low <= 0)).sum()),
                "hours_without_trades_pct": (d.volume == 0).mean() * 100,
                "avg_daily_usd": (d.volume * d.close).mean() * 24 * float(p.contract_value),
                "largest_hourly_move_pct": move.max() * 100, "at": move.idxmax(),
            }  # fmt: skip
            if paths[1].exists():
                f = pd.read_csv(paths[1])
                row["funding_missing_hours"] = int((~d.time.isin(f.time)).sum())
            else:
                row["funding_missing_hours"] = len(d)
        rows.append(row)
    table = pd.DataFrame(rows).sort_values("symbol")
    table.to_csv(out / "data_availability.csv", index=False, float_format="%.4f")
    return table


def average_coin(market: Market, signals, cfg: RotationConfig, start: pd.Timestamp) -> tuple:
    """Daily return of all eligible coins (funding paid, no trading costs), and each coin's own return."""
    day = market.index[market.index.hour == cfg.ranking_hour_utc]
    price = market.open.reindex(day)
    # a coin delisted within the day ends at its last price
    ahead = (
        market.open.where(market.open.notna(), market.close.shift(1).ffill(limit=24))
        .reindex(day)
        .shift(-1)
    )
    ahead.iloc[-1] = market.close.iloc[-1]
    paid = market.funding.fillna(0).cumsum().reindex(day)
    forward = ahead / price - 1
    ok = signals.eligible.reindex(day) & price.notna()
    funding = (paid.shift(-1) - paid).fillna(0)
    forward, ok = forward[day >= start], ok[day >= start]
    mean = (forward - funding.reindex(forward.index)).where(ok).mean(axis=1)
    return mean, forward.where(ok)


def ranking_edge(market: Market, signals, start: pd.Timestamp) -> tuple:
    """Return after the ranking of each rank group, minus the average eligible coin. No costs."""
    times = market.index[(market.index.hour == 0) & (market.index >= start)]
    rank = (
        pd.DataFrame(signals.score, market.index, market.close.columns)
        .reindex(times)
        .rank(axis=1, ascending=False, method="first")
    )
    n = rank.max(axis=1)
    groups = {
        "Top 5": rank <= 5, "Rank 6-10": (rank > 5) & (rank <= 10), "Rank 11-20": (rank > 10) & (rank <= 20),
        "Middle": (rank > 20) & rank.le(n - 10, axis=0), "Bottom 10": rank.gt(n - 10, axis=0),
    }  # fmt: skip
    rows, series = [], {}
    prices = market.open.ffill(limit=72)
    for h in (1, 4, 8, 12, 24, 48, 72):
        f = (prices.shift(-h) / prices - 1).reindex(times).where(rank.notna())
        base = f.mean(axis=1)
        row = {"hours_after": h, "average_coin_pct": base.mean() * 100}
        for name, mask in groups.items():
            x = (f.where(mask).mean(axis=1) - base).dropna()
            lag = max(1, h // 24)  # overlapping windows count as fewer observations in the t-value
            row[name] = x.mean() * 100
            row[name + " t"] = x.mean() / x.std() * np.sqrt(len(x) / lag)
        ic = pd.Series({t: f.loc[t].rank().corr(rank.loc[t]) for t in times}).dropna() * -1
        lag = max(1, h // 24)
        row |= {
            "rank_correlation": ic.mean(),
            "rank_correlation t": ic.mean() / ic.std() * np.sqrt(len(ic) / lag),
        }
        rows.append(row)
    return pd.DataFrame(rows).set_index("hours_after")


def suspects(market: Market, trades: pd.DataFrame) -> pd.DataFrame:
    """Hours in which a held coin moved 25%+ and gave back most of it in the next hour (possible bad ticks)."""
    move = market.close / market.close.shift(1) - 1
    after = market.close.shift(-1) / market.close - 1
    odd = (move.abs() > 0.25) & (((1 + move) * (1 + after) - 1).abs() < move.abs() * 0.4)
    rows = []
    for t in trades.itertuples():
        hit = odd.loc[t.entry_time - 24 * HOUR : t.exit_time, t.symbol]
        rows += [
            (t.symbol, h, move.at[h, t.symbol] * 100, after.at[h, t.symbol] * 100, t.net_pnl)
            for h in hit[hit].index
        ]
    return pd.DataFrame(
        rows, columns=["symbol", "hour", "move_pct", "next_hour_pct", "trade_net_pnl"]
    )


def style(ax, title: str) -> None:
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, length=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)


def charts(out: Path, curves: dict, base: dict, monthly: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=130)
    for (name, eq), color in zip(curves.items(), (BLUE, ORANGE, AQUA, YELLOW)):
        ax.plot(eq.index, eq, color=color, linewidth=2, label=f"{name}: {usd(eq.iloc[-1])}")
    ax.set_yscale("log")
    ticks = [
        v
        for v in (1, 5, 10, 25, 50, 100, 250, 500, 1000, 2000, 4000, 8000, 16000)
        if ax.get_ylim()[0] <= v <= ax.get_ylim()[1]
    ]
    ax.set_yticks(ticks, [usd(v) for v in ticks])
    ax.minorticks_off()
    style(ax, "Value of $1,000 after costs (log scale)")
    ax.legend(frameon=False, labelcolor=INK, loc="best")
    fig.tight_layout(), fig.savefig(out / "equity_curve.png"), plt.close(fig)

    eq = next(iter(curves.values()))
    dd = (eq / eq.cummax() - 1) * 100
    fig, ax = plt.subplots(figsize=(11, 3.8), dpi=130)
    ax.fill_between(dd.index, dd, 0, color=BLUE, alpha=0.15, linewidth=0)
    ax.plot(dd.index, dd, color=BLUE, linewidth=1.5)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    style(ax, "Fall from the highest value so far (daily)")
    fig.tight_layout(), fig.savefig(out / "drawdown.png"), plt.close(fig)

    from matplotlib.colors import LinearSegmentedColormap

    months = monthly.drop(columns="Year")
    limit = np.nanmax(np.abs(months.to_numpy()))
    fig, ax = plt.subplots(figsize=(11, 1.2 + 0.7 * len(months)), dpi=130)
    cmap = LinearSegmentedColormap.from_list("d", ["#ec4647", "#f1f1f1", "#257de0"])
    ax.imshow(months, cmap=cmap, vmin=-limit, vmax=limit, aspect="auto")
    for (i, j), v in np.ndenumerate(months.to_numpy()):
        if np.isfinite(v):
            ax.text(
                j,
                i,
                f"{v:+.0f}%",
                ha="center",
                va="center",
                fontsize=9,
                color="white" if abs(v) > 0.7 * limit else INK,
            )
    ax.set_xticks(range(12), months.columns), ax.set_yticks(range(len(months)), months.index)
    style(ax, "Net return by month")
    ax.grid(False)
    fig.tight_layout(), fig.savefig(out / "monthly_returns.png"), plt.close(fig)

    trades = base["trades"]
    top = trades.groupby("symbol").hours.sum().nlargest(25).index[::-1]
    fig, ax = plt.subplots(figsize=(11, 7.5), dpi=130)
    for won, color, label in (
        (True, BLUE, "Trade made money"),
        (False, ORANGE, "Trade lost money"),
    ):
        t = trades[trades.symbol.isin(top) & ((trades.net_pnl > 0) == won)]
        ax.barh(
            [top.get_loc(s) for s in t.symbol],
            t.exit_time - t.entry_time,
            left=t.entry_time,
            color=color,
            height=0.6,
            label=label,
        )
    ax.set_yticks(range(len(top)), top, fontsize=8)
    ax.xaxis_date()
    style(ax, "When each coin was held (25 longest-held coins)")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.05), ncols=2)
    fig.tight_layout(), fig.savefig(out / "portfolio_composition.png"), plt.close(fig)


def table(df: pd.DataFrame, index_name: str = "") -> str:
    head = f"| {index_name} | " + " | ".join(map(str, df.columns)) + " |"
    lines = [head, "|:---|" + "---:|" * len(df.columns)]
    return "\n".join(
        lines
        + [f"| {i} | " + " | ".join(map(str, r)) + " |" for i, r in zip(df.index, df.to_numpy())]
    )


def experiment_table(rows: dict) -> str:
    keep = {
        "Net return": lambda s: f"{s['net_return_pct']:+.1f}%", "Before costs*": lambda s: f"{s['free_return_pct']:+.1f}%",
        "Average day, net†": lambda s: f"{s['frac']['avg_day_pct']:+.2f}%", "Average day before costs*": lambda s: f"{s['free_avg_day_pct']:+.2f}%", "Largest fall": lambda s: f"{s['max_drawdown_pct']:.1f}%",
        "Weekly t": lambda s: f"{s['weekly_t']:.2f}",
        "Daily turnover†": lambda s: f"{s['frac']['daily_turnover_pct']:.0f}%", "Trades†": lambda s: num(s["frac"]["trades"]),
        "Average hold†": lambda s: f"{s['frac']['avg_holding_hours']:.0f} h",
    }  # fmt: skip
    return table(
        pd.DataFrame({n: {k: f(s) for k, f in keep.items()} for n, s in rows.items()}).T, "Setting"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", default="config/momentum_rotation.yaml")
    parser.add_argument(
        "--version", choices=list(VERSIONS), default=None, help="overrides the config"
    )
    parser.add_argument("--reports-dir", default=None)
    parser.add_argument("--compare", action="store_true", help="only compare versions already run")
    parser.add_argument("--random-runs", type=int, default=300)
    args = parser.parse_args()
    if args.compare:
        return compare()
    cfg = RotationConfig.load(args.config)
    cfg = replace(cfg, version=args.version or cfg.version)
    direction = sum(side for side, _ in cfg.legs)  # 1 long, -1 short, 0 both
    title = "Momentum rotation" if cfg.version == LONG else NAMES[cfg.version]
    out = Path(args.reports_dir) if args.reports_dir else folder_of(cfg.version)
    out.mkdir(parents=True, exist_ok=True)

    coverage = availability(cfg, out)
    market = Market.load(DATA, cfg.universe, cfg.end)
    signals = build_signals(market, cfg)
    start = pd.Timestamp(cfg.start) if cfg.start else first_day(signals, cfg.min_universe)
    print(f"{len(market.close.columns)} coins, test {start:%Y-%m-%d} to {cfg.end}", flush=True)

    results: dict = {}

    def go(name: str, mkt=market, runs_from=start, **changes) -> tuple:
        """Run and save one variation, plus the same variation without any cost or size limit."""
        c = replace(cfg, **changes)
        sig = (
            signals
            if mkt is market and c.lookback_hours == cfg.lookback_hours
            else build_signals(mkt, c)
        )
        if any(k in changes for k in ("min_dollar_volume_24h", "min_traded_hours_24h")):
            sig = build_signals(mkt, c)
        result = RotationBacktest(mkt, c, sig.score, runs_from).run()
        s = save(result, c, name, out, mkt, sig if name == "baseline" else None)
        free = RotationBacktest(mkt, replace(c, **FREE), sig.score, runs_from).run()
        # a nearly empty account can no longer buy whole contracts, so settings are compared without that limit
        whole = c.round_contracts
        frac = (
            RotationBacktest(mkt, replace(c, round_contracts=False), sig.score, runs_from).run()
            if whole
            else result
        )
        s["frac"] = summarise(frac, c)
        results[name] = {"free": free, "frac": frac}
        free_days = daily_equity(free, c.initial_capital).pct_change().dropna()
        s["free_avg_day_pct"], s["free_weekly_t"] = float(free_days.mean() * 100), weekly_t(
            free_days
        )
        s["free_return_pct"] = (free["hourly"].equity.iloc[-1] / c.initial_capital - 1) * 100
        print(
            f"{name:32s} net {s['net_return_pct']:+8.1f}%  before costs {s['free_return_pct']:+9.1f}%  DD {s['max_drawdown_pct']:.0f}%",
            flush=True,
        )
        return s, result, free

    base, result, free = go("baseline")
    trades = result["trades"]
    total = cfg.initial_capital + trades.net_pnl.sum()
    assert np.isclose(total, base["final_capital"]), "trades do not add up to the final capital"

    # look-ahead check on the real data: everything after the middle day is scrambled
    middle = start + (pd.Timestamp(cfg.end) - start).floor("D") // 2
    middle = middle.normalize()
    rng = np.random.default_rng(0)
    fake = replace_after(market, middle, rng)
    other = RotationBacktest(fake, cfg, build_signals(fake, cfg).score, start).run()
    cut = market.index.get_loc(middle)
    same = [h for h in result["history"] if h[0] <= cut] == [
        h for h in other["history"] if h[0] <= cut
    ]
    assert same, "a decision changed when later prices changed: look-ahead"

    # benchmarks
    month = market.usd.loc[start - pd.Timedelta(days=30) : start - HOUR].sum()
    eligible_now = signals.eligible.columns[signals.eligible.loc[start]]
    five = month[eligible_now].nlargest(5).index.tolist()
    hold, side = ("Short and hold", -1) if direction < 0 else ("Buy and hold", 1)
    benches = {
        f"{hold} BTC": ["BTCUSD"],
        f"{hold} all {len(eligible_now)} coins": eligible_now.tolist(),
        f"{hold} 5 most traded": five,
    }
    bench, curves = {}, {title: daily_equity(result, cfg.initial_capital)}
    for name, coins in benches.items():
        r = buy_and_hold(market, cfg, coins, start, side)
        bench[name] = summarise(r, cfg)
        curves[name] = daily_equity(r, cfg.initial_capital)
        print(f"{name:32s} net {bench[name]['net_return_pct']:+8.1f}%", flush=True)

    # is there an edge?
    mean_coin, _ = average_coin(market, signals, cfg, start)
    edge = ranking_edge(market, signals, start)
    edge.round(4).to_csv(out / "ranking_edge.csv")
    net = curves[title].pct_change().dropna()
    net.index -= pd.Timedelta(days=1)
    mean_coin = mean_coin.reindex(net.index).fillna(0)
    rival = mean_coin * (-1 if direction < 0 else 1)  # what the same side of the average coin made
    halves = {
        "First half": net.index < middle,
        "Second half": net.index >= middle,
        "Whole": net.index == net.index,
    }
    half_rows = {}
    for name, mask in halves.items():
        y, x = net[mask], rival[mask]
        beta = np.cov(y, x)[0, 1] / x.var()
        resid = y - beta * x
        half_rows[name] = {
            "net": ((1 + y).prod() - 1) * 100, "average_coin": ((1 + x).prod() - 1) * 100,
            "mean_daily_excess": (y - x if direction else y).mean() * 100, "beta": beta, "alpha_daily": resid.mean() * 100,
            "alpha_t": resid.mean() / resid.std() * np.sqrt(len(resid)), "weekly_t": weekly_t(y),
        }  # fmt: skip
    halves_table = pd.DataFrame(half_rows).T
    halves_table.round(4).to_csv(out / "halves.csv")

    free_cfg = replace(cfg, **FREE)
    row = np.isfinite(signals.score)
    global random_run  # a forked worker needs a module-level name; the market is shared, not copied

    def random_run(seed: int) -> float:
        noise = np.where(row, np.random.default_rng(seed).random(row.shape), np.nan)
        r = RotationBacktest(market, free_cfg, noise, start).run()
        return (r["hourly"].equity.iloc[-1] / cfg.initial_capital - 1) * 100

    market.hourly_usd  # computed once, before the workers start
    with multiprocessing.get_context("fork").Pool(3) as pool:
        random_returns = np.array(pool.map(random_run, range(args.random_runs)))
    pd.Series(random_returns, name="return_before_costs_pct").to_csv(
        out / "random_portfolios.csv", index=False
    )
    beats = float((random_returns < base["free_return_pct"]).mean() * 100)
    print(f"beats {beats:.0f}% of random portfolios", flush=True)

    # stress tests of the baseline
    hours = {h: go(f"ranking_hour/{h:02d}", ranking_hour_utc=h)[0] for h in range(24)}
    stress = {
        "Baseline": base,
        "Fractional contracts allowed": go("stress/fractional_contracts", round_contracts=False)[0],
        "No 5%-of-volume limit": go("stress/no_volume_limit", volume_participation_max=None)[0],
        "Double slippage": go("stress/double_slippage", slippage_base=cfg.slippage_base * 2)[0],
        "Fill one hour later": go("stress/fill_1h_later", fill_delay_hours=1)[0],
        "Coins above $2,50,000 a day": go(
            "stress/min_volume_250k", min_dollar_volume_24h=250_000.0
        )[0],
        "Coins above $10,00,000 a day": go(
            "stress/min_volume_1m", min_dollar_volume_24h=1_000_000.0
        )[0],
        "Equal share of equity per coin": go("stress/equity_share", allocation="equity_share")[0],
    }
    everything = Market.load(DATA, "all", cfg.end)
    stress["All contracts, stocks and metals too"] = go(
        "stress/all_contracts", mkt=everything, universe="all"
    )[0]
    del everything

    # the four requested experiments
    shares = {3: 50.0, 5: 30.0, 10: 15.0}  # each 1.5 x the equal share
    groups = {
        "A. Portfolio size": {
            f"{n} coins{'' if direction else ' a side'}": base if n == 5 else go(f"experiments/A_top_{n}", positions=n, max_allocation_pct=shares[n])[0] for n in (3, 5, 10)
        },
        "B. Exit boundary": {
            f"Exit outside first {n}": base if n == 10 else go(f"experiments/B_exit_{n}", exit_rank=n)[0] for n in (5, 10, 15, 20)
        },
        "C. Rebalancing": {
            **{f"Every {h} hours": go(f"experiments/C_every_{h}h", rebalance_hours=h)[0] for h in (4, 8, 12)},
            "Daily": base,
            "Every 2 days (even days)": go("experiments/C_every_48h", rebalance_hours=48)[0],
            "Every 2 days (odd days)": go("experiments/C_every_48h_shifted", rebalance_hours=48, ranking_hour_utc=24)[0],
        },
        "D. Momentum formula": {
            "4+8+12+16+24 h": base,
            **{f"{'+'.join(map(str, l))} h": go("experiments/D_" + "_".join(map(str, l)), lookback_hours=l)[0] for l in ([4, 8, 12], [8, 16, 24], [12, 24])},
        },
    }  # fmt: skip
    # did keeping coins ranked 6-10 help? same days, exit at rank 5 against exit at rank n
    day_returns = (
        lambda name, kind: daily_equity(results[name][kind], cfg.initial_capital)
        .pct_change()
        .dropna()
        * 100
    )
    retention = {}
    for kind in ("free", "frac"):
        strict = day_returns("experiments/B_exit_5", kind)
        for n, name in (
            (10, "baseline"),
            (15, "experiments/B_exit_15"),
            (20, "experiments/B_exit_20"),
        ):
            gap = day_returns(name, kind) - strict
            retention[f"Exit at {n} against 5, {'before' if kind == 'free' else 'after'} costs"] = {
                "Difference a day": f"{gap.mean():+.2f}%",
                "t": f"{gap.mean() / gap.std() * np.sqrt(len(gap)):.2f}",
            }
    flat = pd.DataFrame(
        {
            f"{g} | {n}": {k: v for k, v in s.items() if k != "frac"}
            | {
                f"frac_{k}": s["frac"][k]
                for k in ("avg_day_pct", "daily_turnover_pct", "trades", "avg_holding_hours")
            }
            for g, rows in groups.items()
            for n, s in rows.items()
        }
    ).T
    flat.to_csv(out / "experiments.csv", index_label="experiment")
    pd.DataFrame(stress).T.drop(columns="frac").to_csv(out / "stress.csv", index_label="test")

    # calendar and market conditions
    eq = curves[title]
    monthly = ((1 + net).resample("MS").prod() - 1) * 100
    grid = pd.DataFrame(
        {"y": monthly.index.year, "m": monthly.index.month, "r": monthly.to_numpy()}
    ).pivot(index="y", columns="m", values="r")
    grid = grid.reindex(columns=range(1, 13)).set_axis(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], axis=1
    )
    grid["Year"] = [((1 + net[net.index.year == y]).prod() - 1) * 100 for y in grid.index]
    charts(out, curves, result, grid)
    btc = (
        daily_equity(buy_and_hold(market, cfg, ["BTCUSD"], start), cfg.initial_capital)
        .pct_change()
        .dropna()
    )
    btc.index -= pd.Timedelta(days=1)
    clean = daily_equity(results["baseline"]["frac"], cfg.initial_capital).pct_change().dropna()
    clean.index -= pd.Timedelta(days=1)
    clean = ((1 + clean).resample("MS").prod() - 1) * 100
    months = pd.DataFrame(
        {
            "strategy": clean,
            "baseline": monthly,
            "btc": ((1 + btc).resample("MS").prod() - 1) * 100,
            "average coin": ((1 + mean_coin).resample("MS").prod() - 1) * 100,
        }
    )
    months["market"] = np.select(
        [months.btc > 5, months.btc < -5], ["BTC up > 5%", "BTC down > 5%"], "BTC sideways"
    )
    months.round(3).to_csv(out / "monthly.csv", index_label="month")
    regimes = months.groupby("market").agg(
        months=("strategy", "size"),
        profitable=("strategy", lambda x: int((x > 0).sum())),
        strategy=("strategy", "mean"),
        baseline=("baseline", "mean"),
        baseline_profitable=("baseline", lambda x: int((x > 0).sum())),
        average_coin=("average coin", "mean"),
        btc=("btc", "mean"),
    )

    by_coin = (
        trades.groupby("symbol")
        .agg(
            trades=("net_pnl", "size"),
            days_held=("hours", lambda x: x.sum() / 24),
            gross=("gross_pnl", "sum"),
            net=("net_pnl", "sum"),
            points=("net_return_pct", lambda x: x.sum() / cfg.slots),
        )
        .sort_values("points", ascending=False)
    )
    by_coin.round(4).to_csv(out / "coin_contribution.csv")
    odd = suspects(market, trades)
    odd.to_csv(out / "suspect_prices.csv", index=False, float_format="%.4g")
    good_hours = sum(s["net_return_pct"] > 0 for s in hours.values())
    pd.DataFrame(hours).T.drop(columns="frac").to_csv(
        out / "ranking_hours.csv", index_label="ranking_hour_utc"
    )

    f, s2 = half_rows["First half"], half_rows["Second half"]
    marks = {
        "1. Net profit in both halves": (f["net"] > 0 and s2["net"] > 0, f"{f['net']:+.0f}% and {s2['net']:+.0f}%"),
        "2. Weekly t of at least 2.4": (base["weekly_t"] >= 2.4, f"{base['weekly_t']:.2f}"),
        ("3. Beats zero and the average coin in both halves" if direction == 0 else "3. Beats shorting the average coin in both halves" if direction < 0 else "3. Beats the average coin in both halves"): (min(f["mean_daily_excess"], s2["mean_daily_excess"], f["alpha_daily"], s2["alpha_daily"]) > 0, f"daily alpha {f['alpha_daily']:+.2f}% and {s2['alpha_daily']:+.2f}%"),
        "4. Beats 95% of random portfolios before costs": (beats >= 95, f"beats {beats:.0f}%"),
        "5. Profitable without its best coin": (base["net_pnl"] - base["best_coin_pnl"] > 0, usd(base["net_pnl"] - base["best_coin_pnl"])),
        "6. Profitable at most ranking hours": (good_hours > 12, f"{good_hours} of 24"),
    }  # fmt: skip
    counts = signals.eligible.loc[start:].iloc[::24].sum(axis=1)
    listed = market.close.loc[start:].iloc[::24].notna().sum(axis=1)
    has_bar, usd24 = market.close.notna(), market.hourly_usd * 24
    no_score = has_bar & signals.raw_score.isna()
    thin = has_bar & ~no_score & (usd24 < cfg.min_dollar_volume_24h)
    other_reason = has_bar & ~no_score & ~thin & ~signals.eligible
    reasons = pd.DataFrame(
        {
            "listed": has_bar.sum(axis=1),
            "qualified": (has_bar & signals.eligible).sum(axis=1),
            "no_24h_history_or_missing_candle": no_score.sum(axis=1),
            "too_little_volume": thin.sum(axis=1),
            "too_few_traded_hours": other_reason.sum(axis=1),
        }
    )
    reasons.loc[start:].iloc[::24].to_csv(out / "exclusions.csv", index_label="time_utc")
    write_report(
        out,
        cfg,
        base,
        bench,
        marks,
        halves_table,
        edge,
        random_returns,
        stress,
        groups,
        hours,
        grid,
        regimes,
        by_coin,
        coverage,
        odd,
        counts,
        listed,
        trades,
        retention,
    )
    (out / "pass_marks.json").write_text(
        json.dumps({k: [bool(v[0]), v[1]] for k, v in marks.items()}, indent=1)
    )
    print("\n".join(f"{'PASS' if ok else 'FAIL'} {k}: {v}" for k, (ok, v) in marks.items()))
    print("report:", out / "REPORT.md")


def folder_of(version: str) -> Path:
    return Path("reports/momentum_rotation") if version == LONG else SHORTS / version


def compare() -> None:
    """One table and one chart of every version that has been run."""
    rows, curves = {}, {}
    for version, name in NAMES.items():
        folder = folder_of(version)
        b = json.loads((folder / "baseline/summary.json").read_text())
        marks = json.loads((folder / "pass_marks.json").read_text())
        tests = [
            pd.read_csv(folder / f) for f in ("experiments.csv", "stress.csv", "ranking_hours.csv")
        ]
        every = pd.concat(tests).net_return_pct
        hours = tests[2].net_return_pct
        free = tests[1].iloc[0].free_return_pct
        rnd = pd.read_csv(folder / "random_portfolios.csv").iloc[:, 0]
        rows[name] = {
            "$1,000 became": usd(b["final_capital"]), "Before costs": f"{free:+.0f}%", "Largest fall": f"{b['max_drawdown_pct']:.0f}%",
            "Worst day": f"{b['worst_day_pct']:.0f}%", "Weekly t": f"{b['weekly_t']:.2f}", "Trades": num(b["trades"]), "Liquidated": b.get("liquidations", 0),
            "Beats random": f"{(rnd < free).mean() * 100:.0f}%", "Profitable hours": f"{(hours > 0).sum()} of 24",
            "Best of all settings": f"{every.max():+.0f}%", "Marks passed": f"{sum(m[0] for m in marks.values())} of 6",
        }  # fmt: skip
        curves[name] = pd.read_csv(
            folder / "baseline/daily.csv", index_col=0, parse_dates=True
        ).equity
    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=130)
    for (name, eq), color in zip(curves.items(), (BLUE, ORANGE, AQUA, YELLOW, "#ee7fac")):
        ax.plot(eq.index, eq, color=color, linewidth=1.8, label=f"{name}: {usd(eq.iloc[-1])}")
    ax.set_yscale("log")
    low, high = ax.get_ylim()
    ticks = [v for v in (1, 5, 10, 50, 100, 500, 1000, 2000, 5000) if low <= v <= high]
    ax.set_yticks(ticks, [usd(v) for v in ticks])
    ax.minorticks_off()
    style(ax, "Value of $1,000 after costs, all versions (log scale)")
    ax.legend(frameon=False, labelcolor=INK, loc="lower left")
    fig.tight_layout(), fig.savefig(SHORTS / "all_versions.png"), plt.close(fig)
    text = "# All versions compared\n\nMade by `run_momentum_rotation.py --compare`.\n\n" + table(
        pd.DataFrame(rows).T.T, ""
    )
    (SHORTS / "COMPARISON.md").write_text(text + "\n\n![All versions](all_versions.png)\n")
    print(text)


def replace_after(market: Market, when: pd.Timestamp, rng) -> Market:
    """Copy of the market with every number from ``when`` on multiplied by random factors."""

    def scramble(x: pd.DataFrame) -> pd.DataFrame:
        x = x.copy()
        later = x.index >= when
        x.loc[later] = x.loc[later] * rng.uniform(0.2, 5, (later.sum(), x.shape[1]))
        return x

    return Market(
        *(scramble(getattr(market, n)) for n in ("open", "high", "low", "close", "usd", "funding")),
        market.contract_value,
    )


def write_report(
    out,
    cfg,
    b,
    bench,
    marks,
    halves,
    edge,
    rnd,
    stress,
    groups,
    hours,
    grid,
    regimes,
    by_coin,
    coverage,
    odd,
    counts,
    listed,
    trades,
    retention,
) -> None:
    pct = lambda v, d=1: f"{v:+.{d}f}%"
    title = "Momentum rotation" if cfg.version == LONG else NAMES[cfg.version]
    shorting = "Shorting the average coin" if cfg.version.startswith("short") else "Average coin"
    crypto = coverage[coverage.crypto]
    metrics = {
        "Period": f"{b['start'][:10]} to {cfg.end} ({b['days']} days)", "Initial capital": usd(b["initial_capital"]),
        "Final capital": usd(b["final_capital"], 2), "Net return": pct(b["net_return_pct"]), "Return a year (CAGR)": pct(b["cagr_pct"]),
        "Return with zero costs and no size limit": pct(b["free_return_pct"]), "Largest fall": f"{b['max_drawdown_pct']:.1f}%",
        "Longest time below a previous high": f"{b['longest_drawdown_days']:.0f} days", "Sharpe / Sortino / Calmar": f"{b['sharpe']:.2f} / {b['sortino']:.2f} / {b['calmar']:.2f}",
        "Profit factor": f"{b['profit_factor']:.2f}", "Volatility a year": f"{b['volatility_pct']:.0f}%",
        "Trades (won / lost)": f"{num(b['trades'])} ({num(b['winners'])} / {num(b['losers'])})", "Win rate": f"{b['win_rate_pct']:.1f}%",
        "Average win / loss": f"{usd(b['avg_win'], 2)} ({pct(b['avg_win_pct'])}) / {usd(b['avg_loss'], 2)} ({pct(b['avg_loss_pct'])})",
        "Average holding time": f"{b['avg_holding_hours'] / 24:.1f} days", "Most losses in a row": b["max_consecutive_losses"],
        "Average positions held": f"{b['avg_positions']:.2f}", "Average / largest exposure": f"{b['avg_exposure_pct']:.0f}% / {b['max_exposure_pct']:.0f}% of equity",
        "Average daily turnover": f"{b['daily_turnover_pct']:.0f}% of equity", "Replacements": num(b["replacements"]), "Positions liquidated": b["liquidations"], "Average score of chosen coins": pct(b["avg_entry_score_pct"]),
        "Best / worst day": f"{b['best_day']} {pct(b['best_day_pct'])} / {b['worst_day']} {pct(b['worst_day_pct'])}",
        "Best / worst coin": f"{b['best_coin']} {usd(b['best_coin_pnl'])} / {b['worst_coin']} {usd(b['worst_coin_pnl'])}",
        "Most often traded": ", ".join(f"{s} ({n})" for s, n in trades.symbol.value_counts().head(8).items()),
        "Entries cut by the volume limit": f"{b['entries_capped']} of {num(b['entries'])}", "Entries skipped (contract too large / no trades)": f"{num(b['skipped_too_small'])} / {b['skipped_no_trades']}",
        "Held hours without funding data": b["missing_funding_hours"],
    }  # fmt: skip
    bench_rows = {title: b, **bench}
    bench_table = pd.DataFrame(
        {
            n: {
                "Final": usd(s["final_capital"]),
                "Net return": pct(s["net_return_pct"]),
                "Largest fall": f"{s['max_drawdown_pct']:.1f}%",
                "Sharpe": f"{s['sharpe']:.2f}",
            }
            for n, s in bench_rows.items()
        }
    ).T
    costs = pd.DataFrame(
        {
            "Amount": {
                "Price gains before costs": usd(b["gross_pnl"]),
                "Slippage": usd(-b["slippage"]),
                "Fees with GST": usd(-b["fees"]),
                "Funding": usd(-b["funding"]),
                "Net": usd(b["net_pnl"]),
            }
        }
    )
    hour_values = np.array([s["net_return_pct"] for s in hours.values()])
    month_table = grid.map(lambda v: "" if pd.isna(v) else f"{v:+.0f}%")
    half_table = pd.DataFrame({
        "Net": halves.net.map(pct), shorting: halves.average_coin.map(pct),
        "Alpha a day": halves.alpha_daily.map(lambda v: pct(v, 2)), "Alpha t": halves.alpha_t.round(2), "Beta": halves.beta.round(2),
    })  # fmt: skip
    edge_table = pd.DataFrame(
        {
            c: [f"{v:+.2f}% (t {t:.1f})" for v, t in zip(edge[c], edge[c + " t"])]
            for c in ("Top 5", "Rank 6-10", "Rank 11-20", "Middle", "Bottom 10")
        },
        index=[f"{h} h" for h in edge.index],
    )
    regime_table = pd.DataFrame(
        {
            "Months": regimes.months,
            "Baseline a month": regimes.baseline.map(pct),
            "Profitable": regimes.baseline_profitable,
            "Parts of a contract allowed": regimes.strategy.map(pct),
            "Profitable ": regimes.profitable,
            "Average coin": regimes.average_coin.map(pct),
            "BTC": regimes.btc.map(pct),
        }
    )
    coin_table = lambda d: table(
        pd.DataFrame(
            {
                "Trades": d.trades,
                "Days held": d.days_held.round(0).astype(int),
                "Constant stake": d.points.map(lambda v: f"{v:+.0f}%"),
                "Actual": d.net.map(lambda v: usd(v, 2)),
            }
        ),
        "Coin",
    )
    ends = {
        c: coverage[c].sum()
        for c in (
            "gaps_inside",
            "duplicates",
            "off_the_hour",
            "bad_prices",
            "funding_missing_hours",
        )
    }
    late = (coverage.first_candle - coverage.listed) / HOUR
    text = (
        f"""# {title}: backtest

Research only. Generated by `run_momentum_rotation.py`; settings in `baseline/config.yaml`. The conclusions are in {'`ASSESSMENT.md`' if cfg.version == LONG else '`../ASSESSMENT.md`'}.

## Pass marks (fixed before the run)

{table(pd.DataFrame({"Result": {k: v[1] for k, v in marks.items()}, "Verdict": {k: "Pass" if v[0] else "**Fail**" for k, v in marks.items()}}), "Mark")}

## Baseline

{table(pd.DataFrame({"Value": metrics}), "Measure")}

![Equity](equity_curve.png)
![Drawdown](drawdown.png)

### Where the money went

{table(costs, "")}

Average of {num(b['frac']['trades'])} trades with parts of a contract allowed, % of the position: {pct(b['frac']['trade_gross_pnl_pct'], 2)} before costs, {pct(-b['frac']['trade_slippage_pct'], 2)} slippage, {pct(-b['frac']['trade_fees_pct'], 2)} fees, {pct(-b['frac']['trade_funding_pct'], 2)} funding, {pct(b['frac']['trade_net_pnl_pct'], 2)} net.

### Halves

{table(half_table, "")}

## Benchmarks (same dates, fees, slippage and funding)

{table(bench_table, "")}

"5 most traded" = highest dollar volume in the 30 days before the start; Delta gives no market value.

## Does the ranking predict anything?

Average return after the 00:00 ranking, minus the average eligible coin, before costs.

{table(edge_table, "Held for")}

Random portfolios before costs: median {pct(np.median(rnd), 0)}, best 5% above {pct(np.percentile(rnd, 95), 0)}; this version {pct(b['free_return_pct'])}.

## Months

![Months](monthly_returns.png)

{table(month_table, "Year")}

Average month, as specified and with parts of a contract allowed:

{table(regime_table, "Market that month")}

## Coins

![Composition](portfolio_composition.png)

{len(by_coin)} coins traded, {(by_coin.net > 0).sum()} made money. "Constant stake" adds up net returns as if every trade had used 1/{cfg.slots} of the starting capital, so late trades count as much as early ones although little money was left by then. All coins together: {by_coin.points.sum():+.0f}%; without the best coin {by_coin.points.sum() - by_coin.points.iloc[0]:+.0f}%. Best ten:

{coin_table(by_coin.head(10))}

Worst ten:

{coin_table(by_coin.tail(10)[::-1])}

## Experiments

One change at a time; the baseline stays as it is. *Zero costs and no size limit. †Same costs, but parts of a contract allowed: whole contracts stop fitting once the account is nearly empty, which would blur the comparison.

"""
        + "\n\n".join(f"### {g}\n\n{experiment_table(r)}" for g, r in groups.items())
        + f"""

### Did the retention rule help?

{table(pd.DataFrame(retention).T, "")}

## Stress tests of the baseline

{experiment_table(stress)}

Ranking at each of the 24 hours: {sum(hour_values > 0)} profitable, median {pct(np.median(hour_values))}, from {pct(hour_values.min())} to {pct(hour_values.max())}.

## Data

- Source: Delta Exchange India API only. {len(coverage)} perpetuals ever listed: {(coverage.state == 'live').sum()} live, {(coverage.state != 'live').sum()} delisted; {len(crypto)} crypto, {len(coverage) - len(crypto)} tokenised stocks, funds, metals or oil. All are quoted in USD; Delta India has no USDT perpetuals.
- Every contract is in `data_availability.csv`. Without candles: {', '.join(coverage[coverage.hours.isna()].symbol) or 'none'}. Candles starting over a day after listing: {', '.join(coverage[late > 24].symbol) or 'none'}.
- Checks over all contracts: {ends['gaps_inside']:.0f} missing hours inside a history, {ends['duplicates']:.0f} duplicates, {ends['off_the_hour']:.0f} bad timestamps, {ends['bad_prices']:.0f} impossible prices, {num(ends['funding_missing_hours'])} hours without funding.
- On an average day {listed.mean():.0f} crypto coins were listed and {counts.mean():.0f} qualified ({counts.iloc[0]:.0f} on the first day, {counts.iloc[-1]:.0f} on the last). The rest had under {usd(cfg.min_dollar_volume_24h)} of trades in 24 hours, too few traded hours, or under 25 hours of history. `exclusions.csv` counts the reasons for each day.
- Sudden moves of 25%+ mostly undone within an hour, in or just before a trade: {len(odd)} (`suspect_prices.csv`). None was removed.
"""
    )
    (out / "REPORT.md").write_text(text)


if __name__ == "__main__":
    main()
