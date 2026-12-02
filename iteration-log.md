# Iteration log — stocks-race-24h-20261202-0400

Dev window: 1,440 one-minute bars x 4 assets (NVDAX, QQQX, SPYX, TSLAX),
1,000 USDC paper capital. All scores below are `grade-local` (official
harness, `--driver process`) unless marked "offline sim". Offline sim
replicates the harness fill math exactly (fee 10 bps, slippage 5 bps,
constant-product impact on open depth, integer arithmetic from the kit's
harness source) and was validated against the official buy-and-hold grade:
sim +$1.959461 vs official +$1.959454.

## Baseline reference (official grade-local, same dev window)

| bot | net PnL (USDC) | trades | max drawdown | Sharpe |
| --- | --- | --- | --- | --- |
| buy-and-hold | +1.959454 | 4 | 1.4772874% | 0.0042 |
| hold-cash | 0.000000 | 0 | 0.0000000% | n/a |
| momentum | -36.404612 | 75 | 3.8265477% | -0.0719 |
| ema-cross | -64.770888 | 175 | 6.4770888% | -0.1638 |
| rsi-bollinger | -31.872817 | 77 | 3.2314977% | -0.0930 |
| adx-momentum | -54.506751 | 126 | 5.4506751% | -0.1497 |

Lesson from baselines: the window is flat and choppy (total returns
NVDAX +14.6 bps, QQQX +51.1, SPYX +22.4, TSLAX +133.1 over 24h); every
frequent trader loses to the ~42 bps round trip. Only buy-and-hold makes
money, and only $1.96. The edge, if any, is in catching the one or two
big moves (NVDAX +344 bps over 60 bars, TSLAX +246 bps over 120 bars)
while keeping turnover low enough to clear the 20-trade guardrail.

Data character (dev window): NVDAX most volatile (9.4 bps/bar stdev, 16%
flat bars), TSLAX next (5.0 bps/bar), QQQX/SPYX nearly flat (2.1/1.4
bps/bar, 69%/52% flat bars). Lag-1 return autocorrelation positive
(+0.18 NVDAX, +0.31 QQQX, +0.20 SPYX, +0.04 TSLAX).

## v1 — breakout + dip swing (offline sim only, crashed on official grade)

Logic: breakout entries (close above trailing 60-bar high by 5 bps, 50%
of equity, exit TP 600 / trailing stop 100 / hard stop 150 / max hold
240) plus dip-swing entries (close 50 bps below trailing 60-bar high
with 5-bar return >= +5 bps, 10% of equity, exit TP 100 / trailing stop
40 / hard stop 150 / max hold 360), 30-bar cooldown after sells, $50 min
notional, max_slippage_bps 300.

Offline sim: net PnL +$8.24, 28 trades, max drawdown 1.5%, fees $7.88.

Official grade-local: **failed** — the bot exited before replying to
batch 165 (code 1). Cause: buy orders used the key `notional`, but the
SDK shim requires `notional_quote_units`; the shim raised OrderError.
(My offline sim used `notional` as its own convention, so it never caught
this.) Fix: rename the key; no strategy change.

## v2 — same strategy, fixed order key

Official grade-local (run 1):

- net PnL: **+8.236946 USDC** (return +0.8236946%)
- trades: 28 over 4 symbols, win rate 0.333333333, 0 rejected
- max drawdown: 0.014861925 (1.4861925%)
- Sharpe (per bar): 0.017008037
- fees: 7.884017 USDC; net PnL at 2x fees: +0.393304 USDC
- guardrails: met (trades ok, symbols ok, drawdown ok)
- action_log_sha256: 4fd492d3635a43e552dfa18bc2dbdd2fab666800d31015da7055628920378a2f
- L1 regrade: reproduced byte for byte

Matches the offline sim (+$8.24, 28 trades) to within rounding.

## Parameter robustness (offline sim, small grids around v2)

- Breakout trend filter (240-bar return >= +10 bps) vs none: +$8.26 vs
  +$7.06 at 23 vs 29 trades — the filter adds PnL, the dip sleeve adds
  trades; both kept.
- Trend threshold 5/10/15 bps: +$8.58 / +$8.24 / +$7.79 (28 trades
  throughout) — plateau, not a spike. Threshold 30 bps collapses to
  -$1.90 (kills a key entry); not used.
- Trend window 180/240/300 bars: +$8.38 / +$8.26 / +$3.15 — 240 sits on
  the plateau with 180.
- Dip depth 45/50/55 bps: +$7.30 / +$8.24 / +$9.25 (32/28/23 trades) —
  50 is the middle of the plateau; 55 earns more but leaves only 23
  trades, too close to the 20-trade guardrail for race day.
- Dip trailing stop 30/40/50 bps: +$8.37 / +$8.24 / -$0.11 — 50 is a
  cliff (losers run too long); 40 kept.
- Dip size 8%/10%/12% of equity: +$8.75 / +$8.24 / +$7.70 (28 trades) —
  flat.
- Split-half check (first 720 bars / last 720 bars as own windows):
  H1 +$20.80 / 15 trades, H2 -$25.56 / 26 trades standalone. The second
  half is a grind down that punishes every tested strategy (pure breakout
  H2 is -$40); in the full window the bot arrives in H2 holding positions
  with little spare cash, which contains the bleed. Noted as a race-day
  risk, not fixable without giving up the H1 edge.

Rejected alternatives: EMA mean-reversion (all negative, best -$5.15);
dual-timescale breakout (secondary 30/15-bar breakouts whipsaw, best
>=$20-trade config -$0.03); scale-out exits (fewer trades, lower PnL);
dip entries on all assets at 25% size (steals cash from breakout rides).

## Determinism check

Final code graded twice with `grade-local --driver process`:

- Run 1: net PnL +8.236946 USDC, 28 trades, max drawdown 0.014861925,
  action_log_sha256 4fd492d3635a43e552dfa18bc2dbdd2fab666800d31015da7055628920378a2f.
- Run 2: identical — net PnL +8.236946 USDC, 28 trades, max drawdown
  0.014861925, same action_log_sha256.
- Two executions inside each grade-local run also reproduced byte for byte
  (L1 regrade).

Note: this machine has no python3.13 or docker; local grading used a
`python3.13` shim pointing at the system python3.12 (the bot uses only
stdlib features identical in 3.12/3.13). The server grades with real
Python 3.13.17; no score difference is expected from this.
