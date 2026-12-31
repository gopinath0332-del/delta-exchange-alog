"""The optional entry gate and deposits of the shared-wallet backtest engine."""

from datetime import datetime
from types import SimpleNamespace

import pytest

import backtest.portfolio_engine as pe
from core.config import BacktestingConfig, RiskManagementConfig


class Gate:
    def __init__(self, blocked=()):
        self.blocked, self.closed = blocked, []

    def allows(self, segment, wallet):
        return segment["symbol"] not in self.blocked

    def on_close(self, segment, net_pnl, wallet):
        self.closed.append((segment["symbol"], net_pnl, wallet))


@pytest.fixture
def batches(monkeypatch):
    config = SimpleNamespace(
        backtesting=BacktestingConfig(), risk_management=RiskManagementConfig(), settings={}
    )
    monkeypatch.setattr(pe, "get_config", lambda: config)
    monkeypatch.setattr(pe, "get_contract_value", lambda symbol: 0.01)
    monkeypatch.setattr(pe, "get_product_metadata", lambda symbol: {})
    trade = dict(type="LONG", status="CLOSED", entry_price=100.0, exit_price=110.0, entry_atr=2.0)
    trade |= dict(entry_time="01-06-26 00:00", exit_time="01-06-26 05:00")
    base = dict(timeframe="1h", leverage=5, enable_partial_tp=False, stop_loss_pct=0.25)
    return [{**base, "symbol": s, "raw_trades": [dict(trade)]} for s in ("AUSD", "BUSD")]


def test_open_gate_changes_nothing_and_sees_every_close(batches):
    gate = Gate()
    free = pe.SharedWalletPortfolioEngine(1000.0).run(batches)
    gated = pe.SharedWalletPortfolioEngine(1000.0, entry_gate=gate).run(batches)
    assert gated == free and free["total_exits"] == 2 and free["gated_entries"] == 0
    assert gate.closed[-1][2] == pytest.approx(free["final_wallet"])


def test_blocked_entry_is_never_opened(batches):
    result = pe.SharedWalletPortfolioEngine(1000.0, entry_gate=Gate({"AUSD"})).run(batches)
    assert result["gated_entries"] == 1
    assert [c["Symbol"] for c in result["per_coin"]] == ["BUSD"]


def test_deposit_sizes_later_entries_but_is_not_profit(batches):
    batches[1]["raw_trades"][0] |= dict(entry_time="03-06-26 00:00", exit_time="03-06-26 05:00")
    plain = pe.SharedWalletPortfolioEngine(1000.0).run(batches)
    topped = pe.SharedWalletPortfolioEngine(1000.0, deposits=[(datetime(2026, 6, 2), 1000.0)]).run(
        batches
    )
    profit = lambda r: {c["Symbol"]: c["NetPnL"] for c in r["per_coin"]}
    assert topped["total_invested"] == 2000.0
    assert topped["net_pnl"] == pytest.approx(sum(profit(topped).values()))
    assert topped["final_wallet"] == pytest.approx(2000.0 + topped["net_pnl"])
    assert profit(topped)["AUSD"] == profit(plain)["AUSD"]  # before the deposit
    assert profit(topped)["BUSD"] > 1.8 * profit(plain)["BUSD"]  # after it


def test_deposit_does_not_hide_a_drawdown(batches):
    for batch, day in zip(batches, ("01", "03")):
        batch["raw_trades"][0] |= dict(
            entry_time=f"{day}-06-26 00:00", exit_time=f"{day}-06-26 05:00", exit_price=95.0
        )
    plain = pe.SharedWalletPortfolioEngine(1000.0).run(batches)
    topped = pe.SharedWalletPortfolioEngine(1000.0, deposits=[(datetime(2026, 6, 2), 1000.0)]).run(
        batches
    )
    assert plain["max_dd_pct"] > 1
    assert topped["max_dd_pct"] == pytest.approx(plain["max_dd_pct"], rel=0.05)
