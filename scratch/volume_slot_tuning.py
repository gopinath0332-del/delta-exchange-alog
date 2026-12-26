#!/usr/bin/env python3
"""Can the 12h volume-change slot be tuned? Plan fixed 2026-12-26 before any result of this file.

STEP 1    Does volume change say anything about a trade? Every Donchian trade of every coin while it is among the 60
          most traded, in five equal groups by the volume change at entry. If the top group is not better than the
          rest in both halves, on 1h and on 2h, the ranking has nothing to tune.
STEP 2    Three fixes for flaws seen in the picks. The Donchian rules stay as they are.
          signal  pick the largest volume change among the coins that have a signal on this candle
                  (before: only the first coin of all, which seldom has one)
          base    the 12 hours before must hold enough volume for a full position under the 5% cap: $1,59,600 on 2h,
                  $3,19,200 on 1h. Follows from the sizing rules, not fitted. (Before: jumps from almost nothing.)
          day     compare with the same 12 hours a day earlier, which removes the day/night rhythm
          all     the three together
CONTROL   300 slots with random picks from exactly the coins that version could choose from: a new draw every candle
          for signal and all, every 12 hours otherwise.
MARKS     As in volume_slot_test.py; mark 6 becomes: makes money on 1h and on 2h. Costs, sizes and data the same.
          Both halves have been seen, so a pass is a lead to follow on new data, not a reason to go live.

Run from the repo root:  venv/bin/python scratch/volume_slot_tuning.py [4h]
"""

from concurrent.futures import ProcessPoolExecutor

import volume_slot_test as v
from volume_slot_test import BT, END, LEV, LIVE, RM, SEC, SPLIT, START, WALLET, np, pd, stats

FULL = (
    RM.fractional_margin_cap * LEV * WALLET / BT.volume_participation_max
)  # dollar volume a candle
VERSIONS = ("original", "signal", "base", "day", "all")


def allowed(version, pool, before, sig, tf):
    """Candles x coins that a version may pick from."""
    ok = pool & (before > 0)
    if version in ("base", "all"):
        ok &= before >= FULL * 12 * 3600 / SEC[tf]
    if version in ("signal", "all"):
        ok &= sig
    return ok


def scores(volume, version, hours):
    total = volume.rolling(12).sum()
    before = total.shift(24 if version in ("day", "all") else 12)
    return total.loc[hours].to_numpy(), before.loc[hours].to_numpy()


def choose(score, ok, names, clock):
    best = np.where(ok, score, -1.0).argmax(axis=1)
    return {int(t): (names[b] if any_ else None) for t, b, any_ in zip(clock, best, ok.any(axis=1))}


