#!/usr/bin/env python3
"""Backtest of the rebuilt scanner (2027-01-02) and the live ten, as one HTML report. Plan fixed before any result.

SCANNER   Every day at 10:00 in India, listings 7 to 30 days old, closed 2h candles, the limits of config/coin_scanner.yaml:
          15-day average volume $500k, RVOL 2, ADX 25, daily range 8%; top 3 a day by the scanner's score; one alert a coin.
          Open interest is left out of filter and score: Delta keeps no old values. So the real scanner alerts less often.
TRADING   From the alert on, 180 days of the live Donchian rules on 2h (config/settings.yaml, long 9/9, short 9/20). Fees,
          slippage, funding and the 5% of volume limit included. Example wallet $10,000, where no smallest order is too big.
          ALONE   each coin on its own wallet, trades pooled       WALLET  one wallet, at most 10 alerted coins at a time
LIVE TEN  the coins in settings.yaml, 25 December 2025 on, on $1,000 and $10,000, alone and with 3 slots for alerted coins.
          They were picked with hindsight on this same year.
THIN      does the warning mean anything? Every coin alone on 2h since January 2025: trades opened while the typical (median)
          day of the last 15 was below $200k, against the rest. Same split for the live ten.
RANDOM    each alert replaced by a random listing 7 to 30 days old on the same day that was never alerted, 200 draws.
DATA      Delta, listings since July 2024, delisted ones included, to 25 December 2026.
MARKS     on ALONE unless said: 1. average trade above zero   2. t at least 3.8, by entry month   3. profit in both halves (split
          1 January 2026)   4. profit without the best 3 coins   5. beats 95% of the random draws   6. WALLET makes money
          One more version: about 655 variants tried on this data.

Run from the repo root (no .env, no network):  venv/bin/python scratch/scanner_live_report.py
Writes reports/scanner/report.html
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, "scratch")
from scanner_filters_test import days  # sets UTC, no .env
from new_listings_test import slots
from donchian_bands_test import FROM, month_t, table, usd
from donchian_live_report import Detail, facts, rows
from donchian_top10_test import job as tf_job
from loss_pause_test import CANDLES, DAY, END, LIVE, P, batch, ct, cut, load, ts
from sip_test import START, simulate

import numpy as np
import pandas as pd
import yaml

from backtest.portfolio_engine import SharedWalletPortfolioEngine

W, HOLD, SPLIT, THIN = 1e4, 180 * DAY, ts("2026-01-01"), 200e3
C = yaml.safe_load(open("config/coin_scanner.yaml"))["coin_scanner"]
assert C["live_min_typical_volume_usd"] == THIN


def typical_volume(s):
    """Median of the last 15 full days of dollar volume, known at the start of each day."""
    raw = load(s)
    d = (raw.volume * raw.close).groupby(raw.time // DAY).sum() * ct.get_contract_value(s)
    return d.reindex(range(d.index[0], d.index[-1] + 2), fill_value=0.0).rolling(15).median().shift()


def coin_job(s):
    """Batch on 2h, and all its trades alone on one wallet with the typical volume at entry."""
    b = batch((s, "2h"))
    t = simulate([b], 0, END, wallet=W)[1] if b["raw_trades"] else pd.DataFrame()
    return s, b, mark(t) if len(t) else t


def mark(t):
    t["pct"] = 100 * t.pnl / t.wallet
    t["known"] = np.array([e.timestamp() for e in t.entry]) + 7200
    t["typical"] = 0.0
    for s, g in t.groupby("symbol"):
        t.loc[g.index, "typical"] = typical_volume(s).reindex((g.known // DAY).astype(int)).to_numpy()
    return t


def alone_job(args):
    b, a, e = args
    c = cut(b, a, e)
    t = simulate([c], a, END, wallet=W)[1] if c["raw_trades"] else pd.DataFrame()
    if len(t):
        t["pct"] = 100 * t.pnl / t.wallet
    return t


def shared(batches, wallet):
    """One wallet: facts, trades and the wallet after each exit."""
    log = Detail()
    r = SharedWalletPortfolioEngine(wallet, entry_gate=log).run(batches)
    t = pd.DataFrame([x for x in log.trades.values() if x["pnl"] is not None])
    t["pct"] = 100 * t.pnl / t.wallet
    curve = [[int(x["when"].timestamp()), round(x["wallet"], 2)] for x in log.exits]
    return {**facts(r, t), "start": wallet, "curve": curve, "sides": side(t)}, t


def side(t):
    return [dict(side=s, trades=len(g), won=100 * (g.pnl > 0).mean(), avg=g.pct.mean(), profit=g.pnl.sum()) for s, g in t.groupby("side")]  # fmt: skip


def group(name, g):
    return dict(name=name, coins=g.symbol.nunique(), trades=len(g), won=100 * (g.pnl > 0).mean(), avg=g.pct.mean(), profit=g.pnl.sum(), t=month_t(g))  # fmt: skip


def alerts(d):
    """One alert a coin, at most top_n a day, by the scanner's score without open interest."""
    ok = d[(d.avg15 >= C["min_avg_volume_usd"]) & (d.rvol >= C["min_rvol"]) & (d.adx >= C["min_adx"]) & (d.adr >= C["min_daily_range_pct"])]  # fmt: skip
    done = {}
    for run, g in ok.sort_values("run").groupby("run"):
        g = g[~g.symbol.isin(done)]
        rank = lambda c: g[c].rank(method="min") / len(g)
        g = g.assign(score=0.4 * rank("avg15") + 0.2 * rank("adr") + 0.1 * rank("adx"))
        done |= {s: int(run) for s in g.nlargest(C["top_n_coins"], "score").symbol}
    return done, ok


