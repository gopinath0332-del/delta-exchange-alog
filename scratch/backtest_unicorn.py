#!/usr/bin/env python3
"""
Standalone research backtest for the ICT Unicorn Strategy (Breaker Block + FVG)
on the 10 live Delta Exchange portfolio coins (1h raw OHLC, full 2024-2026 history).

Uses:
- Zero-lookahead swing pivot confirmation (confirmed strictly after `pivot_bars` closes)
- Raw OHLC fills (no Heikin Ashi smoothing)
- Single chronological shared-wallet portfolio simulation ($1,000 start)
- Full exchange charges: taker commission per symbol (_products.csv), base slippage (0.10%/side),
  size-dependent market impact (+0.05% per $2,500 above $2,500), and real hourly funding
  from ../backtest-data/crypto-futures/delta_funding_1H_from_2024/
- Volume participation cap (5% of 20-bar avg dollar volume)
- Conservative same-bar conflict resolution (stop loss beats take profit if both hit)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

DATA_ROOT = Path("../backtest-data/crypto-futures")
OHLC_DIR = DATA_ROOT / "delta_crypto_data_1H_from_2024"
FUNDING_DIR = DATA_ROOT / "delta_funding_1H_from_2024"
PRODUCTS_CSV = OHLC_DIR / "_products.csv"

LIVE_COINS = [
    "SKYAIUSD",
    "RIVERUSD",
    "BEATUSD",
    "SOXLBUSD",
    "HUSD",
    "EVAAUSD",
    "PIUSD",
    "WLDUSD",
    "KITEUSD",
    "AIOTUSD",
]

# Portfolio & exchange charge settings matching config/settings.yaml
INITIAL_WALLET = 1000.0
LEVERAGE = 5.0
RISK_PCT_PER_TRADE = 0.015
FRACTIONAL_MARGIN_CAP = 0.07
MAX_MARGIN_USD = 1000.0
MAX_PORTFOLIO_MARGIN_PCT = 0.80
SLIPPAGE_BASE = 0.0010
SLIPPAGE_IMPACT_THRESHOLD = 2500.0
SLIPPAGE_IMPACT_RATE = 0.0005
VOLUME_PARTICIPATION_MAX = 0.05
VOLUME_LOOKBACK = 20


@dataclass
class UnicornParams:
    pivot_bars: int = 3
    min_fvg_atr: float = 0.15
    entry_mode: str = "midpoint"  # "midpoint" or "edge"
    stop_atr_buf: float = 0.25
    min_stop_atr: float = 0.30
    max_stop_atr: float = 6.0
    rr_ratio: float = 2.0
    max_wait_bars: int = 24
    max_hold_bars: int = 120
    max_mss_lookback: int = 40
    slippage_mult: float = 1.0
    use_ema_filter: bool = False
    ema_len: int = 200


@dataclass
class SignalTrade:
    symbol: str
    side: str  # "LONG" or "SHORT"
    entry_time: int
    exit_time: int
    entry_price: float
    exit_price: float
    stop_price: float
    tp_price: float
    exit_reason: str  # "TP", "SL", "TIME"
    avg_dollar_vol: float
    rr_target: float


def load_product_meta() -> Dict[str, Dict[str, float]]:
    df = pd.read_csv(PRODUCTS_CSV)
    meta: Dict[str, Dict[str, float]] = {}
    for _, row in df.iterrows():
        sym = str(row["symbol"])
        meta[sym] = {
            "contract_value": float(row["contract_value"]),
            "taker_fee": float(row["taker_commission_rate"]),
        }
    return meta


def load_ohlc(symbol: str) -> pd.DataFrame:
    path = OHLC_DIR / f"{symbol}_1h.csv"
    df = pd.read_csv(path).sort_values("time").drop_duplicates("time").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    # Guard against corrupt zero-low prints (noted in README)
    df = df[df["low"] > 0].reset_index(drop=True)
    return df


class FundingLookup:
    def __init__(self, symbol: str):
        path = FUNDING_DIR / f"{symbol}_1h.csv"
        if path.exists():
            f = pd.read_csv(path).sort_values("time").drop_duplicates("time")
            self.times = f["time"].to_numpy(dtype=float)
            rates = f["funding_rate_pct_8h"].to_numpy(dtype=float) / 100.0 / 8.0
            self.prefix = np.concatenate([[0.0], np.cumsum(rates)])
        else:
            self.times = None
            self.prefix = None

    def accrued(self, ts: float) -> float:
        return float(self.prefix[np.searchsorted(self.times, ts, side="left")])

    def cost(self, side: str, notional: float, entry_ts: int, exit_ts: int) -> float:
        if self.prefix is None or exit_ts <= entry_ts:
            return 0.0
        rate = self.accrued(float(exit_ts)) - self.accrued(float(entry_ts))
        c = notional * rate
        return c if side == "LONG" else -c


def compute_atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    prev_close = np.roll(close, 1)
    prev_close[0] = close[0]
    tr = np.maximum(high - low, np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)))
    atr = pd.Series(tr).ewm(alpha=1.0 / period, adjust=False).mean().to_numpy(dtype=float)
    return atr


def detect_unicorn_trades(
    symbol: str,
    df: pd.DataFrame,
    contract_value: float,
    params: UnicornParams,
) -> List[SignalTrade]:
    """Generate zero-lookahead Unicorn (Breaker Block + FVG) trades on raw OHLC."""
    n = len(df)
    k = params.pivot_bars
    if n < 250:
        return []

    t_arr = df["time"].to_numpy(dtype=np.int64)
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)
    v = df["volume"].to_numpy(dtype=float)
    atr = compute_atr(df, 14)
    ema = pd.Series(c).ewm(span=params.ema_len, adjust=False).mean().to_numpy(dtype=float)
    dollar_vol = (
        pd.Series(v * c * contract_value).rolling(VOLUME_LOOKBACK, min_periods=1).mean().to_numpy()
    )

    # Confirmed swings: tuple (pivot_idx, price)
    swing_highs: List[Tuple[int, float]] = []
    swing_lows: List[Tuple[int, float]] = []

    # Active pending limit orders (at most 1 per direction)
    pending: Dict[str, Optional[Dict[str, Any]]] = {"LONG": None, "SHORT": None}
    active_pos: Optional[Dict[str, Any]] = None
    trades: List[SignalTrade] = []

    # Track last consumed MSS pivot index to avoid duplicate triggers on same break
    used_bull_sh = -1
    used_bear_sl = -1

    start_bar = max(2 * k + 5, 200 if params.use_ema_filter else 30)

    for i in range(start_bar, n):
        # 1. Confirm swing pivot at p = i - k (strictly known only now at close of bar i)
        p = i - k
        if p >= k:
            win_h_left = h[p - k : p]
            win_h_right = h[p + 1 : p + k + 1]
            if h[p] > win_h_left.max() and h[p] >= win_h_right.max():
                swing_highs.append((p, h[p]))
                if len(swing_highs) > 10:
                    swing_highs.pop(0)

            win_l_left = l[p - k : p]
            win_l_right = l[p + 1 : p + k + 1]
            if l[p] < win_l_left.min() and l[p] <= win_l_right.min():
                swing_lows.append((p, l[p]))
                if len(swing_lows) > 10:
                    swing_lows.pop(0)

        # 2. Manage open position on raw OHLC (conservative: SL checked before TP)
        if active_pos is not None:
            side = active_pos["side"]
            sl = active_pos["stop"]
            tp = active_pos["tp"]
            exited = False
            exit_price = 0.0
            reason = ""

            if side == "LONG":
                if l[i] <= sl:
                    exit_price = min(sl, o[i]) if o[i] < sl else sl
                    reason = "SL"
                    exited = True
                elif h[i] >= tp:
                    exit_price = max(tp, o[i]) if o[i] > tp else tp
                    reason = "TP"
                    exited = True
            else:
                if h[i] >= sl:
                    exit_price = max(sl, o[i]) if o[i] > sl else sl
                    reason = "SL"
                    exited = True
                elif l[i] <= tp:
                    exit_price = min(tp, o[i]) if o[i] < tp else tp
                    reason = "TP"
                    exited = True

            if not exited and (i - active_pos["entry_bar"]) >= params.max_hold_bars:
                exit_price = c[i]
                reason = "TIME"
                exited = True

            if exited:
                trades.append(
                    SignalTrade(
                        symbol=symbol,
                        side=side,
                        entry_time=int(active_pos["entry_time"]),
                        exit_time=int(t_arr[i]),
                        entry_price=active_pos["entry_price"],
                        exit_price=exit_price,
                        stop_price=sl,
                        tp_price=tp,
                        exit_reason=reason,
                        avg_dollar_vol=active_pos["avg_dollar_vol"],
                        rr_target=params.rr_ratio,
                    )
                )
                active_pos = None

        # 3. Check pending Unicorn limit orders for fill or expiration/invalidation
        if active_pos is None:
            for side in ("LONG", "SHORT"):
                order = pending[side]
                if order is None:
                    continue
                if i > order["expire_bar"]:
                    pending[side] = None
                    continue

                ep = order["entry"]
                sl = order["stop"]
                tp = order["tp"]

                if side == "LONG":
                    # Gap below stop before fill -> invalidate
                    if o[i] <= sl:
                        pending[side] = None
                        continue
                    # Limit fill if bar touches entry
                    if l[i] <= ep:
                        # Conservative: if same bar also breaks stop, fill & stop out immediately
                        if l[i] <= sl:
                            trades.append(
                                SignalTrade(
                                    symbol=symbol,
                                    side=side,
                                    entry_time=int(t_arr[i]),
                                    exit_time=int(t_arr[i]),
                                    entry_price=ep,
                                    exit_price=sl,
                                    stop_price=sl,
                                    tp_price=tp,
                                    exit_reason="SL",
                                    avg_dollar_vol=float(dollar_vol[i]),
                                    rr_target=params.rr_ratio,
                                )
                            )
                        else:
                            active_pos = {
                                "side": side,
                                "entry_bar": i,
                                "entry_time": int(t_arr[i]),
                                "entry_price": ep,
                                "stop": sl,
                                "tp": tp,
                                "avg_dollar_vol": float(dollar_vol[i]),
                            }
                        pending = {"LONG": None, "SHORT": None}
                        break
                else:
                    if o[i] >= sl:
                        pending[side] = None
                        continue
                    if h[i] >= ep:
                        if h[i] >= sl:
                            trades.append(
                                SignalTrade(
                                    symbol=symbol,
                                    side=side,
                                    entry_time=int(t_arr[i]),
                                    exit_time=int(t_arr[i]),
                                    entry_price=ep,
                                    exit_price=sl,
                                    stop_price=sl,
                                    tp_price=tp,
                                    exit_reason="SL",
                                    avg_dollar_vol=float(dollar_vol[i]),
                                    rr_target=params.rr_ratio,
                                )
                            )
                        else:
                            active_pos = {
                                "side": side,
                                "entry_bar": i,
                                "entry_time": int(t_arr[i]),
                                "entry_price": ep,
                                "stop": sl,
                                "tp": tp,
                                "avg_dollar_vol": float(dollar_vol[i]),
                            }
                        pending = {"LONG": None, "SHORT": None}
                        break

        # 4. Detect new Unicorn setups at close of bar i
        if active_pos is not None or atr[i] <= 0 or i < 3:
            continue

        cur_atr = atr[i]

        # --- Bullish Unicorn: L1 -> H1 -> LL (< L1), then close > H1 (MSS) with overlapping Bull FVG ---
        if len(swing_highs) >= 1 and len(swing_lows) >= 2:
            sh_idx, sh_price = swing_highs[-1]
            if (
                sh_idx != used_bull_sh
                and (i - sh_idx) <= params.max_mss_lookback
                and c[i] > sh_price
                and c[i - 1] <= sh_price
                and (not params.use_ema_filter or c[i] > ema[i])
            ):
                # Require liquidity sweep: a swing low after sh_idx that broke below an earlier swing low
                lows_after = [sl for sl in swing_lows if sl[0] > sh_idx]
                lows_before = [sl for sl in swing_lows if sl[0] < sh_idx]
                if lows_after and lows_before:
                    ll_idx, ll_price = lows_after[-1]
                    prev_l_idx, prev_l_price = lows_before[-1]
                    if ll_price < prev_l_price:
                        # Bullish breaker block = last up-close candle near H1 (between prev_l and ll)
                        bb_idx = None
                        for j in range(min(sh_idx + 1, ll_idx - 1), max(prev_l_idx, sh_idx - 3) - 1, -1):
                            if j >= 0 and c[j] > o[j]:
                                bb_idx = j
                                break
                        if bb_idx is not None:
                            bb_low, bb_high = l[bb_idx], h[bb_idx]
                            # Search displacement leg [ll_idx .. i] for a bullish FVG overlapping the breaker
                            best_zone = None
                            best_dist = float("inf")
                            bb_mid = 0.5 * (bb_low + bb_high)
                            for j in range(max(2, ll_idx + 2), i + 1):
                                if l[j] > h[j - 2] and (l[j] - h[j - 2]) >= params.min_fvg_atr * cur_atr:
                                    z_low = max(bb_low, h[j - 2])
                                    z_high = min(bb_high, l[j])
                                    if z_low < z_high:
                                        z_mid = 0.5 * (z_low + z_high)
                                        dist = abs(z_mid - bb_mid)
                                        if dist < best_dist:
                                            best_dist = dist
                                            best_zone = (z_low, z_high)
                            if best_zone is not None:
                                z_low, z_high = best_zone
                                entry = z_high if params.entry_mode == "edge" else 0.5 * (z_low + z_high)
                                stop = bb_low - params.stop_atr_buf * cur_atr
                                risk = entry - stop
                                if (
                                    risk >= params.min_stop_atr * cur_atr
                                    and risk <= params.max_stop_atr * cur_atr
                                    and c[i] > z_low
                                ):
                                    tp = entry + params.rr_ratio * risk
                                    pending["LONG"] = {
                                        "entry": entry,
                                        "stop": stop,
                                        "tp": tp,
                                        "expire_bar": i + params.max_wait_bars,
                                    }
                                    used_bull_sh = sh_idx

        # --- Bearish Unicorn: H1 -> L1 -> HH (> H1), then close < L1 (MSS) with overlapping Bear FVG ---
        if len(swing_lows) >= 1 and len(swing_highs) >= 2:
            sl_idx, sl_price = swing_lows[-1]
            if (
                sl_idx != used_bear_sl
                and (i - sl_idx) <= params.max_mss_lookback
                and c[i] < sl_price
                and c[i - 1] >= sl_price
                and (not params.use_ema_filter or c[i] < ema[i])
            ):
                highs_after = [sh for sh in swing_highs if sh[0] > sl_idx]
                highs_before = [sh for sh in swing_highs if sh[0] < sl_idx]
                if highs_after and highs_before:
                    hh_idx, hh_price = highs_after[-1]
                    prev_h_idx, prev_h_price = highs_before[-1]
                    if hh_price > prev_h_price:
                        # Bearish breaker block = last down-close candle near L1
                        bb_idx = None
                        for j in range(min(sl_idx + 1, hh_idx - 1), max(prev_h_idx, sl_idx - 3) - 1, -1):
                            if j >= 0 and c[j] < o[j]:
                                bb_idx = j
                                break
                        if bb_idx is not None:
                            bb_low, bb_high = l[bb_idx], h[bb_idx]
                            best_zone = None
                            best_dist = float("inf")
                            bb_mid = 0.5 * (bb_low + bb_high)
                            for j in range(max(2, sl_idx + 2), i + 1):
                                if j < hh_idx + 2:
                                    continue
                                if h[j] < l[j - 2] and (l[j - 2] - h[j]) >= params.min_fvg_atr * cur_atr:
                                    z_low = max(bb_low, h[j])
                                    z_high = min(bb_high, l[j - 2])
                                    if z_low < z_high:
                                        z_mid = 0.5 * (z_low + z_high)
                                        dist = abs(z_mid - bb_mid)
                                        if dist < best_dist:
                                            best_dist = dist
                                            best_zone = (z_low, z_high)
                            if best_zone is not None:
                                z_low, z_high = best_zone
                                entry = z_low if params.entry_mode == "edge" else 0.5 * (z_low + z_high)
                                stop = bb_high + params.stop_atr_buf * cur_atr
                                risk = stop - entry
                                if (
                                    risk >= params.min_stop_atr * cur_atr
                                    and risk <= params.max_stop_atr * cur_atr
                                    and c[i] < z_high
                                ):
                                    tp = entry - params.rr_ratio * risk
                                    pending["SHORT"] = {
                                        "entry": entry,
                                        "stop": stop,
                                        "tp": tp,
                                        "expire_bar": i + params.max_wait_bars,
                                    }
                                    used_bear_sl = sl_idx

    return trades


def slip_rate(notional: float, mult: float) -> float:
    extra = max(0.0, notional - SLIPPAGE_IMPACT_THRESHOLD)
    rate = SLIPPAGE_BASE + (extra / SLIPPAGE_IMPACT_THRESHOLD) * SLIPPAGE_IMPACT_RATE
    return rate * mult


def run_shared_wallet(
    all_trades: List[SignalTrade],
    meta: Dict[str, Dict[str, float]],
    funding_map: Dict[str, FundingLookup],
    slippage_mult: float = 1.0,
) -> Dict[str, Any]:
    if not all_trades:
        return {"trades": 0, "net_pnl": 0.0, "return_pct": 0.0}

    # Build chronological events:
    # 0 = EXIT of already-open trade (frees margin before new entries at same ts)
    # 1 = ENTRY
    # 2 = EXIT of a same-bar trade (entry_time == exit_time, must close after its own entry)
    events = []
    for idx, tr in enumerate(all_trades):
        events.append((tr.entry_time, 1, "ENTRY", idx, tr))
        exit_prio = 2 if tr.exit_time == tr.entry_time else 0
        events.append((tr.exit_time, exit_prio, "EXIT", idx, tr))
    events.sort(key=lambda x: (x[0], x[1]))

    wallet = INITIAL_WALLET
    peak = INITIAL_WALLET
    max_dd = 0.0
    locked_margin = 0.0
    peak_locked_pct = 0.0

    active: Dict[int, Dict[str, Any]] = {}
    skipped_margin = 0
    skipped_volume = 0
    volume_capped = 0

    total_comm = 0.0
    total_slip = 0.0
    total_fund = 0.0
    closed: List[Dict[str, Any]] = []
    eq_points: List[Tuple[int, float]] = [(events[0][0], INITIAL_WALLET)]

    for ts, _, ev, idx, tr in events:
        cv = meta[tr.symbol]["contract_value"]
        fee_rate = meta[tr.symbol]["taker_fee"]

        if ev == "ENTRY":
            max_locked = wallet * MAX_PORTFOLIO_MARGIN_PCT
            room = max(0.0, max_locked - locked_margin)
            if room <= 0.0 or wallet <= 0.0:
                skipped_margin += 1
                continue

            stop_dist = abs(tr.entry_price - tr.stop_price)
            if stop_dist <= 0:
                continue

            # Risk-based sizing: risk 1.5% of wallet at the actual SL distance
            risk_usd = wallet * RISK_PCT_PER_TRADE
            raw_contracts = int(risk_usd / (stop_dist * cv))
            # Cap margin by fractional_margin_cap, hard $1,000 cap, and available room
            cap_margin = min(wallet * FRACTIONAL_MARGIN_CAP, MAX_MARGIN_USD, room)
            max_contracts_margin = int((cap_margin * LEVERAGE) / (tr.entry_price * cv))
            size = min(raw_contracts, max_contracts_margin)

            # Volume participation cap
            if tr.avg_dollar_vol > 0:
                max_notional_vol = tr.avg_dollar_vol * VOLUME_PARTICIPATION_MAX
                max_contracts_vol = int(max_notional_vol / (tr.entry_price * cv))
                if max_contracts_vol < size:
                    volume_capped += 1
                    size = max_contracts_vol

            if size < 1:
                if tr.avg_dollar_vol > 0 and tr.avg_dollar_vol * VOLUME_PARTICIPATION_MAX < tr.entry_price * cv:
                    skipped_volume += 1
                else:
                    skipped_margin += 1
                continue

            margin = (size * tr.entry_price * cv) / LEVERAGE
            locked_margin += margin
            util = (locked_margin / wallet * 100.0) if wallet > 0 else 0.0
            if util > peak_locked_pct:
                peak_locked_pct = util

            active[idx] = {"size": size, "margin": margin}

        else:
            pos = active.pop(idx, None)
            if pos is None:
                continue
            size = pos["size"]
            locked_margin = max(0.0, locked_margin - pos["margin"])

            entry_notional = size * tr.entry_price * cv
            exit_notional = size * tr.exit_price * cv
            e_slip = slip_rate(entry_notional, slippage_mult)
            x_slip = slip_rate(exit_notional, slippage_mult)

            if tr.side == "LONG":
                eff_entry = tr.entry_price * (1.0 + e_slip)
                eff_exit = tr.exit_price * (1.0 - x_slip)
                gross = (tr.exit_price - tr.entry_price) * size * cv
                slipped_pnl = (eff_exit - eff_entry) * size * cv
            else:
                eff_entry = tr.entry_price * (1.0 - e_slip)
                eff_exit = tr.exit_price * (1.0 + x_slip)
                gross = (tr.entry_price - tr.exit_price) * size * cv
                slipped_pnl = (eff_entry - eff_exit) * size * cv

            slip_cost = gross - slipped_pnl
            comm_cost = (eff_entry * size * cv + eff_exit * size * cv) * fee_rate
            fund_cost = funding_map[tr.symbol].cost(tr.side, entry_notional, tr.entry_time, tr.exit_time)

            net = slipped_pnl - comm_cost - fund_cost
            wallet += net
            total_slip += slip_cost
            total_comm += comm_cost
            total_fund += fund_cost

            if wallet > peak:
                peak = wallet
            dd = (peak - wallet) / peak * 100.0 if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

            eq_points.append((ts, wallet))
            closed.append(
                {
                    "symbol": tr.symbol,
                    "side": tr.side,
                    "entry_time": tr.entry_time,
                    "exit_time": tr.exit_time,
                    "exit_reason": tr.exit_reason,
                    "margin": pos["margin"],
                    "gross": gross,
                    "slip": slip_cost,
                    "comm": comm_cost,
                    "funding": fund_cost,
                    "net": net,
                    "wallet": wallet,
                }
            )

    df_c = pd.DataFrame(closed)
    n_trades = len(df_c)
    wins = df_c[df_c["net"] > 0]["net"] if n_trades else pd.Series(dtype=float)
    losses = df_c[df_c["net"] < 0]["net"] if n_trades else pd.Series(dtype=float)
    gross_win = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
    pf = gross_win / gross_loss if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)
    win_rate = (len(wins) / n_trades * 100.0) if n_trades else 0.0

    # CAGR & daily Sharpe/Sortino
    eq_df = pd.DataFrame(eq_points, columns=["ts", "equity"])
    eq_df["dt"] = pd.to_datetime(eq_df["ts"], unit="s", utc=True)
    span_days = max(1.0, (eq_df["dt"].iloc[-1] - eq_df["dt"].iloc[0]).total_seconds() / 86400.0)
    cagr = ((max(wallet, 1e-9) / INITIAL_WALLET) ** (365.25 / span_days) - 1.0) * 100.0 if wallet > 0 else -100.0

    daily = eq_df.set_index("dt")["equity"].resample("1D").last().ffill()
    rets = daily.pct_change().dropna()
    sharpe = float(rets.mean() / rets.std() * math.sqrt(365)) if len(rets) > 1 and rets.std() > 0 else 0.0
    downside = rets[rets < 0]
    sortino = (
        float(rets.mean() / downside.std() * math.sqrt(365))
        if len(downside) > 1 and downside.std() > 0
        else 0.0
    )

    per_coin = []
    if n_trades:
        for sym, grp in df_c.groupby("symbol"):
            cw = grp[grp["net"] > 0]["net"]
            cl = grp[grp["net"] < 0]["net"]
            cpf = float(cw.sum()) / float(abs(cl.sum())) if len(cl) and abs(cl.sum()) > 0 else float("inf")
            per_coin.append(
                {
                    "symbol": sym,
                    "trades": len(grp),
                    "wr": len(cw) / len(grp) * 100.0,
                    "pf": cpf,
                    "gross": float(grp["gross"].sum()),
                    "charges": float(grp["comm"].sum() + grp["slip"].sum() + grp["funding"].sum()),
                    "net": float(grp["net"].sum()),
                }
            )
        per_coin.sort(key=lambda x: x["net"], reverse=True)

    reason_counts = df_c["exit_reason"].value_counts().to_dict() if n_trades else {}

    return {
        "trades": n_trades,
        "signals": len(all_trades),
        "skipped_margin": skipped_margin,
        "skipped_volume": skipped_volume,
        "volume_capped": volume_capped,
        "final_wallet": wallet,
        "net_pnl": wallet - INITIAL_WALLET,
        "return_pct": (wallet - INITIAL_WALLET) / INITIAL_WALLET * 100.0,
        "cagr": cagr,
        "max_dd": max_dd,
        "sharpe": sharpe,
        "sortino": sortino,
        "win_rate": win_rate,
        "pf": pf,
        "gross_pnl": float(df_c["gross"].sum()) if n_trades else 0.0,
        "comm": total_comm,
        "slip": total_slip,
        "funding": total_fund,
        "peak_margin_pct": peak_locked_pct,
        "span_days": span_days,
        "start_dt": str(eq_df["dt"].iloc[0].date()),
        "end_dt": str(eq_df["dt"].iloc[-1].date()),
        "per_coin": per_coin,
        "reasons": reason_counts,
        "closed_df": df_c,
    }


def run_config(
    label: str,
    params: UnicornParams,
    dfs: Dict[str, pd.DataFrame],
    meta: Dict[str, Dict[str, float]],
    funding_map: Dict[str, FundingLookup],
) -> Dict[str, Any]:
    all_trades: List[SignalTrade] = []
    for sym, df in dfs.items():
        all_trades.extend(detect_unicorn_trades(sym, df, meta[sym]["contract_value"], params))
    res = run_shared_wallet(all_trades, meta, funding_map, slippage_mult=params.slippage_mult)
    res["label"] = label
    return res


def fmt_row(r: Dict[str, Any]) -> str:
    return (
        f"{r['label']:<30} | {r['trades']:>4} | {r['win_rate']:>5.1f}% | {r['pf']:>4.2f} | "
        f"${r['gross_pnl']:>+8.2f} | ${r['comm']+r['slip']+r['funding']:>7.2f} | "
        f"${r['net_pnl']:>+8.2f} ({r['return_pct']:>+6.1f}%) | DD {r['max_dd']:>5.1f}% | SR {r['sharpe']:>+5.2f}"
    )


def main() -> None:
    meta = load_product_meta()
    dfs: Dict[str, pd.DataFrame] = {}
    funding_map: Dict[str, FundingLookup] = {}

    print("Data coverage (Delta 1h raw OHLC + hourly funding):")
    for sym in LIVE_COINS:
        df = load_ohlc(sym)
        dfs[sym] = df
        funding_map[sym] = FundingLookup(sym)
        d0 = datetime.fromtimestamp(int(df["time"].iloc[0]), tz=timezone.utc).date()
        d1 = datetime.fromtimestamp(int(df["time"].iloc[-1]), tz=timezone.utc).date()
        f_ok = "funding:yes" if funding_map[sym].times is not None else "funding:NO"
        print(f"  {sym:<10} {len(df):>6} bars  {d0} -> {d1}  cv={meta[sym]['contract_value']}  fee={meta[sym]['taker_fee']*100:.2f}%  {f_ok}")

    configs = [
        ("Baseline (mid, RR 2.0, p=3)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=2.0)),
        ("RR 1.5 (mid, p=3)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=1.5)),
        ("RR 3.0 (mid, p=3)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=3.0)),
        ("RR 4.0 (mid, p=3)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=4.0)),
        ("Zone edge entry (RR 2.0)", UnicornParams(pivot_bars=3, entry_mode="edge", rr_ratio=2.0)),
        ("Zone edge entry (RR 3.0)", UnicornParams(pivot_bars=3, entry_mode="edge", rr_ratio=3.0)),
        ("EMA 200 filter (mid, RR 2.0)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=2.0, use_ema_filter=True)),
        ("EMA 200 filter (mid, RR 3.0)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=3.0, use_ema_filter=True)),
        ("Slower pivots p=5 (RR 2.0)", UnicornParams(pivot_bars=5, entry_mode="midpoint", rr_ratio=2.0)),
        ("Stress: 1.5x slip (base)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=2.0, slippage_mult=1.5)),
        ("Stress: 2.0x slip (base)", UnicornParams(pivot_bars=3, entry_mode="midpoint", rr_ratio=2.0, slippage_mult=2.0)),
    ]

    print("\n" + "=" * 126)
    print(f"{'Configuration':<30} | {'Trd':>4} | {'WR':>6} | {'PF':>4} | {'GrossPnL':>9} | {'Charges':>8} | {'NetPnL (Ret%)':>18} | {'MaxDD':>8} | {'Sharpe':>8}")
    print("-" * 126)
    results = []
    for label, p in configs:
        r = run_config(label, p, dfs, meta, funding_map)
        results.append(r)
        print(fmt_row(r))
    print("=" * 126)

    base = results[0]
    print(f"\n--- Baseline Detailed Breakdown ({base['start_dt']} -> {base['end_dt']}, {base['span_days']:.0f} days) ---")
    print(f"Signals generated: {base['signals']} | Executed: {base['trades']} | Skipped (margin): {base['skipped_margin']} | Skipped (vol): {base['skipped_volume']} | Vol-capped: {base['volume_capped']}")
    print(f"Final Wallet: ${base['final_wallet']:.2f} | Net PnL: ${base['net_pnl']:+.2f} ({base['return_pct']:+.2f}%) | CAGR: {base['cagr']:+.2f}%")
    print(f"Max Drawdown: {base['max_dd']:.2f}% | Sharpe: {base['sharpe']:+.2f} | Sortino: {base['sortino']:+.2f} | Peak Margin Util: {base['peak_margin_pct']:.1f}%")
    print(f"Charges: Commission=${base['comm']:.2f}, Slippage=${base['slip']:.2f}, Funding=${base['funding']:.2f}, Total=${base['comm']+base['slip']+base['funding']:.2f}")
    print(f"Exit reasons: {base['reasons']}")

    print("\nPer-coin breakdown (Baseline):")
    for c in base["per_coin"]:
        print(f"  {c['symbol']:<10} trd={c['trades']:>3}  WR={c['wr']:>5.1f}%  PF={c['pf']:>4.2f}  gross=${c['gross']:>+8.2f}  charges=${c['charges']:>6.2f}  net=${c['net']:>+8.2f}")

    # Split baseline trades into first half vs second half (rough OOS check)
    all_base = []
    for sym, df in dfs.items():
        all_base.extend(detect_unicorn_trades(sym, df, meta[sym]["contract_value"], UnicornParams()))
    all_base.sort(key=lambda t: t.entry_time)
    mid_idx = len(all_base) // 2
    if mid_idx > 10:
        first_half = run_shared_wallet(all_base[:mid_idx], meta, funding_map)
        second_half = run_shared_wallet(all_base[mid_idx:], meta, funding_map)
        print(f"\nChronological Split (Baseline, $1,000 reset each half):")
        print(f"  First half  ({first_half['start_dt']} -> {first_half['end_dt']}): {first_half['trades']} trades, WR {first_half['win_rate']:.1f}%, PF {first_half['pf']:.2f}, Net ${first_half['net_pnl']:+.2f} ({first_half['return_pct']:+.1f}%), MaxDD {first_half['max_dd']:.1f}%")
        print(f"  Second half ({second_half['start_dt']} -> {second_half['end_dt']}): {second_half['trades']} trades, WR {second_half['win_rate']:.1f}%, PF {second_half['pf']:.2f}, Net ${second_half['net_pnl']:+.2f} ({second_half['return_pct']:+.1f}%), MaxDD {second_half['max_dd']:.1f}%")


if __name__ == "__main__":
    main()