def study(tf):
    live = {s for s, _ in LIVE} | {"ORDERUSD"}
    raws = {
        s: v.to_tf(v.load(s), tf)
        for s in v.P.symbol
        if s not in live and (v.CANDLES / f"{s}_1h.csv").exists()
    }
    raws = {s: r for s, r in raws.items() if len(r) > 110}
    coins = {s: v.Coin(r) for s, r in raws.items()}
    costs = {s: v.batch_costs(s, r) for s, r in raws.items()}
    volume, first = v.volumes(list(coins))
    names = volume.columns.to_numpy()
    clock = np.arange(START, END, SEC[tf])
    hours = clock + SEC[tf] - 3600
    pool = v.pools(volume, first).loc[hours].to_numpy()
    sig = (
        np.column_stack(
            [pd.Series(coins[s].sig, index=coins[s].time).reindex(clock).fillna(0) for s in names]
        )
        != 0
    )
    table = lambda trades: v.legs_table(trades, costs, tf)

    # step 1
    now, before = scores(volume, "original", hours)
    with np.errstate(divide="ignore", invalid="ignore"):
        change = now / before
    every = {}
    for k, s in enumerate(names):
        c, i = coins[s], 0
        while i < len(c.time) - 1:
            if c.sig[i] and c.time[i] >= START:
                row = (c.time[i] - START) // SEC[tf]
                if pool[row, k] and before[row, k] > 0:
                    i, legs = c.trade_from(i)
                    every.setdefault(s, []).extend({**x, "change": change[row, k]} for x in legs)
            i += 1
    d = table(every)
    d["change"] = [x["change"] for legs in every.values() for x in legs]
    d["group"] = pd.qcut(d.change, 5, labels=False)
    out = [
        f"\n===== {tf}, STEP 1: {d.part.sum():.0f} trades, average % of wallet after costs ====="
    ]
    group = lambda name, g: out.append(
        f"{name:26s}{g.part.sum():6.0f} trades {stats(g, g.cost)[0]:+.3f} (t {stats(g, g.cost)[1]:+.2f}), halves"
        f" {v.average(g[g.t0 < SPLIT]):+.3f} {v.average(g[g.t0 >= SPLIT]):+.3f}"
    )
    for k, g in d.groupby("group"):
        group(
            f"group {k + 1}: {100 * (g.change.min() - 1):+.0f}% to {100 * (g.change.max() - 1):+.0f}%",
            g,
        )
    # shown only to see whether the extreme end, where the slot fishes, is different
    group("top 2%", d[d.change >= d.change.quantile(0.98)])

    # step 2
    out.append(f"\n===== {tf}, STEP 2 =====")
    rng, means = np.random.default_rng(20261226), {}
    for version in VERSIONS:
        now, before = scores(volume, version, hours)
        ok = allowed(version, pool, before, sig, tf)
        with np.errstate(divide="ignore", invalid="ignore"):
            picks = choose(np.where(before > 0, now / before, -1.0), ok, names, clock)
        trades = v.slot(coins, picks, tf)
        d = table(trades)
        d["pnl"] = v.pnl(d)
        hold = 1 if version in ("signal", "all") else 12 * 3600 // SEC[tf]
        rand = []
        for _ in range(300):
            draw = rng.random(ok[::hold].shape)
            draw = np.repeat(draw, hold, axis=0)[: len(clock)]
            ok_then = np.repeat(ok[::hold], hold, axis=0)[: len(clock)]
            rand.append(v.average(table(v.slot(coins, choose(draw, ok_then, names, clock), tf))))
        mean, t, n = stats(d, d.cost)
        means[version] = mean
        h1, h2 = (d[m].pnl.sum() * WALLET / 100 for m in (d.t0 < SPLIT, d.t0 >= SPLIT))
        best3 = d.groupby("symbol").pnl.sum().nlargest(3)
        rest = d[~d.symbol.isin(best3.index)].pnl.sum() * WALLET / 100
        beats = 100 * (mean > np.array(rand)).mean()
        solo = v.run(v.engine_batches(trades, costs, tf), WALLET)
        marks = [mean > 0, t >= 3.8, h1 > 0 and h2 > 0, rest > 0, beats >= 95]
        out.append(
            f"{version:9s}{n:5.0f} trades {d.symbol.nunique():3d} coins | {mean:+.3f}% a trade, t {t:+.2f} | P&L"
            f" ${h1 + h2:+.0f}, halves {h1:+.0f} {h2:+.0f}, without best 3 coins {rest:+.0f} | random median"
            f" {np.median(rand):+.3f}, beats {beats:.0f}% | shrunk {100 * d.shrunk.mean():.0f}% | compounded"
            f" {solo['return_pct']:+.0f}%, drop {solo['max_dd_pct']:.0f}% | marks 1-5 {[int(x) for x in marks]}"
        )
    return out, means


def self_check():
    """Later volume must not change earlier picks."""
    volume, first = v.volumes(["BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "DOGEUSD"])
    other = volume.copy()
    other.loc[SPLIT:] = other.loc[SPLIT:].to_numpy()[:, ::-1] * 7
    clock = np.arange(START, END, 3600)
    sig = np.random.default_rng(1).random((len(clock), 5)) < 0.3
    for version in VERSIONS:
        got = []
        for x in (volume, other):
            now, before = scores(x, version, clock)
            ok = allowed(version, v.pools(x, first).loc[clock].to_numpy(), before, sig, "1h")
            got.append(choose(now / np.maximum(before, 1), ok, volume.columns.to_numpy(), clock))
        a, b = got
        assert all(a[t] == b[t] for t in a if t < SPLIT) and a != b
        if version in ("signal", "all"):
            col = {s: k for k, s in enumerate(volume.columns)}
            assert all(sig[(t - START) // 3600, col[s]] for t, s in a.items() if s)
    print("Self-check passed")


if __name__ == "__main__":
    self_check()
    with ProcessPoolExecutor(2) as workers:
        done = list(workers.map(study, v.TFS))
    for out, _ in done:
        print("\n".join(out))
    print(
        "\nMark 6, money on every timeframe run:",
        {k: all(m[k] > 0 for _, m in done) for k in VERSIONS},
    )
