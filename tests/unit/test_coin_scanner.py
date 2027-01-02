"""Offline tests for the new-coin scanner: measures, filters, live-coin warnings and alert texts."""

import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import core.coin_scanner as cs
from core.runner import _scanner_messages, _send_scanner_discord_messages

NOW = 1_800_000_000
PRICE = 10.0


def candles(daily_usd, swing=0.005, slope=0.0):
    """2h candles ending at NOW plus one unfinished one. daily_usd: dollars per day, newest first."""
    out = []
    for day, dollars in enumerate(daily_usd):
        for bar in range(12):
            close = PRICE * (1 - slope) ** (day * 12 + bar)
            out.append(dict(time=NOW - cs.BAR * (day * 12 + bar + 1), open=close, high=close * (1 + swing), low=close * (1 - swing), close=close, volume=dollars / 12 / close))  # fmt: skip
    unfinished = dict(time=NOW - 60, open=PRICE, high=PRICE * 9, low=PRICE, close=PRICE, volume=1e12)
    return [unfinished] + out


class Client:
    def __init__(self, coins, listed=(), balance="1000"):
        self.coins, self.listed, self.balance = coins, listed, balance
        self.tickers = {
            s: dict(symbol=s, mark_price=str(PRICE), contract_value="1", oi_value_usd="5000", tags=[])
            for s in coins
        }

    def _make_direct_request(self, endpoint, params=None):
        if endpoint == "/v2/tickers":
            return {"result": list(self.tickers.values())}
        made = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
        return {"result": [dict(symbol=s, id=1, launch_time=made) for s in self.listed], "meta": {}}

    def get_historical_candles(self, symbol, **_):
        return self.coins[symbol]

    def get_wallet_balance(self):
        return {"result": [{"asset_symbol": "USD", "balance": self.balance}]}


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(cs, "OI_SNAPSHOTS_FILE", str(tmp_path / "oi.json"))
    monkeypatch.setattr(cs, "REQUEST_GAP_SEC", 0)
    monkeypatch.setattr(cs.NewCoinScanner, "_ensure_data_dir", lambda self: None)
    monkeypatch.setattr(cs.time, "time", lambda: NOW)

    def build(client, live=()):
        config = SimpleNamespace(
            settings={"multi_coin": {"donchian_channel": {"symbols": [{"symbol": s} for s in live]}, "ema_supertrend": {"symbols": []}}},  # fmt: skip
            risk_management=SimpleNamespace(settlement_asset="USD", fractional_margin_cap=0.07, max_margin_usd=1000.0),  # fmt: skip
        )
        return cs.NewCoinScanner(client, config)

    return build


def oi_rising(symbol):
    with open(cs.OI_SNAPSHOTS_FILE, "w") as f:
        json.dump({symbol: {"2020-01-01": 1, "2020-01-02": 2, "2020-01-03": 3}}, f)


GOOD = [3e6] + [6e5] * 19  # a busy last day on top of a good average


def test_indian_grouping():
    assert cs.usd(1234567) == "$12,34,567"
    assert cs.usd(12345678.9, 2) == "$1,23,45,678.90"
    assert cs.usd(-52302) == "-$52,302"
    assert cs.usd(999) == "$999"
    assert cs.usd(-0.2) == "$0"


def test_measure_uses_dollar_volume_of_closed_candles(make):
    client = Client({"AUSD": candles([150e3] + [0] * 14 + [900e3] * 5)})
    m = make(client).measure("AUSD", client.tickers["AUSD"])
    assert m["avg_volume"] == pytest.approx(10e3)  # 15 days only, the unfinished candle left out
    assert m["typical_volume"] == 0
    assert m["avg_volume_90d"] == pytest.approx((150e3 + 5 * 900e3) / 20)
    assert m["rvol"] == 7
    assert m["min_order_usd"] == 20


def test_contract_value_scales_volume_and_order(make):
    client = Client({"AUSD": candles([1000] * 20)})
    client.tickers["AUSD"]["contract_value"] = "10"
    m = make(client).measure("AUSD", client.tickers["AUSD"])
    assert m["avg_volume"] == pytest.approx(10e3) and m["min_order_usd"] == 200


def test_days_without_candles_count_as_zero_volume(make):
    rows = candles([1e6] * 20)
    gap = [c for c in rows if not NOW - 9 * cs.DAY <= c["time"] < NOW - 4 * cs.DAY]
    client = Client({"AUSD": gap})
    assert make(client).measure("AUSD", client.tickers["AUSD"])["avg_volume"] == pytest.approx(10e6 / 15)


def test_daily_range_is_per_day_not_per_candle(make):
    # Each 2h candle moves about 2%, the day about 12%: the old 2h measure would never reach 8%
    client = Client({"AUSD": candles([1e6] * 20, slope=0.001)})
    small = make(client).measure("AUSD", client.tickers["AUSD"])["daily_range_pct"]
    client.coins["AUSD"] = candles([1e6] * 20, slope=0.01)
    large = make(client).measure("AUSD", client.tickers["AUSD"])["daily_range_pct"]
    assert small < 8 < large


