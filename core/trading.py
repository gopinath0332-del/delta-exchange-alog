"""
Centralized trading execution logic.
Handles order placement, leverage setting, and margin calculations.
"""

from typing import Optional, Dict, Any
import time
import os
import uuid
import json
import math
from datetime import datetime
from core.exceptions import TradingError
from core.logger import get_logger
from api.rest_client import DeltaRestClient
from notifications.manager import NotificationManager
from core.firestore_client import journal_trade, get_open_trade_by_symbol  # For trade journaling to Firestore

logger = get_logger(__name__)

def _extract_order_pnl(order_details: Optional[Dict[str, Any]]) -> Optional[float]:
    """Extract realized PnL from a Delta Exchange order dictionary."""
    if not order_details:
        return None
    pnl_val = order_details.get("realized_pnl")
    if pnl_val is None and isinstance(order_details.get("meta_data"), dict):
        pnl_val = order_details["meta_data"].get("pnl") or order_details["meta_data"].get("cashflow")
    return float(pnl_val) if pnl_val is not None else None


def _fetch_reconciliation_exit_details(
    client: DeltaRestClient,
    product_id: int,
    expected_side: str,
) -> tuple[Optional[float], Optional[float], Optional[float], Optional[Any]]:
    """
    Fetch realized PnL, fill price, fees, and order_id for an externally closed
    position (e.g., exchange bracket stop-loss) from recent closed orders.
    """
    try:
        now_us = int(time.time() * 1_000_000)
        history = client.get_order_history(
            state="closed",
            product_id=product_id,
            page_size=20,
            max_pages=1,
        )
        matching = [
            o for o in (history or [])
            if str(o.get("side", "")).lower() == expected_side.lower()
            and float(o.get("size", 0) or 0) > 0
            and float(o.get("unfilled_size", 0) or 0) < float(o.get("size", 0) or 0)
        ]
        if not matching:
            return None, None, None, None

        matching.sort(
            key=lambda o: str(o.get("updated_at") or o.get("created_at") or ""),
            reverse=True,
        )
        matched = matching[0]
        pnl = _extract_order_pnl(matched)
        fill_raw = matched.get("avg_fill_price") or matched.get("stop_price") or matched.get("limit_price")
        fill_price = float(fill_raw) if fill_raw is not None else None
        order_id = matched.get("id")

        fees = None
        for fee_key in ("paid_commission", "commission"):
            if matched.get(fee_key) is not None:
                fees = abs(float(matched[fee_key]))
                break
        if fees is None:
            try:
                fee_txns = client.get_wallet_transactions(
                    transaction_types="commission",
                    start_time_us=now_us - (3600 * 1_000_000),
                    end_time_us=now_us,
                    product_id=product_id,
                )
                if fee_txns:
                    fees = abs(float(fee_txns[0].get("amount", 0)))
            except Exception as fe:
                logger.warning(f"Failed to fetch reconciliation commission txns: {fe}")

        logger.info(
            f"Reconciliation exit details fetched from order {order_id}: "
            f"PnL={pnl}, Fill={fill_price}, Fees={fees}"
        )
        return pnl, fill_price, fees, order_id
    except Exception as e:
        logger.warning(f"Failed to fetch reconciliation exit details for product {product_id}: {e}")
        return None, None, None, None


def _parse_position_timestamp_us(created_at) -> Optional[int]:
    """
    Convert a position's created_at value to microseconds epoch.

    Handles seconds (int/float) and ISO 8601 strings from the Delta API.

    Args:
        created_at: Timestamp as int/float seconds, milliseconds, or ISO string

    Returns:
        Microseconds epoch int, or None if parsing fails
    """
    if created_at is None:
        return None
    try:
        if isinstance(created_at, (int, float)):
            ts = float(created_at)
            if ts > 1e15:   # already microseconds
                return int(ts)
            if ts > 1e12:   # milliseconds
                return int(ts * 1_000)
            return int(ts * 1_000_000)  # seconds → microseconds
        # ISO string (e.g. "2024-03-14T10:30:00Z")
        dt = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        return int(dt.timestamp() * 1_000_000)
    except Exception:
        return None


