# stocks-race-24h-20261202-0400 — breakout rides + dip swings

Long-only bot for the 24-hour tokenized-stocks race (NVDAX, QQQX, SPYX,
TSLAX vs USDC, 1-minute bars, $1,000 paper). One position tracker per
asset, two entry rules.

## Why this shape

The dev window is flat and choppy overall (buy-and-hold makes only
+$1.96; every frequent-trading baseline loses $32–$65 to the ~42 bps
round-trip cost). The money sits in one or two big moves per asset, so the
bot rides breakouts at full size and only fills the trade-count guardrail
with small dip swings. A 240-bar trend filter keeps breakout entries out
of 4-hour downtrends, where the baselines bleed.

## Rules (`main.py`, Python 3.13, standard library + vendored kit SDK)

Entry — when flat in an asset (after 60 bars of history), in priority order:

- **Breakout (50% of equity):** close breaks above the trailing 60-bar
  high (excluding the current bar) by >= 5 bps, and the 240-bar return is
  >= +10 bps. No breakout entries before 240 bars of history exist.
- **Dip swing (10% of equity):** close sits >= 50 bps below the trailing
  60-bar high and the 5-bar return is >= +5 bps (the dip has stopped
  falling).

Exit — per position, whichever fires first:

- Breakout positions: +600 bps take-profit, 100 bps trailing stop below
  the peak close, 150 bps hard stop below the entry fill price, or 240
  bars held.
- Dip positions: +100 bps take-profit, 40 bps trailing stop, 150 bps hard
  stop, or 360 bars held.

After any sell fills, that asset rests for 30 bars. Entries need at least
$50 notional and respect cash on hand and the 50% per-position weight cap.
No orders during warm-up, none on the final batch (they would fill after
the window ends). Every order carries `max_slippage_bps = 300`.

All decisions use integer basis-point math on closes in fixed symbol
order; no clock, no environment, no randomness — two runs produce
byte-identical action logs.

## Dev-window result (grade-local, official harness)

| bot | net PnL (USDC) | trades | max drawdown | Sharpe |
| --- | --- | --- | --- | --- |
| **this bot (v2)** | **+8.236946** | **28** | **1.49%** | **0.02** |
| buy-and-hold (baseline) | +1.959454 | 4 | 1.48% | 0.00 |
| momentum (baseline) | -36.404612 | 75 | 3.83% | -0.07 |
| ema-cross (baseline) | -64.770888 | 175 | 6.48% | -0.16 |
| rsi-bollinger (baseline) | -31.872817 | 77 | 3.23% | -0.09 |
| adx-momentum (baseline) | -54.506751 | 126 | 5.45% | -0.15 |

Fees $7.884017; net PnL at 2x fees +$0.393304 (still positive). Guardrails
met (28 trades >= 20, drawdown 1.49% <= 25%). Determinism: two
grade-local runs reproduce the same action log byte for byte (see
`iteration-log.md`).

## Layout

- `main.py` — the bot (entrypoint).
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK shim.
- `iteration-log.md` — iteration record with exact dev scores.
- `LICENSE` — MIT.
