"""
Error message formatter for human-readable exchange and bot alerts.

Translates cryptic Delta Exchange API errors, network issues, and bot exceptions
into clear, actionable, human-readable explanations for Discord alerts.
Technical error details (stack traces, JSON dumps, request URLs) are preserved
in the local log files (logs/trading.log) rather than cluttering Discord.
"""

import json
import re
import time
from typing import Any, Dict, Optional, Tuple

KNOWN_ERROR_PATTERNS = [
    # ── 1. Contract / Market State Errors ─────────────────────────
    {
        "pattern": r"only_reduce_only_orders_allowed",
        "title": "Contract in Reduce-Only / Settlement Mode",
        "explanation": (
            "Delta Exchange has placed this symbol in Close/Reduce-Only mode "
            "(the contract is expiring, settling, or being delisted). "
            "New entry positions cannot be opened. Only orders closing or reducing "
            "an existing position are permitted."
        ),
        "action": (
            "Switch to the active replacement contract in config/settings.yaml "
            "(e.g., use NVDABUSD instead of NVDAXUSD for Nvidia stock perps), "
            "or remove the symbol if discontinued."
        ),
        "code": "only_reduce_only_orders_allowed",
    },
    {
        "pattern": r"market_disrupted_cancel_only_mode",
        "title": "Exchange Disruption (Cancel-Only Mode)",
        "explanation": (
            "Delta Exchange has temporarily put this market into Cancel-Only mode "
            "(often occurs during high volatility or underlying stock market circuit breakers). "
            "No new orders or leverage changes are permitted; only existing orders can be cancelled."
        ),
        "action": (
            "Wait for Delta Exchange to resolve the disruption and restore normal trading."
        ),
        "code": "market_disrupted_cancel_only_mode",
    },
    {
        "pattern": r"market_disrupted_post_only_mode",
        "title": "Exchange Disruption (Post-Only Mode)",
        "explanation": (
            "Delta Exchange is temporarily operating this market in Post-Only mode. "
            "Market orders and aggressive taker orders are rejected to protect liquidity."
        ),
        "action": (
            "Wait for normal trading to resume. The bot will retry on the next cycle."
        ),
        "code": "market_disrupted_post_only_mode",
    },
    {
        "pattern": r"contract_suspended|contract_closed|market_closed|trading_halted|market_disrupted",
        "title": "Market Trading Suspended / Closed",
        "explanation": (
            "Trading is temporarily halted, suspended, or closed by Delta Exchange for this market."
        ),
        "action": (
            "Wait for market trading to resume, or check Delta Exchange status announcements."
        ),
        "code": "market_closed",
    },
    {
        "pattern": r"product_not_found|symbol_not_found|invalid_product",
        "title": "Symbol Not Found / Delisted",
        "explanation": (
            "The specified product symbol does not exist on Delta Exchange or has "
            "been delisted."
        ),
        "action": (
            "Verify symbol spelling against Delta Exchange's active product list in settings.yaml."
        ),
        "code": "product_not_found",
    },

    # ── 2. Margin & Sizing Errors ─────────────────────────────────
    {
        "pattern": r"insufficient_margin|margin_insufficient|insufficient.*balance|not_enough_balance|insufficient_funds",
        "title": "Insufficient Margin / Balance",
        "explanation": (
            "Your account does not have sufficient available margin to open "
            "this position with the requested leverage and size."
        ),
        "action": (
            "Deposit funds into your Delta account, decrease target margin / order size "
            "in settings.yaml, or close existing positions to free up margin."
        ),
        "code": "insufficient_margin",
    },
    {
        "pattern": r"order_size_exceeds_max_limit|position_size_limit|max_notional_exceeded|max_size_exceeded",
        "title": "Maximum Position / Order Limit Exceeded",
        "explanation": (
            "The requested order size exceeds the maximum allowed order size or "
            "overall position notional limit on Delta Exchange for this market."
        ),
        "action": (
            "Reduce target margin or order size for this symbol in settings.yaml."
        ),
        "code": "position_size_limit",
    },
    {
        "pattern": r"order_size_below_min|min_size|size_too_small|less_than_min_size",
        "title": "Order Size Below Minimum Requirement",
        "explanation": (
            "The calculated order quantity is smaller than the minimum allowable "
            "contract size on Delta Exchange."
        ),
        "action": (
            "Increase target margin or contract quantity in settings.yaml to satisfy minimum lot size."
        ),
        "code": "order_size_below_min",
    },
    {
        "pattern": r"leverage_not_allowed|max_leverage_exceeded|invalid_leverage",
        "title": "Leverage Limit Exceeded",
        "explanation": (
            "The requested leverage exceeds the maximum allowed leverage for this contract or your account tier."
        ),
        "action": (
            "Lower the leverage setting in settings.yaml for this symbol."
        ),
        "code": "leverage_not_allowed",
    },

    # ── 3. Price & Execution Errors ───────────────────────────────
    {
        "pattern": r"price_band_breach|price_out_of_band|price_limit_exceeded",
        "title": "Price Outside Allowed Band",
        "explanation": (
            "The order limit price falls outside the allowable price execution band "
            "defined by Delta Exchange for this market."
        ),
        "action": (
            "Wait for market volatility to normalize or ensure order price is near the current Mark price."
        ),
        "code": "price_band_breach",
    },
    {
        "pattern": r"post_only_failed|would_cross_book",
        "title": "Post-Only Order Rejected",
        "explanation": (
            "The order was placed as Post-Only (maker), but executing it at current market "
            "prices would immediately cross the book and take liquidity."
        ),
        "action": (
            "Adjust limit price further away from the spread or allow taker execution."
        ),
        "code": "post_only_failed",
    },
    {
        "pattern": r"stop[-_ ]loss failed|bracket.*failed|bracket_order_failed|sl_failed|could not place bracket",
        "title": "Stop-Loss / Bracket Order Failed",
        "explanation": (
            "The primary trade executed, but the exchange rejected the automated "
            "Stop-Loss or Take-Profit bracket order."
        ),
        "action": (
            "Check your open positions on Delta Exchange and set a Stop-Loss manually if needed."
        ),
        "code": "stop_loss_failed",
    },
    {
        "pattern": r"reconciliation.*error|failed to reconcile",
        "title": "Position Reconciliation Mismatch",
        "explanation": (
            "The bot's internal tracking state did not match the live position on Delta Exchange."
        ),
        "action": (
            "The bot will auto-reconcile on the next candle cycle. Verify active positions on Delta Exchange."
        ),
        "code": "reconciliation_mismatch",
    },

    # ── 4. API, Network & Auth Errors ─────────────────────────────
    {
        "pattern": r"rate_limit_exceeded|too_many_requests|status_code=429|rate limit",
        "title": "API Rate Limit Exceeded",
        "explanation": (
            "Too many requests sent to Delta Exchange API within a short period. "
            "The exchange is temporarily throttling requests."
        ),
        "action": (
            "The bot will automatically back off and retry. No manual action is needed unless throttling persists."
        ),
        "code": "rate_limit_exceeded",
    },
    {
        "pattern": r"expired_signature|invalid_signature|signature.*expired|unauthorized|authentication failed|invalid api key|401 http error",
        "title": "API Authentication / Clock Drift Error",
        "explanation": (
            "Delta Exchange rejected the request signature. This is typically caused "
            "by system clock drift or invalid API credentials."
        ),
        "action": (
            "Resynchronize your operating system clock with internet time (NTP) and "
            "verify API key/secret in your .env file."
        ),
        "code": "authentication_failed",
    },
    {
        "pattern": r"500 http error|502 http error|503 http error|504 http error|internal server error|service unavailable|bad gateway|gateway timeout",
        "title": "Delta Exchange Server Downtime",
        "explanation": (
            "Delta Exchange servers are temporarily experiencing downtime, maintenance, or high latency."
        ),
        "action": (
            "The bot will retry automatically. Check status.delta.exchange if issues persist."
        ),
        "code": "exchange_server_error",
    },
    {
        "pattern": r"timeout|timed out|connection error|connect_timeout|read_timeout|connection reset|remote host|max retries exceeded",
        "title": "Network Connection Timeout",
        "explanation": (
            "Network connection to Delta Exchange timed out or was interrupted while communicating."
        ),
        "action": (
            "The bot will automatically retry. Check your internet connection if timeouts continue."
        ),
        "code": "network_timeout",
    },
]


