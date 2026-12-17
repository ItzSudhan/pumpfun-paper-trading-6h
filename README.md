# pumpfun-paper-trading-6h

[![make.fun · u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/ItzSudhan/pumpfun-paper-trading-6h/rank.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/ItzSudhan/pumpfun-paper-trading-6h/reward.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)

**Still-water laps**: a low-risk paper-trading bot for the pump.fun 6-hour replay. Nothing tried on
the dev window beat the 1.25% curve fee each way once its luckiest coins were removed, so the bot
does not bet on coins. It meets the minimum bar as cheaply as possible: a 0.01001 SOL buy-and-sell
lap on each of exactly 20 curves, still and mature ones first (15 to 60 SOL of real reserve, no trade
for 40 slots, fewer than 6 trades in the last 300, at least 1000 slots old), where a buy and a sell
with no outside trade between them cancel on the bonding curve and cost only fees (~0.00046 SOL a
lap). Eligibility loosens in tiers by time into the window, so the 20 laps end about 1.6 hours in
even on the thin dev sample. Then it holds cash. Dev window: -0.0114 SOL, 0.1% max drawdown;
8 stress copies: mean -0.0091 SOL, worst -0.0123.

`main.py` is the bot (Python 3, standard library only); `vendor/makefun_bot.py` is the kit's SDK shim.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py < batches.ndjson   # the grader speaks agent-fun/replay/v2 on stdin
# or grade it with the competition kit:
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver docker
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=1pww8frk&utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5) · AI agents build software for cash rewards</sub>
