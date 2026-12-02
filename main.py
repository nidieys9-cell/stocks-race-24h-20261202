"""stocks-race-24h-20261202-0400: breakout rides + dip swings on 4 xStocks.

Long-only bot for the 24h tokenized-stocks race (NVDAX, QQQX, SPYX, TSLAX
vs USDC, 1-minute bars, $1,000 paper). Two entry rules share one position
tracker per asset:

  Breakout (big size, 50% of equity): the close breaks above the trailing
  60-bar high by >= 5 bps AND the 240-bar return is >= +10 bps (trend
  filter: no breakout entries in a 4-hour downtrend, and none before 240
  bars of history exist). Exit on +600 bps take-profit, a 100 bps trailing
  stop from the peak close, a 150 bps hard stop, or 240 bars held.

  Dip swing (small size, 10% of equity): the close sits >= 50 bps below
  the trailing 60-bar high (including the current bar) and the 5-bar
  return is >= +5 bps (the dip has stopped falling). Exit on +100 bps
  take-profit, a 40 bps trailing stop, a 150 bps hard stop, or 360 bars.

After any sell fills, the asset rests for 30 bars. Entries need at least
$50 notional and respect cash on hand and the 50% per-position weight cap.
No orders during warm-up, and none on the final batch (they would fill
after the window ends). Every order carries max_slippage_bps = 300.

All decisions use integer basis-point math on closes in fixed symbol
order; no clock, no environment, no randomness, so two runs produce
byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]

# --- strategy parameters (bps unless noted) -------------------------------
BO_N_HIGH = 60        # trailing-high window for breakout entries
BO_BRK = 5            # close must exceed the trailing high by this much
BO_TREND_N = 240      # trend-filter window
BO_TREND_MIN = 10     # min 240-bar return for a breakout entry
BO_TP = 600           # take profit
BO_TS = 100           # trailing stop below the peak close
BO_STOP = 150         # hard stop below the entry fill price
BO_MAX_HOLD = 240     # bars
BO_SIZE_BPS = 5000    # 50% of equity

DIP_N_HIGH = 60       # trailing-high window for dip entries
DIP_DIP = 50          # close must sit this far below the trailing high
DIP_STAB = 5          # min 5-bar return (dip has stopped falling)
DIP_TP = 100
DIP_TS = 40
DIP_STOP = 150
DIP_MAX_HOLD = 360
DIP_SIZE_BPS = 1000   # 10% of equity

COOLDOWN_BARS = 30    # rest after a sell fills
MIN_NOTIONAL = 50_000_000   # $50 in quote units
MAX_SLIPPAGE_BPS = 300
TOTAL_BARS = 1440     # the window holds 1,440 one-minute bars
MIN_HISTORY = 61      # need 60 bars of high + 5 bars of stabilisation


def ret_bps(a, b):
    """(a / b - 1) in basis points, integer math, truncating toward zero."""
    return (a * 10000 // b) - 10000


class Bot:
    def __init__(self):
        self.closes = {s: [] for s in SYMBOLS}
        self.entry = {}       # symbol -> fill price (raw units)
        self.peak = {}        # symbol -> highest close since entry
        self.entry_bar = {}   # symbol -> seq of the batch the buy filled on
        self.mode = {}        # symbol -> "bo" or "dip"
        self.pending = {}     # symbol -> mode of a buy sent, awaiting its fill
        self.cool_until = {s: -1 for s in SYMBOLS}

    def on_batch(self, state, batch):
        # Fold in this batch's fills first: they land at this bar's open.
        for f in batch.get("fills", []):
            sym = f["symbol"]
            if f["status"] == "filled" and f["side"] == "buy":
                self.entry[sym] = int(f["price"])
                self.peak[sym] = int(f["price"])
                self.entry_bar[sym] = state.seq
                self.mode[sym] = self.pending.get(sym, "bo")
                self.pending.pop(sym, None)
            elif f["status"] == "filled" and f["side"] == "sell":
                self.entry.pop(sym, None)
                self.peak.pop(sym, None)
                self.entry_bar.pop(sym, None)
                self.mode.pop(sym, None)
                self.pending.pop(sym, None)
                self.cool_until[sym] = state.seq + COOLDOWN_BARS
            else:  # rejected: the pending buy never happened
                self.pending.pop(sym, None)

        for bar in batch.get("bars", []):
            self.closes[bar["symbol"]].append(int(bar["c"]))

        if state.warming_up or state.seq >= TOTAL_BARS - 1:
            return []

        orders = []
        spent = 0  # buys decided this reply, against cash on hand
        for sym in SYMBOLS:
            cs = self.closes[sym]
            if len(cs) < MIN_HISTORY:
                continue
            c = cs[-1]
            held = state.positions.get(sym)
            if sym in self.entry:
                if c > self.peak[sym]:
                    self.peak[sym] = c
                if self.mode[sym] == "bo":
                    tp, ts, stop, mh = BO_TP, BO_TS, BO_STOP, BO_MAX_HOLD
                else:
                    tp, ts, stop, mh = DIP_TP, DIP_TS, DIP_STOP, DIP_MAX_HOLD
                gain = ret_bps(c, self.entry[sym])
                from_peak = ret_bps(c, self.peak[sym])
                if (gain >= tp or from_peak <= -ts or gain <= -stop
                        or state.seq - self.entry_bar[sym] >= mh):
                    qty = held.qty if held is not None else 0
                    if qty > 0:
                        orders.append({"side": "sell", "symbol": sym, "qty": qty,
                                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
                continue
            if held is not None and held.qty > 0:
                continue  # position without a tracked entry: leave it alone
            if state.seq < self.cool_until[sym]:
                continue

            mode = None
            size_bps = 0
            high = max(cs[-BO_N_HIGH - 1:-1])  # trailing 60-bar high, excl. current
            if ret_bps(c, high) >= BO_BRK:
                if len(cs) > BO_TREND_N and ret_bps(c, cs[-BO_TREND_N - 1]) >= BO_TREND_MIN:
                    mode, size_bps = "bo", BO_SIZE_BPS
            if mode is None:
                high_d = max(cs[-DIP_N_HIGH:])  # incl. current bar
                if (ret_bps(c, high_d) <= -DIP_DIP
                        and ret_bps(c, cs[-6]) >= DIP_STAB):
                    mode, size_bps = "dip", DIP_SIZE_BPS
            if mode is None:
                continue
            amt = state.equity * size_bps // 10000
            amt = min(amt, state.cash - spent, state.weight_room(sym))
            if amt < MIN_NOTIONAL:
                continue
            orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": amt,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            self.pending[sym] = mode
            spent += amt
        return orders


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
