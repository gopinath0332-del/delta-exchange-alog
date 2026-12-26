"""Hour-by-hour portfolio backtest for strategies/momentum_rotation.py (research only).

SharedWalletPortfolioEngine replays finished single-coin trades. A rotation cannot work that way,
because which coin is bought depends on all the others, so this engine walks through time itself.
"""

from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import yaml

from backtest.engine import calculate_slippage_rate
from strategies.momentum_rotation import eligibility, momentum_score, rank_coins, select

HOUR = pd.Timedelta(hours=1)
NOT_CRYPTO = "bStocks|xStock|ONDO Token|Gold|silver"  # in the description of tokenised assets


# version -> legs of (side, which end of the ranking); each leg holds ``positions`` coins
VERSIONS = {
    "long_strongest": [(1, "strongest")],
    "short_weakest": [(-1, "weakest")],
    "short_strongest": [(-1, "strongest")],
    "long_strongest_short_weakest": [(1, "strongest"), (-1, "weakest")],
    "long_weakest_short_strongest": [(1, "weakest"), (-1, "strongest")],
}


@dataclass(frozen=True)
class RotationConfig:
    """Settings; every field is explained in config/momentum_rotation.yaml."""

    version: str
    start: Optional[str]
    end: str
    universe: str
    lookback_hours: List[int]
    rebalance_hours: int
    ranking_hour_utc: int
    positions: int
    exit_rank: Optional[int]  # None = never sell (used by the buy-and-hold benchmarks)
    initial_capital: float
    allocation: str
    max_allocation_pct: float
    leverage: float
    maintenance_margin_pct: float
    round_contracts: bool
    fee_rate: float
    gst_on_fees: float
    slippage_base: float
    slippage_impact_threshold_usd: float
    slippage_impact_rate: float
    funding_enabled: bool
    min_dollar_volume_24h: float
    min_traded_hours_24h: int
    max_stale_hours: int
    min_universe: int
    volume_participation_max: Optional[float]
    fill_delay_hours: int
    max_fill_delay_hours: int

    def __post_init__(self) -> None:
        if self.version not in VERSIONS:
            raise ValueError(f"unknown version: {self.version}")
        if self.allocation not in ("available_cash", "equity_share"):
            raise ValueError(f"unknown allocation: {self.allocation}")
        if self.universe not in ("crypto", "all"):
            raise ValueError(f"unknown universe: {self.universe}")
        if self.leverage < 1 or self.positions < 1 or self.rebalance_hours < 1:
            raise ValueError("leverage, positions and rebalance_hours must be at least 1")
        if self.exit_rank is not None and self.exit_rank < self.positions:
            raise ValueError("exit_rank must not be smaller than positions")

    @property
    def legs(self) -> List[tuple]:
        return VERSIONS[self.version]

    @property
    def slots(self) -> int:
        return self.positions * len(self.legs)

    @classmethod
    def load(cls, path: str = "config/momentum_rotation.yaml") -> "RotationConfig":
        return cls(**yaml.safe_load(Path(path).read_text()))


