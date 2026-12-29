"""EMA trend strategy: long-only 50/100 cross above EMA 200, no stop, 2x leverage."""

import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import yaml

from core.trading import calculate_position_size, execute_strategy_signal, get_trade_config

SETTINGS = yaml.safe_load((Path(__file__).parents[2] / "config/settings.yaml").read_text())
VVV = {  # as it was traded live
    "symbol": "VVVUSD",
    "timeframe": "4h",
    "candle_type": "standard",
    "leverage": 2,
    "fractional_margin_cap": 0.07,
    "position_sizing_type": "atr",
    "atr_margin_multiplier": 2.0,
    "target_margin": 100,
}
CANDLE = 4 * 3600
T0 = 1_700_006_400  # a 4h boundary


@pytest.fixture(autouse=True)
def state_dir(tmp_path):
    with patch("core.persistence.get_state_dir", return_value=tmp_path):
        yield tmp_path


@pytest.fixture
def make():
    """Build a strategy; a second one for the same symbol is the bot after a restart."""
    risk = SimpleNamespace(
        enable_profit_milestones=True, profit_milestones=[{"pnl_pct": 50.0, "exit_pct": 0.5}]
    )
    fake = SimpleNamespace(settings=SETTINGS, risk_management=risk)
    with (
        patch("strategies.ema_trend_strategy.get_config", return_value=fake),
        patch("strategies.base_strategy.get_config", return_value=fake),
    ):
        from strategies.ema_trend_strategy import EMATrendStrategy

        yield lambda: EMATrendStrategy(symbol="VVVUSD")


@pytest.fixture
def strategy(make):
    return make()


def candles(n=4000, seed=6):
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.012, n)))
    return pd.DataFrame(
        {
            "time": T0 + CANDLE * np.arange(n),
            "open": close,
            "high": close * 1.004,
            "low": close * 0.996,
            "close": close,
        }
    )


def signal(strategy, df, i):
    """The signal while candle i + 1 is still forming, so candle i is the last closed one."""
    return strategy.check_signals(
        df.iloc[: i + 2], (T0 + CANDLE * (i + 1) + 600) * 1000, live_pos_data=None
    )[0]


def expected(df):
    """Slow, independent list of (candle, action)."""
    k = [2 / 51, 2 / 101, 2 / 201]
    ema, pos, out = [df.close[0]] * 3, 0, []
    for i, price in enumerate(df.close):
        was_below = ema[0] <= ema[1]
        ema = [e + a * (price - e) for e, a in zip(ema, k)]
        if pos and ema[0] < ema[1]:
            pos = 0
            out.append((i, "EXIT_LONG"))
        elif not pos and i >= 200 and was_below and ema[0] > ema[1] and price > ema[2]:
            pos = 1
            out.append((i, "ENTRY_LONG"))
    return out


def test_live_signals_match_an_independent_loop(strategy):
    df = candles()
    want, got = expected(df), []
    for i in range(200, len(df) - 1):
        action = signal(strategy, df, i)
        if action:
            got.append((i, action))
            strategy.update_position_state(action, 0, None, df.close[i])
    assert got == [w for w in want if w[0] < len(df) - 1] and len(got) > 20


def test_cross_below_trend_ema_is_skipped(strategy):
    df = candles(20000)
    fast, slow, trend = strategy._emas(df)
    crossed = (fast.shift() <= slow.shift()) & (fast > slow) & (df.index > 200)
    below = np.flatnonzero(crossed & (df.close <= trend))
    assert len(below) and all(signal(strategy, df, i) is None for i in below[:5])
    above = np.flatnonzero(crossed & (df.close > trend))
    assert signal(strategy, df, above[0]) == "ENTRY_LONG"


def test_exit_missed_while_bot_was_down_still_closes(strategy):
    df = candles()
    exit_at = next(i for i, a in expected(df) if a == "EXIT_LONG")
    strategy.reconcile_position(10, 100.0)  # restart: the position is adopted from the exchange
    assert signal(strategy, df, exit_at + 1) == "EXIT_LONG"


