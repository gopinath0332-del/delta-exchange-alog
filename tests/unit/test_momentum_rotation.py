"""Momentum rotation (research backtest): score, ranking, retention, accounting and look-ahead."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from backtest.rotation_engine import (
    VERSIONS,
    Market,
    RotationBacktest,
    RotationConfig,
    build_signals,
    buy_and_hold,
)
from strategies.momentum_rotation import eligibility, momentum_score, rank_coins, select

CFG = replace(
    RotationConfig.load(), min_universe=1, round_contracts=False, max_allocation_pct=100.0
)
T0 = pd.Timestamp("2026-01-01")


def market(close: pd.DataFrame, usd: float = 1e6, funding: float = 0.0) -> Market:
    """Each hour opens at the previous close."""
    has = close.notna()
    opens = close.shift(1).fillna(close).where(has)
    return Market(
        open=opens,
        high=np.maximum(opens, close),
        low=np.minimum(opens, close),
        close=close,
        usd=has * usd,
        funding=close * 0 + funding,
        contract_value=pd.Series(1.0, index=close.columns),
    )


def random_market(days: int = 30, coins: int = 25, seed: int = 0) -> Market:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(T0, periods=days * 24, freq="h")
    steps = rng.normal(0, 0.02, (len(idx), coins))
    m = market(
        pd.DataFrame(np.exp(steps.cumsum(0)), idx, [f"C{i:02d}" for i in range(coins)]),
        funding=1e-5,
    )
    m.usd[:] = rng.exponential(2e5, m.usd.shape) * (rng.random(m.usd.shape) > 0.1)
    return m


def run(m: Market, cfg: RotationConfig = CFG, day: int = 3):
    return RotationBacktest(m, cfg, build_signals(m, cfg).score, T0 + pd.Timedelta(days=day)).run()


def test_score_is_average_of_the_five_returns():
    idx = pd.date_range(T0, periods=30, freq="h")
    close = pd.DataFrame({"A": 100.0}, index=idx)
    # price at the ranking is 110; earlier prices are set to give 3, 5, 7, 8 and 10 percent
    close.iloc[25] = 110.0
    for hours, pct in {4: 3, 8: 5, 12: 7, 16: 8, 24: 10}.items():
        close.iloc[25 - hours] = 110.0 / (1 + pct / 100)
    assert momentum_score(close, [4, 8, 12, 16, 24]).A.iloc[26] == pytest.approx(6.6)


def test_coin_with_less_than_24_hours_of_history_has_no_score():
    idx = pd.date_range(T0, periods=48, freq="h")
    close = pd.DataFrame({"NEW": np.where(np.arange(48) >= 10, 5.0, np.nan)}, index=idx)
    score = momentum_score(close, [4, 24]).NEW
    assert score.first_valid_index() == idx[10 + 24 + 1]  # 25 closed candles are needed


def test_illiquid_and_stale_coins_are_not_eligible():
    idx = pd.date_range(T0, periods=40, freq="h")
    usd = pd.DataFrame({"OK": 5000.0, "THIN": 100.0, "HALTED": 5000.0}, index=idx)
    usd.loc[idx[36:], "HALTED"] = 0.0
    last = eligibility(usd, 50_000, 18, 2).iloc[-1]
    assert last.to_dict() == {"OK": True, "THIN": False, "HALTED": False}


def test_ranking_is_descending_and_skips_missing_scores():
    assert rank_coins(np.array([1.0, np.nan, 5.0, -2.0, 5.0])).tolist() == [2, 4, 0, 3]


def test_retention_example_from_the_specification():
    exits, entries = select(list("AFGHIJKLMNBCDE"), list("ABCDE"), 5, 10)
    assert exits == list("BCDE")
    assert entries == list("FGHI")  # final portfolio A, F, G, H, I


def test_holding_inside_top_ten_but_outside_top_five_is_kept():
    exits, entries = select(list("ABCDEFGHIJK"), list("JKAB"), 5, 10)
    assert exits == ["K"]
    assert entries == ["C", "D"]  # J stays at rank 10, so only two slots are free


def test_fewer_coins_than_slots():
    assert select(list("AB"), [], 5, 10) == ([], ["A", "B"])


@pytest.mark.parametrize("version", VERSIONS)
def test_no_future_data_is_used(version):
    cfg = replace(CFG, version=version)
    m, day = random_market(), 15
    cut = T0 + pd.Timedelta(days=day)
    spoiled = random_market()
    for frame in (
        spoiled.open,
        spoiled.high,
        spoiled.low,
        spoiled.close,
        spoiled.usd,
        spoiled.funding,
    ):
        frame.loc[frame.index >= cut] *= np.random.default_rng(1).uniform(
            0.1, 9, frame.loc[frame.index >= cut].shape
        )
    a, b = run(m, cfg), run(spoiled, cfg)
    index = m.index.get_loc(cut)
    before = lambda r: [
        h for h in r["history"] if h[0] <= index
    ]  # includes the ranking at the cut itself
    assert before(a) == before(b)
    assert len(before(a)) == day - 3 + 1
    known = a["hourly"].index < cut
    pd.testing.assert_frame_equal(a["hourly"][known], b["hourly"][known])


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("leverage", [1.0, 3.0])
def test_accounting_adds_up_and_capital_is_never_overspent(leverage, version):
    m, cfg = random_market(), replace(CFG, leverage=leverage, version=version)
    r = run(m, cfg)
    trades, hourly = r["trades"], r["hourly"]
    assert len(trades) > 20
    final = hourly.equity.iloc[-1]
    assert final == pytest.approx(cfg.initial_capital + trades.net_pnl.sum())
    parts = trades.gross_pnl - trades.slippage - trades.fees - trades.funding
    assert np.allclose(parts, trades.net_pnl)
    assert hourly.positions.max() == cfg.slots
    # exposure may exceed the entry leverage only through losses, never at a purchase
    buys = trades.groupby("entry_time").notional.sum()
    assert (hourly.equity * leverage * 1.1).reindex(buys.index).ge(buys).all()
    if leverage == 1 and version == "long_strongest":  # a losing short grows, a long shrinks
        assert hourly.exposure.max() <= 1.0 + 1e-3


def test_late_exit_delays_the_replacement_instead_of_borrowing():
    idx = pd.date_range(T0, periods=24 * 5, freq="h")
    close = pd.DataFrame({"A": 1.0, "B": 1.0}, index=idx)
    close.loc[idx[60:], "A"] = 1.5  # A leads on day 3
    close.loc[idx[85:], "B"] = 3.0  # B leads on day 4
    m = market(close)
    m.usd.loc[idx[96:99], "A"] = 0.0  # A cannot be sold for three hours
    cfg = replace(CFG, positions=1, exit_rank=1)
    t = run(m, cfg)["trades"]
    assert t.symbol.tolist() == ["A", "B"]
    assert t.exit_time[0] == t.entry_time[1] == idx[99]


def test_delisted_holding_is_closed_at_its_last_price():
    idx = pd.date_range(T0, periods=24 * 6, freq="h")
    close = pd.DataFrame({"DEAD": np.linspace(1, 2, len(idx)), "B": 1.0}, index=idx)
    close.loc[idx[80:], "DEAD"] = np.nan
    t = run(market(close), replace(CFG, positions=1, exit_rank=1))["trades"].iloc[0]
    assert (t.symbol, t.exit_reason, t.exit_time) == ("DEAD", "delisted", idx[80])
    assert t.exit_price == pytest.approx(close.DEAD.iloc[79])


def test_missing_candle_while_holding_keeps_the_last_price():
    close = pd.DataFrame({"A": 1.0}, index=pd.date_range(T0, periods=24 * 5, freq="h"))
    close.iloc[80] = np.nan
    m = market(close)
    m.funding[:] = 1e-4  # funding is known although the candle is missing
    r = run(m, replace(CFG, positions=1, exit_rank=1))
    assert r["hourly"].equity.notna().all()
    assert np.isfinite(r["trades"].net_pnl).all()


def test_position_is_limited_by_volume_and_leaves_cash_idle():
    close = pd.DataFrame({"A": 1.0}, index=pd.date_range(T0, periods=24 * 5, freq="h"))
    r = run(market(close, usd=2_500.0), replace(CFG, positions=1, exit_rank=1))
    assert r["trades"].notional[0] == pytest.approx(0.05 * 2_500)
    assert r["stats"]["entries_capped"] == 1


def test_leveraged_position_is_liquidated():
    idx = pd.date_range(T0, periods=24 * 5, freq="h")
    close = pd.DataFrame({"A": 1.0}, index=idx)
    close.loc[idx[80:]] = 0.7
    t = run(market(close), replace(CFG, positions=1, exit_rank=1, leverage=5.0))["trades"].iloc[0]
    assert t.exit_reason == "liquidated"
    assert t.net_return_pct == pytest.approx(-100, abs=1)


def test_buy_and_hold_pays_costs_once_and_funding_every_hour():
    idx = pd.date_range(T0, periods=24 * 5, freq="h")
    close = pd.DataFrame({"A": 1.0, "B": 1.0}, index=idx)
    r = buy_and_hold(market(close, funding=1e-4), CFG, ["A", "B"], idx[48])
    t = r["trades"]
    assert len(t) == 2
    assert t.funding.sum() == pytest.approx(t.units.sum() * 1e-4 * 72)
    assert t.fees.sum() == pytest.approx(2 * 1000 * 0.0005 * 1.18, rel=0.01)


def test_short_weakest_picks_from_the_bottom_and_gains_when_price_falls():
    idx = pd.date_range(T0, periods=24 * 5, freq="h")
    close = pd.DataFrame(
        {"UP": np.linspace(1, 2, len(idx)), "DOWN": np.linspace(2, 1, len(idx))}, idx
    )
    cfg = replace(CFG, version="short_weakest", positions=1, exit_rank=1)
    t = run(market(close, funding=1e-5), cfg)["trades"].iloc[0]
    assert (t.symbol, t.side) == ("DOWN", "short")
    assert t.gross_pnl > 0 and t.net_pnl > 0
    assert t.funding < 0  # a short receives a positive rate
    assert (
        t.entry_price < close.DOWN.iloc[71] and t.exit_price > close.DOWN.iloc[-1]
    )  # slippage hurts


def test_short_is_liquidated_when_the_price_doubles():
    close = pd.DataFrame({"A": 1.0}, index=pd.date_range(T0, periods=24 * 5, freq="h"))
    close.iloc[80:] = 2.5
    r = run(market(close), replace(CFG, version="short_strongest", positions=1, exit_rank=1))
    t = r["trades"].iloc[0]
    assert t.exit_reason == "liquidated"
    assert t.net_return_pct == pytest.approx(-100, abs=1)
    assert r["hourly"].equity.min() >= 0


def test_two_sided_version_splits_the_money():
    m = random_market()
    r = run(m, replace(CFG, version="long_strongest_short_weakest"))
    first = r["trades"][r["trades"].entry_time == r["trades"].entry_time.min()]
    assert set(first.side) == {"long", "short"}
    assert first.notional.max() <= CFG.initial_capital / 10 * 1.001
