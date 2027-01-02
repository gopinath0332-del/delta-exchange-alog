"""
New Coin Scanner Module.
Scans Delta Exchange for newly listed perpetual contracts, warns when a live coin gets thin and
sends a weekly summary. Alerts only: it never places orders or changes settings.
"""

import os
import json
import time
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Tuple, Optional
import pandas as pd
import yaml
import ta

from core.config import Config
from api.rest_client import DeltaRestClient
from core.logger import get_logger
from core.trading import find_balance

logger = get_logger(__name__)

# State paths
STATE_FILE = "data/scanner_state.json"
OI_SNAPSHOTS_FILE = "data/oi_snapshots.json"

DAY = 86400
BAR = 7200  # 2h candles
MIN_CONTRACTS = 2  # the bot's smallest order: even, so half can be closed (core/trading.py)
REQUEST_GAP_SEC = 5.0  # the rate limiter is shared with the live trading threads
TOKEN_KINDS = {"xStock": "stock token", "metal": "commodity token"}  # Delta's own tags


def usd(value: float, decimals: int = 0) -> str:
    """Dollar amount in Indian grouping: 1234567 -> $12,34,567."""
    text = f"{abs(value):.{decimals}f}"
    whole, _, frac = text.partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    sign = "-" if value < 0 and float(text) else ""
    return f"{sign}${tail}" + (f".{frac}" if frac else "")


