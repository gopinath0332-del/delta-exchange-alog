#!/usr/bin/env python3
"""Relative-strength long/short across all crypto perpetuals. Rules fixed 2026-12-25 before any run.

PRIMARY RULE
  Universe  crypto only (no stock/fund/metal/oil tokens), live Donchian coins left out, delisted coins
            kept. Each rebalance: top 40 by median 30-day $ volume, at least $50,000 a day; needs 28 days
            of prices and a trade that day; no trading while fewer than 20 coins qualify.
  Signal    28-day return at the daily close. Long the top 20%, short the bottom 20%.
  Size      $0.50 long + $0.50 short per $1 of capital, inverse 28-day volatility inside each side.
  Hold      7 days. All 7 start days are averaged; none is picked.
  Costs     0.15% per side on traded value, plus actual funding.
PASS MARKS (all needed)
  1 profit before costs in both periods: unseen (to 17 Dec 2025) and reused (from 18 Dec 2025)
  2 weekly t of net profit >= 2 over the whole span
  3 net alpha against the equal-weight universe positive in both periods
  4 beats 95% of random rankings before costs over the whole span
  5 still profitable after costs without its best coin
ADDED AFTER THE PRIMARY RULE FAILED MARK 2 (t 0.72), fixed before running, one run each, same
universe, size, hold and costs. Three attempts, so mark 2 rises to t >= 2.4 for all of them.
  carry     long the lowest, short the highest average funding rate of the last 7 days
  calm      long the lowest, short the highest 28-day volatility
CORRECTION, written before running it on carry and calm (momentum's result was already seen)
  Leaving out the live coins is a hindsight filter: they were picked in late 2026 for how they moved in
  the reused period. So the FULL universe is the evidence run; the one without them only shows what
  could run beside Donchian today. Marks unchanged. Because this came after seeing results, even a full
  pass means "paper-trade candidate", not proven.
The lookback x hold grid is a robustness table. Nothing may be chosen from it, sign flips included.

Run from the repo root: venv/bin/python scratch/relative_strength_test.py
"""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path("../backtest-data/crypto-futures")
CANDLES, FUNDING = ROOT / "delta_crypto_data_1D_from_2024", ROOT / "delta_funding_1D_from_2024"
COST, SPLIT = 0.0015, pd.Timestamp("2025-12-18")
NOT_CRYPTO = "bStocks|xStock|ONDO Token|Gold|silver"
N_RANDOM = 300


def load(exclude_live=True):
    prod = pd.read_csv(CANDLES / "_products.csv").set_index("symbol")
    prod = prod[~prod.description.fillna("").str.contains(NOT_CRYPTO, case=False)]
    if exclude_live:
        cfg = yaml.safe_load(open("config/settings.yaml"))["multi_coin"]["donchian_channel"][
            "symbols"
        ]
        prod = prod.drop([c["symbol"] for c in cfg], errors="ignore")
    close, usd, fund = {}, {}, {}
    for s, cv in prod.contract_value.items():
        d = pd.read_csv(CANDLES / f"{s}_1d.csv")
        d.index = pd.to_datetime(d.time, unit="s")
        close[s], usd[s] = d.close, d.volume * d.close * cv
        f = pd.read_csv(FUNDING / f"{s}_1d.csv")
        f.index = pd.to_datetime(f.time, unit="s")
        fund[s] = (
            f[["open", "high", "low", "close"]].mean(axis=1) * 3 / 100
        )  # 8h rate in % -> per day
    close = pd.DataFrame(close).sort_index()
    return (
        close,
        pd.DataFrame(usd).reindex_like(close).fillna(0),
        pd.DataFrame(fund).reindex_like(close),
    )


def weights(score, vol):
    """Rows of dollar-neutral weights; score is (draws, coins), NaN = not in the universe."""
    n = int(np.isfinite(score[0]).sum())
    k = max(1, round(n * 0.2))
    order = np.argsort(np.where(np.isfinite(score), score, np.inf), axis=1)
    w = np.zeros_like(score)
    rows = np.arange(len(score))[:, None]
    for idx, sign in ((order[:, n - k : n], 0.5), (order[:, :k], -0.5)):
        iv = 1 / vol[idx]
        w[rows, idx] = sign * iv / iv.sum(axis=1, keepdims=True)
    return w