def calculate_position_size(
    target_margin: float,
    price: float,
    leverage: int,
    contract_value: float,
    enable_partial_tp: bool = False,
    sizing_type: str = "margin",
    atr: Optional[float] = None,
    atr_multiplier: float = 2.0,
    atr_margin_cap_multiplier: float = 1.5,
    sizing_method: str = "fixed",
    equity: Optional[float] = None,
    risk_pct: float = 0.01,
    fractional_margin_cap: float = 0.2,
    max_margin_usd: Optional[float] = None
) -> int:
    """
    Calculate position size dynamically based on target margin (Fixed) or Account Equity (Fractional).
    
    Args:
        target_margin: Target margin for "fixed" sizing mode.
        price: Current market price.
        leverage: Leverage to apply.
        contract_value: Contract value from product info.
        enable_partial_tp: Whether partial take-profit is enabled.
        sizing_type: "margin" or "atr" (for fixed mode backward compatibility).
        atr: Average True Range value (required for "atr" or "fractional" sizing).
        atr_multiplier: Multiplier for ATR sizing (Distance to Stop).
        atr_margin_cap_multiplier: Safety cap multiplier for margin usage.
        sizing_method: "fixed" (use target_margin) or "fractional" (use % of equity).
        equity: Total account equity (required for "fractional").
        risk_pct: Percentage of equity to risk (e.g., 0.01 for 1%).
        fractional_margin_cap: Maximum fraction of equity to use as margin (e.g., 0.2 for 20%).
        
    Returns:
        tuple: (position_size, justification_string)
    """
    justification = "N/A"
    try:
        # 1. Determine Base Position Size
        if sizing_method.lower() == "fractional" and equity is not None and atr is not None and atr > 0:
            # Formula: (Equity * Risk%) / (ATR * Multiplier * ContractValue)
            risk_amount = equity * risk_pct
            base_size = risk_amount / (atr * atr_multiplier * contract_value)
            calc_mode = f"FRACTIONAL (Equity=${equity:.2f}, Risk={risk_pct*100:.1f}%)"
            justification = (
                f"Equity=${equity:.2f}, Risk={risk_pct*100:.1f}% (${risk_amount:.2f}), "
                f"StopDist=${atr*atr_multiplier:.2f} ({atr_multiplier}xATR) -> BaseSize={base_size:.2f}"
            )
        elif sizing_type.lower() == "atr" and atr is not None and atr > 0:
            base_size = target_margin / (atr * atr_multiplier * contract_value)
            calc_mode = f"ATR-FIXED (ATR={atr:.4f}, Mult={atr_multiplier})"
            justification = f"TargetMargin=${target_margin:.2f}, StopDist=${atr*atr_multiplier:.2f} -> BaseSize={base_size:.2f}"
        else:
            base_size = (target_margin * leverage) / (price * contract_value)
            calc_mode = "MARGIN-FIXED"
            justification = f"TargetMargin=${target_margin:.2f}, Leverage={leverage}x, Price=${price:.2f}"
        
        # 2. Round to integer
        position_size = int(base_size)
        
        # 3. Handle Partial TP sizing consistency
        if enable_partial_tp:
            if position_size % 2 != 0:
                position_size += 1 # Round UP to nearest even
            if position_size < 2:
                position_size = 2
            justification += f" [Rounding to EVEN={position_size}]"
        else:
            if position_size < 1:
                position_size = 1
            justification += f" [Rounding={position_size}]"
        
        # 4. Apply Safety Caps
        actual_margin = (position_size * price * contract_value) / leverage
        limit_reference = target_margin if sizing_method == "fixed" else (equity * fractional_margin_cap)
        max_allowed_margin = limit_reference * (atr_margin_cap_multiplier or 1.5)
        if max_margin_usd is not None and max_margin_usd > 0:
            max_allowed_margin = min(max_allowed_margin, max_margin_usd)
        
        if actual_margin > max_allowed_margin:
            old_size = position_size
            position_size = int((max_allowed_margin * leverage) / (price * contract_value))
            
            if enable_partial_tp:
                if position_size % 2 != 0: position_size -= 1
                if position_size < 2: position_size = 2
            else:
                if position_size < 1: position_size = 1
            
            new_margin = (position_size * price * contract_value) / leverage
            logger.debug(
                f"Safety Cap triggered for {calc_mode}: "
                f"Margin ${actual_margin:.2f} > Cap ${max_allowed_margin:.2f}. "
                f"Capping size {old_size} -> {position_size} (New Margin: ${new_margin:.2f})"
            )
            justification += f" | SAFETY CAP: Reduced from {old_size} to {position_size} (Max Margin: ${max_allowed_margin:.2f})"
        
        actual_margin = (position_size * price * contract_value) / leverage
        
        logger.debug(
            f"Position size calculation ({calc_mode}): "
            f"Price=${price:.4f}, Leverage={leverage}x, ATR={atr if atr else 'N/A'} "
            f"-> Position Size={position_size} contracts (Actual Margin=${actual_margin:.2f})"
        )
        
        return position_size, justification
        
    except Exception as e:
        logger.error(f"Error calculating position size: {e}")
        return (2 if enable_partial_tp else 1), f"ERROR: {e}"


_METADATA_CACHE = None

def get_contract_value(symbol: str) -> float:
    """
    Get contract value for a symbol (offline helper for backtesting).
    
    1. Tries to load from product_metadata.json
    2. Falls back to hardcoded common symbols
    3. Defaults to 1.0
    """
    global _METADATA_CACHE
    
    # Try to load cache if not already loaded
    if _METADATA_CACHE is None:
        try:
            meta_path = os.path.join("data", "historical", "product_metadata.json")
            if os.path.exists(meta_path):
                with open(meta_path, "r") as f:
                    _METADATA_CACHE = json.load(f)
            else:
                _METADATA_CACHE = {} # Empty dict to avoid repeated failed loads
        except Exception as e:
            logger.warning(f"Could not load product_metadata.json: {e}")
            _METADATA_CACHE = {}

    # 1. Check Metadata Cache (Full Symbol match - e.g. BTCUSD or BTCUSDT)
    if _METADATA_CACHE and symbol in _METADATA_CACHE:
        return _METADATA_CACHE[symbol].get("contract_value", 1.0)
    
    # 2. Check Metadata Cache (Base Asset match - e.g. BTC)
    symbol_clean = symbol.upper().replace(".P", "").replace("USD", "").replace("USDT", "")
    if _METADATA_CACHE and symbol_clean in _METADATA_CACHE:
        return _METADATA_CACHE[symbol_clean].get("contract_value", 1.0)

    # 3. Fallback to hardcoded common symbols
    mapping = {
        "BTC": 0.001,
        "ETH": 0.01,
        "SOL": 0.1,
        "SUI": 1.0,
        "BNB": 0.01,
        "XRP": 1.0,
        "DOGE": 10.0,
        "ADA": 10.0,
        "LTC": 0.1,
    }
    
    return mapping.get(symbol_clean, 1.0) 

def get_product_metadata(symbol: str) -> Dict[str, Any]:
    """Get all metadata for a symbol from cache."""
    global _METADATA_CACHE
    if _METADATA_CACHE is None:
        get_contract_value(symbol) # Triggers load
    
    return _METADATA_CACHE.get(symbol, {}) if _METADATA_CACHE else {}

