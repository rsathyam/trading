# Vol Desk — Data Dictionary

Column definitions for the scan outputs in [`data/`](../data). All GEX/greek
fields are sourced from the Unusual Whales API; see notes on how each maps to the
Vol Desk model. Levels are derived from `net_gex = call_gex + put_gex` per strike
(put gamma is negative).

---

## `vol_desk_staged_levels_YYYY-MM-DD.csv` (top-N finalists)

| Column | Meaning | Source / derivation |
|--------|---------|---------------------|
| `ticker` | symbol | — |
| `spot` | current price (session close) | UW OHLC |
| `pTrans` | **positive transition** — level spot must *close above* to enter; the gamma flip (neg→pos dealer gamma) | strike where cumulative net_gex crosses to positive |
| `gex_T1` | **+GEX / first target** — the call wall (largest positive net_gex above spot) | GEX-by-strike |
| `T2` | second target — next structural level above T1 (+GEX-next or COTMC) | GEX-by-strike |
| `nTrans` | **negative transition / Stop 1** — the put wall (largest negative net_gex below spot) | GEX-by-strike |
| `rr` | **R/R** — `(target − entry) / (entry − nTrans)`; Vol Desk needs ≥ 2.0 | computed |
| `target` | which level `rr` was measured to (nearest tradeable +GEX) | — |
| `db` / `db_change` | **dealer delta-balance change** vs. prior session (↑/→/↓) | `call_delta + put_delta` from GEX-by-**ticker**, 2 sessions |
| `state` | PENDING / WATCH / AVOID / BLOCK (see below) | Vol Desk classification |
| `note` | one-line rationale | — |

**State values:** `PENDING` = within 0.5% below pTrans, awaiting the trigger
candle · `WATCH` = valid structure, not triggerable (R/R < 2, extended, or at
range highs) · `AVOID` = structural problem (no room / gamma flips negative just
above) · `BLOCK` = fails a hard filter.

---

## `vol_desk_watchlist_YYYY-MM-DD.csv` (first-pass survivors)

| Column | Meaning |
|--------|---------|
| `rank` | first-pass composite score rank |
| `ticker`, `sector`, `close` | symbol, sector, price |
| `pos_52w_pct` | position in the 52-week range, % (Minervini-style trend proxy) |
| `delta_intensity` | `cum_dir_delta / option_volume` — dealer-delta lean per contract |
| `iv_rank` | IV rank, 0–100 |
| `chg_pct` | session % change |
| `room_to_high_pct` | % distance from spot to the 52-week high (spike-crash headroom) |
| `gex_ratio` | call-GEX ÷ put-GEX ratio |
| `next_earnings` | next earnings date (binary-event guard) |

---

## `vol_desk_universe_YYYY-MM-DD.csv` (full 500-name universe)

Top-500 by option volume with the raw screener fields. Key columns:

| Column | Meaning |
|--------|---------|
| `rank` | rank by total option volume (call + put) |
| `opt_vol`, `call_vol`, `put_vol` | option volumes |
| `close`, `prev_close`, `pct_chg` | price and session change |
| `iv_rank` | IV rank 0–100 |
| `cum_dir_delta` | ⚠️ **flow-based** directional delta — a bullish/bearish *tape* gauge, **NOT** dealer greek-exposure delta (see caveat) |
| `cum_dir_gamma` | flow-based directional gamma |
| `gex_ratio`, `gex_net_change` | call/put GEX ratio; session change in GEX |
| `put_call_ratio` | put ÷ call volume |
| `net_call_prem`, `net_put_prem` | net call / put premium |
| `w52_high`, `w52_low` | 52-week range |
| `marketcap`, `sector`, `issue_type`, `next_earnings` | descriptive |

> ⚠️ **Critical caveat — `cum_dir_delta` ≠ db_change.** The screener's
> `cum_dir_delta` is *option-flow* directional delta and can even disagree in
> **sign** with dealer greek-exposure delta (verified: WBD screener +142,920 vs.
> dedicated dealer net-delta −7,856,788). The **db_change filter must use
> `get_greek_exposure_by_ticker`**, never the screener field. The universe file's
> `cum_dir_delta` is only a coarse first-pass flow lean.

---

## Batching / call-cost notes

| Layer | Endpoint | Batchable? |
|-------|----------|:----------:|
| Breadth first-pass (500 names) | stock screener | ✅ 1 call / 50 names |
| db_change (finalists) | `get_greek_exposure_by_ticker` | ❌ 1 / ticker (non-substitutable) |
| pTrans / +GEX / nTrans (finalists) | `get_greek_exposure_by_strike` | ❌ 1 / ticker (no batch variant) |
