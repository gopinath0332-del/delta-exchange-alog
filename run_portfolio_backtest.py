#!/usr/bin/env python3
"""
Portfolio Backtest Runner
=========================
Runs backtests for all coins defined in multi_coin.donchian_channel
in settings.yaml and generates individual + combined portfolio reports.

Usage:
    python run_portfolio_backtest.py --data-folder ../backtest-data/crypto-futures
    python run_portfolio_backtest.py  # uses default data folder from config
"""

import argparse
import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd

# Force UTC timezone for consistent backtest reporting
os.environ['TZ'] = 'UTC'
if hasattr(time, 'tzset'):
    time.tzset()

from core.logger import setup_logging, get_logger
from core.config import get_config
from core.trading import get_trade_config
from backtest.data_loader import DataLoader
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_metrics
from backtest.reporter import Reporter
from backtest.candle_transform import apply_heikin_ashi
from backtest.market_costs import MarketCosts


# ─── Portfolio definition ────────────────────────────────────────────────────
# Dynamically loaded from multi_coin.donchian_channel.symbols in settings.yaml
STRATEGY_NAME = "donchian_channel"
INITIAL_PORTFOLIO_CAPITAL = 1000.0  # Total portfolio budget in USD


def load_portfolio_from_settings(config, strategy_name: str = STRATEGY_NAME) -> list[dict]:
    """Load portfolio coin definitions from settings.yaml (multi_coin.<strategy>.symbols)."""
    multi_coin_cfg = config.settings.get("multi_coin", {})
    strategy_cfg = multi_coin_cfg.get(strategy_name, {})
    raw_symbols = strategy_cfg.get("symbols", []) or []

    portfolio = []
    for entry in raw_symbols:
        if not isinstance(entry, dict) or not entry.get("symbol") or not entry.get("timeframe"):
            continue
        portfolio.append({
            "symbol": entry["symbol"],
            "timeframe": str(entry["timeframe"]),
            "candle_type": entry.get("candle_type", "standard"),
            "leverage": entry.get("leverage", 5),
        })
    return portfolio

# Subfolder name for this portfolio run's data files  
TF_TO_SUBFOLDER = {
    "1h": "delta_crypto_data_1H",
    "2h": "delta_crypto_data_2H",
    "4h": "delta_crypto_data_4H",
    "6h": "delta_crypto_data_6H",
}


def find_csv(data_root: str, symbol: str, timeframe: str) -> Path | None:
    """Locate a symbol's CSV file across timeframe subfolders."""
    subfolder = TF_TO_SUBFOLDER.get(timeframe)
    if subfolder:
        for base in (Path(data_root), Path(data_root) / "Futures"):
            p = base / subfolder / f"{symbol}_{timeframe}.csv"
            if p.exists():
                return p
    # Fallback: flat directory
    p = Path(data_root) / f"{symbol}_{timeframe}.csv"
    return p if p.exists() else None


def run_single_coin(
    coin_cfg: dict,
    data_root: str,
    reporter: Reporter,
    per_coin_capital: float,
    start_ts: int | None = None,
    end_ts: int | None = None,
) -> dict | None:
    """Run backtest for one coin and return its metrics dict."""
    logger = get_logger(__name__)
    symbol = coin_cfg["symbol"]
    timeframe = coin_cfg["timeframe"]
    candle_type_str = coin_cfg.get("candle_type", "standard")
    leverage = coin_cfg.get("leverage", 5)

    # Normalize candle type for internal use
    internal_candle = "heikin_ashi" if "heikin" in candle_type_str.lower() else "standard"

    filepath = find_csv(data_root, symbol, timeframe)
    if filepath is None:
        logger.error(f"[{symbol}] CSV not found for {symbol}_{timeframe} in {data_root}")
        return None

    loader = DataLoader(str(filepath.parent))
    df = loader.load_data(filepath)
    if df.empty:
        logger.warning(f"[{symbol}] No data loaded from {filepath}")
        return None

    # Filter by requested date range (or default to past 1 year)
    if start_ts is not None:
        df = df[df["time"] >= start_ts]
    else:
        now_ts = int(time.time())
        one_year_ago_ts = now_ts - (365 * 24 * 3600)
        df = df[df["time"] >= one_year_ago_ts]
    if end_ts is not None:
        df = df[df["time"] <= end_ts]
    df = df.reset_index(drop=True)
    if df.empty:
        logger.warning(f"[{symbol}] No data within the requested date range")
        return None

    logger.info(f"[{symbol}] {len(df)} bars | {timeframe} | {internal_candle} candles")

    # Apply Heikin Ashi transform for signal generation, keeping raw OHLC for real fill prices
    raw_df = df.copy()
    if internal_candle == "heikin_ashi":
        df = apply_heikin_ashi(df)

    # Load strategy
    from strategies.donchian_strategy import DonchianChannelStrategy
    strategy = DonchianChannelStrategy()
    strategy.timeframe = timeframe
    if hasattr(strategy, "_update_bars_per_day"):
        strategy._update_bars_per_day(timeframe)
    strategy.leverage = leverage

    # Live-accurate sizing: every coin references the FULL shared wallet.
    # fractional sizing → risk = 1.5% × $1,000 = $15/trade,
    # margin cap        → 7%  × $1,000 = $70/trade  (matches live bot)
    from core.config import get_config as _gc
    cfg = _gc()
    original_capital = cfg.backtesting.initial_capital
    cfg.backtesting.initial_capital = per_coin_capital   # per_coin_capital == total wallet ($1,000)

    engine = BacktestEngine(strategy, symbol, timeframe, STRATEGY_NAME, leverage=leverage)
    engine.initial_capital = per_coin_capital
    engine.equity = per_coin_capital
    from core.trading import get_contract_value
    market_costs = MarketCosts.build(
        symbol, raw_df, data_root, get_contract_value(symbol),
        lookback_bars=getattr(cfg.backtesting, "volume_lookback_bars", 20),
    )
    if engine.funding_enabled and not market_costs.has_funding:
        logger.warning(f"[{symbol}] No funding history in {data_root}; funding not charged")
    engine.market_costs = market_costs

    trades, equity_df = engine.run(df, raw_df=raw_df if internal_candle == "heikin_ashi" else None)

    # Restore config capital
    cfg.backtesting.initial_capital = original_capital

    metrics = calculate_metrics(
        strategy_name=f"{STRATEGY_NAME} ({symbol})",
        initial_capital=per_coin_capital,
        final_capital=engine.equity,
        trades=trades,
        equity_df=equity_df,
        data_df=df,
    )
    metrics["Symbol"] = symbol
    metrics["Timeframe"] = timeframe
    metrics["Candle Type"] = "Heikin Ashi" if internal_candle == "heikin_ashi" else "Standard"
    metrics["Leverage"] = leverage
    # Attach raw data so portfolio dashboard can build equity curve + monthly heatmap
    metrics["_equity_df"] = equity_df
    metrics["_trades"]    = trades
    metrics["_raw_batch"] = {
        "symbol": symbol,
        "timeframe": timeframe,
        "leverage": leverage,
        "enable_partial_tp": getattr(strategy, "enable_partial_tp", False),
        "stop_loss_pct": engine.stop_loss_pct,
        "raw_trades": getattr(strategy, "trades", []),
        "market_costs": market_costs,
    }

    # Per-coin HTML report
    trades_df = pd.DataFrame(trades)
    if not trades_df.empty:
        csv_path = reporter.reports_dir / f"{symbol}_{timeframe}_trades.csv"
        trades_df.to_csv(csv_path, index=False)

    reporter.generate_report(
        symbol=symbol,
        timeframe=timeframe,
        metrics=metrics,
        trades=trades,
        equity_df=equity_df,
        candle_type=internal_candle,
    )

    logger.info(
        f"[{symbol}] Done | Return: {metrics['Total Return %']:+.2f}% | "
        f"PF: {metrics['Profit Factor']:.2f} | "
        f"WR: {metrics['Win Rate %']:.1f}% | "
        f"Trades: {metrics['Number of Trades']}"
    )
    return metrics


