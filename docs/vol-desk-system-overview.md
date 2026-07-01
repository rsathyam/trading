# Vol Desk — System Overview

Vol Desk is a mechanical swing trading system for single-stock options built
entirely on **GEX (Gamma Exposure)** and dealer positioning data.

The core thesis: when dealer delta positioning flips bullish on a name with
strong options structure, price tends to accelerate toward the next major gamma
level — the **+GEX**. We enter just above the positive transition level
(**pTrans**) and ride to +GEX as the primary target.

The system is rules-first by design. The only discretion it allows is at the
first profit target (take it, or lock and ride). Everything else — entry
qualification, position state, and exits — is mechanical.

---

## Data Layer

Every evening we run two scans.

### Gamma screen (master file)

The master file. Contains 700+ names, each with:

- Dealer delta balance and prior-session delta
- Grade across 11 structural rules
- OI depth
- Minervini momentum score
- Key GEX levels: **pTrans**, **nTrans**, **zeroGEX**, **+GEX**, **COTMP**
  (Center of Put Mass), **COTMC** (Center of Call Mass)

Every position lives and dies in this file.

### P2P scan (pTrans → +GEX)

A filtered list of names where spot has already crossed above pTrans, showing
the R/R and cushion to the +GEX target. This surfaces the immediate entry
candidates each evening.

---

## Grading a Setup

Every name must clear **five filters** before it touches the portfolio.

| # | Filter | Threshold | Exceptions |
|---|--------|-----------|------------|
| 1 | **Grade** | ≥ 9 / 11 | None. Grade ≤ 8 is a hard block. |
| 2 | **db_change** (delta balance change vs. prior session) | ≥ 0.50 | Grade 11 DEEP → 0.30. Delta pegged at 1.00 for two consecutive sessions is *sustained* → exempt from the db filter. |
| 3 | **COTMP cushion** (spot above Center of Put Mass) | ≥ 2.0% | Grade 11 DEEP and high db_change → 1.0%. |
| 4 | **No spike-crash pattern** | — | None. If +GEX is a prior spike high where institutional selling already occurred, blocked regardless of every other filter. |
| 5 | **R/R** (upside to +GEX ÷ downside to pTrans) | ≥ 2.0 | None. |

Notes on the filters:

- **Grade** is the structural quality bar — 11 boolean rules across call/put GEX
  ratios, OI depth, and gamma positioning.
- **db_change** catches names where dealer positioning is *actively recovering*
  toward bullish, not merely already bullish. Names pegged at 1.00 for two
  sessions aren't recovering — they're already fully positioned — so they are
  treated as sustained and exempted.
- **COTMP cushion** is the structural floor. Less than 2% means spot is too
  close to where the put concentration sits.
- **Spike-crash** is a hard no: 0/3 on validated data.

---

## Entry

We do **not** enter on pre-market snapshots.

The trigger is the **first 5-minute candle close above pTrans at the open**.
That confirmed close is the signal — not the level, not the pre-market price,
the 5-minute close. This eliminates fakeouts and gap fills.

Entry states:

- **CONFIRMED** — all filters pass, spot above pTrans, greenlit at open.
- **PENDING** — within 0.5% below pTrans, watching the first candle.
- **BLOCKED** — any filter failed, no entry.

---

## Position Management

Once in, **entry filter logic no longer applies.** The exit framework is the
only thing that governs an open position.

| Stop | Trigger | Action |
|------|---------|--------|
| **Stop 1** | Close below **nTrans** (negative transition level — the structural stop) | Exit at the next open, no discretion. |
| **Stop 2** | Hard cap of **−10% from entry** while below pTrans | Out immediately. Non-negotiable. |
| **Stop 3** (time) | By **day 7**, position must have made ≥ **50% progress** toward T1 | If not, exit and revisit. A position sitting still for a week isn't going to the target — free the capital. |
| **Stop 4** (stalling) | **< 10%/day progress for three consecutive sessions** | Exit regardless of day count. |

Position states while open:

- Above pTrans but not yet at target → **CONFIRMED** — hold it.
- Below pTrans but still above nTrans → **WATCH** — hold existing, add nothing.

---

## Taking Profit

**T1 = the +GEX level.** When it hits, two choices:

1. **Exit** and bank the gain, or
2. **Lock the stop to entry** and ride toward **T2** (the next structural level —
   usually +GEX next or COTMC).

You **cannot hold T2 without first locking T1.** That rule exists to prevent
giving back a winner while chasing an extension.

---

## Regime Overlay

Three gates run daily before approving new entries:

| Gate | Condition |
|------|-----------|
| **Basket** | SPY or QQQ up > 0.5% on the session (market showing follow-through). |
| **Bull:Bear** | > 3.0:1 bull to bear names across the full 700-name universe. |
| **VIX delta** | Dealer positioning on VIX must be negative (bearish on vol = bullish for equities). |

Gate requirements by track:

- **P2P Track 1 (mechanical)** — may run at **2/3 gates** on strong individual
  setups.
- **B Continuation bucket** — requires the full **3/3** before any entries.

Additional daily overlays:

- **HYG** and **sector ETF** positioning as a credit and rotation check.
- HYG turning bear while equities stay bullish is a known divergence signal —
  warrants **smaller sizing** on new entries.

---

## B Continuation Bucket

A second track for names already in confirmed uptrends that are pulling back into
or breaking above a GEX level.

Different thesis — these are names with:

- Strong Minervini scores (**≥ 100**)
- Clean staircase structure
- Dealer positioning supporting continuation

Same stop framework as P2P, but the entry is at **trend continuation** rather
than the initial pTrans break. Requires the full **3/3** regime gate.

---

## What Makes It Work

Three things:

1. The **grade filter** removes structurally weak setups before they start.
2. The **db_change filter** catches names where dealer positioning is actively
   shifting — not just currently bullish.
3. The **mechanical stop framework** removes discretion from the most emotional
   decision in trading: when to exit a loser.

The only discretion the system allows is at **T1** (take it, or lock and ride).
Everything else is rules.

### Validated edge (first two weeks)

- **db_change ≥ 0.50 on entry → 100% win rate** on closed trades.
- **Spike-crash pattern → 0% win rate.**

That's the core of the system in two data points.

---

## Glossary

| Term | Meaning |
|------|---------|
| **GEX** | Gamma Exposure — dealer gamma positioning. |
| **pTrans** | Positive transition level. Primary entry reference. |
| **nTrans** | Negative transition level. Structural stop (Stop 1). |
| **zeroGEX** | Zero gamma exposure level. |
| **+GEX** | Positive gamma level. Primary target (T1). |
| **COTMP** | Center of Put Mass — structural floor for the cushion filter. |
| **COTMC** | Center of Call Mass — a candidate T2 level. |
| **db_change** | Delta balance change vs. the prior session. |
| **R/R** | Reward-to-risk: upside to +GEX ÷ downside to pTrans. |
| **T1 / T2** | First / second profit target. |
