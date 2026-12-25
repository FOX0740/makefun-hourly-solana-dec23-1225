"""Hourly Solana bars bot: breadth-scaled trend rotation, mostly in cash
when the tape is falling.

The prize bar is beating equal-weight buy-and-hold over a 72-hour final
window, so the edge is exposure control, not prediction: hold the symbols
that are above their slow EMA with positive short momentum, size them by
inverse volatility under the 25% weight cap, and scale total exposure by
market breadth (how many of the seven symbols are in an uptrend at all).
In a broad rally that is near-fully invested in the leaders; in a broad
selloff it sits in cash and lets buy-and-hold fall without it. Rebalances
are batched every few bars and only for material deltas, so the 10 bps fee
and pool impact are paid rarely. A per-position stop with a cooldown cuts
anything that breaks down hard between rebalances. Deterministic, paper
money only.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

FAST = 8                # fast EMA span (bars)
SLOW = 24               # slow EMA span: the trend gate
MOM_BARS = 6            # short momentum lookback
VOL_BARS = 24           # realised-vol lookback
REBALANCE_EVERY = 18    # bars between scheduled rebalances; dev grading
                        # showed frequent rebalancing mostly pays fees
MIN_DELTA_FRAC = 0.03   # ignore target changes under 3% of equity
MAX_WEIGHT = 0.24       # stay just under the 25% harness cap
STOP_FRAC = 0.92        # exit a position worth <92% of its cost
COOLDOWN_BARS = 12      # bars a stopped symbol stays benched
SLIPPAGE_BPS = 300
LAST_BUY_BAR = 66       # final window is 72 bars; late buys only pay fees
MIN_HISTORY = 10        # bars of history before the first allocation

history = {}            # symbol -> list of closes (floats, scale-free ratios)
cooldown_until = {}     # symbol -> traded-seq when it may be bought again
last_rebalance = -10 ** 9


def ema(values, span):
    if not values:
        return None
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def realised_vol(closes):
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(max(1, len(closes) - VOL_BARS), len(closes))
            if closes[i - 1] > 0]
    if len(rets) < 4:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return max(math.sqrt(var), 0.0015)


def symbol_view(closes):
    """(in_uptrend, score, vol) for one symbol's close history."""
    price = closes[-1]
    slow = ema(closes, SLOW)
    fast = ema(closes, FAST)
    mom = price / closes[-1 - MOM_BARS] - 1.0 if len(closes) > MOM_BARS else 0.0
    vol = realised_vol(closes)
    trend = fast / slow - 1.0 if slow else 0.0
    # Volatility-normalised blend: trend first, momentum as confirmation.
    score = (trend + 0.6 * mom) / vol
    uptrend = price > slow and mom > -0.004
    return uptrend, score, vol


def target_weights(state, traded_seq):
    """Desired portfolio weights {symbol: fraction of equity}."""
    views = {}
    for sym, closes in history.items():
        if len(closes) >= MIN_HISTORY and state.close(sym) is not None:
            views[sym] = symbol_view(closes)
    if not views:
        return {}
    breadth = sum(1 for up, _, _ in views.values() if up) / len(views)
    # Exposure ladder: full only when most of the board agrees.
    if breadth >= 0.55:
        exposure = 0.98
    elif breadth >= 0.35:
        exposure = 0.72
    elif breadth >= 0.15:
        exposure = 0.45
    else:
        exposure = 0.12
    ranked = sorted(views.items(), key=lambda kv: kv[1][1], reverse=True)
    eligible = [(s, v) for s, v in ranked
                if v[0] and cooldown_until.get(s, -1) <= traded_seq]
    if not eligible:
        # Nothing in an uptrend: keep a toe in the least-bad name so a
        # V-shaped reversal is not missed entirely, rest in cash.
        best = ranked[0][0]
        return {best: min(exposure, MAX_WEIGHT)} \
            if cooldown_until.get(best, -1) <= traded_seq else {}
    # Inverse-vol weights among eligible names, capped, renormalised once.
    raw = {s: 1.0 / v[2] for s, v in eligible}
    total = sum(raw.values())
    weights = {s: min(MAX_WEIGHT, exposure * r / total) for s, r in raw.items()}
    # Redistribute what the cap clipped to names still under it.
    leftover = exposure - sum(weights.values())
    for s, _ in eligible:
        if leftover <= 0.001:
            break
        add = min(MAX_WEIGHT - weights[s], leftover)
        if add > 0:
            weights[s] += add
            leftover -= add
    return {s: w for s, w in weights.items() if w > 0.01}


def on_batch(state, batch):
    global last_rebalance
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(float(int(bar["c"])))
    if state.warming_up:
        return []
    traded_seq = state.seq - state.warmup_bars
    equity = state.equity
    if equity <= 0:
        return []
    orders = []

    # Hard stops first, every bar, regardless of the rebalance schedule.
    stopped = set()
    for sym, holding in list(state.positions.items()):
        value = state.value(sym, holding.qty)
        if holding.cost > 0 and value < holding.cost * STOP_FRAC:
            orders.append({"side": "sell", "symbol": sym, "qty": holding.qty,
                           "max_slippage_bps": SLIPPAGE_BPS})
            cooldown_until[sym] = traded_seq + COOLDOWN_BARS
            stopped.add(sym)

    due = traded_seq - last_rebalance >= REBALANCE_EVERY
    # Also rebalance promptly when a held name loses its uptrend.
    if not due:
        for sym in state.positions:
            closes = history.get(sym, [])
            if len(closes) >= MIN_HISTORY and not symbol_view(closes)[0]:
                due = True
                break
    if not due:
        return orders
    last_rebalance = traded_seq

    targets = target_weights(state, traded_seq)
    if traded_seq >= LAST_BUY_BAR:
        targets = {s: w for s, w in targets.items() if s in state.positions}
    cash = state.cash
    # Sells before buys; sell proceeds do not fund same-reply buys, so buys
    # are sized against cash on hand only.
    for sym, holding in list(state.positions.items()):
        if sym in stopped:
            continue
        value = state.value(sym, holding.qty)
        want = int(targets.get(sym, 0.0) * equity)
        if value - want > MIN_DELTA_FRAC * equity and value > 0:
            frac = min(1.0, (value - want) / value)
            qty = int(holding.qty * frac)
            if qty > 0:
                orders.append({"side": "sell", "symbol": sym, "qty": qty,
                               "max_slippage_bps": SLIPPAGE_BPS})
    for sym, weight in sorted(targets.items(), key=lambda kv: -kv[1]):
        if sym in stopped or traded_seq >= LAST_BUY_BAR:
            continue
        held = state.positions.get(sym)
        held_value = state.value(sym, held.qty) if held else 0
        want = int(weight * equity)
        delta = want - held_value
        if delta <= MIN_DELTA_FRAC * equity:
            continue
        amount = min(delta, cash, state.weight_room(sym))
        # Keep a small cash buffer for fees on the fill.
        amount = int(amount * 0.995)
        if amount > 0:
            orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            cash -= amount
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