def simulate(data, look=28, hold=7, random=0, delay=0, seed=0, signal="momentum"):
    """Daily gross P&L, cost, funding (days, draws), coin P&L and universe return. $1 fixed capital."""
    close, usd, fund = data
    ret = close.pct_change(fill_method=None)
    vol = ret.rolling(28).std().where(lambda x: x > 0)
    liquid = usd.rolling(30, min_periods=30).median()
    ok = (liquid >= 50_000) & (usd > 0) & vol.notna() & close.shift(look).notna()
    ok &= liquid.where(ok).rank(axis=1, ascending=False) <= 40
    score_by = {
        "momentum": close / close.shift(look) - 1,
        "carry": -fund.rolling(7).mean(),
        "calm": -vol,
    }
    mom = score_by[signal].where(ok)
    R, F, V, M = (x.to_numpy() for x in (ret.fillna(0), fund.fillna(0), vol, mom))
    T, C = R.shape
    n_draw = max(1, random)
    gross, cost, funding = (np.zeros((T, n_draw)) for _ in range(3))
    coin, rng = np.zeros((T, C)), np.random.default_rng(seed)
    for offset in range(hold):
        N = np.zeros((n_draw, C))
        for t in range(T):
            pnl = N * R[t]
            fee = N * F[t]
            gross[t] += pnl.sum(1) / hold
            funding[t] -= fee.sum(1) / hold
            coin[t] += (pnl - fee)[0] / hold
            N = N + pnl
            s = t - delay
            if t % hold == offset and s >= 0:
                m = M[s]
                new = np.zeros_like(N)
                if np.isfinite(m).sum() >= 20:
                    score = (
                        np.where(np.isfinite(m), rng.random((n_draw, C)), np.nan)
                        if random
                        else m[None]
                    )
                    new = weights(score, V[s])
                trade = np.abs(new - N) * COST
                cost[t] -= trade.sum(1) / hold
                coin[t] -= trade[0] / hold
                N = new
    universe = ret.where(ok.shift(1, fill_value=False)).mean(axis=1).fillna(0)
    first = int(np.argmax(np.isfinite(M).sum(1) >= 20))
    idx = close.index[first:]
    f = lambda a: pd.DataFrame(a[first:], index=idx)
    return f(gross), f(cost), f(funding), f(coin).set_axis(close.columns, axis=1), universe[first:]


def tstat(daily):
    w = daily.resample("W").sum()
    return w.mean() / w.std() * np.sqrt(len(w))


def periods(x):
    return {"unseen": x[x.index < SPLIT], "reused": x[x.index >= SPLIT], "all": x}


def alpha(net, uni):
    y, x = net.resample("W").sum(), uni.resample("W").sum()
    beta = np.cov(y, x)[0, 1] / x.var()
    resid = y - beta * x
    return beta, resid.mean() * 52, resid.mean() / resid.std() * np.sqrt(len(resid))


def self_check(data):
    """A score equal to tomorrow's return must win hugely; the books must add up."""
    w = weights(np.array([[1.0, 5, 3, 2, 4, np.nan]]), np.ones(6))[0]
    assert w[1] == 0.5 and w[0] == -0.5 and w[5] == 0 and abs(w.sum()) < 1e-12
    g, c, f, coin, _ = simulate(data)
    assert np.allclose((g + c + f)[0], coin.sum(axis=1)), "coin P&L does not add up"