def test_failed_entry_is_retried_but_not_repeated_after_a_fill(strategy):
    df = candles()
    entry_at = next(i for i, a in expected(df) if a == "ENTRY_LONG")
    assert signal(strategy, df, entry_at) == "ENTRY_LONG"
    strategy.run_backtest(df.iloc[: entry_at + 1])  # the runner replays history every cycle
    strategy.current_position, strategy.active_trade = 0, None
    assert signal(strategy, df, entry_at) == "ENTRY_LONG"  # order had failed
    strategy.update_position_state("ENTRY_LONG", 0, None, 101.0)
    assert strategy.entry_price == 101.0
    strategy.reconcile_position(0, 0.0)  # closed on the exchange in the same candle
    assert strategy.current_position == 0 and signal(strategy, df, entry_at) is None


def test_warmup_replay_gives_the_same_trades(strategy):
    df = candles()
    strategy.run_backtest(df)
    assert len(strategy.trades) == sum(a == "EXIT_LONG" for _, a in expected(df))


def test_too_little_history_gives_no_signal(strategy):
    assert signal(strategy, candles(150), 148) is None


def test_no_stop_and_no_milestone(strategy):
    strategy.current_position, strategy.entry_price = 1, 100.0
    assert strategy.check_profit_milestones(500.0) == (None, "")
    assert strategy.initial_sl_price is None and getattr(strategy, "stop_loss_pct", None) is None


def test_not_in_the_live_portfolio():
    # The user removed it on 2026-12-29; ema_supertrend still builds on this class.
    assert "ema_trend" not in SETTINGS["multi_coin"]
    assert "VVVUSD" not in [
        c["symbol"] for s in SETTINGS["multi_coin"].values() for c in s["symbols"]
    ]
    assert SETTINGS["strategies"]["ema_trend"]["historical_days"] * 6 >= 1000


def run_one_cycle(strategy, df, position=None):
    """One cycle of the real live loop, with a fake exchange and fake order execution."""
    from core.runner import run_strategy_terminal

    df = df.copy()
    forming = int(time.time()) // CANDLE * CANDLE
    df["time"] += forming - df["time"].iloc[-1]
    client = MagicMock()
    client.get_products.return_value = [{"symbol": "VVVUSD", "id": 1, "tick_size": "0.001"}]
    client.get_positions.return_value = [position] if position else []
    client.get_historical_candles.return_value = df.to_dict("records")
    trade = {"enabled": True, "leverage": 2, "order_size": 1, "target_margin": 100.0}
    done = {"success": True, "execution_price": 101.0, "trade_id": "T1"}
    sleeps = lambda seconds: None if seconds <= 2 else (_ for _ in ()).throw(KeyboardInterrupt)
    with (
        patch("strategies.ema_trend_strategy.EMATrendStrategy", return_value=strategy),
        patch("core.runner.get_trade_config", return_value=trade),
        patch("core.runner.execute_strategy_signal", return_value=done) as execute,
        patch("core.runner.time.sleep", side_effect=sleeps),
        patch("socket.create_connection"),
    ):
        run_strategy_terminal(
            config=SimpleNamespace(settings=SETTINGS, default_historical_days=30),
            strategy_name="ema_trend",
            symbol="VVVUSD",
            mode="live",
            candle_type="standard",
            timeframe="4h",
            shared_client=client,
            shared_notifier=MagicMock(),
            prefetched_wallet_balance_str="N/A",
            symbol_settings=VVV,
        )
    return client, execute


def entry_candles():
    df = candles()
    entry_at = next(i for i, a in expected(df) if a == "ENTRY_LONG" and i > 1000)
    return df.iloc[: entry_at + 2]


def test_runner_starts_it_and_sends_the_entry(strategy):
    client, execute = run_one_cycle(strategy, entry_candles())
    order = execute.call_args.kwargs
    assert order["action"] == "ENTRY_LONG" and order["atr"] > 0
    assert order["sizing_config"]["leverage"] == 2 and not order["enable_partial_tp"]
    assert order["stop_loss_price"] is None and order["stop_loss_pct"] is None
    assert strategy.current_position == 1 and strategy.trade_id == "T1"
    assert strategy.entry_price == 101.0
    asked = client.get_historical_candles.call_args.kwargs
    assert asked["end"] - asked["start"] == 180 * 86400


def test_restart_keeps_the_open_trade(make):
    df, before, after = entry_candles(), make(), make()
    run_one_cycle(before, df)
    before.update_excursions(50.0)
    before.update_excursions(300.0)
    before.reconcile_position(5, 101.0)  # every cycle saves
    position = {"product_id": 1, "size": "5", "entry_price": "101"}
    _, execute = run_one_cycle(after, df, position)
    execute.assert_not_called()
    assert (after.current_position, after.trade_id, after.entry_price) == (1, "T1", 101.0)
    assert (after.min_price_seen, after.max_price_seen) == (50.0, 300.0)