def _build_trade_diagnostics(all_metrics: list[dict], wallet: float) -> dict:
    """Aggregate portfolio-wide trade diagnostics for the dark analytics dashboard."""
    records = []
    for m in all_metrics:
        sym = m["Symbol"]
        for t in (m.get("_trades") or []):
            entry_str = str(t.get("Entry Time") or "").split(" (")[0].strip()
            exit_str = str(t.get("Exit Time") or "").split(" (")[0].strip()
            edt = pd.to_datetime(exit_str, format="%d-%m-%y %H:%M", errors="coerce")
            sdt = pd.to_datetime(entry_str, format="%d-%m-%y %H:%M", errors="coerce")
            if pd.isna(edt):
                continue
            pnl = float(t.get("Profit/Loss", 0) or 0)
            margin = float(t.get("Margin", 0) or 0)
            fee = float(t.get("Fee", 0) or 0)
            base_cap = wallet * 0.07  # 7% fixed margin baseline ($70 on $1,000)
            fixed_pnl = pnl * (base_cap / margin) if margin > 0 else pnl
            dur_mins = ((edt - sdt).total_seconds() / 60.0) if pd.notna(sdt) else 0.0
            records.append({
                "symbol": sym,
                "entry_dt": sdt,
                "exit_dt": edt,
                "pnl": pnl,
                "fixed_pnl": fixed_pnl,
                "margin": margin,
                "fee": fee,
                "side": str(t.get("Position Type") or "UNKNOWN").upper(),
                "exit_type": str(t.get("Exit Type") or "OTHER").upper(),
                "bars_held": float(t.get("Bars Held", 0) or 0),
                "mae_pct": float(t.get("MAE %", 0) or 0),
                "mfe_pct": float(t.get("MFE %", 0) or 0),
                "dur_mins": max(dur_mins, 0.0),
            })

    if not records:
        return {"empty": True}

    df = pd.DataFrame(records).sort_values("exit_dt").reset_index(drop=True)
    df["trade_num"] = df.index + 1
    df["cum_dyn"] = df["pnl"].cumsum()
    df["cum_fix"] = df["fixed_pnl"].cumsum()
    df["dd_dyn"] = df["cum_dyn"] - df["cum_dyn"].cummax()
    df["dd_fix"] = df["cum_fix"] - df["cum_fix"].cummax()
    df["month"] = df["exit_dt"].dt.strftime("%Y-%m")
    df["year"] = df["exit_dt"].dt.year
    df["month_num"] = df["exit_dt"].dt.month
    df["dow"] = df["entry_dt"].dt.day_name().fillna(df["exit_dt"].dt.day_name())
    entry_hour = df["entry_dt"].dt.hour.fillna(df["exit_dt"].dt.hour)

    def _session(h):
        if h < 8:
            return "Asia (00:00-08:00 UTC)"
        if h < 16:
            return "Europe (08:00-16:00 UTC)"
        return "US (16:00-24:00 UTC)"

    df["session"] = entry_hour.apply(_session)
    df["is_win"] = df["pnl"] > 0

    return {
        "empty": False,
        "df": df,
        "total_trades": len(df),
        "wins": int(df["is_win"].sum()),
        "losses": int((~df["is_win"]).sum()),
        "gross_profit": float(df.loc[df["pnl"] > 0, "pnl"].sum()),
        "gross_loss": float(abs(df.loc[df["pnl"] < 0, "pnl"].sum())),
        "total_fees": float(df["fee"].sum()),
        "dyn_peak": float(df["cum_dyn"].max()),
        "fix_peak": float(df["cum_fix"].max()),
        "dyn_max_dd": float(df["dd_dyn"].min()),
        "fix_max_dd": float(df["dd_fix"].min()),
        "peak_margin": float(df["margin"].max()),
        "avg_margin": float(df["margin"].mean()),
        "avg_hold_mins": float(df["dur_mins"].mean()),
        "avg_win_mins": float(df.loc[df["is_win"], "dur_mins"].mean()) if df["is_win"].any() else 0.0,
        "avg_loss_mins": float(df.loc[~df["is_win"], "dur_mins"].mean()) if (~df["is_win"]).any() else 0.0,
        "avg_bars": float(df["bars_held"].mean()),
        "avg_mfe": float(df["mfe_pct"].mean()),
        "avg_mae": float(df["mae_pct"].mean()),
    }


def _fmt_dur(mins: float) -> str:
    if mins <= 0:
        return "0m"
    if mins < 60:
        return f"{mins:.0f}m"
    hrs = mins / 60.0
    if hrs < 24:
        return f"{hrs:.1f} hrs"
    return f"{hrs / 24.0:.1f} days"