def get_trade_config(symbol: str, sizing_config: Optional[Dict[str, Any]] = None):
    """
    Get trade configuration for a symbol from settings.yaml and optional sizing_config.

    Priority for leverage / target_margin:
        1. sizing_config dict  (multi-coin YAML entry, passed by runner)  ← highest
        2. settings.yaml → single_coin[base_asset]                        ← per-symbol YAML
        3. risk_management defaults from settings.yaml                    ← global YAML fallback
        4. Hardcoded defaults (leverage=5, target_margin=40)              ← last resort

    enable_orders:
        Controlled solely by the global ENABLE_ORDER_PLACEMENT env var.
        If a symbol is listed in settings.yaml it will execute orders when
        the global flag is true — no per-symbol flag needed.

    Args:
        symbol: Trading symbol (e.g., 'PIPPINUSD')
        sizing_config: Optional dictionary of sizing overrides (e.g. from multi_coin config)

    Returns:
        dict: {
            "order_size": int,
            "leverage": int,
            "enabled": bool,
            "base_asset": str,
            "target_margin": float,
            "sizing_type": str,
            "atr_multiplier": float,
            "atr_margin_cap_multiplier": float
        }
    """
    # 1. Determine Base Asset (e.g. PIPPINUSD → PIPPIN)
    base_asset = symbol.upper().replace("USD", "").replace("USDT", "").replace("-", "").replace("/", "").replace("_", "")

    # 2. Hardcoded defaults (last resort)
    order_size = 1
    leverage = 5
    target_margin = 40.0

    # 3. Position sizing type defaults from risk_management section
    from core.config import get_config
    config = get_config()
    sizing_type = config.risk_management.position_sizing_type if hasattr(config, 'risk_management') else "margin"
    sizing_method = config.risk_management.sizing_method if hasattr(config, 'risk_management') else "fixed"
    risk_pct = config.risk_management.risk_pct_per_trade if hasattr(config, 'risk_management') else 0.01
    fractional_margin_cap = config.risk_management.fractional_margin_cap if hasattr(config, 'risk_management') else 0.2
    max_margin_usd = getattr(config.risk_management, 'max_margin_usd', None) if hasattr(config, 'risk_management') else None
    atr_multiplier = config.risk_management.atr_margin_multiplier if hasattr(config, 'risk_management') else 2.0
    atr_margin_cap_multiplier = config.risk_management.atr_margin_cap_multiplier if hasattr(config, 'risk_management') else 1.5

    # 4. Load per-symbol defaults from settings.yaml single_coin section (Priority 2)
    single_coin_cfg = config.settings.get("single_coin", {}).get(base_asset, {})
    if single_coin_cfg:
        leverage = int(single_coin_cfg.get("leverage", leverage))
        target_margin = float(single_coin_cfg.get("target_margin", target_margin))
        logger.debug(f"Loaded single_coin config for {base_asset}: leverage={leverage}, target_margin={target_margin}")

    # 5. Load overrides from sizing_config (Priority 1 — multi-coin YAML entry passed by runner)
    if sizing_config:
        if "position_sizing_type" in sizing_config:
            sizing_type = sizing_config["position_sizing_type"].lower()
        if "sizing_method" in sizing_config:
            sizing_method = sizing_config["sizing_method"].lower()
        if "risk_pct" in sizing_config:
            risk_pct = float(sizing_config["risk_pct"])
        if "fractional_margin_cap" in sizing_config:
            fractional_margin_cap = float(sizing_config["fractional_margin_cap"])
        if "atr_margin_multiplier" in sizing_config:
            atr_multiplier = float(sizing_config["atr_margin_multiplier"])
        if "leverage" in sizing_config:
            leverage = int(sizing_config["leverage"])
        if "target_margin" in sizing_config:
            target_margin = float(sizing_config["target_margin"])
        if "atr_margin_cap_multiplier" in sizing_config:
            atr_margin_cap_multiplier = float(sizing_config["atr_margin_cap_multiplier"])
        if "max_margin_usd" in sizing_config:
            max_margin_usd = float(sizing_config["max_margin_usd"]) if sizing_config["max_margin_usd"] is not None else None
        logger.debug(f"Loaded sizing_config overrides for {symbol.upper()} from multi-coin settings")

    # 6. Global kill-switch — single source of truth for order execution
    enable_orders = os.getenv("ENABLE_ORDER_PLACEMENT", "false").lower() == "true"

    return {
        "order_size": order_size,  # Deprecated: kept for backwards compatibility
        "leverage": leverage,
        "enabled": enable_orders,
        "base_asset": base_asset,
        "target_margin": target_margin,
        "sizing_type": sizing_type,
        "sizing_method": sizing_method,
        "risk_pct": risk_pct,
        "fractional_margin_cap": fractional_margin_cap,
        "settlement_asset": config.risk_management.settlement_asset if hasattr(config, 'risk_management') else "USDT",
        "atr_multiplier": atr_multiplier,
        "atr_margin_cap_multiplier": atr_margin_cap_multiplier,
        "max_margin_usd": max_margin_usd,
    }


