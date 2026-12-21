"""Funding accrual and volume-based size limits used by both backtest engines."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from backtest.market_costs import MarketCosts, _time_key, cap_contracts_by_volume

T0 = datetime(2026, 6, 1, 0, 0)


def hourly_funding(rate_pct_8h: float, hours: int = 48) -> MarketCosts:
    times = np.array([(T0 + timedelta(hours=h)).timestamp() for h in range(hours)])
    return MarketCosts(times, np.full(hours, rate_pct_8h / 100.0 / 8.0))


def test_long_pays_positive_funding_for_each_hour_held():
    mc = hourly_funding(0.08)  # 0.08% per 8h -> 0.01% per hour
    cost = mc.funding_cost("LONG", 1_000.0, T0, T0 + timedelta(hours=10))
    assert cost == pytest.approx(1_000.0 * 0.0001 * 10)


def test_short_receives_positive_funding():
    mc = hourly_funding(0.08)
    assert mc.funding_cost("SHORT", 1_000.0, T0, T0 + timedelta(hours=10)) == pytest.approx(-1.0)


def test_no_funding_data_costs_nothing():
    assert MarketCosts().funding_cost("LONG", 1_000.0, T0, T0 + timedelta(hours=5)) == 0.0


def test_build_reads_csv_and_averages_dollar_volume(tmp_path):
    hours = [int((T0 + timedelta(hours=h)).timestamp()) for h in range(4)]
    (tmp_path / "delta_funding_1H").mkdir()
    pd.DataFrame({"time": hours, "funding_rate_pct_8h": [0.08] * 4}).to_csv(
        tmp_path / "delta_funding_1H" / "TESTUSD_funding_1h.csv", index=False
    )
    raw = pd.DataFrame({"time": hours, "close": [2.0] * 4, "volume": [100, 100, 300, 300]})

    mc = MarketCosts.build("TESTUSD", raw, str(tmp_path), contract_value=10.0, lookback_bars=2)

    assert mc.has_funding
    # bar 3: mean of (300, 300) contracts * $2 * 10 = $6,000; 5% of it = $300
    assert mc.max_notional(_time_key(hours[3]), 0.05) == pytest.approx(300.0)
    assert mc.max_notional(_time_key(hours[3]), None) is None
    assert mc.max_notional("01-01-20 00:00", 0.05) is None  # unknown bar: no limit


def test_cap_keeps_even_size_for_partial_tp():
    # $300 limit at $10 x 1 per contract -> 30 contracts, already even
    assert cap_contracts_by_volume(100, 10.0, 1.0, 300.0, True) == 30
    # $310 -> 31 contracts -> rounded down to 30 for the 50% split
    assert cap_contracts_by_volume(100, 10.0, 1.0, 310.0, True) == 30


def test_cap_skips_trade_below_minimum_size():
    assert cap_contracts_by_volume(10, 10.0, 1.0, 15.0, True) == 0  # 1 contract < 2
    assert cap_contracts_by_volume(10, 10.0, 1.0, 15.0, False) == 1


def test_cap_leaves_small_orders_alone():
    assert cap_contracts_by_volume(4, 10.0, 1.0, 1_000.0, True) == 4
    assert cap_contracts_by_volume(4, 10.0, 1.0, None, True) == 4