def test_position_closed_while_down_is_reported_once(make, state_dir):
    df, before, after = entry_candles(), make(), make()
    run_one_cycle(before, df)
    _, execute = run_one_cycle(after, df)  # the exchange is flat now
    execute.assert_called_once()  # reported, and no second entry on the same candle
    call = execute.call_args.kwargs
    assert call["action"] == "EXIT_LONG" and call["is_reconciliation"] and call["trade_id"] == "T1"
    assert after.current_position == 0 and not list(state_dir.iterdir())
    assert after.reconcile_position(0, 0.0) == (None, "")


def test_exit_clears_the_saved_trade(strategy, state_dir):
    strategy.update_position_state("ENTRY_LONG", 0, None, 100.0)
    assert len(list(state_dir.iterdir())) == 1
    strategy.update_position_state("EXIT_LONG", 0, None, 120.0)
    assert not list(state_dir.iterdir()) and strategy.trade_id is None


def test_real_config_gives_2x_and_a_capped_size():
    from core.config import RiskManagementConfig

    fake = SimpleNamespace(
        settings=SETTINGS, risk_management=RiskManagementConfig(**SETTINGS["risk_management"])
    )
    with patch("core.config.get_config", return_value=fake):
        cfg = get_trade_config("VVVUSD", sizing_config=VVV)
        assert get_trade_config("VVVUSD")["leverage"] == 2  # the fallback path too
    assert (cfg["leverage"], cfg["fractional_margin_cap"], cfg["risk_pct"]) == (2, 0.07, 0.015)
    assert (cfg["sizing_method"], cfg["atr_multiplier"], cfg["max_margin_usd"]) == (
        "fractional",
        2.0,
        1000.0,
    )

    def size(atr):
        return calculate_position_size(
            target_margin=cfg["target_margin"],
            price=32.0,
            leverage=cfg["leverage"],
            contract_value=1.0,
            sizing_type=cfg["sizing_type"],
            atr=atr,
            atr_multiplier=cfg["atr_multiplier"],
            atr_margin_cap_multiplier=cfg["atr_margin_cap_multiplier"],
            sizing_method=cfg["sizing_method"],
            equity=1000.0,
            risk_pct=cfg["risk_pct"],
            fractional_margin_cap=cfg["fractional_margin_cap"],
            max_margin_usd=cfg["max_margin_usd"],
        )[0]

    assert size(2.5) == 3  # 15 / (2 x 2.5)
    assert size(0.1) == 4  # capped: $140 of position at $32


@pytest.mark.parametrize("stop_loss_pct, placed", [(None, False), (0.25, True)])
def test_entry_without_stop_needs_the_leverage_set(stop_loss_pct, placed):
    client, notifier = MagicMock(), MagicMock()
    client.get_ticker.return_value = {"close": "1.0"}
    client.get_positions.return_value = []
    client.get_wallet_balance.return_value = {
        "result": [{"asset_symbol": "USD", "balance": "1000"}]
    }
    client.set_leverage.side_effect = Exception("timeout")
    client.place_order.return_value = {"id": 1, "avg_fill_price": "1.0"}
    trade = {
        "order_size": 1,
        "leverage": 2,
        "enabled": True,
        "base_asset": "TEST",
        "target_margin": 100.0,
        "sizing_method": "fractional",
        "settlement_asset": "USD",
    }
    with (
        patch("core.trading.get_trade_config", return_value=trade),
        patch("core.trading.journal_trade"),
        patch("core.trading.time.sleep"),
    ):
        res = execute_strategy_signal(
            client=client,
            notifier=notifier,
            symbol="TESTUSD",
            action="ENTRY_LONG",
            price=1.0,
            market_price=1.0,
            rsi=None,
            reason="Cross",
            mode="live",
            strategy_name="ema_trend",
            atr=0.05,
            stop_loss_pct=stop_loss_pct,
            product={"id": 123, "symbol": "TESTUSD", "contract_value": "1.0", "tick_size": "0.001"},
        )
    assert res["success"] is placed and client.place_order.called is placed
    if placed:
        client.place_bracket_order.assert_called_once()
    else:
        assert notifier.send_error.call_args.args[0] == "Entry Skipped: TESTUSD"
