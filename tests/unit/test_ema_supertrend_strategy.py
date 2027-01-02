"""EMA + Supertrend: long and short, half out at a target, no stop, one exit blocks the rest of the UTC day."""

import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import yaml

from core.trading import calculate_position_size, get_trade_config

SETTINGS = yaml.safe_load((Path(__file__).parents[2] / "config/settings.yaml").read_text())
CFG = SETTINGS["strategies"]["ema_supertrend"]
COINS = [  # as traded live from 2026-12-29 to 2027-01-02
    {"symbol": "ENAUSD", "timeframe": "2h", "candle_type": "standard", "leverage": 2},
    {"symbol": "SUIUSD", "timeframe": "4h", "candle_type": "standard", "leverage": 1},
]
for coin in COINS:
    coin |= {"fractional_margin_cap": 0.07, "position_sizing_type": "atr"}
    coin |= {"atr_margin_multiplier": 2.0, "target_margin": 100}
CANDLE = 2 * 3600
DAY = 86400
T0 = 1_699_920_000  # 00:00 UTC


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
        patch("strategies.ema_supertrend_strategy.get_config", return_value=fake),
        patch("strategies.base_strategy.get_config", return_value=fake),
    ):
        from strategies.ema_supertrend_strategy import EMASupertrendStrategy

        def build():
            s = EMASupertrendStrategy("ENAUSD")
            s.timeframe = "2h"
            return s

        yield build


@pytest.fixture
def strategy(make):
    return make()


def candles(n=4000, seed=3):
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.012, n)))
    before = np.r_[100, close[:-1]]
    return pd.DataFrame(
        {
            "time": T0 + CANDLE * np.arange(n),
            "open": before,
            "high": np.maximum(before, close) * 1.004,
            "low": np.minimum(before, close) * 0.996,
            "close": close,
        }
    )


def expected(df):
    """Slow, independent list of (candle, action, ATR), written from the Pine file."""
    h, l, c, n = df.high.tolist(), df.low.tolist(), df.close.tolist(), len(df)
    tr = [h[0] - l[0]] + [
        max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)
    ]

    def slow(src, k, alpha):
        out = [None] * (k - 1) + [sum(src[:k]) / k]
        for x in src[k:]:
            out.append(alpha * x + (1 - alpha) * out[-1])
        return out

    e200, e20, e50 = (slow(c, k, 2 / (k + 1)) for k in (200, 20, 50))
    a10, a20 = slow(tr, 10, 1 / 10), slow(tr, 20, 1 / 20)
    up = dn = None
    bullish, was, pos, closed_day, out = False, 0, 0, -1, []
    for i in range(9, n):
        mid = (h[i] + l[i]) / 2
        u, d = mid + 13 * a10[i], mid - 13 * a10[i]
        if up is not None:
            d = d if d > dn or c[i - 1] < dn else dn
            u = u if u < up or c[i - 1] > up else up
            bullish = c[i] >= d if bullish else c[i] > u
        up, dn = u, d
        if i < 219:
            continue
        steep = abs(e200[i] - e200[i - 20]) >= 0.5 * a20[i]
        buy = steep and c[i] > e200[i] and bullish and e20[i] > e50[i]
        sell = steep and c[i] < e200[i] and not bullish and e20[i] < e50[i]
        now = 1 if buy else -1 if sell else 0
        if pos == 1 and c[i] < e200[i] and not bullish or pos == -1 and c[i] > e200[i] and bullish:
            out.append((i, "EXIT_LONG" if pos == 1 else "EXIT_SHORT", a10[i]))
            pos, closed_day = 0, (T0 + CANDLE * (i + 1)) // DAY
        elif not pos and now and now == was and (T0 + CANDLE * i) // DAY != closed_day:
            pos = now
            out.append((i, "ENTRY_LONG" if now == 1 else "ENTRY_SHORT", a10[i]))
        was = now
    return out


def signal(strategy, df, i, price=None):
    """The signal while candle i + 1 is still forming, so candle i is the last closed one."""
    seen = df.iloc[: i + 2].copy()
    if price is not None:
        seen.iloc[-1, seen.columns.get_loc("close")] = price
    return strategy.check_signals(seen, (T0 + CANDLE * (i + 1) + 600) * 1000)[0]


def first(df, action):
    return next((i, atr) for i, a, atr in expected(df) if a == action and i > 300)


def test_live_signals_match_an_independent_loop(strategy):
    df = candles()
    want, got = expected(df), []
    for i in range(220, len(df) - 1):
        action = signal(strategy, df, i)
        if action == "PARTIAL_EXIT":
            strategy.update_position_state(action, 0, None, df.close[i])
        elif action:
            got.append((i, action))
            strategy.update_position_state(action, (T0 + CANDLE * (i + 1)) * 1000, None, 1.0)
            strategy.tp_level = None
    assert got == [(i, a) for i, a, _ in want if i < len(df) - 1]
    assert {a for _, a in got} == {"ENTRY_LONG", "ENTRY_SHORT", "EXIT_LONG", "EXIT_SHORT"}
    assert len(got) > 10


