"""One wallet parser for every Delta response shape."""

import pytest

from core.runner import _wallet_balance_str
from core.trading import find_balance

USD = {"asset_symbol": "USD", "balance": "1200", "available_balance": "900"}
USDT = {"asset_symbol": "USDT", "balance": "50", "available_balance": "40"}


@pytest.mark.parametrize("wallet", [
    [USDT, USD],                      # bare list
    {"result": [USDT, USD]},          # wrapped list (usual Delta shape)
    {"result": USD},                  # single balance object
    {"result": {"USD": USD}},         # dict keyed by asset
])
def test_find_balance_all_shapes(wallet):
    assert find_balance(wallet, "USD") == USD


@pytest.mark.parametrize("wallet", [{"result": [USDT]}, {"result": []}, None, "error"])
def test_find_balance_missing(wallet):
    assert find_balance(wallet, "USD") == {}


def test_startup_string_prefers_usd_then_usdt_then_first():
    assert _wallet_balance_str({"result": [USDT, USD]}) == "$900.00"
    assert _wallet_balance_str({"result": [{"asset_symbol": "BTC", "available_balance": "1"}, USDT]}) == "$40.00"
    assert _wallet_balance_str({"result": [{"asset_symbol": "BTC", "available_balance": "1"}]}) == "$1.00 (BTC)"
    assert _wallet_balance_str({"result": []}) == "N/A"
