[![make.fun · u-anhtan7d123-hourly-solana-trading-3554cf3e](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/FOX0740/makefun-hourly-solana-dec23-1225/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/FOX0740/makefun-hourly-solana-dec23-1225/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-3554cf3e)

# Breadth-Scaled Trend Rotation — Hourly Solana Trading Bot

Entry for https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-3554cf3e

Paper-trading bot for the `bars-replay/v1` harness (seven Solana symbols,
hourly bars, 72-bar final window, prize only above buy-and-hold). It holds
symbols above their slow EMA with positive short momentum, sized by
inverse volatility under the 25% weight cap, and scales total exposure by
market breadth: near-fully invested in the leaders during a broad rally,
mostly in cash during a broad selloff. Rebalances are spaced 18 bars apart
and only for material deltas, because dev grading showed frequent
rebalancing mostly pays fees; a per-position stop with a cooldown cuts
breakdowns between rebalances. On the dev window it lost far less than the
buy-and-hold baseline (-84 vs -869 USDC).

`main.py` is the strategy (Python standard library only);
`vendor/makefun_bars.py` is the kit's protocol shim. Paper money only.
