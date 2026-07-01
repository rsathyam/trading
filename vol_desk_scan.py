#!/usr/bin/env python3
"""
Vol Desk scanner — mechanical GEX/dealer-positioning swing scan against the
Unusual Whales API. Replicates the pipeline documented in docs/vol-desk-*.md:

  regime gate  ->  top-500 universe (by option volume)  ->  first-pass filter
  ->  per-finalist GEX levels (pTrans / +GEX / nTrans, R/R) + db_change

Outputs three CSVs into data/:
  vol_desk_universe_<date>.csv        (500 names, raw screener fields)
  vol_desk_watchlist_<date>.csv       (first-pass survivors)
  vol_desk_staged_levels_<date>.csv   (top-N finalists with levels + db_change)

Usage:
  export UW_TOKEN=your_unusual_whales_api_token
  python3 vol_desk_scan.py                 # scan last trading day, top 10 finalists
  python3 vol_desk_scan.py --top 20        # deep-pull top 20 survivors
  python3 vol_desk_scan.py --date 2026-07-01
  python3 vol_desk_scan.py --verbose

Requires: Python 3.9+, `requests`. Token: https://unusualwhales.com/api
Note: this is a mechanical screen for your own decision-making, not advice.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
import datetime as dt
from typing import Any, Dict, List, Optional, Tuple

import requests

BASE = "https://api.unusualwhales.com"
DATA_DIR = "data"

# ---- Vol Desk thresholds (see docs/vol-desk-entry-exit.md) ----
RR_MIN = 2.0
DB_MIN = 0.50              # informational; db_change here is raw dealer-delta trend
COTMP_CUSHION_MIN = 2.0    # % (approximated via nearest put-wall distance)
MOMENTUM_MIN = 0.55        # lower bound of 52w range position (first pass)
MOMENTUM_MAX = 0.99        # spike-crash guard (avoid blow-off top)
IV_RANK_MAX = 92.0         # event-risk guard


# --------------------------------------------------------------------------
# API helpers
# --------------------------------------------------------------------------
class UW:
    def __init__(self, token: str, verbose: bool = False):
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {token}",
                               "Accept": "application/json"})
        self.verbose = verbose

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{BASE}{path}"
        for attempt in range(4):
            r = self.s.get(url, params=params, timeout=30)
            if r.status_code == 429:                     # rate limit -> back off
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            body = r.json()
            # UW wraps payloads as {"data": [...]} (sometimes {"result": [...]})
            if isinstance(body, dict):
                return body.get("data", body.get("result", body))
            return body
        r.raise_for_status()

    # --- endpoints ---
    def screener(self, limit: int = 500) -> List[Dict[str, Any]]:
        return self.get("/api/screener/stocks",
                        {"order": "volume", "order_direction": "desc",
                         "limit": limit}) or []

    def gex_by_strike(self, ticker: str, date: Optional[str] = None) -> List[Dict[str, Any]]:
        p = {"date": date} if date else None
        return self.get(f"/api/stock/{ticker}/greek-exposure/strike", p) or []

    def gex_by_ticker(self, ticker: str, timeframe: str = "1W") -> List[Dict[str, Any]]:
        return self.get(f"/api/stock/{ticker}/greek-exposure",
                        {"timeframe": timeframe}) or []

    def market_tide(self, date: Optional[str] = None) -> List[Dict[str, Any]]:
        p = {"interval_5m": "true"}
        if date:
            p["date"] = date
        return self.get("/api/market/market-tide", p) or []


def num(x: Any) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def field(row: Dict[str, Any], *names: str) -> Optional[float]:
    """Read the first present field among candidate names (API naming varies)."""
    for n in names:
        if n in row and row[n] not in (None, ""):
            v = num(row[n])
            if v is not None:
                return v
    return None


# --------------------------------------------------------------------------
# Level derivation from GEX-by-strike
# --------------------------------------------------------------------------
def net_gex_by_strike(rows: List[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """Return sorted [(strike, net_gex)] where net_gex = call_gex + put_gex."""
    out = []
    for r in rows:
        k = field(r, "strike", "strike_price")
        cg = field(r, "call_gex", "call_gamma_oi", "call_gamma")
        pg = field(r, "put_gex", "put_gamma_oi", "put_gamma")
        if k is None or cg is None or pg is None:
            continue
        out.append((k, cg + pg))          # put gamma already negative
    out.sort(key=lambda t: t[0])
    return out


def derive_levels(rows: List[Dict[str, Any]], spot: float) -> Dict[str, Optional[float]]:
    """pTrans (gamma flip), +GEX/T1 (call wall above), nTrans (put wall below)."""
    ng = net_gex_by_strike(rows)
    if not ng:
        return {"pTrans": None, "gex_T1": None, "T2": None, "nTrans": None}

    above = [(k, v) for k, v in ng if k > spot]
    below = [(k, v) for k, v in ng if k < spot]

    # +GEX target(s): strongest positive net-gex strikes above spot
    pos_above = sorted([(k, v) for k, v in above if v > 0], key=lambda t: -t[1])
    gex_t1 = pos_above[0][0] if pos_above else None
    t2 = None
    if len(pos_above) > 1:
        # next distinct wall above T1
        higher = sorted([k for k, v in pos_above if gex_t1 and k > gex_t1])
        t2 = higher[0] if higher else pos_above[1][0]

    # nTrans: strongest negative net-gex strike below spot (put wall)
    neg_below = sorted([(k, v) for k, v in below if v < 0], key=lambda t: t[1])
    ntrans = neg_below[0][0] if neg_below else (below[0][0] if below else None)

    # pTrans: gamma flip -- cumulative net-gex (low->high) crossing to positive
    cum, prev, flip = 0.0, None, None
    for k, v in ng:
        cum += v
        if prev is not None and prev < 0 <= cum and flip is None:
            flip = k
        prev = cum
    # if spot already sits in positive-gamma territory, pTrans ~= nearest support shelf
    ptrans = flip if flip is not None else ntrans

    return {"pTrans": ptrans, "gex_T1": gex_t1, "T2": t2, "nTrans": ntrans}


def dealer_delta_trend(series: List[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float]]:
    """Net dealer delta (call_delta+put_delta) for the last two sessions."""
    pts = []
    for r in series:
        cd = field(r, "call_delta", "call_delta_oi")
        pd = field(r, "put_delta", "put_delta_oi")
        if cd is None or pd is None:
            continue
        pts.append((r.get("date", ""), cd + pd))
    pts.sort(key=lambda t: t[0])
    if not pts:
        return None, None
    today = pts[-1][1]
    prev = pts[-2][1] if len(pts) > 1 else None
    return prev, today


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------
def run(uw: UW, date: Optional[str], top_n: int, verbose: bool) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tag = date or dt.date.today().isoformat()

    # ---- 1. Universe (top 500 by option volume) ----
    if verbose:
        print("Fetching universe (top 500 by option volume)...")
    uni = uw.screener(limit=500)
    if not uni:
        print("No screener data returned — check UW_TOKEN / plan access.", file=sys.stderr)
        sys.exit(1)

    def uget(r, *names):
        return field(r, *names)

    recs = []
    for r in uni:
        cv = uget(r, "call_volume") or 0
        pv = uget(r, "put_volume") or 0
        recs.append({
            "ticker": r.get("ticker"),
            "opt_vol": cv + pv, "call_vol": cv, "put_vol": pv,
            "close": uget(r, "close"), "prev_close": uget(r, "prev_close"),
            "iv_rank": uget(r, "iv_rank"),
            "cum_dir_delta": uget(r, "cum_dir_delta"),
            "gex_ratio": uget(r, "gex_ratio"),
            "put_call_ratio": uget(r, "put_call_ratio"),
            "w52_high": uget(r, "week_52_high", "high_52"),
            "w52_low": uget(r, "week_52_low", "low_52"),
            "sector": r.get("sector"),
            "issue_type": r.get("issue_type"),
            "next_earnings": r.get("next_earnings_date"),
        })
    recs.sort(key=lambda x: -(x["opt_vol"] or 0))
    write_csv(f"{DATA_DIR}/vol_desk_universe_{tag}.csv", recs,
              ["ticker", "opt_vol", "call_vol", "put_vol", "close", "prev_close",
               "iv_rank", "cum_dir_delta", "gex_ratio", "put_call_ratio",
               "w52_high", "w52_low", "sector", "issue_type", "next_earnings"])
    print(f"Universe: {len(recs)} names -> {DATA_DIR}/vol_desk_universe_{tag}.csv")

    # ---- 2. Regime gate ----
    regime = compute_regime(uw, recs, date, verbose)
    print("\n=== REGIME GATE ===")
    for k, v in regime["detail"].items():
        print(f"  {k}: {v}")
    print(f"  -> {regime['passed']}/3 gates | {regime['verdict']}")

    # ---- 3. First-pass filter ----
    watch = first_pass(recs)
    write_csv(f"{DATA_DIR}/vol_desk_watchlist_{tag}.csv", watch,
              ["rank", "ticker", "sector", "close", "pos_52w_pct",
               "delta_intensity", "iv_rank", "room_to_high_pct", "next_earnings"])
    print(f"\nFirst-pass survivors: {len(watch)} -> {DATA_DIR}/vol_desk_watchlist_{tag}.csv")

    # ---- 4. Deep pull on finalists ----
    finalists = watch[:top_n]
    print(f"\nDeep-pulling GEX levels + db_change on top {len(finalists)}...")
    staged = []
    for i, w in enumerate(finalists, 1):
        t = w["ticker"]
        spot = w["close"]
        if spot is None:
            continue
        try:
            strikes = uw.gex_by_strike(t, date)
            series = uw.gex_by_ticker(t, "1W")
        except requests.HTTPError as e:
            if verbose:
                print(f"  [{t}] API error: {e}")
            continue
        lv = derive_levels(strikes, spot)
        prev_nd, today_nd = dealer_delta_trend(series)
        rr = compute_rr(spot, lv)
        db_dir = ("improving" if (prev_nd is not None and today_nd is not None and today_nd > prev_nd)
                  else "weakening" if (prev_nd is not None and today_nd is not None and today_nd < prev_nd)
                  else "flat")
        state = classify(spot, lv, rr, today_nd, db_dir, w["pos_52w_pct"])
        staged.append({
            "rank": i, "ticker": t, "spot": round(spot, 2),
            "pTrans": rnd(lv["pTrans"]), "gex_T1": rnd(lv["gex_T1"]),
            "T2": rnd(lv["T2"]), "nTrans": rnd(lv["nTrans"]),
            "rr": round(rr, 2) if rr is not None else "",
            "net_delta_prev": rnd(prev_nd), "net_delta_today": rnd(today_nd),
            "db_change": db_dir, "state": state,
        })
        if verbose:
            print(f"  [{t}] spot {spot} pTrans {lv['pTrans']} +GEX {lv['gex_T1']} "
                  f"nTrans {lv['nTrans']} R/R {rr} db {db_dir} -> {state}")
    write_csv(f"{DATA_DIR}/vol_desk_staged_levels_{tag}.csv", staged,
              ["rank", "ticker", "spot", "pTrans", "gex_T1", "T2", "nTrans",
               "rr", "net_delta_prev", "net_delta_today", "db_change", "state"])
    print(f"Staged levels: {len(staged)} -> {DATA_DIR}/vol_desk_staged_levels_{tag}.csv")

    # ---- 5. Summary ----
    print("\n=== TOP FINALISTS ===")
    print(f"{'#':>2} {'TKR':<6}{'spot':>8}{'pTrans':>8}{'+GEX':>8}{'nTrans':>8}{'R/R':>6}  {'db':<10} state")
    for s in staged:
        print(f"{s['rank']:>2} {s['ticker']:<6}{s['spot']:>8}{str(s['pTrans']):>8}"
              f"{str(s['gex_T1']):>8}{str(s['nTrans']):>8}{str(s['rr']):>6}  "
              f"{s['db_change']:<10} {s['state']}")
    if regime["verdict"].startswith("STAND DOWN"):
        print("\nRegime is red -> all names are WATCH, no new entries approved today.")


def compute_regime(uw: UW, recs, date, verbose) -> Dict[str, Any]:
    by_t = {r["ticker"]: r for r in recs}
    detail = {}
    passed = 0

    # Basket: SPY or QQQ > +0.5%
    def pct(t):
        r = by_t.get(t)
        if r and r["close"] and r["prev_close"]:
            return (r["close"] / r["prev_close"] - 1) * 100
        return None
    spy, qqq = pct("SPY"), pct("QQQ")
    basket_ok = (spy is not None and spy > 0.5) or (qqq is not None and qqq > 0.5)
    detail["Basket (SPY/QQQ >+0.5%)"] = f"SPY {fmt(spy)}%  QQQ {fmt(qqq)}%  -> {'PASS' if basket_ok else 'FAIL'}"
    passed += basket_ok

    # Bull:Bear across universe (proxy: names up vs down on the session)
    ups = sum(1 for r in recs if r["close"] and r["prev_close"] and r["close"] > r["prev_close"])
    downs = sum(1 for r in recs if r["close"] and r["prev_close"] and r["close"] < r["prev_close"])
    ratio = (ups / downs) if downs else float("inf")
    bb_ok = ratio > 3.0
    detail["Bull:Bear (>3.0:1)"] = f"{ups}:{downs} = {ratio:.2f}:1 -> {'PASS' if bb_ok else 'FAIL'}"
    passed += bb_ok

    # VIX delta: dealer net delta on VIX must be negative
    vix_ok = False
    try:
        prev_nd, today_nd = dealer_delta_trend(uw.gex_by_ticker("VIX", "1W"))
        vix_ok = today_nd is not None and today_nd < 0
        detail["VIX delta (negative)"] = f"net dealer delta {fmt(today_nd)} -> {'PASS' if vix_ok else 'FAIL'}"
    except requests.HTTPError:
        detail["VIX delta (negative)"] = "unavailable"
    passed += vix_ok

    verdict = ("STAND DOWN (need 2/3 for Track 1, 3/3 for B-Continuation)"
               if passed < 2 else f"Track 1 OK ({passed}/3)" if passed < 3 else "All tracks OK (3/3)")
    return {"passed": passed, "verdict": verdict, "detail": detail}


def first_pass(recs) -> List[Dict[str, Any]]:
    out = []
    for r in recs:
        if (r["issue_type"] or "") not in ("Common Stock", "ADR"):
            continue
        close, hi, lo = r["close"], r["w52_high"], r["w52_low"]
        dd, ov, ivr = r["cum_dir_delta"], r["opt_vol"], r["iv_rank"]
        if None in (close, hi, lo, dd, ov) or hi <= lo or ov <= 0:
            continue
        rng = (close - lo) / (hi - lo)
        if dd <= 0 or rng < MOMENTUM_MIN or rng > MOMENTUM_MAX:
            continue
        if ivr is not None and ivr > IV_RANK_MAX:
            continue
        dint = dd / ov
        room = (hi - close) / close * 100
        chg = (close / r["prev_close"] - 1) if r["prev_close"] else 0
        score = (min(dint, 3) / 3) * 0.45 + rng * 0.35 + (1 if chg > 0 else 0) * 0.10 + (min(room, 15) / 15) * 0.10
        out.append({"_score": score, "ticker": r["ticker"], "sector": r["sector"],
                    "close": close, "pos_52w_pct": round(rng * 100, 1),
                    "delta_intensity": round(dint, 2),
                    "iv_rank": round(ivr, 1) if ivr is not None else "",
                    "room_to_high_pct": round(room, 1),
                    "next_earnings": r["next_earnings"]})
    out.sort(key=lambda x: -x["_score"])
    for i, r in enumerate(out, 1):
        r["rank"] = i
        r.pop("_score", None)
    return out


def compute_rr(spot: float, lv: Dict[str, Optional[float]]) -> Optional[float]:
    # target = nearest tradeable +GEX with meaningful upside; stop = nTrans
    t1, nt = lv["gex_T1"], lv["nTrans"]
    target = t1
    if t1 and (t1 - spot) / spot < 0.01 and lv["T2"]:   # T1 basically at spot -> use T2
        target = lv["T2"]
    if not target or not nt or spot <= nt or target <= spot:
        return None
    return (target - spot) / (spot - nt)


def classify(spot, lv, rr, net_delta, db_dir, pos52) -> str:
    if net_delta is not None and net_delta < 0:
        return "BLOCK (dealer delta negative)"
    if db_dir == "weakening":
        return "BLOCK (db_change weakening)"
    if pos52 is not None and pos52 >= 99:
        return "AVOID (at 52w high / extended)"
    if rr is None:
        return "WATCH (no clean R/R)"
    if lv["pTrans"] and spot < lv["pTrans"]:
        return "PENDING (below pTrans, watch trigger candle)" if (lv["pTrans"] - spot) / spot <= 0.005 else "WATCH (below pTrans)"
    if rr >= RR_MIN:
        return "PENDING (above pTrans, R/R ok)"
    return f"WATCH (R/R {rr:.1f} < {RR_MIN})"


# --------------------------------------------------------------------------
# utilities
# --------------------------------------------------------------------------
def rnd(x):
    return round(x, 2) if isinstance(x, (int, float)) else ""


def fmt(x):
    return f"{x:.2f}" if isinstance(x, (int, float)) else "NA"


def write_csv(path: str, rows: List[Dict[str, Any]], cols: List[str]) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Vol Desk GEX scanner (Unusual Whales API)")
    p.add_argument("--date", help="Trading date YYYY-MM-DD (default: last trading day)")
    p.add_argument("--top", type=int, default=10, help="How many survivors to deep-pull (default 10)")
    p.add_argument("--token", default=os.environ.get("UW_TOKEN"),
                   help="UW API token or set UW_TOKEN")
    p.add_argument("--verbose", action="store_true")
    a = p.parse_args(argv)
    if not a.token:
        print("Error: set UW_TOKEN or pass --token (get one at unusualwhales.com/api)", file=sys.stderr)
        return 2
    run(UW(a.token, a.verbose), a.date, a.top, a.verbose)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except requests.HTTPError as e:
        print(f"HTTP error: {e}", file=sys.stderr)
        raise SystemExit(1)
