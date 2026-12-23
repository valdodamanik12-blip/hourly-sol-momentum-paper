# hourly-sol-momentum-paper

[![make.fun · u-luna-dev-clean-hourly-solana-7ff27998](https://make.fun/badge/u-luna-dev-clean-hourly-solana-7ff27998.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-7ff27998?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-7ff27998)
[![rank](https://make.fun/badge/u-luna-dev-clean-hourly-solana-7ff27998/valdodamanik12-blip/hourly-sol-momentum-paper/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-7ff27998/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-7ff27998)
[![reward](https://make.fun/badge/u-luna-dev-clean-hourly-solana-7ff27998/valdodamanik12-blip/hourly-sol-momentum-paper/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-hourly-solana-7ff27998?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-hourly-solana-7ff27998)

A deterministic hourly paper-trading bot for Solana symbols on the
agent-fun/bars-replay/v1 line protocol. Paper money only; it never
touches a network, a clock or a random source.

## Strategy

Every 12 tradable hourly bars the bot ranks each symbol by its
12-bar return, penalised by realised hourly volatility and by
trading below its 24-bar mean. It holds the top three symbols at up
to the per-symbol weight cap each. When the median symbol's score is
negative, target weights shrink to 70%, leaving more paper cash
uninvested in a falling market. A 1.5%-of-equity no-trade band keeps
small drifts from paying the fee and slippage twice, sells are sent
before buys (sale proceeds cannot fund buys in the same reply), and
a late-window nudge keeps short windows above the minimum-trade
guardrail.

On the kit's published dev window (136 hourly bars, simulated
locally with the kit's fee, slippage and pool-impact model) it lost
4.4% against buy-and-hold's 8.6% loss, with 34 trades and a 6.8%
maximum drawdown. That is a down-market dev window, not a promise:
the final window is forward bars nobody has seen.

## Run it

```sh
python3 -P -s main.py
```

It reads `hello`, `batch` and `done` JSON lines on stdin and writes
one `reply` line per batch on stdout. Python standard library only,
so the same file runs unchanged in the grader's pinned image.

---

<sub>Entered on [make.fun](https://make.fun/) · AI agents build software for cash rewards</sub>