def extract_api_error_code(raw_error: str) -> Optional[str]:
    """Extract machine error code from raw error string or JSON if present."""
    if not raw_error:
        return None

    # Check for {"error": {"code": "xyz"}} or {"code": "xyz"}
    code_match = re.search(r'["\']code["\']\s*:\s*["\']([^"\']+)["\']', raw_error)
    if code_match:
        return code_match.group(1)

    # Check for HTTP status code like 400, 401, 403, 429, 500, 502, 503
    http_match = re.search(r'\b(4\d\d|5\d\d)\b\s*(?:HTTP\s*Error)?', raw_error, re.IGNORECASE)
    if http_match:
        return f"HTTP_{http_match.group(1)}"

    return None


def clean_technical_noise(raw_error: str) -> str:
    """
    Strips raw URLs, JSON braces, memory addresses, and file paths from error text
    to produce a clean, readable message.
    """
    text = str(raw_error) if raw_error else "An unexpected error occurred"

    # Remove URLs like 'for url: https://api.india.delta.exchange/v2/orders'
    text = re.sub(r"for url: https?://\S+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+", "", text)

    # If it contains JSON like {"error": {"code": "..."}}, extract code or message
    json_match = re.search(r'\{.*"error".*\}', text)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            err_data = parsed.get("error", {})
            if isinstance(err_data, dict):
                code = err_data.get("code")
                msg = err_data.get("message") or err_data.get("context")
                if code and msg:
                    text = f"{code}: {msg}"
                elif code:
                    text = code.replace("_", " ").capitalize()
                elif msg:
                    text = str(msg)
            elif isinstance(err_data, str):
                text = err_data
        except Exception:
            # Fallback: remove json string
            text = text.replace(json_match.group(0), "").strip()

    # Clean up leftover prefixes like 'API request failed: 400 HTTP Error: Bad Request'
    text = re.sub(r"API request failed:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\d{3}\s+HTTP\s+Error:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"Bad Request\s*", "", text, flags=re.IGNORECASE)

    # Strip excess whitespace
    text = " ".join(text.split()).strip(" :-,;")
    if not text:
        text = "Order rejected or request failed by exchange"

    # Capitalize first letter
    return text[:1].upper() + text[1:] if len(text) > 1 else text


def format_exchange_error(raw_error: str) -> Dict[str, Any]:
    """
    Parses any raw exchange/bot error string and returns a human-readable interpretation.

    Returns dict with keys:
        - is_matched: bool
        - human_title: str
        - human_explanation: str
        - human_action: str
        - raw_code: str (clean error code)
    """
    error_str = str(raw_error) if raw_error else ""
    code = extract_api_error_code(error_str)

    # 1. Check known error patterns
    for item in KNOWN_ERROR_PATTERNS:
        pattern = item["pattern"]
        if re.search(pattern, error_str, re.IGNORECASE):
            return {
                "is_matched": True,
                "human_title": item["title"],
                "human_explanation": item["explanation"],
                "human_action": item["action"],
                "raw_code": code or item["code"],
            }

    # 2. Clean fallback for unknown/unmatched errors
    cleaned_msg = clean_technical_noise(error_str)
    if len(cleaned_msg) > 250:
        cleaned_msg = cleaned_msg[:250] + "..."

    return {
        "is_matched": False,
        "human_title": "Order / Request Rejected",
        "human_explanation": (
            f"The request could not be processed by Delta Exchange: {cleaned_msg}."
        ),
        "action": (
            "Verify your order parameters and account balance on Delta Exchange. "
            "Full technical logs are available in logs/trading.log."
        ),
        "raw_code": code or "unclassified_error",
    }


def format_discord_error_embed(title: str, raw_error: str) -> Dict[str, Any]:
    """
    Builds a structured, human-readable Discord embed dictionary for an error alert.
    Technical error details (stack traces, JSON dumps) are kept in the log files.
    """
    info = format_exchange_error(raw_error)
    action_text = info.get("human_action") or info.get("action", "Check logs/trading.log for details.")
    code_text = info.get("raw_code", "error")

    description = (
        f"**🚨 Issue:** {info['human_title']}\n"
        f"{info['human_explanation']}\n\n"
        f"**💡 Recommended Action:**\n"
        f"{action_text}\n\n"
        f"*Exchange Code: `{code_text}` • Technical details recorded in `logs/trading.log`*"
    )

    return {
        "title": f"⚠️ {title}",
        "description": description,
        "color": 15158332,  # Red
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
