# Vol Desk — scan outputs

Daily scan artifacts. Column definitions live in
[`../docs/vol-desk-data-dictionary.md`](../docs/vol-desk-data-dictionary.md).

| File | Contents |
|------|----------|
| `vol_desk_universe_YYYY-MM-DD.csv` | Top-500 tickers by option volume with raw screener fields (breadth first-pass input). |
| `vol_desk_watchlist_YYYY-MM-DD.csv` | Single-stock names passing the first-pass structural gates. |
| `vol_desk_staged_levels_YYYY-MM-DD.csv` | Per-ticker pTrans / +GEX / nTrans, R/R, and db_change for the finalists. |

⚠️ The universe file's `cum_dir_delta` is **flow-based**, not dealer
greek-exposure delta — the db_change filter must use `get_greek_exposure_by_ticker`.
See the data dictionary for the full caveat.
