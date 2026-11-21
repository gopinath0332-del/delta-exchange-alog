"""
Error message formatter for human-readable exchange and bot alerts.

Translates cryptic Delta Exchange API errors (e.g. 'only_reduce_only_orders_allowed')
into clear, actionable explanations for Discord and log alerts.
"""

import json
import re
import time
from typing import Any, Dict, Optional, Tuple

KNOWN_ERROR_PATTERNS = [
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
            "or remove the symbol if it is being discontinued."
        ),
        "code": "only_reduce_only_orders_allowed",
    },
    {
        "pattern": r"insufficient_margin|margin_insufficient|insufficient.*balance",
        "title": "Insufficient Margin / Balance",
        "explanation": (
            "Your account does not have sufficient available margin to open "
            "this position with the requested leverage and size."
        ),
        "action": (
            "Deposit funds into your Delta account, decrease target margin / order size "
            "in settings.yaml, or close other positions to free up margin."
        ),
        "code": "insufficient_margin",
    },
    {
        "pattern": r"order_size_exceeds_max_limit|position_size_limit|max_notional_exceeded",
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
        "pattern": r"order_size_below_min|min_size|size_too_small",
        "title": "Order Size Below Minimum Requirement",
        "explanation": (
            "The calculated order quantity is smaller than the minimum allowable "
            "contract size on Delta Exchange."
        ),
        "action": (
            "Increase target margin or contract quantity to satisfy the minimum lot size."
        ),
        "code": "order_size_below_min",
    },
    {
        "pattern": r"price_band_breach|price_out_of_band",
        "title": "Price Outside Allowed Price Band",
        "explanation": (
            "The order limit price falls outside the allowable price execution band "
            "defined by Delta Exchange for this market."
        ),
        "action": (
            "Check current market volatility and ensure limit price is near Mark/LTP price."
        ),
        "code": "price_band_breach",
    },
    {
        "pattern": r"post_only_failed|would_cross_book",
        "title": "Post-Only Order Rejected",
        "explanation": (
            "The order was placed with Post-Only (maker), but executing it at the "
            "current market price would immediately cross the book and take liquidity."
        ),
        "action": (
            "Adjust limit price further away from the spread or allow taker execution."
        ),
        "code": "post_only_failed",
    },
    {
        "pattern": r"rate_limit_exceeded|too_many_requests|status_code=429",
        "title": "API Rate Limit Exceeded",
        "explanation": (
            "Too many requests sent to Delta Exchange API within a short period. "
            "Requests are being throttled."
        ),
        "action": (
            "The bot will automatically back off and retry. If this recurs, "
            "increase rate limit spacing in settings.yaml."
        ),
        "code": "rate_limit_exceeded",
    },
    {
        "pattern": r"expired_signature|invalid_signature|signature.*expired",
        "title": "Authentication / Clock Drift Error",
        "explanation": (
            "Delta Exchange rejected the request signature. This is typically caused "
            "by system clock drift or invalid API credentials."
        ),
        "action": (
            "Resynchronize your operating system clock with internet time (NTP) and "
            "verify API key/secret in your .env file."
        ),
        "code": "expired_signature",
    },
    {
        "pattern": r"product_not_found|symbol_not_found|invalid_product",
        "title": "Symbol Not Found / Delisted",
        "explanation": (
            "The specified product symbol does not exist on Delta Exchange or has "
            "been delisted."
        ),
        "action": (
            "Verify symbol spelling against Delta Exchange's active product list."
        ),
        "code": "product_not_found",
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
        
    return None


def format_exchange_error(raw_error: str) -> Dict[str, Any]:
    """
    Parses a raw exchange/bot error string and returns a human-readable interpretation.

    Returns dict with keys:
        - is_matched: bool
        - human_title: str
        - human_explanation: str
        - human_action: str
        - raw_code: str (extracted code or cleaned summary)
    """
    error_str = str(raw_error) if raw_error else ""
    code = extract_api_error_code(error_str)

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

    # Fallback for unrecognized errors
    clean_error = error_str
    # Strip full URLs to keep messages concise
    clean_error = re.sub(r"for url: https?://\S+", "", clean_error).strip()
    # Strip long stack trace noise if present
    if len(clean_error) > 300:
        clean_error = clean_error[:300] + "..."

    return {
        "is_matched": False,
        "human_title": "Exchange API Error",
        "human_explanation": clean_error,
        "human_action": "Check bot logs and Delta Exchange portal for more information.",
        "raw_code": code or "unknown_error",
    }


def format_discord_error_embed(title: str, raw_error: str) -> Dict[str, Any]:
    """
    Builds a structured, human-readable Discord embed dictionary for an error alert.
    """
    info = format_exchange_error(raw_error)
    error_str = str(raw_error)

    if info["is_matched"]:
        desc_parts = [
            f"**🚨 Issue:** {info['human_title']}",
            f"{info['human_explanation']}",
            "",
            f"**💡 Action Required:**",
            f"{info['human_action']}",
            "",
            f"```ansi\n\u001b[0;31mExchange Code:\u001b[0m {info['raw_code']}\n```",
        ]
        description = "\n".join(desc_parts)
    else:
        # Generic error with cleaned ANSI block
        clean_msg = info["human_explanation"]
        description = (
            f"**🚨 Issue:** {info['human_title']}\n"
            f"```ansi\n\u001b[0;31mError:\u001b[0m {clean_msg}\n```\n"
            f"**💡 Action:** {info['human_action']}"
        )

    return {
        "title": f"⚠️ {title}",
        "description": description,
        "color": 15158332,  # Red
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