def _build_diagnostic_html(diag: dict, wallet: float) -> tuple[str, str, str, dict]:
    """Build the Image-1 & Image-2 style dark analytics sections using Plotly + HTML/CSS."""
    import plotly.graph_objects as go

    if diag.get("empty"):
        return "", "", "", {}

    df = diag["df"]

    # ── 1A. Cumulative P&L Curve: Dynamic vs Fixed-Margin ($70)
    fig_cum = go.Figure()
    fig_cum.add_trace(go.Scatter(
        x=df["exit_dt"], y=df["cum_dyn"],
        mode="lines", name="Dynamic Compounding P&L ($)",
        line=dict(color="#10b981", width=2.2),
        fill="tozeroy", fillcolor="rgba(16,185,129,0.12)",
        hovertemplate="<b>%{x|%Y-%m-%d %H:%M}</b><br>Dynamic P&L: $%{y:+,.2f}<extra></extra>",
    ))
    fig_cum.add_trace(go.Scatter(
        x=df["exit_dt"], y=df["cum_fix"],
        mode="lines", name="Fixed-Margin ($70) P&L ($)",
        line=dict(color="#38bdf8", width=1.8),
        hovertemplate="<b>%{x|%Y-%m-%d %H:%M}</b><br>Fixed-Margin P&L: $%{y:+,.2f}<extra></extra>",
    ))
    fig_cum.add_hline(y=0, line_dash="dot", line_color="#475569")
    fig_cum.update_layout(
        height=290,
        plot_bgcolor="#0f172a", paper_bgcolor="#0f172a",
        font=dict(color="#cbd5e1", size=11),
        margin=dict(l=55, r=20, t=15, b=35),
        legend=dict(orientation="h", y=1.12, x=0.5, xanchor="center", font=dict(size=11)),
        xaxis=dict(gridcolor="#1e293b", showgrid=False),
        yaxis=dict(gridcolor="#1e293b", tickprefix="$"),
        hovermode="x unified",
    )
    cum_chart_html = fig_cum.to_html(full_html=False, include_plotlyjs="cdn")

    # ── 1B. Drawdown Underwater Profile ($)
    fig_uw = go.Figure()
    fig_uw.add_trace(go.Scatter(
        x=df["exit_dt"], y=df["dd_dyn"],
        mode="lines", name="Dynamic Drawdown ($)",
        line=dict(color="#f43f5e", width=1.8),
        fill="tozeroy", fillcolor="rgba(244,63,94,0.18)",
        hovertemplate="<b>%{x|%Y-%m-%d %H:%M}</b><br>Dynamic DD: $%{y:,.2f}<extra></extra>",
    ))
    fig_uw.add_trace(go.Scatter(
        x=df["exit_dt"], y=df["dd_fix"],
        mode="lines", name="Fixed-Margin Drawdown ($)",
        line=dict(color="#f59e0b", width=1.5),
        fill="tozeroy", fillcolor="rgba(245,158,11,0.12)",
        hovertemplate="<b>%{x|%Y-%m-%d %H:%M}</b><br>Fixed DD: $%{y:,.2f}<extra></extra>",
    ))
    fig_uw.update_layout(
        height=220,
        plot_bgcolor="#0f172a", paper_bgcolor="#0f172a",
        font=dict(color="#cbd5e1", size=11),
        margin=dict(l=55, r=20, t=15, b=35),
        legend=dict(orientation="h", y=1.15, x=0.5, xanchor="center", font=dict(size=11)),
        xaxis=dict(gridcolor="#1e293b", showgrid=False),
        yaxis=dict(gridcolor="#1e293b", tickprefix="$"),
        hovermode="x unified",
    )
    uw_chart_html = fig_uw.to_html(full_html=False, include_plotlyjs="cdn")

    # ── 1C. Monthly Performance Table
    monthly_grp = df.groupby("month", sort=True).agg(
        trades=("pnl", "count"),
        wins=("is_win", "sum"),
        avg_margin=("margin", "mean"),
        fix_pnl=("fixed_pnl", "sum"),
        dyn_pnl=("pnl", "sum"),
    ).reset_index()
    monthly_rows_html = ""
    for _, r in monthly_grp.iterrows():
        wr = (r["wins"] / r["trades"] * 100) if r["trades"] else 0.0
        fc = "pos" if r["fix_pnl"] >= 0 else "neg"
        dc = "pos" if r["dyn_pnl"] >= 0 else "neg"
        monthly_rows_html += (
            f"<tr>"
            f"<td class='mono'>{r['month']}</td>"
            f"<td>{int(r['trades'])}</td>"
            f"<td>{wr:.1f}%</td>"
            f"<td class='mono'>${r['avg_margin']:,.1f}</td>"
            f"<td class='mono {fc}'>${r['fix_pnl']:+,.2f}</td>"
            f"<td class='mono {dc}'>${r['dyn_pnl']:+,.2f}</td>"
            f"</tr>"
        )

    sec1_html = f"""
    <div class="section">
      <div class="analytics-split">
        <div class="analytics-left">
          <div class="panel-card">
            <div class="panel-head">
              <span>📈 Cumulative P&amp;L Curve: Dynamic vs Fixed-Margin (${wallet*0.07:,.0f})</span>
              <span class="badge-pos">Fixed Peak: ${diag['fix_peak']:+,.2f}</span>
            </div>
            {cum_chart_html}
          </div>
          <div class="panel-card" style="margin-top:16px;">
            <div class="panel-head">
              <span>🌊 Drawdown Underwater Profile ($)</span>
              <span class="badge-neg">Dynamic Max DD: ${diag['dyn_max_dd']:,.2f}</span>
            </div>
            {uw_chart_html}
          </div>
        </div>
        <div class="panel-card monthly-card">
          <div class="panel-head">
            <span>📅 Monthly Performance</span>
            <span class="badge-muted">{len(monthly_grp)} months</span>
          </div>
          <div class="scroll-table">
            <table class="compact-table">
              <thead>
                <tr><th>MONTH</th><th>TRADES</th><th>WIN %</th><th>AVG MARGIN</th><th>FIXED P&amp;L</th><th>DYNAMIC P&amp;L</th></tr>
              </thead>
              <tbody>{monthly_rows_html}</tbody>
            </table>
          </div>
        </div>
      </div>
    </div>"""

    # ── 2A. Margin Size Progression Over Trades
    fig_lot = go.Figure(go.Scatter(
        x=df["exit_dt"], y=df["margin"],
        mode="lines", name="Margin Used ($)",
        line=dict(color="#38bdf8", width=1.6, shape="hv"),
        fill="tozeroy", fillcolor="rgba(56,189,248,0.12)",
        text=df["symbol"],
        hovertemplate="<b>%{text}</b> | %{x|%Y-%m-%d}<br>Margin: $%{y:,.2f}<extra></extra>",
    ))
    fig_lot.update_layout(
        height=250,
        plot_bgcolor="#0f172a", paper_bgcolor="#0f172a",
        font=dict(color="#cbd5e1", size=11),
        margin=dict(l=50, r=20, t=12, b=35),
        xaxis=dict(gridcolor="#1e293b", showgrid=False),
        yaxis=dict(gridcolor="#1e293b", tickprefix="$"),
    )
    lot_chart_html = fig_lot.to_html(full_html=False, include_plotlyjs="cdn")

    # ── 2B. Top Margin / Largest P&L Events Table
    top_events = df.assign(abs_pnl=df["pnl"].abs()).sort_values("abs_pnl", ascending=False).head(30)
    ev_rows_html = ""
    for _, r in top_events.iterrows():
        is_pos = r["pnl"] >= 0
        pill = "<span class='pill-pos'>BIG WIN</span>" if is_pos else "<span class='pill-neg'>BIG LOSS</span>"
        pc = "pos" if is_pos else "neg"
        ev_rows_html += (
            f"<tr>"
            f"<td class='mono'>#{int(r['trade_num'])}</td>"
            f"<td class='mono'>{r['exit_dt'].strftime('%Y-%m-%d')}</td>"
            f"<td><b>{r['symbol']}</b></td>"
            f"<td>{pill}</td>"
            f"<td class='mono'>${r['margin']:,.1f}</td>"
            f"<td class='mono {pc}'>${r['pnl']:+,.2f}</td>"
            f"</tr>"
        )

    # ── 2C. Year Hit/Miss + Gross Profit/Loss + Monthly Tiles
    total_t = diag["total_trades"] or 1
    hit_pct = diag["wins"] / total_t * 100
    gross_tot = (diag["gross_profit"] + diag["gross_loss"]) or 1.0
    gp_pct = diag["gross_profit"] / gross_tot * 100

    years = sorted(df["year"].unique())
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    max_abs_m_pnl = max(
        (abs(float(df[(df["year"] == yr) & (df["month_num"] == m_idx)]["pnl"].sum()))
         for yr in years for m_idx in range(1, 13)),
        default=1.0,
    ) or 1.0
    tiles_rows = ""
    for yr in years:
        ydf = df[df["year"] == yr]
        tiles = ""
        for m_idx, m_name in enumerate(month_names, 1):
            mdf = ydf[ydf["month_num"] == m_idx]
            if mdf.empty:
                tiles += (
                    f"<div class='m-tile-col'>"
                    f"<div class='m-tile empty' title='{yr}-{m_idx:02d}: No trades'></div>"
                    f"<span class='m-tile-lbl'>{m_name}</span></div>"
                )
            else:
                mp = float(mdf["pnl"].sum())
                mt = len(mdf)
                mwr = float(mdf["is_win"].mean() * 100)
                ratio = min(abs(mp) / max_abs_m_pnl, 1.0)
                alpha = 0.25 + 0.65 * ratio
                bg = f"rgba(16,185,129,{alpha:.2f})" if mp >= 0 else f"rgba(244,63,94,{alpha:.2f})"
                bd = "rgba(16,185,129,0.55)" if mp >= 0 else "rgba(244,63,94,0.55)"
                tiles += (
                    f"<div class='m-tile-col'>"
                    f"<div class='m-tile' style='background:{bg};border-color:{bd};' "
                    f"title='{yr}-{m_idx:02d} | P&amp;L: ${mp:+,.2f} | Trades: {mt} | WR: {mwr:.1f}%'></div>"
                    f"<span class='m-tile-lbl'>{m_name}</span></div>"
                )
        tiles_rows += f"<div class='tile-year-row'><span class='mono muted'>{yr}</span><div class='tile-grid'>{tiles}</div></div>"

    sec2_html = f"""
    <div class="section">
      <div class="section-title">🚀 Dynamic Margin Sizing &amp; Capital Compounding (Wallet: ${wallet:,.0f})</div>
      <div class="analytics-split">
        <div class="panel-card">
          <div class="panel-head">
            <span>📊 Margin Size Progression Over Trades</span>
            <span class="badge-cyan">Peak Margin: ${diag['peak_margin']:,.2f} (Avg ${diag['avg_margin']:,.2f})</span>
          </div>
          {lot_chart_html}
        </div>
        <div class="panel-card">
          <div class="panel-head">
            <span>⚡ Notable Trade &amp; Sizing Events (Top 30 by |P&amp;L|)</span>
          </div>
          <div class="scroll-table" style="max-height:255px;">
            <table class="compact-table">
              <thead><tr><th>TRADE</th><th>DATE</th><th>SYMBOL</th><th>EVENT</th><th>MARGIN</th><th>NET P&amp;L</th></tr></thead>
              <tbody>{ev_rows_html}</tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="two-equal" style="margin-top:16px;">
        <div class="panel-card">
          <div class="panel-head"><span>📅 Year Summary ({', '.join(str(y) for y in years)})</span></div>
          <div class="bar-block">
            <div class="bar-labels">
              <span class="pos">Hit {diag['wins']}</span>
              <span class="neg">Miss {diag['losses']}</span>
            </div>
            <div class="progress-track">
              <div class="progress-hit" style="width:{hit_pct:.1f}%"></div>
            </div>
          </div>
          <div class="bar-block" style="margin-top:14px;">
            <div class="bar-labels">
              <span class="pos mono">+${diag['gross_profit']:,.2f} Gross Profit</span>
              <span class="neg mono">-${diag['gross_loss']:,.2f} Gross Loss</span>
            </div>
            <div class="progress-track">
              <div class="progress-gp" style="width:{gp_pct:.1f}%"></div>
            </div>
          </div>
        </div>
        <div class="panel-card">
          <div class="panel-head">
            <span>🟩 Profit Loss</span>
            <span class="muted" style="font-size:0.75rem;">Hover tiles for monthly P&amp;L</span>
          </div>
          {tiles_rows}
        </div>
      </div>
    </div>"""

    # ── 3. Temporal & Diagnostic Breakdown (3-column grid)
    # 3A: Day of Week
    dow_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    dow_grp = df.groupby("dow").agg(
        trades=("pnl", "count"),
        wins=("is_win", "sum"),
        pnl=("pnl", "sum"),
    )
    dow_rows = ""
    for d in dow_order:
        if d not in dow_grp.index:
            continue
        r = dow_grp.loc[d]
        t_cnt = int(r["trades"])
        w_cnt = int(r["wins"])
        l_cnt = t_cnt - w_cnt
        wr = (w_cnt / t_cnt * 100) if t_cnt else 0.0
        pc = "pos" if r["pnl"] >= 0 else "neg"
        dow_rows += f"<tr><td>{d}</td><td>{t_cnt}</td><td>{wr:.1f}%</td><td class='mono muted'>{w_cnt}W / {l_cnt}L</td><td class='mono {pc}'>${r['pnl']:+,.2f}</td></tr>"

    # 3B: Entry Session (UTC) & Duration
    sess_grp = df.groupby("session").agg(
        trades=("pnl", "count"),
        wins=("is_win", "sum"),
        pnl=("pnl", "sum"),
    )
    sess_rows = ""
    for s_name in ["Asia (00:00-08:00 UTC)", "Europe (08:00-16:00 UTC)", "US (16:00-24:00 UTC)"]:
        if s_name not in sess_grp.index:
            continue
        r = sess_grp.loc[s_name]
        t_cnt = int(r["trades"])
        wr = (int(r["wins"]) / t_cnt * 100) if t_cnt else 0.0
        pc = "pos" if r["pnl"] >= 0 else "neg"
        sess_rows += f"<tr><td>{s_name}</td><td>{t_cnt}</td><td>{wr:.1f}%</td><td class='mono {pc}'>${r['pnl']:+,.2f}</td></tr>"

    # 3C: Exit Diagnostics & Long/Short/MFE/MAE
    exit_grp = df.groupby("exit_type").agg(
        trades=("pnl", "count"),
        wins=("is_win", "sum"),
        pnl=("pnl", "sum"),
    ).sort_values("pnl", ascending=False)
    exit_rows = ""
    for et, r in exit_grp.iterrows():
        t_cnt = int(r["trades"])
        w_cnt = int(r["wins"])
        l_cnt = t_cnt - w_cnt
        wr = (w_cnt / t_cnt * 100) if t_cnt else 0.0
        pc = "pos" if r["pnl"] >= 0 else "neg"
        exit_rows += f"<tr><td>{et}</td><td>{t_cnt}</td><td>{wr:.1f}%</td><td class='mono muted'>{w_cnt}W / {l_cnt}L</td><td class='mono {pc}'>${r['pnl']:+,.2f}</td></tr>"

    side_stats = {}
    for sd in ("LONG", "SHORT"):
        sdf = df[df["side"] == sd]
        if not sdf.empty:
            side_stats[sd] = (len(sdf), float(sdf["is_win"].mean() * 100), float(sdf["pnl"].sum()))
    long_txt = f"{side_stats['LONG'][0]} trades | {side_stats['LONG'][1]:.1f}% WR | ${side_stats['LONG'][2]:+,.2f}" if "LONG" in side_stats else "—"
    short_txt = f"{side_stats['SHORT'][0]} trades | {side_stats['SHORT'][1]:.1f}% WR | ${side_stats['SHORT'][2]:+,.2f}" if "SHORT" in side_stats else "—"

    sec3_html = f"""
    <div class="section">
      <div class="section-title">🔍 Temporal &amp; Diagnostic Breakdown</div>
      <div class="diag-grid-3">
        <div class="panel-card">
          <div class="panel-head"><span>📆 Day-of-Week Performance</span></div>
          <table class="compact-table">
            <thead><tr><th>DAY</th><th>TRADES</th><th>WIN %</th><th>W / L</th><th>NET P&amp;L</th></tr></thead>
            <tbody>{dow_rows}</tbody>
          </table>
        </div>
        <div class="panel-card">
          <div class="panel-head"><span>🕒 Entry Session (UTC) &amp; Duration</span></div>
          <table class="compact-table">
            <thead><tr><th>SESSION</th><th>TRADES</th><th>WIN %</th><th>NET P&amp;L</th></tr></thead>
            <tbody>{sess_rows}</tbody>
          </table>
          <div class="diag-kv-list">
            <div class="diag-kv"><span>Avg Holding Time</span><span class="mono">{_fmt_dur(diag['avg_hold_mins'])} ({diag['avg_bars']:.1f} bars)</span></div>
            <div class="diag-kv"><span>Avg Win Duration</span><span class="mono pos">{_fmt_dur(diag['avg_win_mins'])}</span></div>
            <div class="diag-kv"><span>Avg Loss Duration</span><span class="mono neg">{_fmt_dur(diag['avg_loss_mins'])}</span></div>
          </div>
        </div>
        <div class="panel-card">
          <div class="panel-head"><span>🎯 Exit Diagnostics &amp; Side / Excursion</span></div>
          <table class="compact-table">
            <thead><tr><th>EXIT RULE</th><th>TRADES</th><th>WIN %</th><th>W / L</th><th>NET P&amp;L</th></tr></thead>
            <tbody>{exit_rows}</tbody>
          </table>
          <div class="diag-kv-list">
            <div class="diag-kv"><span>LONG Performance</span><span class="mono">{long_txt}</span></div>
            <div class="diag-kv"><span>SHORT Performance</span><span class="mono">{short_txt}</span></div>
            <div class="diag-kv"><span>Avg MFE / MAE</span><span class="mono"><span class="pos">+{diag['avg_mfe']:.2f}%</span> / <span class="neg">-{diag['avg_mae']:.2f}%</span></span></div>
            <div class="diag-kv"><span>Total Fees Paid</span><span class="mono warn">${diag['total_fees']:,.2f}</span></div>
          </div>
        </div>
      </div>
    </div>"""

    extra_stats = {
        "avg_hold_str": _fmt_dur(diag["avg_hold_mins"]),
        "total_fees": diag["total_fees"],
    }
    return sec1_html, sec2_html, sec3_html, extra_stats