@pytest.mark.parametrize("slope, trend", [(0.01, "up"), (-0.01, "down")])
def test_rising_and_falling_coins_both_qualify_once(make, slope, trend):
    client = Client({"AUSD": candles(GOOD, slope=slope)}, listed=["AUSD"])
    oi_rising("AUSD")
    scanner = make(client)
    found = scanner.run_daily_scan()["qualified"]
    assert [(q["symbol"], q["trend"], q["margin_cap"]) for q in found] == [("AUSD", trend, 70)]
    assert scanner.run_daily_scan()["qualified"] == []  # watched now, no second alert


def test_no_listing_alert_for_low_volume_or_live_coin(make):
    client = Client({"AUSD": candles([v / 10 for v in GOOD], slope=0.01)}, listed=["AUSD"])
    oi_rising("AUSD")
    assert make(client).run_daily_scan()["qualified"] == []
    client.coins["AUSD"] = candles(GOOD, slope=0.01)
    assert make(client, live=["AUSD"]).run_daily_scan()["qualified"] == []


def test_thin_live_coin_warns_once_and_again_after_recovery(make):
    client = Client({"AUSD": candles([1e5] * 20), "BUSD": candles([1e6] * 20)})
    scanner = make(client, live=["AUSD", "BUSD"])
    thin = lambda: [w["symbol"] for w in scanner.run_daily_scan()["thin"]]
    assert thin() == ["AUSD"]
    assert thin() == []
    client.coins["AUSD"] = []  # a failed download must not look like a recovery
    assert thin() == []
    client.coins["AUSD"] = candles([1e5] * 20)
    assert thin() == []
    client.coins["AUSD"] = candles([1e6] * 20)
    assert thin() == []
    client.coins["AUSD"] = candles([1e5] * 20)
    assert thin() == ["AUSD"]


def test_one_big_day_does_not_hide_a_thin_coin(make):
    client = Client({"AUSD": candles([5e7] + [1e5] * 19)})
    assert len(make(client, live=["AUSD"]).run_daily_scan()["thin"]) == 1


def test_watched_coin_is_dropped_when_volume_falls(make):
    with open(cs.STATE_FILE, "w") as f:
        json.dump({"monitored_coins": [{"symbol": "AUSD", "peak_oi": 5000}, {"symbol": "GONEUSD"}]}, f)
    client = Client({"AUSD": candles([1e5] * 20, slope=0.01)})
    scanner = make(client)
    removed = scanner.run_daily_scan()["removals"]
    assert [r["symbol"] for r in removed] == ["AUSD"]
    assert removed[0]["reasons"] == ["Average volume below $2,50,000 a day"]
    # A coin that could not be checked stays on the list
    assert [m["symbol"] for m in scanner._load_json(cs.STATE_FILE)["monitored_coins"]] == ["GONEUSD"]


def test_weekly_summary_first_scan_then_every_seven_days(make):
    client = Client({"AUSD": candles([1e5] * 20)}, listed=["AUSD"])
    scanner = make(client, live=["AUSD", "GONEUSD"])
    first = scanner.run_daily_scan()["summary"]
    assert first["scans"] == 1 and first["checked"] == 1
    assert first["thin"] == ["AUSD"] and first["failed"] == {"GONEUSD": 1}
    assert scanner.run_daily_scan()["summary"] is None
    state = scanner._load_json(cs.STATE_FILE)
    state["last_summary_date"] = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    scanner._save_json(cs.STATE_FILE, state)
    again = scanner.run_daily_scan()["summary"]
    assert again["scans"] == 2 and again["failed"] == {"GONEUSD": 2}


def test_exchange_down_is_reported_and_keeps_state(make):
    client = Client({"AUSD": candles([1e5] * 20)})
    scanner = make(client, live=["AUSD"])
    scanner.run_daily_scan()
    client.tickers = {}
    assert scanner.run_daily_scan()["thin"] == []
    state = scanner._load_json(cs.STATE_FILE)
    assert state["thin_live_coins"] == ["AUSD"] and state["week"]["failed"] == {"ticker list": 1}


@pytest.mark.parametrize("balance, text", [("1000", "within your $70.00"), ("10", "ABOVE your $0.70"), (None, "cap unknown")])  # fmt: skip
def test_alert_shows_token_kind_and_smallest_order(make, balance, text):
    client = Client({"AUSD": candles(GOOD, slope=0.01)}, listed=["AUSD"], balance=balance)
    client.tickers["AUSD"]["tags"] = ["xStock"]
    oi_rising("AUSD")
    sent = []
    notifier = SimpleNamespace(send_status_message=lambda **k: sent.append(k))
    _send_scanner_discord_messages(notifier, make(client).run_daily_scan())
    listing, weekly = sent
    assert "stock token" in listing["message"] and text in listing["message"]
    assert "$20.00, margin $4.00 at 5x" in listing["message"]
    assert "average $7,60,000, typical $6,00,000" in listing["message"]
    assert "New listings watched**: AUSD" in weekly["message"]


def test_quiet_day_sends_nothing():
    assert _scanner_messages(dict(qualified=[], thin=[], removals=[], summary=None)) == []