def html(out):
    """One self-contained file. Style and chart code come from the template of donchian_live_report.py."""
    old = Path("scratch/donchian_live_report.tmpl").read_text()
    between = lambda a, b: old[old.index(a) + len(a) : old.index(b)]
    lib = between("const D=/*DATA*/null;", "const y=D.runs.YEAR")
    ticks = lib[lib.index("const step=W<500?3:2;") : lib.index(" const d=pts.map")]
    lib = lib.replace(ticks, "const gap=Math.max(1,Math.ceil((x1-x0)/2.63e6/(W<500?4:8))),d0=new Date(x0*1000);for(let m=1;m<40;m+=gap){const t=Date.UTC(d0.getUTCFullYear(),d0.getUTCMonth()+m,1)/1000;if(t<=x1)s.append(sv('text',{x:X(t),y:H-8,'text-anchor':'middle'},new Date(t*1000).toLocaleString('en-IN',{month:'short',year:'2-digit',timeZone:'UTC'})))}\n")  # fmt: skip
    lib = lib.replace("fill:v<0?'var(--down)':'var(--up)'", "fill:v<0?'var(--down)':v>0?'var(--up)':'var(--axis)'")
    data = json.dumps(out, default=lambda x: bool(x) if isinstance(x, np.bool_) else float(x)).replace("<", "\\u003c")
    page = Path("scratch/scanner_live_report.tmpl").read_text()
    for mark_, text in (("/*CSS*/", between("<style>", "</style>") + "summary{cursor:pointer}"), ("/*LIB*/", lib), ("/*DATA*/null", data)):  # fmt: skip
        page = page.replace(mark_, text)
    Path("reports/scanner").mkdir(parents=True, exist_ok=True)
    Path("reports/scanner/report.html").write_text(page)
    print("HTML reports/scanner/report.html")