@dataclass
class Market:
    """Hourly history, one row per hour (stamped at the open), one column per coin."""

    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    usd: pd.DataFrame  # dollar volume
    funding: pd.DataFrame  # fraction of notional that a long pays for that hour; NaN = unknown
    contract_value: pd.Series

    @property
    def index(self) -> pd.DatetimeIndex:
        return self.close.index

    @cached_property
    def hourly_usd(self) -> np.ndarray:
        """Average hourly dollar volume of the 24 hours before each row."""
        return self.usd.fillna(0).rolling(24, min_periods=1).mean().shift(1).to_numpy()

    @classmethod
    def load(cls, root: Path, universe: str, end: str) -> "Market":
        folder, funding_folder = (
            root / "delta_crypto_data_1H_from_2024",
            root / "delta_funding_1H_from_2024",
        )
        products = pd.read_csv(folder / "_products.csv").set_index("symbol").sort_index()
        if universe == "crypto":
            products = products[
                ~products.description.fillna("").str.contains(NOT_CRYPTO, case=False)
            ]
        read = lambda p: pd.read_csv(p).pipe(
            lambda d: d.set_axis(pd.to_datetime(d.pop("time"), unit="s"))
        )
        candles = {
            s: read(folder / f"{s}_1h.csv")
            for s in products.index
            if (folder / f"{s}_1h.csv").exists()
        }
        funding = {
            s: read(funding_folder / f"{s}_1h.csv").funding_rate_pct_8h
            for s in candles
            if (funding_folder / f"{s}_1h.csv").exists()
        }
        first = min(d.index[0] for d in candles.values())
        grid = pd.date_range(first, pd.Timestamp(end) - HOUR, freq="h")
        frame = lambda col: pd.DataFrame({s: d[col] for s, d in candles.items()}).reindex(grid)
        close = frame("close")
        cv = products.contract_value.reindex(close.columns).astype(float)
        fund = pd.DataFrame(funding).reindex(index=grid, columns=close.columns) / 100 / 8
        return cls(
            frame("open"),
            frame("high"),
            frame("low"),
            close,
            frame("volume") * close * cv,
            fund,
            cv,
        )


@dataclass
class Signals:
    score: np.ndarray  # NaN where a coin may not be ranked
    raw_score: pd.DataFrame
    eligible: pd.DataFrame


def build_signals(market: Market, cfg: RotationConfig) -> Signals:
    raw = momentum_score(market.close, cfg.lookback_hours)
    ok = raw.notna() & eligibility(
        market.usd, cfg.min_dollar_volume_24h, cfg.min_traded_hours_24h, cfg.max_stale_hours
    )
    return Signals(raw.where(ok).to_numpy(), raw, ok)


def first_day(signals: Signals, min_universe: int) -> pd.Timestamp:
    """First 00:00 UTC after which at least ``min_universe`` coins qualified for 7 days in a row.

    The test starts after those 7 days, so the choice uses only what was known then.
    """
    count = signals.eligible.sum(axis=1)
    daily = count[count.index.hour == 0]
    return daily.index[int(np.argmax((daily.rolling(7).min() >= min_universe).to_numpy()))]


