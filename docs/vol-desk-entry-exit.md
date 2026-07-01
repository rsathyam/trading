# Vol Desk — Entry & Exit Criteria

Operational rules for taking and managing a Vol Desk position, from signal to
exit. This is the execution checklist that sits on top of the
[System Overview](vol-desk-system-overview.md).

> Everything here is mechanical. The **only** discretion the system allows is at
> T1 (take it, or lock and ride). Everything else is rules.

---

## 0. Before anything — the regime gate (daily, market-wide)

No new entry is approved unless the regime gates clear for the track:

| Gate | Rule |
|------|------|
| **Basket** | SPY or QQQ > **+0.5%** on the session |
| **Bull:Bear** | > **3.0 : 1** bull-to-bear names across the 700-name universe |
| **VIX delta** | dealer positioning on VIX is **negative** (bearish vol = bullish equities) |

- **P2P Track 1 (mechanical)** may enter at **2 / 3** gates on a strong setup.
- **B Continuation bucket** requires the full **3 / 3**.

If the track's gate threshold isn't met, **stand down** — no entries, regardless
of how good an individual name looks. (Watchlist names still get staged.)

---

## 1. Setup qualification — the five filters

A name must clear **all five** before it's eligible to trigger:

| # | Filter | Threshold | Exception |
|---|--------|-----------|-----------|
| 1 | **Grade** | ≥ 9 / 11 | none — ≤ 8 is a hard block |
| 2 | **db_change** (dealer delta-balance change vs. prior session) | ≥ **0.50** | Grade 11 DEEP → 0.30; delta pegged at 1.00 two sessions = sustained → exempt |
| 3 | **COTMP cushion** (spot above Center of Put Mass) | ≥ **2.0%** | Grade 11 DEEP & high db_change → 1.0% |
| 4 | **No spike-crash** (T1 is not a prior spike high) | — | none — hard block |
| 5 | **R/R** (upside to +GEX ÷ downside to pTrans) | ≥ **2.0** | none |

---

## 2. Entry — the trigger candle

**We do not enter on pre-market snapshots, the level itself, or an intraday wick.**

> **The signal is the first 5-minute candle that _closes_ above pTrans at/after
> the open.**

That confirmed 5-minute close is the entry. It eliminates fakeouts and gap-fills.

### Entry states

| State | Definition | Action |
|-------|------------|--------|
| **CONFIRMED** | all filters pass, spot above pTrans, greenlit at open | enter on the trigger-candle close |
| **PENDING** | within **0.5% below** pTrans, watching the first candle | wait for the 5-min close above pTrans |
| **BLOCKED** | any filter failed | no entry |

---

## 3. Position management — the four stops

Once filled, **entry-filter logic no longer applies.** Only the exit framework
governs the open position.

| Stop | Trigger | Action |
|------|---------|--------|
| **Stop 1 — structural** | close **below nTrans** (negative transition level) | exit at the next open, no discretion |
| **Stop 2 — hard cap** | **−10% from entry** while below pTrans | exit immediately, non-negotiable |
| **Stop 3 — time** | by **day 7**, position hasn't made ≥ **50%** progress to T1 | exit and revisit — free the capital |
| **Stop 4 — stalling** | **< 10%/day** progress for **3 consecutive sessions** | exit regardless of day count |

### Open-position states

| State | Condition | Action |
|-------|-----------|--------|
| **CONFIRMED** | above pTrans, not yet at target | hold |
| **WATCH** | dropped below pTrans but still above nTrans | hold existing, add nothing |

---

## 4. Taking profit — T1 and the lock-and-ride

**T1 = the +GEX level.** When price reaches it, two choices only:

1. **Exit** — bank the gain, or
2. **Lock & ride** — move the stop **to entry**, then hold toward **T2** (the next
   structural level — usually +GEX-next or COTMC).

> **You cannot hold for T2 without first locking T1.** This rule exists to stop a
> winner turning into a giveback while chasing an extension.

---

## Quick reference — one position's lifecycle

```
Regime gate (2/3 or 3/3)  ──►  5 filters pass  ──►  PENDING (within 0.5% of pTrans)
        │                                                    │
        └─ fails → STAND DOWN                                ▼
                                          first 5-min candle CLOSES above pTrans
                                                             │
                                                             ▼
                                                        CONFIRMED (in)
                                          ┌──────────────────┼──────────────────┐
                                          ▼                  ▼                  ▼
                                   close < nTrans      −10% & <pTrans     day7 <50% / 3d stall
                                     (Stop 1)            (Stop 2)          (Stop 3 / Stop 4)
                                          └──────────► EXIT ◄─────────────────┘
                                                             │
                                          price reaches T1 (+GEX):
                                             exit   OR   lock stop to entry → ride to T2
```