def generate_portfolio_dashboard(all_metrics: list[dict], reports_dir: Path, wallet: float = 1000.0, sw_res: dict | None = None):
    """Generate a rich, self-contained portfolio HTML dashboard.

    Live-accurate model:
      - All coins share a single wallet (wallet=$1,000)
      - Each coin is sized with fractional risk against the FULL wallet
      - Portfolio P&L  = sum of individual coin P&Ls
      - Portfolio return = total P&L / wallet × 100
    """
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    import plotly.express as px

    # Each coin's initial_capital == wallet (sizing reference), NOT a split
    # Portfolio level: single wallet + all coins' net PnLs
    coin_pnls = [m["Final Capital"] - m["Initial Capital"] for m in all_metrics]
    total_pnl = sum(coin_pnls)
    total_initial = wallet
    total_final   = wallet + total_pnl
    total_return_pct = (total_pnl / wallet * 100) if wallet > 0 else 0

    # ── Sort by Total Return %
    sorted_metrics = sorted(all_metrics, key=lambda x: x.get("Total Return %", 0), reverse=True)

    # ── Chart 1: Per-coin return bar chart
    symbols   = [m["Symbol"] for m in sorted_metrics]
    returns   = [m.get("Total Return %", 0) for m in sorted_metrics]
    colors_bar = ["#27ae60" if r >= 0 else "#e74c3c" for r in returns]

    fig_returns = go.Figure(go.Bar(
        x=symbols, y=returns,
        marker_color=colors_bar,
        text=[f"{r:+.1f}%" for r in returns],
        textposition="outside",
        hovertemplate="<b>%{x}</b><br>Return: %{y:.2f}%<extra></extra>",
    ))
    fig_returns.update_layout(
        title="Per-Coin Total Return %",
        height=380,
        plot_bgcolor="#0f172a",
        paper_bgcolor="#0f172a",
        font=dict(color="#e2e8f0"),
        margin=dict(l=50, r=30, t=50, b=80),
        xaxis=dict(tickangle=-30),
        yaxis=dict(zeroline=True, zerolinecolor="#475569", gridcolor="#1e293b"),
    )
    returns_html = fig_returns.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 2: Win rate vs Profit Factor scatter
    fig_scatter = go.Figure(go.Scatter(
        x=[m.get("Win Rate %", 0) for m in all_metrics],
        y=[min(m.get("Profit Factor", 0), 10) for m in all_metrics],  # cap at 10 for display
        mode="markers+text",
        text=[m["Symbol"] for m in all_metrics],
        textposition="top center",
        marker=dict(
            size=14,
            color=[m.get("Total Return %", 0) for m in all_metrics],
            colorscale="RdYlGn",
            showscale=True,
            colorbar=dict(title="Return %"),
            line=dict(width=1, color="#334155"),
        ),
        hovertemplate=(
            "<b>%{text}</b><br>"
            "Win Rate: %{x:.1f}%<br>"
            "Profit Factor: %{y:.2f}<extra></extra>"
        ),
    ))
    fig_scatter.add_hline(y=1.0, line_dash="dash", line_color="#64748b",
                          annotation_text="PF = 1.0 (break-even)")
    fig_scatter.update_layout(
        title="Win Rate vs Profit Factor (color = Return%)",
        height=380,
        plot_bgcolor="#0f172a",
        paper_bgcolor="#0f172a",
        font=dict(color="#e2e8f0"),
        xaxis=dict(title="Win Rate %", gridcolor="#1e293b"),
        yaxis=dict(title="Profit Factor", gridcolor="#1e293b"),
        margin=dict(l=60, r=30, t=50, b=60),
    )
    scatter_html = fig_scatter.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 3: PnL Contribution pie (live-accurate — shared wallet)
    # Show which coin contributed what % of total portfolio P&L.
    # Negative contributors are shown as 0 in the pie but labelled separately.
    pnl_per_coin = {m["Symbol"]: m["Final Capital"] - m["Initial Capital"] for m in all_metrics}
    positive_pnl = {k: max(v, 0) for k, v in pnl_per_coin.items()}
    total_pos = sum(positive_pnl.values()) or 1

    fig_alloc = go.Figure(go.Pie(
        labels=list(pnl_per_coin.keys()),
        values=[max(v, 0) for v in pnl_per_coin.values()],
        hole=0.55,
        marker=dict(colors=px.colors.qualitative.Vivid),
        textinfo="label+percent",
        hovertemplate="<b>%{label}</b><br>P&L: $%{customdata:+.2f}<extra></extra>",
        customdata=[pnl_per_coin[m["Symbol"]] for m in all_metrics],
    ))
    fig_alloc.add_annotation(
        text=f"<b>${total_pnl:+,.0f}</b><br><span style='font-size:11px'>Total P&amp;L</span>",
        x=0.5, y=0.5, xref="paper", yref="paper",
        showarrow=False, font=dict(size=17, color="#e2e8f0"),
    )
    fig_alloc.update_layout(
        title="P&L Contribution per Coin (shared $1,000 wallet)",
        height=350,
        plot_bgcolor="#0f172a",
        paper_bgcolor="#0f172a",
        font=dict(color="#e2e8f0"),
        margin=dict(l=20, r=20, t=50, b=20),
        legend=dict(font=dict(size=10)),
    )
    alloc_html = fig_alloc.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 4: Max drawdown bar chart
    fig_dd = go.Figure(go.Bar(
        x=[m["Symbol"] for m in sorted_metrics],
        y=[-m.get("Max Drawdown %", 0) for m in sorted_metrics],
        marker_color="#e74c3c",
        text=[f"-{m.get('Max Drawdown %', 0):.1f}%" for m in sorted_metrics],
        textposition="outside",
        hovertemplate="<b>%{x}</b><br>Max Drawdown: %{y:.2f}%<extra></extra>",
    ))
    fig_dd.update_layout(
        title="Max Drawdown % per Coin",
        height=350,
        plot_bgcolor="#0f172a",
        paper_bgcolor="#0f172a",
        font=dict(color="#e2e8f0"),
        margin=dict(l=50, r=30, t=50, b=80),
        xaxis=dict(tickangle=-30),
        yaxis=dict(title="Drawdown %", gridcolor="#1e293b"),
    )
    dd_html = fig_dd.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 5: Trade count stacked bar (wins vs losses)
    win_counts  = []
    loss_counts = []
    symbols_tc  = []
    for m in sorted_metrics:
        n = m.get("Number of Trades", 0)
        wr = m.get("Win Rate %", 0)
        wins = round(n * wr / 100)
        losses = n - wins
        win_counts.append(wins)
        loss_counts.append(losses)
        symbols_tc.append(m["Symbol"])

    fig_trades = go.Figure()
    fig_trades.add_trace(go.Bar(
        name="Wins", x=symbols_tc, y=win_counts,
        marker_color="#27ae60",
        hovertemplate="<b>%{x}</b><br>Wins: %{y}<extra></extra>",
    ))
    fig_trades.add_trace(go.Bar(
        name="Losses", x=symbols_tc, y=loss_counts,
        marker_color="#e74c3c",
        hovertemplate="<b>%{x}</b><br>Losses: %{y}<extra></extra>",
    ))
    fig_trades.update_layout(
        barmode="stack",
        title="Trade Count — Wins vs Losses",
        height=350,
        plot_bgcolor="#0f172a",
        paper_bgcolor="#0f172a",
        font=dict(color="#e2e8f0"),
        margin=dict(l=50, r=30, t=50, b=80),
        xaxis=dict(tickangle=-30),
        yaxis=dict(title="Trade Count", gridcolor="#1e293b"),
        legend=dict(orientation="h", y=1.05, x=0.5, xanchor="center"),
    )
    trades_html = fig_trades.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 6: Combined Portfolio Equity Curve
    coin_pnl_series = []
    coin_eq_traces  = []
    _vivid = px.colors.qualitative.Vivid
    for _i, _m in enumerate(all_metrics):
        _eq = _m.get("_equity_df")
        if _eq is None or _eq.empty:
            continue
        _eq = _eq.copy()
        if not pd.api.types.is_datetime64_any_dtype(_eq["time"]):
            _eq["time"] = pd.to_datetime(_eq["time"], errors="coerce")
        _eq = _eq.dropna(subset=["time"]).set_index("time")
        _daily = _eq["equity"].resample("D").last().ffill()
        coin_pnl_series.append(_daily - wallet)          # per-coin daily PnL contribution
        coin_eq_traces.append((_m["Symbol"], _daily, _vivid[_i % len(_vivid)]))

    equity_curve_html = ""
    if coin_pnl_series:
        _combined   = pd.concat(coin_pnl_series, axis=1, sort=True).ffill().fillna(0)
        _port_eq    = wallet + _combined.sum(axis=1)

        fig_eq = go.Figure()
        # Faded per-coin lines first
        for _sym, _daily, _col in coin_eq_traces:
            fig_eq.add_trace(go.Scatter(
                x=_daily.index, y=_daily.values,
                mode="lines", name=_sym,
                line=dict(color=_col, width=1, dash="dot"),
                opacity=0.45,
            ))
        # Bold portfolio line on top
        fig_eq.add_trace(go.Scatter(
            x=_port_eq.index, y=_port_eq.values,
            mode="lines", name="Portfolio",
            line=dict(color="#6366f1", width=3),
            fill="tozeroy", fillcolor="rgba(99,102,241,0.07)",
        ))
        fig_eq.add_hline(
            y=wallet, line_dash="dash", line_color="#64748b",
            annotation_text=f"Starting Wallet: ${wallet:,.0f}",
            annotation_position="bottom right",
        )
        fig_eq.update_layout(
            title="Portfolio Equity Curve — Shared $1,000 Wallet (per-coin dotted)",
            height=460,
            plot_bgcolor="#0f172a", paper_bgcolor="#0f172a",
            font=dict(color="#e2e8f0"),
            xaxis=dict(title="Date", gridcolor="#1e293b"),
            yaxis=dict(title="Equity ($)", gridcolor="#1e293b"),
            margin=dict(l=70, r=30, t=55, b=60),
            legend=dict(orientation="h", y=-0.18, font=dict(size=10), traceorder="reversed"),
            hovermode="x unified",
        )
        equity_curve_html = fig_eq.to_html(full_html=False, include_plotlyjs="cdn")

    # ── Chart 7: Monthly Returns Heatmap (Dark Rounded-Tile Matrix)
    _monthly_data = {}
    for _m in all_metrics:
        _sym  = _m["Symbol"]
        _mpnl = {}
        for _t in (_m.get("_trades") or []):
            _exit_str = (_t.get("Exit Time") or "").split(" (")[0].strip()
            _pnl = _t.get("Profit/Loss", 0)
            try:
                _edt = pd.to_datetime(_exit_str, format="%d-%m-%y %H:%M", errors="coerce")
                if pd.isna(_edt):
                    continue
                _mk = _edt.strftime("%Y-%m")
                _mpnl[_mk] = _mpnl.get(_mk, 0) + _pnl
            except Exception:
                continue
        _monthly_data[_sym] = _mpnl

    _all_months = sorted({mk for d in _monthly_data.values() for mk in d})
    _syms_hm    = [_m["Symbol"] for _m in all_metrics]
    _month_labels = [pd.to_datetime(mk + "-01").strftime("%b '%y") for mk in _all_months]

    heatmap_html = ""
    if _all_months:
        _coin_vals = [
            abs(_monthly_data.get(_s, {}).get(mk, 0) / wallet * 100)
            for _s in _syms_hm for mk in _all_months
        ]
        _max_coin_pct = max(_coin_vals, default=1.0) or 1.0
        _port_vals = [
            abs(sum(_monthly_data.get(_s, {}).get(mk, 0) for _s in _syms_hm) / wallet * 100)
            for mk in _all_months
        ]
        _max_port_pct = max(_port_vals, default=1.0) or 1.0

        def _tile_cell(val_pct: float, pnl_usd: float, sym_lbl: str, m_lbl: str, max_scale: float) -> str:
            if pnl_usd == 0:
                return f"<div class='hm-tile empty' title='{sym_lbl} | {m_lbl}: No trades'></div>"
            ratio = min(abs(val_pct) / max_scale, 1.0)
            alpha = 0.24 + 0.68 * ratio
            if val_pct >= 0:
                bg = f"rgba(16,185,129,{alpha:.2f})"
                bd = "rgba(16,185,129,0.55)"
                tc = "#ecfdf5"
            else:
                bg = f"rgba(244,63,94,{alpha:.2f})"
                bd = "rgba(244,63,94,0.55)"
                tc = "#fff1f2"
            return (
                f"<div class='hm-tile' style='background:{bg};border-color:{bd};color:{tc};' "
                f"title='{sym_lbl} | {m_lbl} | P&amp;L: ${pnl_usd:+,.2f} ({val_pct:+.1f}% of wallet)'>"
                f"{val_pct:+.1f}%</div>"
            )

        _hm_rows = ""
        for _sym in _syms_hm:
            _cells = ""
            for mk, ml in zip(_all_months, _month_labels):
                _usd = _monthly_data.get(_sym, {}).get(mk, 0)
                _pct = _usd / wallet * 100
                _cells += _tile_cell(_pct, _usd, _sym, ml, _max_coin_pct)
            _hm_rows += f"<div class='hm-row'><div class='hm-sym'>{_sym}</div><div class='hm-tiles' style='grid-template-columns:repeat({len(_all_months)},1fr);'>{_cells}</div></div>"

        # Portfolio total row
        _pcells = ""
        for mk, ml in zip(_all_months, _month_labels):
            _pusd = sum(_monthly_data.get(_s, {}).get(mk, 0) for _s in _syms_hm)
            _ppct = _pusd / wallet * 100
            _pcells += _tile_cell(_ppct, _pusd, "PORTFOLIO", ml, _max_port_pct)
        _hm_rows += f"<div class='hm-row hm-total'><div class='hm-sym'>PORTFOLIO</div><div class='hm-tiles' style='grid-template-columns:repeat({len(_all_months)},1fr);'>{_pcells}</div></div>"

        _lbl_cells = "".join(f"<div class='hm-mlbl'>{ml}</div>" for ml in _month_labels)
        _hm_footer = f"<div class='hm-row'><div class='hm-sym'></div><div class='hm-tiles' style='grid-template-columns:repeat({len(_all_months)},1fr);'>{_lbl_cells}</div></div>"

        heatmap_html = f"""
        <div class="hm-wrap">
          <div class="panel-head">
            <span>🟩 Monthly Returns Heatmap (% of ${wallet:,.0f} Wallet)</span>
            <span class="muted" style="font-size:0.75rem;">Hover tiles for exact P&amp;L</span>
          </div>
          {_hm_rows}
          {_hm_footer}
        </div>"""

    # ── Summary table rows
    table_rows = ""
    for m in sorted_metrics:
        ret = m.get("Total Return %", 0)
        pf  = m.get("Profit Factor", 0)
        wr  = m.get("Win Rate %", 0)
        dd  = m.get("Max Drawdown %", 0)
        sh  = m.get("Sharpe Ratio", 0)
        n   = m.get("Number of Trades", 0)
        tf  = m.get("Timeframe", "")
        ct  = m.get("Candle Type", "")
        init_cap = m.get("Initial Capital", 0)  # == wallet ($1,000) — sizing reference
        fin_cap  = m.get("Final Capital", 0)
        pnl_usd  = fin_cap - init_cap            # coin's absolute P&L contribution
        # Wallet-contribution %: how much this coin moved the $1,000 wallet
        wallet_contrib_pct = (pnl_usd / wallet * 100) if wallet > 0 else 0

        ret_class    = "pos" if ret >= 0 else "neg"
        pnl_class    = "pos" if pnl_usd >= 0 else "neg"
        pf_class     = "pos" if pf >= 1 else "neg"
        contrib_class = "pos" if wallet_contrib_pct >= 0 else "neg"
        link = f'<a href="{m["Symbol"]}_{tf}_report.html" target="_blank">&#128202;</a>'

        pf_disp = "inf" if pf == float("inf") else f"{pf:.2f}"

        table_rows += f"""
        <tr>
            <td class="symbol">{m['Symbol']} {link}</td>
            <td>{tf} | {ct}</td>
            <td class="{ret_class}">{ret:+.2f}%</td>
            <td class="{pnl_class}">${pnl_usd:+,.2f}</td>
            <td class="{contrib_class}">{wallet_contrib_pct:+.2f}%</td>
            <td>{n}</td>
            <td>{wr:.1f}%</td>
            <td class="{pf_class}">{pf_disp}</td>
            <td>{dd:.1f}%</td>
            <td>{sh:.2f}</td>
        </tr>"""

    # Overall portfolio row
    all_pf_vals = [m.get("Profit Factor", 0) for m in all_metrics if m.get("Profit Factor", 0) != float("inf")]
    avg_pf = sum(all_pf_vals) / len(all_pf_vals) if all_pf_vals else 0
    avg_wr = sum(m.get("Win Rate %", 0) for m in all_metrics) / len(all_metrics)
    max_dd = max(m.get("Max Drawdown %", 0) for m in all_metrics)
    total_trades = sum(m.get("Number of Trades", 0) for m in all_metrics)

    portfolio_ret_class = "pos" if total_return_pct >= 0 else "neg"
    pnl_total = total_pnl  # sum of all coin P&Ls

    run_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data_start = min(m.get("Start Date", "N/A") for m in all_metrics)
    data_end   = max(m.get("End Date",   "N/A") for m in all_metrics)

    diag = _build_trade_diagnostics(all_metrics, wallet)
    sec1_html, sec2_html, sec3_html, extra_stats = _build_diagnostic_html(diag, wallet)
    avg_hold_str = extra_stats.get("avg_hold_str", "—")

    # ── Shared-Wallet KPIs & Per-Coin Table (if available)
    if sw_res:
        kpi_ret_pct = sw_res["return_pct"]
        kpi_net_pnl = sw_res["net_pnl"]
        kpi_final = sw_res["final_wallet"]
        kpi_ret_sub = f"${kpi_net_pnl:+,.2f} net P&L (Isolated sum: {total_return_pct:+.2f}%)"
        kpi_final_sub = f"Started at ${wallet:,.0f} | Max locked: ${sw_res['max_locked_margin']:,.0f}"
        kpi_trades_lbl = "Shared-Wallet Entries"
        kpi_trades_val = f"{sw_res['total_entries']}"
        kpi_trades_sub = f"{sw_res['total_exits']} exits | Capped: {sw_res['capped_entries']} | Skipped: {sw_res['skipped_entries']}"
        kpi_wr_lbl = "Shared-Wallet Win Rate"
        kpi_wr_val = f"{sw_res['win_rate']:.2f}%"
        kpi_wr_sub = "Across all shared-wallet exits"
        kpi_pf_lbl = "Shared-Wallet PF"
        kpi_pf_val = f"{sw_res['profit_factor']:.2f}"
        kpi_pf_sub = f"Max trade margin: ${sw_res['max_trade_margin_seen']:,.2f}"
        kpi_dd_lbl = "Shared-Wallet Max DD"
        kpi_dd_val = f"-{sw_res['max_dd_pct']:.2f}%"
        kpi_dd_sub = f"Peak wallet: ${sw_res['peak_wallet']:,.2f}"

        sw_rows = ""
        for row in sw_res.get("per_coin", []):
            pf_str = "inf" if row["PF"] == float("inf") else f"{row['PF']:.2f}"
            pnl_cls = "pos" if row["NetPnL"] >= 0 else "neg"
            sw_rows += (
                f"<tr>"
                f"<td class='symbol'>{row['Symbol']}</td>"
                f"<td>{row['TF']}</td>"
                f"<td>{row['Exits']}</td>"
                f"<td>{row['WinRate']:.1f}%</td>"
                f"<td>{pf_str}</td>"
                f"<td class='{pnl_cls}'>${row['NetPnL']:+,.2f}</td>"
                f"<td>${row['MaxMargin']:,.2f}</td>"
                f"</tr>"
            )
        sw_table_html = f"""
<div class="section">
  <div class="section-title">🏦 True Shared-Wallet Per-Coin Breakdown (Chronological | Locked Margin Pool | $1k Cap)</div>
  <div class="table-wrapper">
    <table>
      <thead>
        <tr>
          <th>Symbol</th><th>TF</th><th>Exits</th><th>Win %</th><th>Profit Factor</th><th>Net P&L ($)</th><th>Max Trade Margin</th>
        </tr>
      </thead>
      <tbody>{sw_rows}</tbody>
      <tfoot>
        <tr class="tfoot-row">
          <td colspan="2">TOTAL SHARED WALLET</td>
          <td>{sw_res['total_exits']}</td>
          <td>{sw_res['win_rate']:.2f}%</td>
          <td>{sw_res['profit_factor']:.2f}</td>
          <td class="{'pos' if kpi_net_pnl >= 0 else 'neg'}">${kpi_net_pnl:+,.2f} ({kpi_ret_pct:+.2f}%)</td>
          <td>${sw_res['max_trade_margin_seen']:,.2f}</td>
        </tr>
      </tfoot>
    </table>
  </div>
</div>
"""
    else:
        kpi_ret_pct = total_return_pct
        kpi_net_pnl = pnl_total
        kpi_final = total_final
        kpi_ret_sub = f"${pnl_total:+,.2f} net P&L"
        kpi_final_sub = f"Shared wallet started at ${wallet:,.0f}"
        kpi_trades_lbl = "Total Trades"
        kpi_trades_val = f"{total_trades}"
        kpi_trades_sub = f"Across {len(all_metrics)} coins"
        kpi_wr_lbl = "Avg Win Rate"
        kpi_wr_val = f"{avg_wr:.1f}%"
        kpi_wr_sub = "Portfolio average"
        kpi_pf_lbl = "Avg Profit Factor"
        kpi_pf_val = f"{avg_pf:.2f}"
        kpi_pf_sub = "Portfolio average"
        kpi_dd_lbl = "Worst Max Drawdown"
        kpi_dd_val = f"-{max_dd:.1f}%"
        kpi_dd_sub = "Single-coin worst case"
        sw_table_html = ""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Portfolio Backtest Dashboard — Donchian Channel Strategy</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg:       #0a0f1e;
    --surface:  #111827;
    --border:   #1e293b;
    --accent:   #6366f1;
    --accent2:  #22d3ee;
    --text:     #e2e8f0;
    --muted:    #94a3b8;
    --pos:      #22c55e;
    --neg:      #ef4444;
    --warn:     #f59e0b;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Inter', sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
  }}
  /* ── Hero Header */
  .hero {{
    background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #0f172a 100%);
    border-bottom: 1px solid var(--border);
    padding: 40px 60px 32px;
    position: relative;
    overflow: hidden;
  }}
  .hero::before {{
    content: '';
    position: absolute;
    top: -80px; right: -80px;
    width: 320px; height: 320px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(99,102,241,0.15) 0%, transparent 70%);
  }}
  .hero-badge {{
    display: inline-block;
    background: rgba(99,102,241,0.15);
    border: 1px solid rgba(99,102,241,0.4);
    border-radius: 20px;
    padding: 4px 14px;
    font-size: 0.75rem;
    color: #a5b4fc;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-bottom: 16px;
  }}
  .hero h1 {{
    font-size: 2rem;
    font-weight: 700;
    background: linear-gradient(135deg, #e2e8f0, #a5b4fc);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin-bottom: 8px;
  }}
  .hero-meta {{
    color: var(--muted);
    font-size: 0.875rem;
    display: flex;
    gap: 24px;
    flex-wrap: wrap;
    margin-top: 16px;
  }}
  .hero-meta span {{ display: flex; align-items: center; gap: 6px; }}
  /* ── KPI Cards */
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 16px;
    padding: 32px 60px;
    background: var(--bg);
  }}
  .kpi-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    position: relative;
    overflow: hidden;
    transition: transform 0.2s, border-color 0.2s;
  }}
  .kpi-card:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
  .kpi-card::after {{
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 3px;
    border-radius: 12px 12px 0 0;
  }}
  .kpi-card.accent::after  {{ background: var(--accent); }}
  .kpi-card.pos::after     {{ background: var(--pos); }}
  .kpi-card.neg::after     {{ background: var(--neg); }}
  .kpi-card.warn::after    {{ background: var(--warn); }}
  .kpi-card.cyan::after    {{ background: var(--accent2); }}
  .kpi-label {{ font-size: 0.75rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 8px; }}
  .kpi-value {{ font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; }}
  .kpi-value.pos {{ color: var(--pos); }}
  .kpi-value.neg {{ color: var(--neg); }}
  .kpi-value.neutral {{ color: var(--text); }}
  .kpi-sub {{ font-size: 0.78rem; color: var(--muted); margin-top: 4px; }}
  /* ── Section */
  .section {{
    padding: 0 60px 40px;
  }}
  .section-title {{
    font-size: 1.1rem;
    font-weight: 600;
    color: var(--text);
    margin-bottom: 16px;
    display: flex;
    align-items: center;
    gap: 10px;
  }}
  .section-title::after {{
    content: '';
    flex: 1;
    height: 1px;
    background: var(--border);
  }}
  /* ── Charts grid */
  .chart-grid-2 {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
    margin-bottom: 20px;
  }}
  .chart-box {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 4px;
    overflow: hidden;
  }}
  .chart-box.full {{ grid-column: 1 / -1; }}
  /* ── Table */
  .table-wrapper {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow-x: auto;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.875rem;
  }}
  thead tr {{
    border-bottom: 2px solid var(--border);
  }}
  thead th {{
    padding: 14px 16px;
    text-align: left;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--muted);
    white-space: nowrap;
  }}
  tbody tr {{
    border-bottom: 1px solid var(--border);
    transition: background 0.15s;
  }}
  tbody tr:last-child {{ border-bottom: none; }}
  tbody tr:hover {{ background: rgba(99,102,241,0.05); }}
  tbody td {{ padding: 13px 16px; white-space: nowrap; }}
  .symbol {{ font-weight: 600; font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; }}
  .pos {{ color: var(--pos); font-weight: 500; }}
  .neg {{ color: var(--neg); font-weight: 500; }}
  .tfoot-row td {{
    padding: 14px 16px;
    font-weight: 700;
    background: rgba(99,102,241,0.08);
    border-top: 2px solid var(--accent);
    color: var(--text);
  }}
  a {{ color: var(--accent2); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  /* ── Insight cards */
  .insight-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 16px;
    margin-bottom: 40px;
  }}
  .insight-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }}
  .insight-card h3 {{
    font-size: 0.85rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--muted);
    margin-bottom: 12px;
  }}
  .insight-item {{
    display: flex;
    justify-content: space-between;
    padding: 6px 0;
    border-bottom: 1px solid var(--border);
    font-size: 0.875rem;
  }}
  .insight-item:last-child {{ border-bottom: none; }}
  .insight-val {{ font-family: 'JetBrains Mono', monospace; font-size: 0.82rem; }}
  /* ── Dark Analytics Panels (Dynamic vs Fixed, Monthly, Compounding, Temporal) */
  .mono {{ font-family: 'JetBrains Mono', monospace; }}
  .muted {{ color: var(--muted); }}
  .warn {{ color: var(--warn); }}
  .analytics-split {{
    display: grid;
    grid-template-columns: 1.55fr 1fr;
    gap: 20px;
    align-items: stretch;
  }}
  .two-equal {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
  }}
  .diag-grid-3 {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 20px;
  }}
  @media (max-width: 1100px) {{
    .analytics-split, .two-equal, .diag-grid-3 {{ grid-template-columns: 1fr; }}
  }}
  .panel-card {{
    background: #0f172a;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
  }}
  .panel-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--text);
    margin-bottom: 12px;
    gap: 8px;
  }}
  .badge-pos {{ color: #10b981; font-size: 0.78rem; font-family: 'JetBrains Mono', monospace; font-weight: 600; }}
  .badge-neg {{ color: #f43f5e; font-size: 0.78rem; font-family: 'JetBrains Mono', monospace; font-weight: 600; }}
  .badge-cyan {{ color: #38bdf8; font-size: 0.78rem; font-family: 'JetBrains Mono', monospace; font-weight: 600; }}
  .badge-muted {{ color: var(--muted); font-size: 0.75rem; }}
  .scroll-table {{
    overflow-y: auto;
    max-height: 555px;
    border-radius: 8px;
  }}
  .compact-table {{ width: 100%; border-collapse: collapse; font-size: 0.78rem; }}
  .compact-table thead th {{
    padding: 8px 10px;
    font-size: 0.68rem;
    color: var(--muted);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    background: #0f172a;
  }}
  .compact-table tbody td {{ padding: 8px 10px; border-bottom: 1px solid rgba(30,41,59,0.6); }}
  .pill-pos {{
    background: rgba(16,185,129,0.16); color: #10b981; border: 1px solid rgba(16,185,129,0.35);
    padding: 2px 7px; border-radius: 4px; font-size: 0.68rem; font-weight: 600;
  }}
  .pill-neg {{
    background: rgba(244,63,94,0.16); color: #f43f5e; border: 1px solid rgba(244,63,94,0.35);
    padding: 2px 7px; border-radius: 4px; font-size: 0.68rem; font-weight: 600;
  }}
  .bar-block {{ display: flex; flex-direction: column; gap: 6px; }}
  .bar-labels {{ display: flex; justify-content: space-between; font-size: 0.78rem; font-weight: 600; }}
  .progress-track {{
    width: 100%; height: 8px; background: rgba(244,63,94,0.35);
    border-radius: 999px; overflow: hidden;
  }}
  .progress-hit {{ height: 100%; background: linear-gradient(90deg, #38bdf8, #10b981); border-radius: 999px; }}
  .progress-gp  {{ height: 100%; background: #10b981; border-radius: 999px; }}
  .tile-year-row {{ display: flex; align-items: flex-start; gap: 12px; margin-top: 10px; }}
  .tile-year-row > span {{ padding-top: 6px; font-size: 0.82rem; }}
  .tile-grid {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 8px; flex: 1; }}
  .m-tile-col {{ display: flex; flex-direction: column; align-items: center; gap: 5px; }}
  .m-tile {{
    width: 100%; height: 28px; border-radius: 5px; border: 1px solid transparent;
    cursor: default; transition: transform 0.12s;
  }}
  .m-tile:hover {{ transform: scale(1.06); }}
  .m-tile.empty {{ background: #1e293b; border-color: rgba(51,65,85,0.6); }}
  .m-tile-lbl {{ font-size: 0.7rem; color: var(--muted); }}
  .hm-wrap {{ padding: 4px 6px; }}
  .hm-row {{ display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }}
  .hm-row.hm-total {{ margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border); }}
  .hm-sym {{
    width: 95px; flex-shrink: 0; font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem; font-weight: 600; color: var(--text); text-align: right;
  }}
  .hm-row.hm-total .hm-sym {{ color: var(--accent2); }}
  .hm-tiles {{ display: grid; gap: 6px; flex: 1; }}
  .hm-tile {{
    height: 30px; border-radius: 5px; border: 1px solid transparent;
    display: flex; align-items: center; justify-content: center;
    font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; font-weight: 600;
    cursor: default; transition: transform 0.12s;
  }}
  .hm-tile:hover {{ transform: scale(1.05); }}
  .hm-tile.empty {{ background: #1e293b; border-color: rgba(51,65,85,0.5); }}
  .hm-mlbl {{ text-align: center; font-size: 0.72rem; color: var(--muted); padding-top: 2px; }}
  .diag-kv-list {{ margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--border); }}
  .diag-kv {{ display: flex; justify-content: space-between; font-size: 0.78rem; padding: 4px 0; color: var(--muted); }}
  /* ── Footer */
  footer {{
    text-align: center;
    padding: 24px;
    color: var(--muted);
    font-size: 0.75rem;
    border-top: 1px solid var(--border);
  }}
</style>
</head>
<body>

<!-- Hero -->
<div class="hero">
  <div class="hero-badge">🏦 Portfolio Backtest Report</div>
  <h1>Donchian Channel Strategy — Multi-Coin Portfolio</h1>
  <div class="hero-meta">
    <span>Generated: {run_date}</span>
    <span>Data period: {data_start} to {data_end}</span>
    <span>Shared wallet: ${wallet:,.0f}</span>
    <span>Risk/trade: 1.5% = ${wallet*0.015:,.0f} | Margin cap: 7% = ${wallet*0.07:,.0f}</span>
    <span>Strategy: donchian_channel (Heikin Ashi) | Coins: {len(all_metrics)}</span>
  </div>
</div>

<!-- KPI Cards -->
<div class="kpi-grid">
  <div class="kpi-card {'pos' if kpi_ret_pct >= 0 else 'neg'}">
    <div class="kpi-label">{'Shared-Wallet Return' if sw_res else 'Portfolio Return'}</div>
    <div class="kpi-value {'pos' if kpi_ret_pct >= 0 else 'neg'}">{kpi_ret_pct:+.2f}%</div>
    <div class="kpi-sub">{kpi_ret_sub}</div>
  </div>
  <div class="kpi-card {'pos' if kpi_final > wallet else 'neg'}">
    <div class="kpi-label">{'Final Shared Wallet' if sw_res else 'Final Portfolio Value'}</div>
    <div class="kpi-value neutral">${kpi_final:,.2f}</div>
    <div class="kpi-sub">{kpi_final_sub}</div>
  </div>
  <div class="kpi-card accent">
    <div class="kpi-label">{kpi_trades_lbl}</div>
    <div class="kpi-value neutral">{kpi_trades_val}</div>
    <div class="kpi-sub">{kpi_trades_sub}</div>
  </div>
  <div class="kpi-card cyan">
    <div class="kpi-label">{kpi_wr_lbl}</div>
    <div class="kpi-value neutral">{kpi_wr_val}</div>
    <div class="kpi-sub">{kpi_wr_sub}</div>
  </div>
  <div class="kpi-card warn">
    <div class="kpi-label">{kpi_pf_lbl}</div>
    <div class="kpi-value neutral">{kpi_pf_val}</div>
    <div class="kpi-sub">{kpi_pf_sub}</div>
  </div>
  <div class="kpi-card neg">
    <div class="kpi-label">{kpi_dd_lbl}</div>
    <div class="kpi-value neg">{kpi_dd_val}</div>
    <div class="kpi-sub">{kpi_dd_sub}</div>
  </div>
</div>

{sw_table_html}

{sec1_html}
{sec2_html}
{sec3_html}

<!-- Charts row 1 -->
<div class="section">
  <div class="section-title">📊 Performance Overview</div>
  <div class="chart-grid-2">
    <div class="chart-box full">{equity_curve_html}</div>
    <div class="chart-box full">{heatmap_html}</div>
    <div class="chart-box full">{returns_html}</div>
    <div class="chart-box">{scatter_html}</div>
    <div class="chart-box">{alloc_html}</div>
    <div class="chart-box">{dd_html}</div>
    <div class="chart-box">{trades_html}</div>
  </div>
</div>

<!-- Insight cards -->
<div class="section">
  <div class="section-title">💡 Portfolio Insights</div>
  <div class="insight-grid">"""

    # Best / worst coin
    best  = sorted_metrics[0]
    worst = sorted_metrics[-1]
    most_trades  = max(all_metrics, key=lambda x: x.get("Number of Trades", 0))
    fewest_trades = min(all_metrics, key=lambda x: x.get("Number of Trades", 0))
    highest_pf = max(all_metrics, key=lambda x: min(x.get("Profit Factor", 0), 100))
    lowest_dd  = min(all_metrics, key=lambda x: x.get("Max Drawdown %", 0))
    highest_wr = max(all_metrics, key=lambda x: x.get("Win Rate %", 0))

    html += f"""
    <div class="insight-card">
      <h3>🏆 Best vs Worst</h3>
      <div class="insight-item"><span>Best Return</span> <span class="insight-val pos">{best['Symbol']} {best.get('Total Return %', 0):+.1f}%</span></div>
      <div class="insight-item"><span>Worst Return</span> <span class="insight-val neg">{worst['Symbol']} {worst.get('Total Return %', 0):+.1f}%</span></div>
      <div class="insight-item"><span>Highest Win Rate</span> <span class="insight-val pos">{highest_wr['Symbol']} {highest_wr.get('Win Rate %', 0):.1f}%</span></div>
      <div class="insight-item"><span>Lowest Drawdown</span> <span class="insight-val pos">{lowest_dd['Symbol']} -{lowest_dd.get('Max Drawdown %', 0):.1f}%</span></div>
    </div>
    <div class="insight-card">
      <h3>📈 Trading Activity</h3>
      <div class="insight-item"><span>Most Active</span> <span class="insight-val">{most_trades['Symbol']} ({most_trades.get('Number of Trades', 0)} trades)</span></div>
      <div class="insight-item"><span>Least Active</span> <span class="insight-val">{fewest_trades['Symbol']} ({fewest_trades.get('Number of Trades', 0)} trades)</span></div>
      <div class="insight-item"><span>Avg trades/coin</span> <span class="insight-val">{total_trades // len(all_metrics)}</span></div>
      <div class="insight-item"><span>Total signals fired</span> <span class="insight-val">{total_trades}</span></div>
    </div>
    <div class="insight-card">
      <h3>💎 Quality Metrics</h3>
      <div class="insight-item"><span>Best Profit Factor</span> <span class="insight-val pos">{highest_pf['Symbol']} {min(highest_pf.get('Profit Factor', 0), 100):.2f}</span></div>
      <div class="insight-item"><span>Avg Profit Factor</span> <span class="insight-val">{avg_pf:.2f}</span></div>
      <div class="insight-item"><span>Profitable coins</span> <span class="insight-val pos">{sum(1 for m in all_metrics if m.get('Total Return %', 0) > 0)}/{len(all_metrics)}</span></div>
      <div class="insight-item"><span>Avg Hold per Trade</span> <span class="insight-val">{avg_hold_str}</span></div>
    </div>
  </div>
</div>

<!-- Summary Table -->
<div class="section">
  <div class="section-title">📋 Detailed Results Table</div>
  <div class="table-wrapper">
    <table>
      <thead>
        <tr>
          <th>Symbol</th>
          <th>TF / Candles</th>
          <th title="Return on coin-level equity (fractional sizing with $1,000 wallet)">Coin Return %</th>
          <th title="Absolute P&amp;L this coin contributed to the shared wallet">Net P&amp;L ($)</th>
          <th title="% of shared $1,000 wallet moved by this coin">Wallet Impact %</th>
          <th>Trades</th>
          <th>Win Rate</th>
          <th>Profit Factor</th>
          <th>Max DD</th>
          <th>Sharpe</th>
        </tr>
      </thead>
      <tbody>{table_rows}</tbody>
      <tfoot>
        <tr class="tfoot-row">
          <td>PORTFOLIO TOTAL</td>
          <td>{len(all_metrics)} coins | $1,000 wallet</td>
          <td>—</td>
          <td class="{'pos' if pnl_total >= 0 else 'neg'}">${pnl_total:+,.2f}</td>
          <td class="{'pos' if total_return_pct >= 0 else 'neg'}">{total_return_pct:+.2f}%</td>
          <td>{total_trades}</td>
          <td>{avg_wr:.1f}%</td>
          <td>{avg_pf:.2f}</td>
          <td>-{max_dd:.1f}%</td>
          <td>—</td>
        </tr>
      </tfoot>
    </table>
  </div>
</div>

<footer>
  Delta Exchange Algo · Donchian Channel Portfolio Backtest · {run_date}
</footer>
</body>
</html>"""

    out_path = reports_dir / "portfolio_dashboard.html"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def main():
    parser = argparse.ArgumentParser(description="Portfolio Backtest — multi_coin donchian_channel")
    parser.add_argument("--data-folder", type=str, default=None,
                        help="Root folder containing delta_crypto_data_XH subdirectories")
    parser.add_argument("--capital", type=float, default=INITIAL_PORTFOLIO_CAPITAL,
                        help=f"Total portfolio capital in USD (default: {INITIAL_PORTFOLIO_CAPITAL})")
    parser.add_argument("--reports-dir", type=str, default="reports/portfolio",
                        help="Output directory for HTML reports (default: reports/portfolio)")
    parser.add_argument("--start-date", type=str, default=None,
                        help="Filter backtest start date (YYYY-MM-DD, UTC). Defaults to past 1 year.")
    parser.add_argument("--end-date", type=str, default=None,
                        help="Filter backtest end date (YYYY-MM-DD, UTC, inclusive end of day).")
    args = parser.parse_args()

    setup_logging(log_level="INFO")
    logger = get_logger(__name__)

    # ── Metadata (best-effort)
    meta_path = Path("data/historical/product_metadata.json")
    if not meta_path.exists():
        try:
            from scripts.fetch_metadata import fetch_and_save_metadata
            logger.info("Fetching product metadata for accurate position sizing…")
            fetch_and_save_metadata(str(meta_path))
        except Exception as e:
            logger.warning(f"Could not fetch metadata ({e}). Using hardcoded defaults.")

    config = get_config()
    portfolio = load_portfolio_from_settings(config, STRATEGY_NAME)
    if not portfolio:
        logger.error(f"No symbols found under multi_coin.{STRATEGY_NAME}.symbols in settings.yaml. Exiting.")
        sys.exit(1)

    data_root = args.data_folder or os.environ.get("BACKTEST_DATA_ROOT", str(Path(__file__).resolve().parent.parent / "backtest-data" / "crypto-futures"))

    total_capital = args.capital
    # LIVE-ACCURATE: every coin sizes against the FULL wallet, not a split.
    # risk/trade = 1.5% x $1,000 = $15  |  margin cap = 7% x $1,000 = $70
    per_coin_capital = total_capital  # <-- shared wallet reference
    logger.info(
        f"Portfolio (from settings.yaml): {len(portfolio)} coins | Shared wallet: ${total_capital:,.0f} | "
        f"Risk/trade: ${total_capital * 0.015:,.2f} (1.5%) | "
        f"Margin cap/trade: ${total_capital * 0.07:,.2f} (7%)"
    )

    start_ts = None
    if args.start_date:
        start_dt = datetime.strptime(args.start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        start_ts = int(start_dt.timestamp())

    end_ts = None
    if args.end_date:
        end_dt = datetime.strptime(args.end_date, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=timezone.utc
        )
        end_ts = int(end_dt.timestamp())

    reporter = Reporter(reports_dir=args.reports_dir)
    all_metrics = []

    for i, coin_cfg in enumerate(portfolio, 1):
        sym = coin_cfg["symbol"]
        tf  = coin_cfg["timeframe"]
        logger.info(f"[{i}/{len(portfolio)}] Backtesting {sym} ({tf})...")
        try:
            metrics = run_single_coin(
                coin_cfg=coin_cfg,
                data_root=data_root,
                reporter=reporter,
                per_coin_capital=per_coin_capital,
                start_ts=start_ts,
                end_ts=end_ts,
            )
            if metrics:
                all_metrics.append(metrics)
        except Exception as e:
            logger.error(f"[{sym}] Backtest failed: {e}", exc_info=True)

    if not all_metrics:
        logger.error("No successful backtests. Exiting.")
        sys.exit(1)

    # -- True Chronological Shared-Wallet Portfolio Simulation (with locked margin, slippage, & max_margin_usd)
    from backtest.portfolio_engine import SharedWalletPortfolioEngine
    coin_batches = [m["_raw_batch"] for m in all_metrics if "_raw_batch" in m]
    sw_res = SharedWalletPortfolioEngine(initial_wallet=total_capital).run(coin_batches) if coin_batches else None

    logger.info("Generating portfolio dashboard...")
    dash_path = generate_portfolio_dashboard(all_metrics, reporter.reports_dir, wallet=total_capital, sw_res=sw_res)
    logger.info(f"Portfolio dashboard: {dash_path.resolve()}")

    # -- Terminal summary (live-accurate: shared wallet model)
    sorted_metrics = sorted(all_metrics, key=lambda x: x.get("Total Return %", 0), reverse=True)
    coin_pnls      = [m["Final Capital"] - m["Initial Capital"] for m in all_metrics]
    total_pnl      = sum(coin_pnls)
    total_initial  = total_capital           # single shared wallet
    total_final    = total_capital + total_pnl
    total_return_pct = (total_pnl / total_capital * 100) if total_capital > 0 else 0

    print("\n" + "=" * 120)
    print(f"  {'LIVE-ACCURATE PORTFOLIO BACKTEST - Donchian Channel | Shared $1,000 Wallet':^116}")
    print(f"  {'Risk/trade: 1.5% = $15  |  Margin cap: 7% = $70  |  Leverage: 5x  |  Heikin Ashi':^116}")
    print("=" * 120)
    print(f"  {'Symbol':<14} {'TF':<5} {'CoinReturn'::>11} {'Net P&L'::>10} {'WalletImpact'::>13} {'Trades':>7} {'Win%':>7} {'PF':>7} {'MaxDD':>8} {'Sharpe':>7}")
    print("-" * 120)
    for m in sorted_metrics:
        sym = m["Symbol"]
        tf  = m.get("Timeframe", "")
        fc  = m.get("Final Capital", 0)
        ic  = m.get("Initial Capital", 0)
        pnl = fc - ic
        wallet_impact = pnl / total_capital * 100
        ret = m.get("Total Return %", 0)
        n   = m.get("Number of Trades", 0)
        wr  = m.get("Win Rate %", 0)
        pf  = m.get("Profit Factor", 0)
        dd  = m.get("Max Drawdown %", 0)
        sh  = m.get("Sharpe Ratio", 0)
        pf_disp = "  inf" if pf == float("inf") else f"{pf:7.2f}"
        print(f"  {sym:<14} {tf:<5} {ret:+11.2f}%  ${pnl:+9,.2f}  {wallet_impact:+12.2f}%  {n:>7} {wr:>6.1f}% {pf_disp} {dd:>7.1f}% {sh:>7.2f}")
    print("-" * 120)
    sign = "+" if total_return_pct >= 0 else ""
    print(f"  {'WALLET: $1,000 -> $'+f'{total_final:,.2f}':<55} Net P&L: ${total_pnl:+,.2f}  Portfolio Return: {sign}{total_return_pct:.2f}%")
    print("=" * 120)
    print(f"\n  [Folder] Individual reports : {Path(args.reports_dir).resolve()}")
    print(f"  [Chart] Portfolio dashboard: {dash_path.resolve()}")

    # -- True Chronological Shared-Wallet Portfolio Summary
    if sw_res:
        print("\n" + "=" * 120)
        print(f"  {'TRUE SHARED-WALLET PORTFOLIO (Chronological | Locked Margin Pool | Real OHLC Fills | Slippage | $1k Cap)':^116}")
        print("=" * 120)
        print(f"  Wallet: ${sw_res['initial_wallet']:,.2f} -> ${sw_res['final_wallet']:,.2f}  |  "
              f"Net P&L: ${sw_res['net_pnl']:+,.2f} ({sw_res['return_pct']:+.2f}%)  |  "
              f"Max DD: {sw_res['max_dd_pct']:.2f}%  |  Win%: {sw_res['win_rate']:.2f}%  |  PF: {sw_res['profit_factor']:.2f}")
        print(f"  Entries: {sw_res['total_entries']}  |  Capped ($1k): {sw_res['capped_entries']}  |  "
              f"Skipped (Margin Full): {sw_res['skipped_entries']}  |  "
              f"Max Trade Margin: ${sw_res['max_trade_margin_seen']:,.2f}  |  "
              f"Max Locked Margin: ${sw_res['max_locked_margin']:,.2f}")
        print(f"  Funding paid: ${sw_res['total_funding']:+.2f}  |  "
              f"Volume-capped entries: {sw_res['volume_capped_entries']}  |  "
              f"Skipped (too thin): {sw_res['volume_skipped_entries']}")
        print("=" * 120)
    print()


if __name__ == "__main__":
    main()