class RotationBacktest:
    """Runs one configuration. ``score`` (hours x coins) can be replaced for controls and benchmarks."""

    def __init__(self, market: Market, cfg: RotationConfig, score: np.ndarray, start: pd.Timestamp):
        self.cfg, self.score, self.index = cfg, score, market.index
        self.symbols = list(market.close.columns)
        self.o, self.hi, self.lo, self.c = (
            x.to_numpy() for x in (market.open, market.high, market.low, market.close)
        )
        self.usd = market.usd.fillna(0).to_numpy()
        self.hourly_usd = market.hourly_usd
        self.funding, self.cv = market.funding.to_numpy(), market.contract_value.to_numpy()
        has_bar = np.isfinite(self.c)
        self.last_bar = len(self.c) - 1 - np.argmax(has_bar[::-1], axis=0)
        self.t0 = int(self.index.get_loc(start)) + cfg.ranking_hour_utc

    def slip(self, notional: float) -> float:
        c = self.cfg
        return calculate_slippage_rate(
            notional, c.slippage_base, c.slippage_impact_threshold_usd, c.slippage_impact_rate
        )

    def run(self) -> Dict[str, Any]:
        cfg, T = self.cfg, len(self.index)
        fee = cfg.fee_rate * (1 + cfg.gst_on_fees)
        self.cash, self.held, self.trades = cfg.initial_capital, {}, []
        self.traded = np.zeros(T)
        exits: set = set()
        entries: Dict[int, tuple] = {}  # coin -> (score, rank, side)
        ranked_at = self.t0
        equity, exposure, count = np.full(T, np.nan), np.zeros(T), np.zeros(T, dtype=int)
        stats = {
            k: 0
            for k in (
                "rebalances",
                "entries",
                "entries_capped",
                "skipped_too_small",
                "skipped_no_trades",
                "missing_funding_hours",
                "retained",
                "retained_below_slots",
                "exits_ranked",
            )
        }
        history = []

        for t in range(self.t0, T):
            for c in [
                c for c in self.held if t > self.last_bar[c]
            ]:  # delisted: settle at the last price
                self._close(c, t, self.c[self.last_bar[c], c], 0.0, fee, "delisted")
                exits.discard(c)

            if (t - self.t0) % cfg.rebalance_hours == 0:
                stats["skipped_no_trades"] += len(entries)
                ranked = rank_coins(self.score[t]).tolist()
                kept, out, new, entries = [], [], [], {}
                for side, end in cfg.legs:
                    order = ranked if end == "strongest" else ranked[::-1]
                    held = [c for c, p in self.held.items() if p["side"] == side]
                    if cfg.exit_rank is None:
                        gone, add = [], [c for c in order if c not in held]
                        add = add[: cfg.positions - len(held)]
                    else:
                        gone, add = select(order, held, cfg.positions, cfg.exit_rank)
                    stay = [c for c in held if c not in gone]
                    stats["retained_below_slots"] += len(set(stay) - set(order[: cfg.positions]))
                    kept, out, new = kept + stay, out + gone, new + add
                    entries |= {c: (self.score[t, c], order.index(c) + 1, side) for c in add}
                stats["rebalances"] += 1
                stats["retained"] += len(kept)
                stats["exits_ranked"] += len(out)
                exits = set(out)
                ranked_at = t
                history.append((t, ranked, kept, out, new))

            if (exits or entries) and t >= ranked_at + cfg.fill_delay_hours:
                for c in [c for c in exits if self.usd[t, c] > 0]:
                    px = self.o[t, c]
                    self._close(c, t, px, self.slip(self.held[c]["units"] * px), fee, "rank")
                    exits.discard(c)
                late = t > ranked_at + cfg.fill_delay_hours + cfg.max_fill_delay_hours
                if late:
                    stats["skipped_no_trades"] += len(entries)
                    entries = {}
                # only cash already released is spent, so a late exit can never create leverage
                for c in list(entries):
                    if self.usd[t, c] > 0 and c not in self.held and len(self.held) < cfg.slots:
                        self._open(c, t, *entries.pop(c), fee, stats)

            for c in list(self.held):
                p, rate = self.held[c], self.funding[t, c]
                side = p["side"]
                # without leverage a long cannot lose more than its margin, but a short can
                if cfg.leverage > 1 or side < 0:
                    worst = self.lo[t, c] if side > 0 else self.hi[t, c]
                    left = p["margin"] + side * p["units"] * (worst - p["entry"]) - p["funding"]
                    if left <= cfg.maintenance_margin_pct / 100 * p["units"] * worst:
                        # shortcut: a liquidation loses the whole margin, as the exchange keeps the rest
                        price = p["entry"] - side * (p["margin"] - p["funding"]) / p["units"]
                        self._close(c, t, max(price, 0.0), 0.0, 0.0, "liquidated")
                        exits.discard(c)
                        continue
                if np.isfinite(self.c[t, c]):  # a missing candle keeps the last price
                    p["mark"] = self.c[t, c]
                if cfg.funding_enabled:
                    if np.isfinite(rate):
                        p["funding"] += side * p["units"] * p["mark"] * rate
                    else:
                        stats["missing_funding_hours"] += 1
            equity[t] = self._equity()
            exposure[t] = sum(p["units"] * p["mark"] for p in self.held.values()) / equity[t]
            count[t] = len(self.held)

        for c in list(self.held):
            self._close(
                c,
                T,
                self.held[c]["mark"],
                self.slip(self.held[c]["units"] * self.held[c]["mark"]),
                fee,
                "end of test",
            )
        equity[T - 1] = self.cash
        s = slice(self.t0, T)
        hourly = pd.DataFrame(
            {
                "equity": equity[s],
                "exposure": exposure[s],
                "positions": count[s],
                "traded": self.traded[s],
            },
            index=self.index[s],
        )
        trades = pd.DataFrame(self.trades)
        return {"hourly": hourly, "trades": trades, "history": history, "stats": stats}

    def _equity(self) -> float:
        return self.cash + sum(
            p["margin"] + p["side"] * p["units"] * (p["mark"] - p["entry"]) - p["funding"]
            for p in self.held.values()
        )

    def _open(
        self, c: int, t: int, score: float, rank: int, side: int, fee: float, stats: Dict[str, int]
    ) -> None:
        cfg, px, equity = self.cfg, self.o[t, c], self._equity()
        vacant = cfg.slots - len(self.held)
        share = self.cash / vacant if cfg.allocation == "available_cash" else equity / cfg.slots
        budget = min(self.cash, share, equity * cfg.max_allocation_pct / 100 / len(cfg.legs))
        notional = wanted = budget / (
            1 / cfg.leverage + fee
        )  # margin and fee both come from the budget
        if cfg.volume_participation_max:
            notional = min(notional, cfg.volume_participation_max * self.hourly_usd[t, c])
        slip = self.slip(notional)
        entry = px * (1 + side * slip)
        units = notional / entry
        if cfg.round_contracts:
            units = np.floor(units / self.cv[c] + 1e-9) * self.cv[c]
        if units <= 0:
            stats["skipped_too_small"] += 1
            return
        stats["entries"] += 1
        stats["entries_capped"] += notional < wanted
        paid = units * entry * fee
        margin = units * entry / cfg.leverage
        self.cash -= margin + paid
        self.traded[t] += units * entry
        self.held[c] = {
            "side": side,
            "units": units,
            "entry": entry,
            "raw": px,
            "margin": margin,
            "fee": paid,
            "funding": 0.0,
            "mark": px,
            "t": t,
            "score": score,
            "rank": rank,
        }

    def _close(self, c: int, t: int, px: float, slip: float, fee: float, reason: str) -> None:
        p = self.held.pop(c)
        side = p["side"]
        fill = px * (1 - side * slip)
        paid = p["units"] * fill * fee
        self.cash += p["margin"] + side * p["units"] * (fill - p["entry"]) - p["funding"] - paid
        self.traded[min(t, len(self.traded) - 1)] += p["units"] * fill
        gross = side * p["units"] * (px - p["raw"])
        slippage = side * p["units"] * (p["entry"] - p["raw"] + px - fill)
        net = gross - slippage - p["fee"] - paid - p["funding"]
        time = self.index[0] + HOUR * t
        entry_time = self.index[p["t"]]
        self.trades.append(
            {"symbol": self.symbols[c], "side": "long" if side > 0 else "short", "entry_time": entry_time, "exit_time": time, "hours": t - p["t"],
             "entry_price": p["entry"], "exit_price": fill, "units": p["units"], "notional": p["units"] * p["entry"],
             "entry_score": p["score"], "entry_rank": p["rank"], "gross_pnl": gross, "slippage": slippage,
             "fees": p["fee"] + paid, "funding": p["funding"], "net_pnl": net,
             "net_return_pct": net / p["margin"] * 100, "exit_reason": reason}
        )  # fmt: skip


def buy_and_hold(
    market: Market, cfg: RotationConfig, coins: List[str], start: pd.Timestamp, side: int = 1
) -> Dict[str, Any]:
    """Equal-dollar basket bought (or sold short, side -1) once and never changed, with the same fees, slippage and funding."""
    score = np.where(market.close.columns.isin(coins), 1.0, np.nan) * np.ones(
        (len(market.index), 1)
    )
    score[market.index != start] = np.nan
    basket = replace(
        cfg, version="long_strongest" if side > 0 else "short_strongest", positions=len(coins), exit_rank=None, max_allocation_pct=100.0, leverage=1.0, ranking_hour_utc=0,
        rebalance_hours=10**9, volume_participation_max=None, round_contracts=False, max_fill_delay_hours=48,
    )  # fmt: skip
    return RotationBacktest(market, basket, score, start).run()