def execute_strategy_signal(
    client: DeltaRestClient, 
    notifier: NotificationManager,
    symbol: str, 
    action: str, 
    price: float,
    market_price: float,
    rsi: float,
    reason: str,
    mode: str,
    strategy_name: str,
    enable_partial_tp: bool = False,
    timeframe: str = "1h",
    atr: Optional[float] = None,
    sizing_config: Optional[Dict[str, Any]] = None,
    stop_loss_price: Optional[float] = None,
    stop_loss_pct: Optional[float] = None,
    is_reconciliation: bool = False,
    trade_id: Optional[str] = None,
    strategy_current_position: int = 0,
    entry_price: Optional[float] = None,
    product: Optional[Dict[str, Any]] = None,
    **kwargs
):
    """
    Execute a strategy signal by placing orders and sending notifications.

    Args:
        strategy_current_position: The strategy's in-memory current_position (0=flat,
            1=long, -1=short). Used in paper mode as the duplicate-entry guard because
            the exchange always returns FLAT (no real orders placed in paper mode), making
            the normal exchange-based guard ineffective for paper trades.
        product: The symbol's product dict cached by the runner at startup. When None,
            it is fetched with get_products().
    """
    # 1. Get symbol configuration
    trade_config = get_trade_config(symbol, sizing_config=sizing_config)

    # Save the original HA candle signal price BEFORE it is potentially overwritten by the
    # actual exchange fill price. We need this to compute the SL percentage-move later.
    # The `price` param is the HA close from runner; `execution_price` (fill) may differ.
    original_signal_price = price
    execution_price = None  # Initialize to avoid UnboundLocalError
    
    try:
        # 1. Resolve Product ID (reuse the runner's cached product to save an API call)
        if product is None:
            product = next((p for p in client.get_products() if p['symbol'] == symbol), None)
        
        if not product:
            logger.error(f"Could not find product for symbol {symbol}")
            return {"success": False, "error": f"Product not found: {symbol}"}
            
        product_id = product['id']
        contract_value = float(product.get('contract_value', 1.0)) # Usually 0.001 BTC or similar
        
        # 2. Get Configuration
        order_size = trade_config['order_size']
        leverage = trade_config['leverage']
        enable_orders = trade_config['enabled']
        base_asset = trade_config['base_asset']
        target_margin = trade_config['target_margin']
        sizing_type = trade_config.get('sizing_type', 'margin')
        sizing_method = trade_config.get('sizing_method', 'fixed')
        risk_pct = trade_config.get('risk_pct', 0.01)
        fractional_margin_cap = trade_config.get('fractional_margin_cap', 0.2)
        max_margin_usd = trade_config.get('max_margin_usd', None)
        settlement_asset = trade_config.get('settlement_asset', 'USDT')
        atr_multiplier = trade_config.get('atr_multiplier', 2.0)
        atr_margin_cap_multiplier = trade_config.get('atr_margin_cap_multiplier', 1.5)
        
        side = None
        is_entry = False
        lot_size = None  # Will be set for notifications
        active_position = None  # Store position data for PnL/fees extraction
        justification = None  # Explanation for sizing
        
        # Handle entry orders with dynamic position sizing
        if action.startswith("ENTRY"):
            is_entry = True
            side = "buy" if action == "ENTRY_LONG" else "sell"
            
            try:
                # Get current market price for accurate calculation
                ticker = client.get_ticker(symbol)
                current_price = float(ticker.get('close', price))
                
                # Fetch account equity for Fractional sizing
                equity = None
                if sizing_method == "fractional":
                    balances = client.get_wallet_balance()
                    # Find specified settlement asset (e.g., USD or USDT)
                    asset_data = next((b for b in balances.get('result', []) if b.get('asset_symbol') == settlement_asset), None)
                    if asset_data:
                        # Use 'balance' (Total Equity) instead of 'available_balance'
                        equity = float(asset_data.get('balance', 0))
                        logger.info(f"Fetched account equity ({settlement_asset}) for sizing: ${equity:.2f}")
                    else:
                        raise TradingError(f"{settlement_asset} balance not found in wallet")

                # Calculate dynamic position size
                order_size, justification = calculate_position_size(
                    target_margin=target_margin,
                    price=current_price,
                    leverage=leverage,
                    contract_value=contract_value,
                    enable_partial_tp=enable_partial_tp,
                    sizing_type=sizing_type,
                    atr=atr,
                    atr_multiplier=atr_multiplier,
                    atr_margin_cap_multiplier=atr_margin_cap_multiplier,
                    sizing_method=sizing_method,
                    equity=equity,
                    risk_pct=risk_pct,
                    fractional_margin_cap=fractional_margin_cap,
                    max_margin_usd=max_margin_usd,
                )
                if justification.startswith("ERROR"):
                    raise TradingError(justification)
                lot_size = order_size  # Store for notification
                logger.info(f"Calculated size for {action}: {order_size} contracts (Method: {sizing_method})")
            except Exception as e:
                # Never trade a size nobody chose: skip the entry instead of a default size.
                logger.error(f"Failed to calculate position size for {symbol}: {e}. Entry skipped.")
                notifier.send_error(f"Entry Skipped: {symbol}", f"{action} not placed: position size unavailable ({e})")
                return {"success": False, "error": f"Position sizing failed: {e}"}
        elif action == "EXIT_LONG" or action == "EXIT_SHORT":
            # For final exits, fetch actual position size from exchange
            # to avoid selling more than what's actually held (e.g., after partial exits)
            side = "sell" if action == "EXIT_LONG" else "buy"
            
            try:
                current_positions = client.get_positions(product_id=product_id)
                active_position = next((p for p in current_positions if float(p.get('size', 0)) != 0), None)
                if active_position:
                    current_size = abs(float(active_position['size']))
                    order_size = int(current_size)
                    lot_size = order_size  # Store for notification
                    logger.info(f"Final Exit: Closing {order_size} lots (actual position size)")
                    logger.info(f"Position data for PnL: {active_position}")
                else:
                    logger.warning("No active position found for final exit. Sending ALERT ONLY.")
                    enable_orders = False
                    reason += " [NO POSITION]"
            except Exception as e:
                logger.error(f"Failed to fetch position for final exit: {e}")
                # Don't place order if we can't verify position
                enable_orders = False
                reason += " [POSITION FETCH FAILED]"
        elif action == "EXIT_LONG_PARTIAL" or action == "EXIT_SHORT_PARTIAL":
            # Determine side based on closing direction
            # If EXIT_LONG_PARTIAL (Closing Long) -> CELL (sell)
            # If EXIT_SHORT_PARTIAL (Closing Short) -> BUY
            side = "sell" if action == "EXIT_LONG_PARTIAL" else "buy"

            # Fetch current position to calculate 50%
            try:
                current_positions = client.get_positions(product_id=product_id)
                active_position = next((p for p in current_positions if float(p.get('size', 0)) != 0), None)
                if active_position:
                    current_size = abs(float(active_position['size']))
                    # Calculate 50% size (integer)
                    partial_size = int(current_size * 0.5)
                    
                    if partial_size > 0:
                        order_size = partial_size
                        lot_size = order_size  # Store for notification
                        logger.info(f"Partial Exit: Closing {order_size} lots (50% of {current_size})")
                    else:
                        logger.warning(f"Position size {current_size} too small to partial. Sending ALERT ONLY.")
                        enable_orders = False
                        reason += " [SIZE TOO SMALL]"
                else:
                    logger.warning("No active position found for partial exit. Sending ALERT ONLY.")
                    enable_orders = False
                    reason += " [NO POSITION]"
            except Exception as e:
                logger.error(f"Failed to fetch position for partial exit: {e}")
                enable_orders = False
        elif action == "PARTIAL_EXIT":
            # Generic PARTIAL_EXIT action (used by Donchian and RSI-200-EMA strategies)
            # Determine side from current exchange position
            try:
                current_positions = client.get_positions(product_id=product_id)
                active_position = next((p for p in current_positions if float(p.get('size', 0)) != 0), None)
                if active_position:
                    current_size = float(active_position['size'])
                    # Positive size = LONG position → sell to close partial
                    # Negative size = SHORT position → buy to close partial
                    side = "sell" if current_size > 0 else "buy"
                    
                    # Calculate 50% of absolute position size
                    partial_size = int(abs(current_size) * 0.5)
                    
                    if partial_size > 0:
                        order_size = partial_size
                        lot_size = order_size  # Store for notification
                        logger.info(f"Partial Exit: Closing {order_size} lots (50% of {abs(current_size)}) - Direction: {'LONG' if current_size > 0 else 'SHORT'}")
                    else:
                        logger.warning(f"Position size {abs(current_size)} too small to partial. Sending ALERT ONLY.")
                        enable_orders = False
                        reason += " [SIZE TOO SMALL]"
                else:
                    logger.warning("No active position found for partial exit. Sending ALERT ONLY.")
                    enable_orders = False
                    reason += " [NO POSITION]"
            except Exception as e:
                logger.error(f"Failed to fetch position for partial exit: {e}")
                enable_orders = False
            
            # Fallback side for generic partial exit
            if not side:
                side = "sell"
        elif action == "MILESTONE_EXIT":
            # Profit milestone exit — dynamic exit percentage parsed from reason string
            import re
            exit_pct_match = re.search(r"exit_pct=([0-9.]+)", reason)
            exit_pct = float(exit_pct_match.group(1)) if exit_pct_match else 0.30
            try:
                current_positions = client.get_positions(product_id=product_id)
                active_position = next((p for p in current_positions if float(p.get('size', 0)) != 0), None)
                if active_position:
                    current_size = float(active_position['size'])
                    side = "sell" if current_size > 0 else "buy"
                    milestone_size = int(math.ceil(abs(current_size) * exit_pct)) if exit_pct > 0 else 0
                    milestone_size = min(milestone_size, int(abs(current_size)))
                    if milestone_size > 0:
                        order_size = milestone_size
                        lot_size = order_size
                        logger.info(
                            f"Milestone Exit: Closing {order_size} lots"
                            f" ({exit_pct:.0%} of {abs(current_size)})"
                            f" - Direction: {'LONG' if current_size > 0 else 'SHORT'}"
                        )
                    else:
                        logger.warning(f"Position size {abs(current_size)} too small for milestone exit. Sending ALERT ONLY.")
                        enable_orders = False
                        reason += " [SIZE TOO SMALL]"
                else:
                    logger.warning("No active position found for milestone exit. Sending ALERT ONLY.")
                    enable_orders = False
                    reason += " [NO POSITION]"
            except Exception as e:
                logger.error(f"Failed to fetch position for milestone exit: {e}")
                enable_orders = False
            
            # Fallback side if position lookup failed or was missing
            if not side:
                side = "sell" # Default for safety in alert-only mode

        if not side:
            logger.warning(f"Unknown action: {action}")
            return {"success": False, "error": f"Unknown action: {action}"}

        # Prevent duplicate entries if position already exists.
        # In PAPER mode the exchange always returns FLAT (no real orders placed), so we
        # cannot rely on get_positions() to detect an active paper trade. Instead we
        # use the strategy's in-memory current_position passed by the runner.
        if is_entry:
            if mode == "paper":
                if strategy_current_position != 0:
                    logger.warning(
                        f"[PAPER] Skipping {action} for {symbol}: "
                        f"Strategy already has an active position "
                        f"(current_position={strategy_current_position}). "
                        f"No duplicate entry."
                    )
                    return {"success": False, "error": "Duplicate entry skipped (paper)"}
            else:
                try:
                    current_positions = client.get_positions(product_id=product_id)
                    # Filter for non-zero size just in case
                    active_position = next((p for p in current_positions if float(p.get('size', 0)) != 0), None)

                    if active_position:
                        logger.warning(f"Skipping {action} for {symbol}: Active position already exists (Size: {active_position.get('size')}).")
                        return {"success": False, "error": "Duplicate entry skipped (position exists)"}
                except Exception as e:
                    logger.error(f"Failed to check existing positions for {symbol}: {e}")
                    return {"success": False, "error": f"Position check failed: {e}"}

        if not enable_orders or is_reconciliation:
            logger.warning(f"Order placement skipped for {symbol}. Reason: {'RECONCILIATION' if is_reconciliation else 'DISABLED'}. Action: {action}")
            reason = (f"[SYNC] {reason}" if is_reconciliation else f"{reason} [DISABLED]")

        # 4. Set Leverage (Only on Entry)
        # Only set leverage if orders are enabled, or maybe we still want to set it?
        # Let's skip it if orders are disabled to be safe/quiet
        if is_entry and mode != "paper" and enable_orders:
            try:
                client.set_leverage(product_id, str(leverage))
                logger.info(f"Set leverage to {leverage}x for {symbol}")
            except Exception as e:
                logger.error(f"Failed to set leverage: {e}")
                # Continue anyway, might already be set
        
        # 5. Resolve trade_id before placing order
        if not trade_id:
            if is_entry:
                timestamp_str = datetime.utcnow().strftime('%Y%m%d%H%M%S')
                trade_id = f"{symbol}_{strategy_name or 'unknown'}_{timestamp_str}_{uuid.uuid4().hex[:6]}"
                logger.info(f"Generated NEW trade_id for entry: {trade_id}")
            else:
                trade_id = get_open_trade_by_symbol(symbol)
                if trade_id:
                    logger.info(f"Resolved trade_id from Firestore for exit: {trade_id}")
                elif active_position and active_position.get('created_at'):
                    entry_ts = active_position.get('created_at', '')
                    trade_id = f"{symbol}_{strategy_name or 'unknown'}_{entry_ts}"
                    logger.warning(f"Could not find open trade in Firestore. Using fallback trade_id: {trade_id}")
                else:
                    logger.warning(f"No trade_id provided for {action} and could not generate fallback.")
        
        # 6. Place Order (Market)
        order = None  # Initialize to prevent UnboundLocalError when orders are disabled
        
        if mode == "paper":
            logger.info(f"[PAPER] Simulating {side.upper()} order for {order_size} contract(s) of {symbol}")
            order = {"id": f"PAPER_{uuid.uuid4().hex[:8]}"}
            margin_used = 0.0
            remaining_margin = 0.0
            # Estimate margin for dashboard consistency
            notional_value = price * order_size * contract_value
            margin_used = notional_value / leverage
        else:
            # Initialize execution_price for live mode
            execution_price = None
            
            # 7. Execute Order if Enabled (Skip if Reconciliation)
            if enable_orders and not is_reconciliation:
                logger.info(f"Placing {side.upper()} order for {order_size} contract(s) of {symbol}")
                try:
                    order = client.place_order(
                        product_id=product_id,
                        size=order_size,
                        side=side,
                        order_type="market_order"
                    )
                    logger.info(f"Order placed successfully: {order.get('id')}")
                    
                    # Fetch actual position from exchange to get precise entry price
                    if is_entry:
                        time.sleep(1.0) # Wait for matching engine
                        try:
                            logger.info("Fetching actual position from exchange for accurate entry price...")
                            pos_check = client.get_positions(product_id=product_id)
                            # Handle list vs dict response just in case, though get_positions usually returns list
                            if isinstance(pos_check, dict):
                                pos_check = [pos_check]
                                
                            real_pos = next((p for p in pos_check if float(p.get('size', 0)) != 0 and p.get('product_id') == product_id), None)
                            
                            if real_pos:
                                real_entry = float(real_pos.get('entry_price', 0))
                                if real_entry > 0:
                                    execution_price = real_entry
                                    price = real_entry # IMPORTANT: Update price for notification
                                    logger.info(f"Updated Execution Price from Exchange Position: {execution_price}")
                        except Exception as ep:
                            logger.warning(f"Failed to fetch real position after order: {ep}")
                    
                    # Attempt to get fill price from response
                    # Attempt to get fill price from response if not already set by position fetch
                    if not execution_price and order.get('avg_fill_price'):
                        execution_price = float(order['avg_fill_price'])
                        logger.info(f"Execution Price from response: {execution_price}")
                    else:
                        # Fallback: Fetch order details? Or just leave as None and use candle close
                        # Usually market orders return fills immediately or we wait a split second
                        pass

                except Exception as e:
                    logger.error(f"Failed to place order: {e}")
                    notifier.send_error(f"Order Failed: {symbol}", str(e))
                    return {"success": False, "error": str(e)}

                # --- RECALCULATE SL USING ACTUAL FILL PRICE ---
                # Prefer direct calculation from stop_loss_pct / leverage anchored to the
                # actual exchange fill price so HA smoothing or forming-candle drift cannot
                # distort the intended margin-loss cap. Fall back to preserving the
                # percentage-move ratio against entry_price (or original_signal_price) if
                # stop_loss_pct is not provided.
                if is_entry and execution_price and execution_price > 0:
                    if stop_loss_pct is not None and leverage > 0:
                        sl_move_pct = stop_loss_pct / leverage
                        if action == "ENTRY_LONG":
                            adjusted_sl = round(execution_price * (1.0 - sl_move_pct), 8)
                        else:
                            adjusted_sl = round(execution_price * (1.0 + sl_move_pct), 8)
                        logger.info(
                            f"SL anchored to fill price ({stop_loss_pct*100:.1f}% margin / {leverage}x): "
                            f"{adjusted_sl:.5f} (fill={execution_price:.5f}, move={sl_move_pct*100:.2f}%, "
                            f"pre-calc SL was {stop_loss_price})"
                        )
                        stop_loss_price = adjusted_sl
                    elif stop_loss_price:
                        sl_ref_price = entry_price if (entry_price and entry_price > 0) else original_signal_price
                        if sl_ref_price > 0:
                            if action == "ENTRY_LONG":
                                sl_drop_pct = (sl_ref_price - stop_loss_price) / sl_ref_price
                                adjusted_sl = round(execution_price * (1.0 - sl_drop_pct), 5)
                                logger.info(
                                    f"SL recalculated to fill price: {adjusted_sl:.5f} "
                                    f"(was {stop_loss_price:.5f} based on ref {sl_ref_price:.5f}, "
                                    f"fill={execution_price:.5f}, drop={sl_drop_pct*100:.2f}%)"
                                )
                                stop_loss_price = adjusted_sl
                            elif action == "ENTRY_SHORT":
                                sl_rise_pct = (stop_loss_price - sl_ref_price) / sl_ref_price
                                adjusted_sl = round(execution_price * (1.0 + sl_rise_pct), 5)
                                logger.info(
                                    f"SL recalculated to fill price: {adjusted_sl:.5f} "
                                    f"(was {stop_loss_price:.5f} based on ref {sl_ref_price:.5f}, "
                                    f"fill={execution_price:.5f}, rise={sl_rise_pct*100:.2f}%)"
                                )
                                stop_loss_price = adjusted_sl

                # --- EXCHANGE BRACKET STOP-LOSS --- (Skip if Reconciliation)
                if is_entry and stop_loss_price and enable_orders and not is_reconciliation:
                    # Try twice; a position must never stay open without an exchange stop.
                    sl_error = None
                    for sl_attempt in range(2):
                        try:
                            # Format price according to tick size precision
                            tick_size = float(product.get('tick_size', '0.01'))
                            p_decimals = 2
                            if tick_size < 1:
                                p_decimals = math.ceil(abs(math.log10(tick_size)))

                            sl_price_str = f"{stop_loss_price:.{p_decimals}f}"

                            logger.info(f"Placing exchange bracket stop-loss at {sl_price_str} for {symbol}")
                            client.place_bracket_order(
                                product_id=product_id,
                                product_symbol=symbol,
                                stop_price=sl_price_str,
                                stop_order_type="market_order"
                            )
                            logger.info(f"Bracket stop-loss placed successfully for {symbol}")
                            sl_error = None
                            break
                        except Exception as sle:
                            sl_error = sle
                            logger.error(f"Failed to place bracket stop-loss for {symbol} (attempt {sl_attempt + 1}/2): {sle}")
                            if sl_attempt == 0:
                                time.sleep(2.0)

                    if sl_error is not None:
                        # Emergency close. The entry is still journalled; next cycle's
                        # reconciliation sees the exchange flat and journals the exit with real PnL.
                        close_side = "sell" if side == "buy" else "buy"
                        try:
                            client.place_order(
                                product_id=product_id,
                                size=order_size,
                                side=close_side,
                                order_type="market_order",
                                reduce_only="true",
                            )
                            reason += " [SL FAILED - POSITION CLOSED]"
                            logger.error(f"Bracket SL failed twice for {symbol}; position closed at market.")
                            notifier.send_error(
                                f"Stop-Loss Failed: {symbol} — position closed",
                                f"Could not place bracket SL at {stop_loss_price} after 2 attempts ({sl_error}). "
                                f"Closed {order_size} contract(s) at market.",
                            )
                        except Exception as ce:
                            logger.error(f"Emergency close failed for {symbol}: {ce}")
                            notifier.send_error(
                                f"URGENT: {symbol} open WITHOUT stop-loss",
                                f"Bracket SL failed ({sl_error}) and the emergency close failed ({ce}). "
                                f"Close the position or set a stop manually.",
                            )
            else:
                logger.info("Skipping actual order placement (ENABLE_ORDER_PLACEMENT is false.)")  # noqa

            # 6. Calculate Margin (Estimated)
            # Do this BEFORE fetching wallet so we have it even if wallet fetch fails
            try:
                notional_value = price * order_size * contract_value
                margin_used = notional_value / leverage
                logger.info(f"Estimated margin used: {margin_used} (Notional: {notional_value}, Leverage: {leverage})")
            except Exception as e:
                logger.error(f"Error calculating margin: {e}")
                margin_used = 0.0

            # 6. Fetch Wallet Balance (For Alert)
            remaining_margin = 0.0
            logger.info("Attempting to fetch wallet balance for notification...")
            try:
                wallet_data = client.get_wallet_balance()
                logger.info(f"Raw wallet data: {wallet_data}")
                
                collateral_currency = product.get('settling_asset', {}).get('symbol') or 'USD'
                logger.info(f"Looking for collateral currency: {collateral_currency}")

                balance_obj = {}
                
                # Robust parsing for different response structures
                if isinstance(wallet_data, list):
                    balance_obj = next((b for b in wallet_data if b.get('asset_symbol') == collateral_currency), {})
                elif isinstance(wallet_data, dict):
                    # Handle nested 'result' key which is common in Delta API
                    data_source = wallet_data.get('result', wallet_data)
                    
                    if isinstance(data_source, list):
                        balance_obj = next((b for b in data_source if b.get('asset_symbol') == collateral_currency), {})
                    elif isinstance(data_source, dict):
                        # Sometimes result might be the balance object itself or map of assets
                        if data_source.get('asset_symbol') == collateral_currency:
                            balance_obj = data_source
                        else:
                            # Try finding by key if it's a dict of usage
                            balance_obj = data_source.get(collateral_currency, {})

                if not balance_obj:
                    logger.warning(f"Could not find wallet balance for {collateral_currency} in response")
                    # Log available assets to help debug
                    if isinstance(wallet_data, dict):
                        data_source = wallet_data.get('result', wallet_data)
                        if isinstance(data_source, list):
                            available_assets = [b.get('asset_symbol', 'unknown') for b in data_source]
                            logger.warning(f"Available assets in response: {available_assets}")
                else:
                    logger.info(f"Found balance object: {balance_obj}")

                # Parse fields
                # Parse fields
                # Use 'balance' (Total Equity) instead of 'available_balance' for "cash value"
                # as requested by the user to match the exchange dashboard.
                remaining_margin = float(balance_obj.get('balance', 0.0))
                logger.info(f"Fetched total wallet balance (equity) for {collateral_currency}: {remaining_margin}")

            except Exception as e:
                logger.error(f"Failed to fetch wallet details: {e}", exc_info=True)
        
        # 7. Extract PnL and Fees (for exit signals)
        pnl = None
        funding_charges = None
        trading_fees = None
        recon_order_id = None
        
        if not is_entry:
            # For exits, we want the ACTUAL realized P&L and commissions from the exchange.
            if mode != "paper" and is_reconciliation and order is None:
                pnl, recon_fill, trading_fees, recon_order_id = _fetch_reconciliation_exit_details(
                    client=client,
                    product_id=product_id,
                    expected_side=side,
                )
                if recon_fill:
                    execution_price = recon_fill

            elif mode != "paper" and order and order.get('id'):
                # Resilient polling loop: wait for the order to be 'closed'
                # to ensure realized_pnl and fill prices are finalized.
                max_attempts = 3
                order_details = None
                for attempt in range(max_attempts):
                    time.sleep(2.0)
                    try:
                        logger.info(f"Polling for fill details (Attempt {attempt+1}/{max_attempts})...")
                        order_details = client.get_order(order.get('id'))
                        if order_details and order_details.get('state') == 'closed':
                            logger.info(f"Order {order.get('id')} confirmed CLOSED.")
                            break
                    except Exception as pe:
                        logger.warning(f"Polling attempt {attempt+1} failed: {pe}")
                
                try:
                    # 1. Fetch exact order details to get Realized PnL
                    if order_details:
                        extracted_pnl = _extract_order_pnl(order_details)
                        pnl = extracted_pnl if extracted_pnl is not None else 0.0
                        
                        # Update execution price if we have it from the order
                        if order_details.get('avg_fill_price'):
                            execution_price = float(order_details.get('avg_fill_price'))
                        logger.info(f"Extracted ACTUAL PnL from Order: ${pnl:+,.4f}")
                    
                    # 2. Fetch Commissions and Funding from Ledger
                    now_us = int(time.time() * 1_000_000)
                    # Tight window for this specific exit's fees
                    start_us = now_us - (60 * 1_000_000) 
                    
                    fee_txns = client.get_wallet_transactions(
                        transaction_types="commission",
                        start_time_us=start_us,
                        end_time_us=now_us,
                        product_id=product_id
                    )
                    if fee_txns:
                        trading_fees = sum(abs(float(t.get("amount", 0))) for t in fee_txns)
                        logger.info(f"Extracted ACTUAL Fees from Ledger: ${trading_fees:,.4f}")
                except Exception as e:
                    logger.error(f"Failed to fetch actual metrics from exchange: {e}")
            
            # 3. Fetch Funding (Always over trade duration)
            if active_position:
                entry_ts_us = _parse_position_timestamp_us(active_position.get("created_at"))
                exit_ts_us = int(time.time() * 1_000_000)
                if entry_ts_us and mode != "paper":
                    try:
                        txns = client.get_funding_transactions(entry_ts_us, exit_ts_us, product_id=product_id)
                        funding_charges = sum(float(t.get("amount", 0)) for t in txns) if txns else float(active_position.get('funding_pnl', 0.0))
                    except Exception:
                        funding_charges = float(active_position.get('funding_pnl', 0.0))
                else:
                    funding_charges = float(active_position.get('funding_pnl', 0.0))
            
            # Fallback if PnL is still None (e.g. paper mode or fetch failed)
            if pnl is None:
                if active_position:
                    pnl = float(active_position.get('unrealized_pnl', 0.0))
                elif mode == "paper" and entry_price and price:
                    pos_direction = strategy_current_position
                    if pos_direction == 0:
                        if "LONG" in action:
                            pos_direction = 1
                        elif "SHORT" in action:
                            pos_direction = -1
                    
                    if pos_direction != 0:
                        pnl_points = price - entry_price
                        if pos_direction == -1:
                            pnl_points = -pnl_points
                        pnl = pnl_points * order_size * contract_value
                        logger.info(f"[PAPER] Simulated PnL: ${pnl:+,.4f} (Direction: {pos_direction}, Points: {pnl_points:.4f}, Size: {order_size})")

            if trading_fees is None:
                if active_position:
                    trading_fees = float(active_position.get('commission', 0.0))
                elif mode == "paper" and entry_price and price:
                    # Calculate simulated trading fees (standard 0.05% taker fee for entry + exit notional value)
                    entry_notional = entry_price * order_size * contract_value
                    exit_notional = price * order_size * contract_value
                    trading_fees = (entry_notional + exit_notional) * 0.0005
                    logger.info(f"[PAPER] Simulated Trading Fees: ${trading_fees:.4f} (0.05% taker fee for entry & exit)")

            if funding_charges is None:
                if active_position:
                    funding_charges = float(active_position.get('funding_pnl', 0.0))
                elif mode == "paper":
                    funding_charges = 0.0

            logger.info(f"Final exit metrics - PnL: ${pnl if pnl is not None else 0:+,.2f}, Fees: ${trading_fees if trading_fees is not None else 0:,.4f}, Funding: ${funding_charges if funding_charges is not None else 0:+,.4f}")
        
        # 8. Send Alert (Directly via REST response)
        try:
            notifier.send_trade_alert(
                symbol=symbol,
                side=action, # "ENTRY_LONG" etc.
                price=execution_price if execution_price and mode != "paper" else price,
                rsi=rsi,
                reason=reason + (" [PAPER]" if mode == "paper" else ""),
                margin_used=margin_used if is_entry else None,
                remaining_margin=remaining_margin,
                strategy_name=strategy_name,
                pnl=pnl,
                funding_charges=funding_charges,
                trading_fees=trading_fees,
                market_price=market_price,
                lot_size=lot_size,
                # Pass configured target margin so Discord/email shows the capital allocation setting
                target_margin=target_margin if is_entry else None,
                timeframe=timeframe,
                stop_loss_price=stop_loss_price,
                atr=atr,
                justification=justification,
                mode=mode
            )
        except Exception as e:
            logger.error(f"Failed to send trade alert: {e}")

        # 8b. Send fee breakdown as a separate Discord message
        pass

        # 9. Journal Trade to Firestore
        # This happens after successful execution and notification
        # Determine entry_price and exit_price based on trade type
        entry_price_for_journal = None
        exit_price_for_journal = None
        
        # Get execution price (actual fill price from exchange)
        actual_execution_price = execution_price if (mode != "paper" and execution_price) else None
        if order and mode != "paper":
            actual_execution_price = float(order.get('avg_fill_price', 0)) if order.get('avg_fill_price') else actual_execution_price
        
        # (trade_id was already resolved before order placement)
        
        if is_entry:
            # For entries, the execution price becomes the entry price
            entry_price_for_journal = actual_execution_price or price
        else:
            # For exits, the execution price becomes the exit price
            exit_price_for_journal = actual_execution_price or price
            # Try to get entry price from active_position if available
            if active_position:
                entry_price_for_journal = float(active_position.get('entry_price', 0.0)) or None
            elif entry_price:
                entry_price_for_journal = entry_price
        
        # --- Premium Metrics Calculation ---
        risk_amount_usd = None
        r_multiple = None
        slippage_usd = None
        
        # Calculate Slippage
        if actual_execution_price and price:
            slippage_usd = abs(actual_execution_price - price)
            
        # Calculate Risk and R-Multiple
        if is_entry:
            if stop_loss_price and entry_price_for_journal:
                risk_per_contract = abs(entry_price_for_journal - stop_loss_price)
                risk_amount_usd = risk_per_contract * order_size * contract_value
        else:
            # On exit, try to calculate R-Multiple if we have pnl and initial risk
            # Note: We'd need to fetch initial_risk from the Firestore doc or pass it in.
            # For now, we'll pass the raw excursion data to journal_trade and let it handle what it can.
            pass

        try:
            journal_trade(
                symbol=symbol,
                action=action,
                side=side,
                price=price,  # Candle close price
                order_size=order_size,
                leverage=leverage,
                mode=mode,
                trade_id=trade_id,  # Links entry and exit together
                strategy_name=strategy_name,
                rsi=rsi,
                reason=reason,
                is_entry=is_entry,
                is_partial_exit=("PARTIAL" in action or action == "MILESTONE_EXIT"),
                entry_price=entry_price_for_journal,
                exit_price=exit_price_for_journal,
                execution_price=actual_execution_price or price,
                pnl=pnl,
                funding_charges=funding_charges,
                trading_fees=trading_fees,
                margin_used=margin_used,
                remaining_margin=remaining_margin,
                product_id=product_id,
                order_id=order.get('id') if order else recon_order_id,
                # New Premium Metrics
                slippage=slippage_usd,
                initial_risk=risk_amount_usd,
                atr=atr,
                stop_loss_price=stop_loss_price,
                **kwargs # Pass excursions (max_price_seen, min_price_seen)
            )
        except Exception as e:
            # Log error but don't fail the trade execution
            logger.error(f"Failed to journal trade to Firestore: {e}", exc_info=True)
        
        return {
            "success": True,
            "execution_price": actual_execution_price or price,
            "trade_id": trade_id,
            "order_id": order.get("id") if order else recon_order_id,
            "order_placed": bool(order and mode != "paper"),
            "paper_order": bool(order and mode == "paper"),
        }

    except Exception as e:
        logger.exception("Strategy Execution Failed", error=str(e))
        notifier.send_error("Execution Failed", str(e))
        return {"success": False, "error": str(e)}
