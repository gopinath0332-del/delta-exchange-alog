#!/usr/bin/env python3
"""Partial take-profit, as Donchian has it, on the live VVV rule (EMA 50/100 above EMA 200, long, no stop).

Plan fixed 2026-12-27 before any result. Asked for by the user; about variants 465 to 469 on this data.
RULE     Sell 50% once, when the real price reaches entry + 6 x ATR (exponential, span 16, at the signal candle).
         A first run used a simple average of 16 candles by mistake; same picture, +$2,625 on 4h. The rest waits for the
         EMA cross. The target fills at its price, or at a better open, and pays full fee and slippage (a market order live).
         Entries and exits do not change, because the signals never look at the position.
MAIN     6 x ATR on VVVUSD 4h. Information only: 3, 4, 8, 10 x ATR, and 1h and 2h.
REST     $1,000 a trade, 1x, 0.15% a side, hourly funding, as ema_cross_test.py. Live size uses today's wallet, 7% margin
         cap, 2x and an even number of contracts.

Run from the repo root:  venv/bin/python scratch/ema_cross_partial.py
"""

import ema_cross_ha as ha
import numpy as np
import pandas as pd

base, WALLET, CAP = ha.base, 3639.49, 0.07 * 2


def true_range(c):
    before = c.close.shift()
    return pd.concat([c.high - c.low, (c.high - before).abs(), (c.low - before).abs()], axis=1).max(axis=1)


def with_partial(c, x, mult, part=0.5):
    """The same trades with `part` sold at the target, if it was reached before the exit."""
    out, level_atr = x.copy(), true_range(c).ewm(span=16, adjust=False).mean()
    out["hit"], out["target"] = -1, x.price + mult * level_atr[x.entry - 1].to_numpy()
    for k, r in enumerate(out.itertuples()):
        last = r.exit if r.closed else r.exit + 1
        reached = np.flatnonzero(c.high[r.entry : last] >= r.target)
        if not len(reached):
            continue
        i = r.entry + reached[0]
        sold = max(c.open[i], r.target) / r.price
        paid = (c.funding[r.entry : i + 1] * c.close[r.entry : i + 1]).sum() / r.price
        half = sold - 1 - paid - base.SIDE_COST * (1 + sold)
        out.loc[out.index[k], ["net", "hit", "sold"]] = [(1 - part) * r.net + part * half, i, half]
    return out


def self_check():
    c = pd.DataFrame(dict(open=[100.0] * 17 + [100, 100, 130, 150], high=[101.0] * 17 + [101, 113, 140, 150], low=[99.0] * 21, close=[100.0] * 18 + [110, 135, 150], funding=0.01))  # fmt: skip
    x = pd.DataFrame([dict(entry=17, exit=20, price=100.0, closed=True, net=0.4)])
    r = with_partial(c, x, 6).iloc[0]  # ATR 2, target 112, reached on candle 18
    assert r.hit == 18 and np.isclose(r.net, 0.2 + 0.5 * (0.12 - 0.021 - 0.0015 * 2.12))
    assert with_partial(c, x, 10).iloc[0].hit == 19  # target 120: a gap fills at the open, 130
    assert np.isclose(with_partial(c, x, 10).iloc[0].sold, 0.30 - 0.0345 - 0.0015 * 2.30)
    assert with_partial(c, x, 30).iloc[0].net == 0.4
    print("Self-check passed")


def main():
    pd.set_option("display.width", 250, "display.max_columns", 60)
    vvv, rows = base.load("delta", "VVVUSD", ha.PRODUCTS.contract_value["VVVUSD"]), {}
    for tf, hours in (("4h", 4), ("2h", 2), ("1h", 1)):
        c = base.resample(vvv, hours)
        x = ha.trades(c, "standard")
        size = np.minimum(0.015 / (2 * (true_range(c).rolling(14).mean() / c.close)[x.entry - 1].to_numpy()), CAP) * WALLET / x.price
        for mult in (None, 3, 4, 6, 8, 10):
            y = x.assign(hit=-1) if mult is None else with_partial(c, x, mult)
            q = np.floor(size) if mult is None else np.floor(size / 2) * 2
            usd, net, first = q * x.price * y.net, y.net, x.entry_time < base.SPLIT
            total = 1000 * net.cumsum()
            rows[f"{tf} {'hold' if mult is None else f'{mult} ATR'}"] = dict(
                trades=len(y), hit=(y.hit >= 0).sum(), win=f"{(net > 0).mean():.0%}", avg=f"{net.mean():+.2%}", total=round(1000 * net.sum()),
                no_best2=round(1000 * (net.sum() - net.nlargest(2).sum())), before=round(1000 * net[first].sum()), after=round(1000 * net[~first].sum()),
                worst=f"{net.min():+.1%}", fall=round((np.maximum(total.cummax(), 0) - total).max()), better=(net > x.net + 1e-12).sum(), worse=(net < x.net - 1e-12).sum(),
                t=round(base.tstat(net, pd.to_datetime(x.entry_time, unit="s").dt.strftime("%Y-%m")), 2), live_usd=round(usd.sum()), live_no_best2=round(usd.sum() - usd.nlargest(2).sum()))  # fmt: skip
            if tf == "4h" and mult == 6:
                day = pd.to_datetime(x.entry_time, unit="s").dt.strftime("%Y-%m-%d")
                when = [str(pd.Timestamp(c.time[i], unit="s").date()) if i >= 0 else "-" for i in y.hit]
                print(pd.DataFrame(dict(entry=day, target=(y.target / x.price - 1), hit=when, hold=x.net, partial=net, sold_half=y.sold,
                                        hold_usd=np.floor(size) * x.price * x.net, partial_usd=usd, contracts=q)).round(3).to_string())  # fmt: skip
    print(pd.DataFrame(rows).T.to_string())


if __name__ == "__main__":
    self_check()
    main()