@pytest.mark.parametrize("action, side", [("ENTRY_LONG", 1), ("ENTRY_SHORT", -1)])
def test_half_closes_once_at_the_target(strategy, action, side):
    df = candles()
    i, atr = first(df, action)
    assert signal(strategy, df, i) == action
    strategy.update_position_state(action, 0, None, 100.0)
    assert strategy.current_position == side and strategy.entry_price == 100.0
    assert strategy.tp_level == pytest.approx(100.0 + side * 5.5 * atr)
    assert signal(strategy, df, i, strategy.tp_level - side * 0.01) is None
    beyond = strategy.tp_level + side * 0.01
    assert signal(strategy, df, i, beyond) == "PARTIAL_EXIT"  # and again until an order worked
    assert signal(strategy, df, i, beyond) == "PARTIAL_EXIT"
    strategy.update_position_state("PARTIAL_EXIT", 0, None, beyond)
    assert signal(strategy, df, i, beyond) is None and strategy.current_position == side
    assert strategy.trades[-1]["status"] == "PARTIAL" and strategy.trades[-1]["points"] > 0


def test_full_exit_comes_before_the_target(strategy):
    df = candles()
    i, _ = first(df, "EXIT_LONG")
    strategy.current_position, strategy.tp_level = 1, 1.0
    assert signal(strategy, df, i) == "EXIT_LONG"


def test_failed_entry_is_retried(strategy):
    df = candles()
    i, _ = first(df, "ENTRY_LONG")
    assert signal(strategy, df, i) == "ENTRY_LONG" == signal(strategy, df, i)


def test_no_entry_on_the_day_of_an_exit_even_after_a_restart(make):
    df, s = candles(), make()
    i, _ = first(df, "ENTRY_SHORT")
    day = (T0 + CANDLE * i) // DAY
    s.current_position = 1
    s.update_position_state("EXIT_LONG", day * DAY * 1000, None, 100.0)
    s.reconcile_position(0, 0.0)  # runs every cycle and must keep the block
    after = make()
    assert (after.current_position, after.closed_day) == (0, day)
    assert signal(after, df, i) is None
    after.closed_day = day - 1
    assert signal(after, df, i) == "ENTRY_SHORT"


def test_adopted_position_has_no_target_but_still_exits(strategy):
    df = candles()
    strategy.tp_level = 1.0
    assert strategy.reconcile_position(-10, 100.0) == (None, "")
    assert strategy.tp_level is None and strategy.current_position == -1
    i, _ = first(df, "EXIT_SHORT")
    assert signal(strategy, df, i) == "EXIT_SHORT"


def test_replay_gives_the_same_trades_and_leaves_the_live_trade_alone(strategy):
    df = candles()
    live = dict(
        current_position=-1, tp_level=5.0, partial_exit_done=True, closed_day=7, entry_price=9.0
    )
    vars(strategy).update(live)
    strategy.run_backtest(df)
    closed = [t for t in strategy.trades if t["status"] == "CLOSED"]
    assert len(closed) == sum(a.startswith("EXIT") for _, a, _ in expected(df))
    assert any(t["status"] == "PARTIAL" for t in strategy.trades)
    assert {k: getattr(strategy, k) for k in live} == live


def test_too_little_history_gives_no_signal(strategy):
    df = candles(150)
    assert signal(strategy, df, 148) is None
    strategy.run_backtest(df)
    assert strategy.trades == []


def test_no_stop_and_no_milestone(strategy):
    strategy.current_position, strategy.entry_price = 1, 100.0
    assert strategy.check_profit_milestones(500.0) == (None, "")
    assert strategy.initial_sl_price is None and getattr(strategy, "stop_loss_pct", None) is None


def test_disabled_but_settings_kept():
    # The user disabled it on 2027-01-02. The bot skips a strategy with an empty coin list.
    assert SETTINGS["multi_coin"]["ema_supertrend"]["symbols"] == []
    # No stop: with more leverage a move seen in the backtest would have liquidated the position.
    got = {c: SETTINGS["single_coin"][c]["leverage"] for c in ("ENA", "SUI")}
    assert got == {"ENA": 2, "SUI": 1}
    assert (CFG["supertrend_factor"], CFG["atr_mult_tp"]) == (13.0, 5.5)
    # The client pages wrongly from 2,000 candles on; SUI needs about 900 for exact signals.
    assert 900 <= CFG["historical_days"] * 24 / 4 and CFG["historical_days"] * 24 / 2 < 1990


def test_no_coin_is_in_two_strategies():
    live = [c["symbol"] for s in SETTINGS["multi_coin"].values() for c in s["symbols"]]
    assert len(live) == len(set(live))


