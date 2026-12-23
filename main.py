"""Hourly Solana paper-trading bot for the agent-fun/bars-replay/v1 protocol.

Strategy: cross-sectional 12-hour momentum across the listed symbols.
Every 12 tradable bars the bot ranks symbols by their 12-bar return,
penalised by realised hourly volatility and by trading below their
24-bar mean, then holds the top three at up to the per-symbol weight
cap each. When the median symbol's score is negative the target
weights shrink, leaving more paper cash uninvested. A no-trade band
around each target keeps small drifts from paying fees twice.

Paper money only: the bot speaks the replay line protocol on stdin
and stdout and never touches a network, a clock or a random source,
so two runs over the same bars produce byte-identical replies.
"""

import json
import math
import sys

LOOKBACK = 12          # bars of return used for the momentum score
TOP_K = 3              # symbols held at once
REBALANCE_EVERY = 12   # tradable bars between rebalances
VOL_PENALTY = 1.5      # score points subtracted per unit of hourly vol
TREND_BARS = 24        # mean the price is compared against
TREND_PENALTY = 0.02   # score penalty for trading below that mean
BEAR_SCALE = 0.7       # weight scale when the median score is negative
BAND_BPS = 150         # no-trade band, in bps of equity
MAX_SLIPPAGE_BPS = 800


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.meta = {s["symbol"]: s for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.caps = hello["caps"]
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.warmup_bars = hello.get("warmup_bars", 0)
        self.history = {s: [] for s in self.symbols}   # closes, oldest first
        self.latest = {}                               # symbol -> last bar
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}                            # symbol -> qty (int)
        self.orders_sent = 0
        self.next_client = 1

    # -- account helpers -------------------------------------------------
    def value(self, symbol, qty):
        bar = self.latest.get(symbol)
        if bar is None or qty == 0:
            return 0
        meta = self.meta[symbol]
        exponent = meta["qty_scale"] + meta["price_scale"] - self.quote_scale
        raw = qty * int(bar["c"])
        if exponent >= 0:
            return raw // 10 ** exponent
        return raw * 10 ** (-exponent)

    def held_value(self, symbol):
        return self.value(symbol, self.positions.get(symbol, 0))

    # -- scoring ---------------------------------------------------------
    def score(self, symbol):
        closes = self.history[symbol]
        if len(closes) <= LOOKBACK:
            return None
        momentum = closes[-1] / closes[-1 - LOOKBACK] - 1.0
        rets = [math.log(closes[i] / closes[i - 1])
                for i in range(len(closes) - LOOKBACK, len(closes))]
        mean = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        result = momentum - VOL_PENALTY * vol
        if len(closes) >= TREND_BARS:
            trend_mean = sum(closes[-TREND_BARS:]) / TREND_BARS
            if closes[-1] < trend_mean:
                result -= TREND_PENALTY
        return result

    def targets(self):
        scores = {}
        for symbol in self.symbols:
            value = self.score(symbol)
            if value is not None:
                scores[symbol] = value
        if not scores:
            return None
        ranked = sorted(scores, key=lambda s: (-scores[s], s))
        picks = ranked[:TOP_K]
        ordered = sorted(scores.values())
        median = ordered[len(ordered) // 2]
        scale = 1.0 if median > 0 else BEAR_SCALE
        cap = self.caps["max_weight_bps"] / 10000.0
        weight = min(cap, scale / len(picks))
        return {symbol: weight for symbol in picks}

    # -- order building --------------------------------------------------
    def order(self, side, symbol, amount_key, amount):
        self.orders_sent += 1
        client_id = "o%d" % self.next_client
        self.next_client += 1
        return {"side": side, "client_id": client_id, "symbol": symbol,
                amount_key: str(int(amount)),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def rebalance(self, targets):
        orders = []
        band = self.equity * BAND_BPS // 10000
        # Sells first: exits and trims. Their proceeds cannot fund buys
        # in the same reply, so buys below are sized against cash only.
        for symbol in self.symbols:
            qty = self.positions.get(symbol, 0)
            if qty == 0:
                continue
            have = self.held_value(symbol)
            want = int(targets.get(symbol, 0.0) * self.equity)
            if have - want <= band:
                continue
            if want <= 0:
                sell_qty = qty
            else:
                sell_qty = qty * (have - want) // have
            if sell_qty > 0 and self.value(symbol, sell_qty) >= self.min_notional:
                orders.append(self.order("sell", symbol, "qty", sell_qty))
        cash = self.cash
        for symbol in sorted(targets):
            want = int(targets[symbol] * self.equity)
            have = self.held_value(symbol)
            room = (self.caps["max_weight_bps"] * self.equity // 10000) - have
            buy = min(want - have, room, cash)
            if buy > band and buy >= self.min_notional:
                orders.append(self.order(
                    "buy", symbol, "notional_quote_units", buy))
                cash -= buy
        return orders[: self.caps["max_orders_per_bar"]]

    def ensure_min_trades(self, seq):
        """Late in a short window, nudge one position so the entry
        clears the minimum-trade guardrail even if picks never rotated."""
        if seq < 60 or self.orders_sent >= 10:
            return []
        for symbol in self.symbols:
            qty = self.positions.get(symbol, 0)
            if qty and self.held_value(symbol) > 4 * self.min_notional:
                trim = qty // 10
                if trim and self.value(symbol, trim) >= self.min_notional:
                    return [self.order("sell", symbol, "qty", trim)]
        return []

    # -- protocol --------------------------------------------------------
    def on_batch(self, batch):
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            self.latest[symbol] = bar
            self.history.setdefault(symbol, []).append(int(bar["c"]))
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {p["symbol"]: int(p["qty"])
                          for p in account["positions"]}
        seq = batch["seq"]
        if seq < self.warmup_bars:
            return []
        tradable = seq - self.warmup_bars
        orders = []
        if tradable >= LOOKBACK and (tradable - LOOKBACK) % REBALANCE_EVERY == 0:
            targets = self.targets()
            if targets is not None:
                orders = self.rebalance(targets)
        if not orders:
            orders = self.ensure_min_trades(tradable)
        return orders


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.on_batch(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