def main():
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    out = {}
    with ProcessPoolExecutor(10) as pool:
        listing = pool.map(days, coins, chunksize=4)
        every = {s: (b, t) for s, b, t in pool.map(coin_job, coins, chunksize=4)}
        d = pd.concat(listing, ignore_index=True)
        found, ok = alerts(d)
        B = {s: b for s, (b, _) in every.items()}
        window = {s: (a, min(a + HOLD, END)) for s, a in found.items()}
        parts = [t for t in pool.map(alone_job, [(B[s], *w) for s, w in window.items()], chunksize=4) if len(t)]
        # last: tf_job changes the timeframe its worker loads, which would spoil the jobs above
        ten = [cut(b, START, END) for b, _ in pool.map(tf_job, LIVE)]
    t = pd.concat(parts, ignore_index=True)
    early = t.entry < pd.Timestamp("2026-01-01")

    # random listings of the same day
    rng, others = np.random.default_rng(20270102), d[~d.symbol.isin(found)]
    def pcts(s, a, e):
        q = every[s][1]
        return q.pct[(q.known >= a) & (q.known < e)].to_numpy() if len(q) else np.array([])
    pools = {s: [pcts(o, *w) for o in others.symbol[others.run == w[0]]] for s, w in window.items()}
    use = [s for s in window if pools[s]]
    mine = np.concatenate([pcts(s, *window[s]) for s in use]).mean()
    draws = np.array([np.concatenate([pools[s][rng.integers(len(pools[s]))] for s in use]).mean() for _ in range(200)])

    by = t.groupby("symbol").pnl.sum()
    out["scan"] = group("All", t) | dict(listings=int(d.symbol.nunique()), days=len(d), passes=len(ok), full=sum(a + HOLD <= END for a in found.values()), best2=t.pnl.sum() - t.pnl.nlargest(2).sum(), best3=by.sum() - by.nlargest(3).sum(), median=by.median(), up=100 * (by > 0).mean(), sides=side(t), mine=mine, draws=draws.tolist(), beat=100 * (mine > draws).mean(), h1=t.pnl[early].sum(), h2=t.pnl[~early].sum())  # fmt: skip
    tag = P.set_index("symbol").description.fillna("").str.contains("bStock|xStock|SLVON|Oil Fund|ONDO", case=False)
    out["groups"] = [group(str(k), g) for k, g in t.groupby(t.entry.dt.year)]
    out["groups"] += [group("Stock or commodity token" if k else "Crypto", g) for k, g in t.groupby(t.symbol.map(tag))]
    now = {s for s, _ in LIVE}
    out["groups"].append(group("Without today's live ten", t[~t.symbol.isin(now)]))
    out["coins"] = [{**r, "alert": found[r["symbol"]]} for r in rows(table(t))]

    order = {s: a - 30 * DAY for s, a in found.items()}  # slots() joins 30 days after this date
    begin = ts("2024-07-01")
    plan = slots(found, order, 10, begin)
    out["wallet"], w = shared([cut(B[s], a, e) for s, a, e in plan], W)
    out["wallet"]["joined"] = len(plan)
    out["years"] = [dict(name=str(y), trades=len(g), won=100 * (g.pnl > 0).mean(), avg=g.pct.mean(), profit=g.pnl.sum()) for y, g in w.groupby(w.entry.dt.year)]  # fmt: skip
    out["months"] = [dict(month=m, trades=len(g), pct=g.pct.sum(), profit=g.pnl.sum()) for m, g in w.groupby(w.entry.dt.strftime("%Y-%m"))]  # fmt: skip

    extra = [cut(B[s], a, e) for s, a, e in slots([s for s in found if s not in now], order, 3, START)]
    out["live"], lt = shared(ten, W)
    out["live1k"] = shared(ten, 1000.0)[0]
    out["plus"], _ = shared(ten + extra, W)
    out["plus"]["names"] = [b["symbol"] for b in extra]
    out["live_coins"] = rows(table(lt))

    a = pd.concat([q for _, q in every.values() if len(q)], ignore_index=True)
    a = a[(a.known >= FROM) & a.typical.notna()]
    lt = mark(lt)
    out["thin"] = [group(n, g) for n, g in (("All coins, thin", a[a.typical < THIN]), ("All coins, not thin", a[a.typical >= THIN]), ("Live ten, thin", lt[lt.typical < THIN]), ("Live ten, not thin", lt[lt.typical >= THIN]))]  # fmt: skip
    s = out["scan"]
    out["marks"] = [
        ["Average trade above zero", s["avg"] > 0, f"{s['avg']:+.3f}% of wallet"],
        ["t score at least 3.8", s["t"] >= 3.8, f"{s['t']:.2f}"],
        ["Profit in both halves", s["h1"] > 0 and s["h2"] > 0, f"{usd(s['h1'])} before 2026, {usd(s['h2'])} in 2026"],
        ["Profit without the best 3 coins", s["best3"] > 0, usd(s["best3"])],
        ["Beats 95% of random new listings", s["beat"] >= 95, f"beats {s['beat']:.0f}% of 200 draws"],
        ["One shared wallet makes money", out["wallet"]["profit"] > 0, usd(out["wallet"]["profit"])],
    ]
    for k, v in out.items():
        small = {x: y for x, y in v.items() if x not in ("curve", "draws")} if isinstance(v, dict) else v
        print(k, json.dumps(small, default=lambda x: round(float(x), 3) if not isinstance(x, np.bool_) else bool(x))[:2600])
    print("random average", draws.mean().round(4))
    html(out)


if __name__ == "__main__":
    main()