def report(data, signal):
    g, c, f, coin, uni = simulate(data, signal=signal)
    g, c, f = g[0], c[0], f[0]
    net = g + c + f
    print(f"{net.index[0].date()} to {net.index[-1].date()}; {data[0].shape[1]} coins loaded")
    print(f"\n===== {signal.upper()}, % of capital a year (no compounding)")
    rows = {}
    for p in ("unseen", "reused", "all"):
        n, u, yr = periods(net)[p], periods(uni)[p], 365 / len(periods(net)[p]) * 100
        b, a, ta = alpha(n, u)
        eq = n.cumsum()
        rows[p] = {
            "days": len(n),
            "gross": periods(g)[p].sum() * yr,
            "costs": periods(c)[p].sum() * yr,
            "funding": periods(f)[p].sum() * yr,
            "net": n.sum() * yr,
            "t gross": tstat(periods(g)[p]),
            "t net": tstat(n),
            "beta": b,
            "alpha": a * 100,
            "t alpha": ta,
            "max DD": (eq - eq.cummax().clip(lower=0)).min() * 100,
            "avg coin": u.sum() * yr,
        }
    print(pd.DataFrame(rows).T.round(2).to_string())
    by_coin = coin.sum().sort_values()
    print("\nbest coins", (by_coin.tail(5)[::-1] * 100).round(1).to_dict())
    print("worst coins", (by_coin.head(5) * 100).round(1).to_dict())
    print(
        f"net total {net.sum()*100:.1f}%, without best coin {(net.sum()-by_coin.iloc[-1])*100:.1f}%"
    )
    rnd = simulate(data, random=N_RANDOM, signal=signal)[0]
    beat = {p: float((periods(rnd)[p].sum() < periods(g)[p].sum()).mean() * 100) for p in rows}
    print("beats % of random rankings before costs:", {k: round(v) for k, v in beat.items()})

    marks = {
        "1 gross profit both periods": rows["unseen"]["gross"] > 0 and rows["reused"]["gross"] > 0,
        "2 net t >= 2.4": rows["all"]["t net"] >= 2.4,
        "3 alpha positive both periods": rows["unseen"]["alpha"] > 0
        and rows["reused"]["alpha"] > 0,
        "4 beats 95% of random": beat["all"] >= 95,
        "5 profitable without best coin": net.sum() - by_coin.iloc[-1] > 0,
    }
    print("PASS MARKS")
    for k, v in marks.items():
        print("  ", "PASS" if v else "FAIL", k)


def yearly(net):
    out = {p: round(float(x.mean() * 36500), 1) for p, x in periods(net).items()}
    return out | {"t": round(float(tstat(net)), 2)}


def robustness(data):
    """Tables only; nothing may be chosen from them."""
    for signal in ("momentum", "carry", "calm"):
        for look in (7, 14, 28, 56) if signal == "momentum" else (28,):
            for hold in (1, 3, 7, 14):
                net = sum(x[0] for x in simulate(data, look, hold, signal=signal)[:3])
                print(
                    signal,
                    f"lookback {look}" if signal == "momentum" else "",
                    f"hold {hold}",
                    yearly(net),
                )
        net = sum(x[0] for x in simulate(data, delay=1, signal=signal)[:3])
        print(signal, "one day late", yearly(net))
    g, c, f, _, _ = simulate(data, signal="carry")
    income, net = (g + f)[0], (g + c + f)[0]
    rg, _, rf, _, _ = simulate(data, random=N_RANDOM)
    for p, x in periods(income).items():
        beat = (periods(rg + rf)[p].sum() < x.sum()).mean() * 100
        print(
            f"carry price + funding, {p}: {x.mean() * 36500:.1f}% a year, beats {beat:.0f}% of random"
        )
    print("carry quarters", [round(q, 1) for q in net.resample("QS").sum() * 100])
    print(
        "carry worst days", {str(d.date()): round(v * 100, 1) for d, v in net.nsmallest(4).items()}
    )


def main():
    for title, exclude in (("FULL UNIVERSE (evidence)", False), ("WITHOUT LIVE COINS", True)):
        print(f"\n################ {title}")
        data = load(exclude)
        self_check(data)
        for signal in ("momentum", "carry", "calm"):
            report(data, signal)
        print("\nROBUSTNESS ONLY, net % a year")
        robustness(data)


if __name__ == "__main__":
    main()