class NewCoinScanner:
    """Scans and monitors newly listed perpetual coins on Delta Exchange."""

    def __init__(self, client: DeltaRestClient, config: Config):
        self.client = client
        self.config = config
        self.scanner_config = self._load_scanner_config()
        self.failed: List[str] = []  # what could not be checked in this scan
        self._ensure_data_dir()

    def _load_scanner_config(self) -> dict:
        """Load coin scanner specific configuration. Every key has its default where it is used."""
        yaml_path = "config/coin_scanner.yaml"
        if os.path.exists(yaml_path):
            try:
                with open(yaml_path, "r") as f:
                    data = yaml.safe_load(f)
                    return data.get("coin_scanner", {})
            except Exception as e:
                logger.error(f"Failed to load config/coin_scanner.yaml: {e}")
        
        # Safe default configuration
        return {}

    def _ensure_data_dir(self):
        """Ensure the data folder exists."""
        os.makedirs("data", exist_ok=True)

    def _load_json(self, filepath: str) -> dict:
        """Helper to load JSON file safely."""
        if os.path.exists(filepath):
            try:
                with open(filepath, "r") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error loading JSON file {filepath}: {e}")
        return {}

    def _save_json(self, filepath: str, data: dict):
        """Helper to save JSON file safely."""
        try:
            with open(filepath, "w") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving JSON file {filepath}: {e}")

    def fetch_candidates(self) -> List[Dict[str, Any]]:
        """
        Fetch candidate perpetual products listed between 7 and 30 days ago.
        Handles API pagination cursor automatically.
        """
        logger.info("Fetching new coin candidates...")
        try:
            params = {
                "states": "live",
                "contract_types": "perpetual_futures",
                "page_size": 100
            }
            products = []
            
            while True:
                response = self.client._make_direct_request("/v2/products", params=params)
                if not response:
                    break
                
                batch = response.get("result", [])
                if not batch:
                    break
                    
                products.extend(batch)
                
                # Check for pagination cursor
                next_cursor = response.get("meta", {}).get("after")
                if not next_cursor:
                    break
                params["after"] = next_cursor

            now = datetime.now(timezone.utc)
            candidates = []

            min_age = self.scanner_config.get("min_listing_age_days", 7)
            max_age = self.scanner_config.get("max_listing_age_days", 30)

            for p in products:
                symbol = p.get("symbol", "")
                if not symbol.endswith("USD"):
                    continue

                created_at_str = p.get("launch_time", p.get("created_at"))
                if not created_at_str:
                    continue

                try:
                    # Parse timestamp (e.g. "2026-06-28T10:00:00Z")
                    created_at = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
                    age_days = (now - created_at).total_seconds() / (24 * 3600)

                    if min_age <= age_days <= max_age:
                        candidates.append({
                            "symbol": symbol,
                            "product_id": p.get("id"),
                            "created_at": created_at_str,
                            "age_days": round(age_days, 1)
                        })
                except Exception as e:
                    logger.warning(f"Error parsing created_at for {symbol}: {e}")

            logger.info(f"Fetched {len(products)} total products. Found {len(candidates)} candidates matching listing age filter.")
            return candidates

        except Exception as e:
            logger.error(f"Failed to fetch candidates: {e}", exc_info=True)
            self.failed.append("product list")
            return []

    def apply_heikin_ashi(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply Heikin Ashi transformation to candle DataFrame."""
        ha = df.copy()
        
        # Convert columns to float
        o = df["open"].astype(float)
        h = df["high"].astype(float)
        l = df["low"].astype(float)
        c = df["close"].astype(float)

        ha["close"] = (o + h + l + c) / 4.0
        
        ha_open = [(o.iloc[0] + c.iloc[0]) / 2.0]
        for i in range(1, len(df)):
            ha_open.append((ha_open[-1] + ha["close"].iloc[i - 1]) / 2.0)
        ha["open"] = ha_open
        
        ha["high"] = pd.concat([h, ha["open"], ha["close"]], axis=1).max(axis=1)
        ha["low"] = pd.concat([l, ha["open"], ha["close"]], axis=1).min(axis=1)
        return ha

    def update_oi_snapshots(self, symbol: str, current_oi: float):
        """Append today's OI snapshot and keep last 7 days."""
        snapshots = self._load_json(OI_SNAPSHOTS_FILE)
        
        if symbol not in snapshots:
            snapshots[symbol] = {}
            
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        snapshots[symbol][today_str] = current_oi
        
        # Sort and keep only the last 7 snapshots to prevent file bloating
        dates_sorted = sorted(snapshots[symbol].keys())
        if len(dates_sorted) > 7:
            for old_date in dates_sorted[:-7]:
                snapshots[symbol].pop(old_date)
                
        self._save_json(OI_SNAPSHOTS_FILE, snapshots)

    def check_oi_growth(self, symbol: str, current_oi: float) -> Tuple[bool, int, float]:
        """
        Check if Open Interest has been increasing for consecutive days.
        Returns: (is_growing_3_days, consecutive_days, growth_rate_3_days)
        """
        snapshots = self._load_json(OI_SNAPSHOTS_FILE)
        symbol_data = snapshots.get(symbol, {})
        
        # Get sorted historical snapshot entries
        sorted_dates = sorted(symbol_data.keys())
        if len(sorted_dates) < 3:
            # Not enough history yet - return False but show progress
            return False, len(sorted_dates), 0.0
            
        # Get last 3 values
        val_today = symbol_data[sorted_dates[-1]]
        val_yesterday = symbol_data[sorted_dates[-2]]
        val_day_before = symbol_data[sorted_dates[-3]]
        
        is_increasing = (val_today > val_yesterday) and (val_yesterday > val_day_before)
        
        # Calculate consecutive up days (max 5)
        consecutive = 0
        for i in range(len(sorted_dates) - 1, 0, -1):
            if symbol_data[sorted_dates[i]] > symbol_data[sorted_dates[i - 1]]:
                consecutive += 1
            else:
                break
                
        # Calculate 3-day growth rate
        growth_rate = 0.0
        if val_day_before > 0:
            growth_rate = (val_today - val_day_before) / val_day_before
            
        return is_increasing, consecutive, growth_rate

    def fetch_tickers(self) -> Dict[str, Dict[str, Any]]:
        """All perpetual tickers in one request: price, open interest, contract size and tags."""
        try:
            response = self.client._make_direct_request(
                "/v2/tickers", params={"contract_types": "perpetual_futures"}
            )
            tickers = {t["symbol"]: t for t in response.get("result", [])}
        except Exception as e:
            logger.error(f"Failed to fetch tickers: {e}", exc_info=True)
            tickers = {}
        if not tickers:
            self.failed.append("ticker list")
        return tickers

    def measure(self, symbol: str, ticker: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Volume, daily range and trend strength of one coin from its closed 2h candles.
        Returns None, and notes the coin in self.failed, if the data cannot be read.
        """
        try:
            if not ticker:
                raise ValueError("no ticker")
            now = int(time.time())
            candles = self.client.get_historical_candles(
                symbol=symbol, resolution="2h", start=now - 90 * DAY, end=now
            )
            if not candles:
                raise ValueError("no candles")
            df = pd.DataFrame(candles).astype(float).sort_values("time")
            df = df[df["time"] + BAR <= now].reset_index(drop=True)  # drop the unfinished candle

            contract_value = float(ticker["contract_value"])
            price = float(ticker["mark_price"])

            # Days are counted back from now; a day without a trade counts as zero volume
            day = ((now - df["time"] - BAR) // DAY).astype(int)
            n_days = int(day.max()) + 1
            traded = (df["volume"] * df["close"] * contract_value).groupby(day).sum()
            traded = traded.reindex(range(n_days), fill_value=0.0)
            daily = df.groupby(day).agg({"high": "max", "low": "min", "close": "last"})
            daily_range = ((daily["high"] - daily["low"]) / daily["close"] * 100.0).loc[:6].mean()
            week_avg = traded.iloc[:7].mean()

            ha = self.apply_heikin_ashi(df)
            ema20 = ta.trend.ema_indicator(ha["close"], window=20)
            adx = 0.0  # too short a history for ADX
            if len(ha) >= 28:
                adx = float(
                    ta.trend.ADXIndicator(ha["high"], ha["low"], ha["close"], window=14)
                    .adx()
                    .iloc[-1]
                )
            tags = ticker.get("tags") or []
            return {
                "symbol": symbol,
                "bars": len(df),
                "volume_days": min(n_days, 15),
                "avg_volume": float(traded.iloc[:15].mean()),
                "typical_volume": float(traded.iloc[:15].median()),
                "avg_volume_90d": float(traded.mean()),
                "rvol": round(float(traded.iloc[0] / week_avg), 2) if week_avg > 0 else 0.0,
                "daily_range_pct": round(float(daily_range), 2),
                "adx": round(adx, 2),
                "trend": "up" if ha["close"].iloc[-1] > ema20.iloc[-1] else "down",
                "oi_value_usd": float(ticker.get("oi_value_usd") or 0.0),
                "min_order_usd": MIN_CONTRACTS * contract_value * price,
                "kind": next((TOKEN_KINDS[t] for t in tags if t in TOKEN_KINDS), "crypto"),
            }
        except Exception as e:
            logger.error(f"Error measuring {symbol}: {e}", exc_info=True)
            self.failed.append(symbol)
            return None

    def evaluate_candidate(
        self, candidate: Dict[str, Any], ticker: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        """Measure a new listing and check the entry filters. None if it cannot be judged yet."""
        symbol = candidate["symbol"]
        # Saved before any filter, so the open-interest history builds up on quiet days too
        if ticker and ticker.get("oi_value_usd"):
            self.update_oi_snapshots(symbol, float(ticker["oi_value_usd"]))

        metrics = self.measure(symbol, ticker)
        if not metrics or metrics["bars"] < 84:  # 7 days of 2h candles
            return None

        oi_growing, oi_days, oi_growth_rate = self.check_oi_growth(symbol, metrics["oi_value_usd"])
        cfg = self.scanner_config
        filters = {
            "volume": metrics["avg_volume"] >= cfg.get("min_avg_volume_usd", 500000),
            "rvol": metrics["rvol"] >= cfg.get("min_rvol", 2.0),
            "adx": metrics["adx"] >= cfg.get("min_adx", 25),
            "daily_range": metrics["daily_range_pct"] >= cfg.get("min_daily_range_pct", 8.0),
            "oi_growth": oi_growing or oi_days >= cfg.get("min_oi_growth_days", 3),
        }
        return {
            **metrics,
            "product_id": candidate["product_id"],
            "age_days": candidate["age_days"],
            "consecutive_oi_days": oi_days,
            "oi_growth_rate": oi_growth_rate,
            "filters": filters,
            "passes": all(filters.values()),
        }

    def score_and_rank(self, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Rank the qualified candidates using percentile ranking.
        Score = 0.4*Vol_Rank + 0.3*OI_Rank + 0.2*Daily_Range_Rank + 0.1*ADX_Rank
        """
        if not candidates:
            return []
            
        # Helper to get relative percentile ranks
        def get_ranks(values: list, reverse: bool = False) -> list:
            if not values:
                return []
            series = pd.Series(values)
            if reverse:
                return (series.rank(method="min", ascending=False) / len(series)).tolist()
            return (series.rank(method="min", ascending=True) / len(series)).tolist()

        # Extract values for ranking
        vols = [c["avg_volume"] for c in candidates]
        oi_growths = [c["oi_growth_rate"] for c in candidates]
        ranges = [c["daily_range_pct"] for c in candidates]
        adxs = [c["adx"] for c in candidates]
        
        # Calculate ranks (higher values are better, so ascending=True matches higher percentile)
        vol_ranks = get_ranks(vols)
        oi_ranks = get_ranks(oi_growths)
        range_ranks = get_ranks(ranges)
        adx_ranks = get_ranks(adxs)
        
        ranked_candidates = []
        for i, c in enumerate(candidates):
            score = (
                0.4 * vol_ranks[i] +
                0.3 * oi_ranks[i] +
                0.2 * range_ranks[i] +
                0.1 * adx_ranks[i]
            ) * 100.0
            
            c_copy = c.copy()
            c_copy["score"] = round(score, 1)
            ranked_candidates.append(c_copy)
            
        # Sort by score descending
        ranked_candidates.sort(key=lambda x: x["score"], reverse=True)
        return ranked_candidates

    def save_monitored_coins(self, qualified: List[Dict[str, Any]]):
        """Save newly qualified coins to the monitored list in scanner_state.json."""
        state = self._load_json(STATE_FILE)
        
        if "monitored_coins" not in state:
            state["monitored_coins"] = []
            
        monitored_symbols = {m["symbol"] for m in state["monitored_coins"]}
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        
        for q in qualified:
            symbol = q["symbol"]
            if symbol not in monitored_symbols:
                state["monitored_coins"].append({
                    "symbol": symbol,
                    "date_added": today_str,
                    "peak_oi": q["oi_value_usd"],
                    "consecutive_low_adx_days": 0
                })
                logger.info(f"Added {symbol} to monitored coins state.")
                
        state["last_run_date"] = today_str
        self._save_json(STATE_FILE, state)

    def check_removal_criteria(self, tickers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Evaluate currently monitored coins in scanner_state.json against removal rules.
        Removes triggering coins from state and returns list of warnings.
        """
        state = self._load_json(STATE_FILE)
        cfg = self.scanner_config
        vol_min = cfg.get("removal_avg_volume_usd", 250000)
        oi_ratio = cfg.get("removal_oi_pct_of_peak", 0.40)
        range_min = cfg.get("removal_daily_range_pct_min", 3.0)
        adx_min = cfg.get("removal_adx_min", 20)
        adx_days = cfg.get("removal_adx_days", 30)

        warnings, remaining = [], []
        for m in state.get("monitored_coins", []):
            time.sleep(REQUEST_GAP_SEC)
            now = self.measure(m["symbol"], tickers.get(m["symbol"]))
            if not now:
                remaining.append(m)  # keep the coin if it could not be checked
                continue

            oi = now["oi_value_usd"]
            m["peak_oi"] = max(m.get("peak_oi", 0.0), oi)
            low_days = m.get("consecutive_low_adx_days", 0) + 1 if now["adx"] < adx_min else 0
            m["consecutive_low_adx_days"] = low_days

            reasons = []
            if now["avg_volume"] < vol_min:
                reasons.append(f"Average volume below {usd(vol_min)} a day")
            if m["peak_oi"] > 0 and oi / m["peak_oi"] < oi_ratio:
                reasons.append(f"Open interest below {oi_ratio:.0%} of its peak")
            if now["daily_range_pct"] < range_min:
                reasons.append(f"Daily range below {range_min:g}%")
            if low_days >= adx_days:
                reasons.append(f"ADX below {adx_min} for {adx_days} days")

            if reasons:
                warnings.append({**now, "reasons": reasons, "peak_oi": m["peak_oi"]})
                logger.info(f"Monitored coin {m['symbol']} triggered removal criteria: {reasons}")
            else:
                remaining.append(m)

        state["monitored_coins"] = remaining
        self._save_json(STATE_FILE, state)
        return warnings

    def live_coins(self) -> List[str]:
        """Symbols the bot trades: every strategy under multi_coin in settings.yaml."""
        strategies = self.config.settings.get("multi_coin", {}).values()
        return list(
            dict.fromkeys(
                c["symbol"]
                for s in strategies
                if isinstance(s, dict)
                for c in s.get("symbols") or []
            )
        )

    def check_live_coins(self, tickers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Coins the bot trades whose typical (median) daily volume of 15 days is too low.
        Returns only the coins that became thin since the last scan; the weekly summary lists all.
        """
        state = self._load_json(STATE_FILE)
        before = state.get("thin_live_coins", [])
        limit = self.scanner_config.get("live_min_typical_volume_usd", 200000)
        thin, new = [], []
        for symbol in self.live_coins():
            time.sleep(REQUEST_GAP_SEC)
            now = self.measure(symbol, tickers.get(symbol))
            if now is None:
                if symbol in before:
                    thin.append(symbol)  # unknown today: keep the last known status
            elif now["typical_volume"] < limit:
                thin.append(symbol)
                if symbol not in before:
                    new.append({**now, "limit": limit})
        state["thin_live_coins"] = thin
        self._save_json(STATE_FILE, state)
        return new

    def margin_cap(self) -> Optional[float]:
        """Largest margin the bot uses for one trade, or None if the wallet cannot be read."""
        try:
            risk = self.config.risk_management
            wallet = find_balance(self.client.get_wallet_balance(), risk.settlement_asset)
            cap = float(wallet["balance"]) * risk.fractional_margin_cap
            return min(cap, risk.max_margin_usd) if risk.max_margin_usd else cap
        except Exception as e:
            logger.warning(f"Scanner could not read the wallet for the margin cap: {e}")
            return None

    def weekly_summary(self, checked: int) -> Optional[Dict[str, Any]]:
        """Count this scan; every 7 days (and after the first scan) return the totals and reset."""
        state = self._load_json(STATE_FILE)
        week = state.get("week", {"scans": 0, "checked": 0, "failed": {}})
        week["scans"] += 1
        week["checked"] += checked
        for name in self.failed:
            week["failed"][name] = week["failed"].get(name, 0) + 1

        today = datetime.now(timezone.utc).date()
        last = state.get("last_summary_date")
        due = not last or (today - datetime.strptime(last, "%Y-%m-%d").date()).days >= 7
        summary = None
        if due:
            summary = {
                **week,
                "monitored": [m["symbol"] for m in state.get("monitored_coins", [])],
                "thin": state.get("thin_live_coins", []),
            }
            state["last_summary_date"] = today.isoformat()
            state.pop("week", None)
        else:
            state["week"] = week
        state["last_run_date"] = today.isoformat()
        self._save_json(STATE_FILE, state)
        return summary

    def run_daily_scan(self) -> Dict[str, Any]:
        """
        Check new listings, the coins found earlier and the coins the bot trades.

        Returns:
            Dict with "qualified", "removals", "thin" (lists) and "summary" (weekly, else None).
        """
        logger.info("Executing New Coin Scanner Daily run...")
        self.failed = []
        tickers = self.fetch_tickers()
        qualified: List[Dict[str, Any]] = []
        removals: List[Dict[str, Any]] = []
        thin: List[Dict[str, Any]] = []
        checked = 0

        if tickers:
            known = {m["symbol"] for m in self._load_json(STATE_FILE).get("monitored_coins", [])}
            known.update(self.live_coins())
            removals = self.check_removal_criteria(tickers)

            for c in self.fetch_candidates():
                time.sleep(REQUEST_GAP_SEC)
                checked += 1
                metrics = self.evaluate_candidate(c, tickers.get(c["symbol"]))
                # One alert per coin: not again every day, and not for a coin already traded
                if metrics and metrics["passes"] and c["symbol"] not in known:
                    qualified.append(metrics)
            qualified = self.score_and_rank(qualified)[: self.scanner_config.get("top_n_coins", 3)]
            if qualified:
                cap = self.margin_cap()
                for q in qualified:
                    q["margin_cap"] = cap
                self.save_monitored_coins(qualified)

            thin = self.check_live_coins(tickers)

        return {
            "qualified": qualified,
            "removals": removals,
            "thin": thin,
            "summary": self.weekly_summary(checked),
        }

    def run_startup_check_if_needed(self) -> Optional[Dict[str, Any]]:
        """Run daily scan on startup if not already run today."""
        state = self._load_json(STATE_FILE)
        last_run = state.get("last_run_date")
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        
        if last_run != today_str:
            logger.info(f"Scanner has not run today yet (last run: {last_run}). Running startup scan...")
            return self.run_daily_scan()
        else:
            logger.info("Scanner already ran today. Skipping startup scan.")
            return None
