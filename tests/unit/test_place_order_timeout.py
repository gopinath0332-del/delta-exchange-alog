"""place_order timeout check: a fill counts only if the position moved in the order's direction."""

from unittest.mock import MagicMock, patch

import pytest

from api.rest_client import DeltaRestClient
from core.exceptions import APIError


def make_client(sizes, results):
    """Client whose position reads return `sizes` in turn and whose order calls return `results`."""
    client = object.__new__(DeltaRestClient)
    client.client = MagicMock()
    client.get_positions = MagicMock(
        side_effect=[[{"product_id": 7, "size": s}] if s else [] for s in sizes]
    )
    client._make_request = MagicMock(side_effect=results)
    return client


def place(client, side="buy"):
    with patch("api.rest_client.time.sleep"):
        return client.place_order(product_id=7, size=2, side=side, order_type="market_order")


def test_entry_timeout_while_still_flat_retries_instead_of_faking_a_fill():
    client = make_client(sizes=[0, 0], results=[Exception("read timed out"), {"id": 99}])
    assert place(client) == {"id": 99}
    assert client._make_request.call_count == 2


def test_entry_timeout_that_landed_is_not_sent_twice():
    client = make_client(sizes=[0, 2], results=[Exception("read timed out")])
    res = place(client)
    assert res["inferred_fill"] is True
    assert client._make_request.call_count == 1


def test_exit_timeout_that_closed_short_is_not_sent_twice():
    client = make_client(sizes=[-2, 0], results=[Exception("read timed out")])
    assert place(client, side="buy")["inferred_fill"] is True


def test_sell_entry_timeout_while_flat_retries():
    client = make_client(sizes=[0, 0], results=[Exception("connection reset"), {"id": 5}])
    assert place(client, side="sell") == {"id": 5}


def test_no_retry_when_position_cannot_be_read_before_order():
    client = make_client(sizes=[], results=[Exception("read timed out")])
    client.get_positions = MagicMock(side_effect=Exception("api down"))
    with pytest.raises(Exception, match="timed out"):
        place(client)
    assert client._make_request.call_count == 1


def test_no_retry_when_position_cannot_be_read_after_timeout():
    client = make_client(sizes=[0], results=[Exception("read timed out")])
    client.get_positions.side_effect = [[], Exception("api down")]
    with pytest.raises(APIError, match="could not be verified"):
        place(client)
    assert client._make_request.call_count == 1