def test_real_config_gives_the_leverage_and_an_even_capped_size():
    from core.config import RiskManagementConfig

    fake = SimpleNamespace(
        settings=SETTINGS, risk_management=RiskManagementConfig(**SETTINGS["risk_management"])
    )
    with patch("core.config.get_config", return_value=fake):
        for coin, price, most in zip(COINS, (0.13, 0.6), (140, 70)):  # $1,000 wallet
            cfg = get_trade_config(coin["symbol"], sizing_config=coin)
            assert get_trade_config(coin["symbol"])["leverage"] == cfg["leverage"]
            size, _ = calculate_position_size(
                target_margin=cfg["target_margin"],
                price=price,
                leverage=cfg["leverage"],
                contract_value=1.0,
                enable_partial_tp=True,
                sizing_type=cfg["sizing_type"],
                atr=price * 0.02,
                atr_multiplier=cfg["atr_multiplier"],
                atr_margin_cap_multiplier=cfg["atr_margin_cap_multiplier"],
                sizing_method=cfg["sizing_method"],
                equity=1000.0,
                risk_pct=cfg["risk_pct"],
                fractional_margin_cap=cfg["fractional_margin_cap"],
                max_margin_usd=cfg["max_margin_usd"],
            )
            assert size % 2 == 0 and most - 2 < size * price <= most


def run_one_cycle(strategy, df, position=None):
    """One cycle of the real live loop, with a fake exchange and fake order execution."""
    from core.runner import run_strategy_terminal

    df = df.copy()
    df["time"] += int(time.time()) // CANDLE * CANDLE - df["time"].iloc[-1]
    client = MagicMock()
    client.get_products.return_value = [{"symbol": "ENAUSD", "id": 1, "tick_size": "0.001"}]
    client.get_positions.return_value = [position] if position else []
    client.get_historical_candles.return_value = df.to_dict("records")
    trade = {"enabled": True, "leverage": 2, "order_size": 1, "target_margin": 100.0}
    done = {"success": True, "execution_price": 101.0, "trade_id": "T1"}
    sleeps = lambda seconds: None if seconds <= 2 else (_ for _ in ()).throw(KeyboardInterrupt)
    with (
        patch("strategies.ema_supertrend_strategy.EMASupertrendStrategy", return_value=strategy),
        patch("core.runner.get_trade_config", return_value=trade),
        patch("core.runner.execute_strategy_signal", return_value=done) as execute,
        patch("core.runner.logger") as log,
        patch("core.runner.time.sleep", side_effect=sleeps),
        patch("socket.create_connection"),
    ):
        run_strategy_terminal(
            config=SimpleNamespace(settings=SETTINGS, default_historical_days=30),
            strategy_name="ema_supertrend",
            symbol="ENAUSD",
            mode="live",
            candle_type="standard",
            timeframe="2h",
            shared_client=client,
            shared_notifier=MagicMock(),
            prefetched_wallet_balance_str="N/A",
            symbol_settings=COINS[0],
        )
    assert not log.error.called, log.error.call_args
    return client, execute


def entry_candles(action="ENTRY_SHORT"):
    df = candles()
    i, atr = first(df, action)
    return df.iloc[: i + 2], atr


def test_runner_sends_a_short_with_a_target_below_the_fill(strategy):
    df, atr = entry_candles()
    client, execute = run_one_cycle(strategy, df)
    order = execute.call_args.kwargs
    assert order["action"] == "ENTRY_SHORT" and order["enable_partial_tp"]
    assert order["atr"] == pytest.approx(atr)
    assert order["stop_loss_price"] is None and order["stop_loss_pct"] is None
    assert strategy.current_position == -1 and strategy.trade_id == "T1"
    assert strategy.tp_level == pytest.approx(101.0 - 5.5 * atr)
    asked = client.get_historical_candles.call_args.kwargs
    assert asked["end"] - asked["start"] == 160 * DAY


def test_partial_is_not_sent_again_after_a_restart(make):
    df, _ = entry_candles()
    before, after = make(), make()
    run_one_cycle(before, df)
    target = before.tp_level
    df = df.copy()
    df.iloc[-1, df.columns.get_loc("close")] = target * 0.99
    position = {"product_id": 1, "size": "-6", "entry_price": "101"}
    after._load_from_disk()
    _, execute = run_one_cycle(after, df, position)
    assert execute.call_args.kwargs["action"] == "PARTIAL_EXIT"
    last = make()
    assert last.partial_exit_done and last.tp_level == target and last.trade_id == "T1"
    _, execute = run_one_cycle(last, df, {**position, "size": "-3"})
    execute.assert_not_called()
    assert last.current_position == -1 and last.partial_exit_done and last.tp_level == target


def test_a_manual_close_is_reported_and_not_bought_back(make):
    df, _ = entry_candles()
    run_one_cycle(make(), df)
    after = make()
    _, execute = run_one_cycle(after, df)  # flat on the exchange, and the signal still holds
    execute.assert_called_once()
    call = execute.call_args.kwargs
    assert call["action"] == "EXIT_SHORT" and call["is_reconciliation"] and call["trade_id"] == "T1"
    assert after.current_position == 0 and after.closed_day is not None
    _, execute = run_one_cycle(make(), df)  # and still blocked after another restart
    execute.assert_not_called()
