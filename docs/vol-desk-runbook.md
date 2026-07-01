# Vol Desk — Runbook

Repeatable operating procedure. Three jobs run on different cadences; each lists
the Unusual Whales endpoints it calls and the artifact it produces. Times are
US/Eastern.

See also: [System Overview](vol-desk-system-overview.md) ·
[Entry & Exit Criteria](vol-desk-entry-exit.md) ·
[Data Dictionary](vol-desk-data-dictionary.md).

---

## Job 1 — Nightly scan (after close, ~5:00–8:00 PM ET)

Builds tomorrow's watchlist. Runs the full universe on the cheap layer, then
deep-pulls only the survivors.

### 1a. Refresh the universe (breadth — batched)

- **Endpoint:** `get_stock_screener`, `order=volume desc`, `limit=50`, paginate
  `offset=0..9` → **10 calls = top 500 by option volume**.
- **Why batched:** the screener payload already carries flow-delta
  (`cum_dir_delta`), `gex_ratio`, `gex_net_change`, `iv_rank`, 52-week range, and
  earnings date — enough for the first pass without any per-ticker calls.
- **Output:** `data/vol_desk_universe_YYYY-MM-DD.csv` (500 rows).

### 1b. First-pass structural filter (no API calls — pure compute)

Drop ETFs/index; keep single stocks that clear the coarse gates:

- bullish flow-delta lean, upper half of the 52-week range, **not** at a blow-off
  high (spike-crash headroom), IV rank < ~92 (event guard).
- **Output:** `data/vol_desk_watchlist_YYYY-MM-DD.csv` (~40–60 survivors).

### 1c. Deep pull on the finalists (depth — 1 call/ticker, NOT batchable)

For the top **N** survivors (typically 10–30):

- **Levels:** `get_greek_exposure_by_strike` → derive pTrans (gamma flip),
  +GEX/T1 (call wall), nTrans (put wall), R/R. **1 call/ticker.**
- **db_change:** `get_greek_exposure_by_ticker` (`timeframe=1W`) → dealer net
  delta (`call_delta + put_delta`) trend vs. prior session. **1 call/ticker,
  non-substitutable — do NOT use the screener's `cum_dir_delta`** (proven to
  disagree in sign; see Data Dictionary).
- **Output:** `data/vol_desk_staged_levels_YYYY-MM-DD.csv` — the PENDING/WATCH
  board for the open.

> **Call budget:** ~10 (universe) + 2N (finalists). For N=15 → ~40 calls/night.
> Deep-scanning all 500 (~1,000 calls) is never done.

---

## Job 2 — At the open (9:30–9:40 AM ET)

Turns staged PENDING names into live entries. **This is where entries are
decided** — the regime gates need intraday data and can't clear the night before.

### 2a. Regime gate (market-wide — batched)

| Gate | Endpoint | Rule |
|------|----------|------|
| Basket | `get_ticker_performances` (SPY,QQQ in one call) | SPY or QQQ > +0.5% on the session |
| Bull:Bear | `get_stock_screener` / breadth count | > 3.0 : 1 bull-to-bear across the universe |
| VIX delta | `get_greek_exposure_by_ticker` (VIX) | dealer VIX delta negative |

- Track 1 needs **2/3**; B Continuation needs **3/3**. If not met → **stand down**,
  no entries today.
- Optional overlays: `get_greek_exposure_by_ticker` on **HYG** + sector ETFs
  (credit/rotation divergence → smaller sizing).

### 2b. Trigger check (PENDING names only)

- Watch the **first 5-minute candle**; enter on the **5-min close above pTrans**
  (not a wick, not pre-market, not the level being touched).
- **Endpoint:** `get_ticker_candles_by_range` (5-min) or a live quote feed for the
  PENDING shortlist only.
- CONFIRMED close + regime OK → **enter**. No close → stays PENDING.

---

## Job 3 — Intraday / close, open positions only

Runs the exit framework on names you **hold** — never the full universe.

| Stop | When checked | Endpoint |
|------|--------------|----------|
| **Stop 2** (−10% while < pTrans) | intraday, continuous | live quote |
| **Stop 1** (close < nTrans) | at/near the close | `get_ticker_ohlc_latest_or_date` |
| **Stop 3** (day-7 < 50% to T1) | daily | position tracker + spot |
| **Stop 4** (< 10%/day, 3 sessions) | daily | position tracker + spot |
| **T1 hit** (+GEX) | intraday | live quote → exit **or** lock stop to entry, ride to T2 |

nTrans/+GEX can be **re-derived** if structure shifts materially, via a fresh
`get_greek_exposure_by_strike` on the held name (1 call).

---

## Cadence summary

| Job | Cadence | Universe touched | API cost |
|-----|---------|------------------|----------|
| 1 — Nightly scan | daily, after close | all 500 (cheap) + ~N deep | ~10 + 2N calls |
| 2 — Open trigger | daily, 9:30–9:40 | PENDING shortlist | ~3 + shortlist |
| 3 — Position mgmt | continuous / at close | open positions only | ~1/position |

**The 500 is the funnel top, scanned cheaply every night; depth is spent only on
finalists, the open trigger only on PENDING, and exits only on what you hold.**
