"""
True chronological shared-wallet portfolio backtest engine.

Models all portfolio symbols against one shared wallet with:
- Locked margin tracking across concurrent open positions
- Available free-margin enforcement (max_portfolio_margin_pct)
- Hard per-trade margin cap (max_margin_usd)
- Size-dependent slippage & per-symbol taker commission
- Historical funding on open positions and a position-size limit vs. bar dollar volume
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from core.config import get_config
from core.logger import get_logger
from core.trading import calculate_position_size, get_contract_value, get_product_metadata
from backtest.engine import apply_slippage, calculate_slippage_rate
from backtest.market_costs import cap_contracts_by_volume

logger = get_logger(__name__)


def _parse_dt(ts_str: Any) -> datetime:
    if isinstance(ts_str, datetime):
        return ts_str
    clean = str(ts_str).split(" (")[0].strip()
    return datetime.strptime(clean, "%d-%m-%y %H:%M")


def assign_backtest_ids(raw_trades: List[Dict[str, Any]]) -> None:
    """Assign stable _backtest_id per logical trade (matching BacktestEngine.run)."""
    next_id = 0
    partial_pending: Dict[str, int] = {}
    for t in raw_trades:
        pair_key = f"{t.get('type', '')}_{t.get('entry_time', '')}"
        is_partial = t.get("status") == "PARTIAL" or "MILESTONE" in str(t.get("status", ""))
        if is_partial:
            if pair_key not in partial_pending:
                t["_backtest_id"] = next_id
                partial_pending[pair_key] = next_id
                next_id += 1
            else:
                t["_backtest_id"] = partial_pending[pair_key]
        elif pair_key in partial_pending:
            t["_backtest_id"] = partial_pending.pop(pair_key)
        else:
            t["_backtest_id"] = next_id
            next_id += 1


class SharedWalletPortfolioEngine:
    """Simulates multi-coin execution against a single shared wallet and locked margin pool."""

    def __init__(
        self,
        initial_wallet: float = 1000.0,
        sizing_method: str = "fractional",
        fixed_target_margin: float = 100.0,
        entry_gate: Optional[Any] = None,
        deposits: Optional[List[Tuple[datetime, float]]] = None,
    ):
        # entry_gate (research only): allows(segment, wallet) -> bool before each entry,
        # on_close(segment, net_pnl, wallet) after each exit. None = every entry is allowed.
        self.entry_gate = entry_gate
        # deposits (research only): (time, USD) added during the run, never counted as profit
        self.deposits = deposits or []
        self.initial_wallet = initial_wallet
        self.sizing_method = sizing_method
        self.fixed_target_margin = fixed_target_margin
        self.config = get_config()
        self.bt_config = self.config.backtesting
        self.rm_config = self.config.risk_management

    def run(self, coin_trade_batches: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Execute chronological shared-wallet simulation.

        Args:
            coin_trade_batches: List of dicts with keys:
                symbol, timeframe, leverage, enable_partial_tp, stop_loss_pct, raw_trades and,
                optionally, market_costs (backtest.market_costs.MarketCosts).
        """
        risk_pct = getattr(self.rm_config, "risk_pct_per_trade", 0.015)
        frac_cap = getattr(self.rm_config, "fractional_margin_cap", 0.07)
        atr_mult = getattr(self.rm_config, "atr_margin_multiplier", 2.0)
        atr_cap_mult = getattr(self.rm_config, "atr_margin_cap_multiplier", 1.0)
        max_margin_usd = getattr(self.rm_config, "max_margin_usd", None)
        max_port_margin_pct = getattr(self.rm_config, "max_portfolio_margin_pct", 0.80)

        slip_base = getattr(self.bt_config, "slippage_base", 0.0)
        slip_thresh = getattr(self.bt_config, "slippage_impact_threshold_usd", 2500.0)
        slip_impact = getattr(self.bt_config, "slippage_impact_rate", 0.0)
        funding_enabled = getattr(self.bt_config, "funding_enabled", False)
        participation = getattr(self.bt_config, "volume_participation_max", None)

        segments: List[Dict[str, Any]] = []
        comm_rates: Dict[str, float] = {}

        for batch in coin_trade_batches:
            sym = batch["symbol"]
            if sym not in comm_rates:
                meta = get_product_metadata(sym)
                comm_rates[sym] = meta.get("taker_commission_rate", self.bt_config.commission)

            raw_trades = batch["raw_trades"]
            assign_backtest_ids(raw_trades)

            for t in raw_trades:
                if (
                    t["status"] not in ["CLOSED", "PARTIAL", "TRAIL STOP", "CHANNEL EXIT", "PNL EXIT"]
                    and not ("exit_price" in t and t["exit_price"])
                    and "MILESTONE" not in str(t.get("status", ""))
                ):
                    continue
                entry_price = float(t["entry_price"])
                exit_price = float(t["exit_price"]) if t.get("exit_price") and t["exit_price"] != "-" else entry_price
                if exit_price == entry_price:
                    continue

                segments.append({
                    "symbol": sym,
                    "timeframe": batch["timeframe"],
                    "leverage": batch["leverage"],
                    "enable_partial_tp": batch["enable_partial_tp"],
                    "stop_loss_pct": batch["stop_loss_pct"],
                    "market_costs": batch.get("market_costs"),
                    "entry_time": t["entry_time"],
                    "trade_key": (sym, t["_backtest_id"]),
                    "type": t["type"],
                    "status": t.get("status", "CLOSED"),
                    "dt_entry": _parse_dt(t["entry_time"]),
                    "dt_exit": _parse_dt(t["exit_time"]),
                    "entry_price": entry_price,
                    "exit_price": exit_price,
                    "entry_atr": float(t.get("entry_atr", 0.0) or 0.0),
                    "exit_pct": float(t["exit_pct"]) if "exit_pct" in t else (0.5 if t["status"] == "PARTIAL" else 1.0),
                })

        trades_by_key: Dict[Any, List[Dict[str, Any]]] = {}
        for seg in segments:
            trades_by_key.setdefault(seg["trade_key"], []).append(seg)

        # Sort EXIT (0) before ENTRY (1) on identical timestamps so freed margin is available
        events = []
        for tkey, segs in trades_by_key.items():
            first = segs[0]
            events.append((first["dt_entry"], 1, "ENTRY", tkey, first))
            for seg in segs:
                events.append((seg["dt_exit"], 0, "EXIT", tkey, seg))
        events += [(when, 0, "DEPOSIT", None, amount) for when, amount in self.deposits]
        events.sort(key=lambda x: (x[0], x[1]))

        wallet = self.initial_wallet
        peak_wallet = self.initial_wallet
        max_dd_pct = 0.0
        locked_margin = 0.0
        max_locked_margin = 0.0
        max_trade_margin_seen = 0.0

        active_positions: Dict[Any, Dict[str, Any]] = {}
        total_entries = 0
        skipped_entries = 0
        gated_entries = 0
        capped_entries = 0
        volume_capped_entries = 0
        volume_skipped_entries = 0
        total_funding = 0.0
        closed_records: List[Dict[str, Any]] = []

        for dt, _, ev_type, tkey, data in events:
            if ev_type == "DEPOSIT":
                # The peak grows by the same share, so new money cannot hide or shrink a drawdown
                peak_wallet *= (wallet + data) / wallet if wallet > 0 else 1.0
                wallet += data
            elif ev_type == "ENTRY":
                total_entries += 1
                if self.entry_gate is not None and not self.entry_gate.allows(data, wallet):
                    gated_entries += 1
                    continue
                sym = data["symbol"]
                cv = get_contract_value(sym)
                lev = data["leverage"]
                price = data["entry_price"]
                atr = data["entry_atr"]
                enable_ptp = data["enable_partial_tp"]

                max_total_locked = wallet * max_port_margin_pct
                available_room = max(0.0, max_total_locked - locked_margin)
                if available_room <= 0.0:
                    skipped_entries += 1
                    continue

                if self.sizing_method == "fixed":
                    size, _ = calculate_position_size(
                        target_margin=self.fixed_target_margin,
                        price=price,
                        leverage=lev,
                        contract_value=cv,
                        enable_partial_tp=enable_ptp,
                        sizing_type="margin",
                        sizing_method="fixed",
                        atr_margin_cap_multiplier=atr_cap_mult,
                        max_margin_usd=max_margin_usd,
                    )
                elif atr > 0:
                    size, _ = calculate_position_size(
                        target_margin=0.0,
                        price=price,
                        leverage=lev,
                        contract_value=cv,
                        enable_partial_tp=enable_ptp,
                        sizing_method="fractional",
                        equity=wallet,
                        risk_pct=risk_pct,
                        atr=atr,
                        atr_multiplier=atr_mult,
                        fractional_margin_cap=frac_cap,
                        atr_margin_cap_multiplier=atr_cap_mult,
                        max_margin_usd=max_margin_usd,
                    )
                else:
                    size = 2 if enable_ptp else 1

                mc = data["market_costs"]
                if mc is not None:
                    capped = cap_contracts_by_volume(
                        size, price, cv, mc.max_notional(data["entry_time"], participation), enable_ptp
                    )
                    if capped <= 0:
                        volume_skipped_entries += 1  # too thin for the minimum size
                        continue
                    if capped < size:
                        volume_capped_entries += 1
                    size = capped

                actual_margin = (size * price * cv) / lev
                if max_margin_usd is not None and actual_margin >= max_margin_usd * 0.99:
                    capped_entries += 1

                # Enforce shared locked-margin pool limit
                if actual_margin > available_room:
                    max_fit_size = int((available_room * lev) / (price * cv))
                    if enable_ptp and max_fit_size % 2 != 0:
                        max_fit_size -= 1
                    min_contracts = 2 if enable_ptp else 1
                    if max_fit_size < min_contracts:
                        skipped_entries += 1
                        continue
                    size = max_fit_size
                    actual_margin = (size * price * cv) / lev

                locked_margin += actual_margin
                if locked_margin > max_locked_margin:
                    max_locked_margin = locked_margin
                if actual_margin > max_trade_margin_seen:
                    max_trade_margin_seen = actual_margin

                active_positions[tkey] = {
                    "initial_size": size,
                    "remaining_pct": 1.0,
                    "margin_locked": actual_margin,
                }

            elif ev_type == "EXIT":
                pos = active_positions.get(tkey)
                if pos is None:
                    continue  # Entry was skipped due to insufficient free margin

                sym = data["symbol"]
                cv = get_contract_value(sym)
                lev = data["leverage"]
                entry_price = data["entry_price"]
                exit_price = data["exit_price"]

                cur_rem = pos["remaining_pct"]
                exit_pct = data["exit_pct"]
                pos_size = pos["initial_size"] * cur_rem * exit_pct
                new_rem = cur_rem * (1.0 - exit_pct)

                released_margin = pos["margin_locked"] * exit_pct
                pos["margin_locked"] = max(0.0, pos["margin_locked"] - released_margin)
                locked_margin = max(0.0, locked_margin - released_margin)

                if new_rem <= 0.0001:
                    locked_margin = max(0.0, locked_margin - pos["margin_locked"])
                    active_positions.pop(tkey, None)
                else:
                    pos["remaining_pct"] = new_rem

                entry_notional = entry_price * pos_size * cv
                exit_notional = exit_price * pos_size * cv
                e_slip = calculate_slippage_rate(entry_notional, slip_base, slip_thresh, slip_impact)
                x_slip = calculate_slippage_rate(exit_notional, slip_base, slip_thresh, slip_impact)
                eff_entry, eff_exit = apply_slippage(entry_price, exit_price, data["type"], e_slip, x_slip)

                if data["type"] == "LONG":
                    pnl = (eff_exit - eff_entry) * pos_size * cv
                else:
                    pnl = (eff_entry - eff_exit) * pos_size * cv

                # No loss cap: a stop that gaps or slips fills worse than the stop, as live does.
                c_rate = comm_rates[sym]
                comm_cost = (eff_entry * pos_size * cv * c_rate) + (eff_exit * pos_size * cv * c_rate)
                funding = 0.0
                if funding_enabled and data["market_costs"] is not None:
                    funding = data["market_costs"].funding_cost(
                        data["type"], entry_notional, data["dt_entry"], data["dt_exit"]
                    )
                total_funding += funding
                net_pnl = pnl - comm_cost - funding
                wallet += net_pnl
                if self.entry_gate is not None:
                    self.entry_gate.on_close(data, net_pnl, wallet)

                if wallet > peak_wallet:
                    peak_wallet = wallet
                dd = (peak_wallet - wallet) / peak_wallet * 100.0 if peak_wallet > 0 else 0.0
                if dd > max_dd_pct:
                    max_dd_pct = dd

                closed_records.append({
                    "Symbol": sym,
                    "Timeframe": data["timeframe"],
                    "Margin": (pos_size * eff_entry * cv) / lev,
                    "NetPnL": net_pnl,
                })

        df_res = pd.DataFrame(closed_records)
        wins = df_res[df_res["NetPnL"] > 0]["NetPnL"] if not df_res.empty else pd.Series(dtype=float)
        losses = df_res[df_res["NetPnL"] < 0]["NetPnL"] if not df_res.empty else pd.Series(dtype=float)
        gross_win = float(wins.sum()) if len(wins) else 0.0
        gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
        pf = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
        win_rate = (len(wins) / len(df_res) * 100.0) if len(df_res) > 0 else 0.0

        per_coin = []
        if not df_res.empty:
            for sym, grp in df_res.groupby("Symbol"):
                c_wins = grp[grp["NetPnL"] > 0]["NetPnL"]
                c_losses = grp[grp["NetPnL"] < 0]["NetPnL"]
                c_pf = (float(c_wins.sum()) / float(abs(c_losses.sum()))) if len(c_losses) > 0 else float("inf")
                per_coin.append({
                    "Symbol": sym,
                    "TF": grp["Timeframe"].iloc[0],
                    "Exits": len(grp),
                    "WinRate": len(c_wins) / len(grp) * 100.0,
                    "PF": c_pf,
                    "NetPnL": float(grp["NetPnL"].sum()),
                    "MaxMargin": float(grp["Margin"].max()),
                })
            per_coin.sort(key=lambda x: x["NetPnL"], reverse=True)

        invested = self.initial_wallet + sum(amount for _, amount in self.deposits)
        return {
            "initial_wallet": self.initial_wallet,
            "total_invested": invested,
            "final_wallet": wallet,
            "net_pnl": wallet - invested,
            "return_pct": (wallet - invested) / invested * 100.0,
            "peak_wallet": peak_wallet,
            "max_dd_pct": max_dd_pct,
            "total_exits": len(df_res),
            "total_entries": total_entries,
            "skipped_entries": skipped_entries,
            "gated_entries": gated_entries,
            "capped_entries": capped_entries,
            "volume_capped_entries": volume_capped_entries,
            "volume_skipped_entries": volume_skipped_entries,
            "total_funding": total_funding,
            "win_rate": win_rate,
            "profit_factor": pf,
            "max_trade_margin_seen": max_trade_margin_seen,
            "max_locked_margin": max_locked_margin,
            "per_coin": per_coin,
        }
