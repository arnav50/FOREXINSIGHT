"""STEP 8 - VCP (Volatility Contraction Pattern) + 3rd-Leg Breakout.
Reads step7_smc.json (+ chain) and REFUSES to run unless Step-7 gate cleared.

VCP (long): prior uptrend -> base with 2-4 contractions of DECREASING range AND volume;
            volume dries up >=50% in the tightest contraction; pivot = high of last
            contraction; breakout closes above pivot on volume >=2x the 20-period average.
3 LEGS    : Leg1 = prior-trend impulse, Leg2 = base (contraction), Leg3 = breakout that
            exceeds the Leg-1 high on expanding volume. (FX/commodities: swing-structure
            adaptation; volume conditions waived where the feed has no volume.)
TARGETS   : base depth projected above pivot; and Leg-1 length from the breakout.
RISK      : stop below the lowest point of the last contraction.

  CHECK: is this specifically the 3rd leg (prior trend -> base -> breakout)?

Usage:  python 08_vcp.py
Output: STEP8_VCP.md + step8_vcp.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: build the VCP base on 15m bars

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
BASE_WINDOW = 50     # bars to look back for the base peak (Leg-1 high)
TREND_LOOKBACK = 180 # bars before the base to measure the prior trend (Leg 1)

_l = threading.local()
def sess():
    if not hasattr(_l, "s"):
        _l.s = requests.Session(); _l.s.headers.update({"User-Agent": UA})
    return _l.s

def ohlc(ticker, rng, interval):
    for a in range(4):
        try:
            r = sess().get(f"https://{HOSTS[a%2]}/v8/finance/chart/{ticker}",
                           params={"range": rng, "interval": interval}, timeout=25)
            if r.status_code in (429, 503, 999): time.sleep(1 + a); continue
            res = r.json()["chart"]["result"][0]; q = res["indicators"]["quote"][0]
            df = pd.DataFrame({"date": pd.to_datetime(res["timestamp"], unit="s"),
                               "open": q["open"], "high": q["high"], "low": q["low"],
                               "close": q["close"], "volume": q.get("volume")}).dropna(subset=["close"])
            return df.sort_values("date").reset_index(drop=True)
        except Exception:
            time.sleep(0.5 * (a + 1))
    return None

def atr(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1/n, adjust=False).mean().iloc[-1])

def pivots(df, k=2):
    h, l = df["high"].values, df["low"].values
    out = []
    for i in range(k, len(df) - k):
        if h[i] == max(h[i - k:i + k + 1]) and h[i] >= h[i - 1]: out.append((i, float(h[i]), "H"))
        if l[i] == min(l[i - k:i + k + 1]) and l[i] <= l[i - 1]: out.append((i, float(l[i]), "L"))
    return out

# ---------- core VCP / 3-leg analysis (factored so it is unit-testable) ------
def analyze(df, cls, struct_levels, bull):
    """Long-side VCP for bull bias; mirrored short-side for bear bias. Returns full dict."""
    sign = 1 if bull else -1
    n = len(df); a = atr(df)
    has_vol = df["volume"].notna().sum() > n * 0.5 and float(df["volume"].fillna(0).sum()) > 0
    vol20 = df["volume"].rolling(20).mean()
    price = float(df["close"].iloc[-1])
    H, Lo, C, V = df["high"].values, df["low"].values, df["close"].values, df["volume"].values

    # --- base peak = Leg-1 high (long) / Leg-1 low (short) ---
    seg = range(max(0, n - BASE_WINDOW), n)
    if bull:
        base_start = max(seg, key=lambda i: H[i]); leg1_extreme = float(H[base_start])
    else:
        base_start = min(seg, key=lambda i: Lo[i]); leg1_extreme = float(Lo[base_start])

    # --- prior trend (Leg 1) ---
    pseg = range(max(0, base_start - TREND_LOOKBACK), base_start + 1)
    if bull:
        prior_ext = float(min(Lo[i] for i in pseg)); leg1_len = leg1_extreme - prior_ext
        move_pct = leg1_len / prior_ext if prior_ext > 0 else 0
    else:
        prior_ext = float(max(H[i] for i in pseg)); leg1_len = prior_ext - leg1_extreme
        move_pct = leg1_len / prior_ext if prior_ext > 0 else 0
    prior_trend_ok = (move_pct >= 0.30) if cls == "STOCK" else (leg1_len / a >= 6.0)

    # --- contractions inside the base (base_start..now) ---
    base = df.iloc[base_start:].reset_index(drop=True)
    bp = pivots(base, 2)
    bh = [(i, p) for i, p, t in bp if t == "H"]; bl = [(i, p) for i, p, t in bp if t == "L"]
    # the base peak/trough at index 0 is never a fractal pivot -> inject it so contraction 1 is captured
    if bull: bh = [(0, leg1_extreme)] + bh
    else:    bl = [(0, leg1_extreme)] + bl
    contractions = []
    if bull:   # each contraction = swing-high down to the following swing-low
        for (ih, ph) in bh:
            nl = [(il, pl) for il, pl in bl if il > ih]
            if nl:
                il, pl = nl[0]; depth = (ph - pl) / ph if ph else 0
                contractions.append({"hi": round(ph, 5), "lo": round(pl, 5), "depth_pct": round(depth * 100, 2),
                                     "hi_i": ih, "lo_i": il})
    else:
        for (il, pl) in bl:
            nh = [(ih, ph) for ih, ph in bh if ih > il]
            if nh:
                ih, ph = nh[0]; depth = (ph - pl) / pl if pl else 0
                contractions.append({"lo": round(pl, 5), "hi": round(ph, 5), "depth_pct": round(depth * 100, 2),
                                     "lo_i": il, "hi_i": ih})
    # keep only the trailing run of strictly-decreasing depths (the VCP funnel)
    decreasing = []
    for ctr in contractions:
        if not decreasing or ctr["depth_pct"] < decreasing[-1]["depth_pct"]:
            decreasing.append(ctr)
        else:
            decreasing = [ctr]
    contractions = decreasing[-4:]
    n_contractions = len(contractions)
    contractions_ok = 2 <= n_contractions <= 4

    # --- pivot = high(long)/low(short) of the LAST contraction ---
    pivot = (contractions[-1]["hi"] if bull else contractions[-1]["lo"]) if contractions else leg1_extreme

    # --- volume dry-up in the tightest (last) contraction ---
    vol_dryup = None; vol_dryup_pct = None
    if has_vol and contractions:
        c = contractions[-1]; s_i = base_start + min(c["hi_i"], c["lo_i"]); e_i = base_start + max(c["hi_i"], c["lo_i"])
        seg_vol = np.nanmean(V[s_i:e_i + 1]) if e_i >= s_i else np.nan
        ref = np.nanmean(V[max(0, s_i - 50):s_i]) if s_i > 0 else np.nanmean(V[:e_i + 1])  # NORMAL vol before the contraction
        if not np.isnan(seg_vol) and ref and ref > 0:
            vol_dryup_pct = round((1 - seg_vol / ref) * 100, 1)
            vol_dryup = bool(seg_vol <= 0.5 * ref)

    # --- breakout (Leg 3): close beyond pivot on >=2x volume (or range-expansion proxy for FX) ---
    last_close, last_vol = float(C[-1]), (float(V[-1]) if has_vol else None)
    beyond_pivot = (last_close > pivot) if bull else (last_close < pivot)
    exceeds_leg1 = (last_close > leg1_extreme) if bull else (last_close < leg1_extreme)
    if has_vol:
        vol_expand = bool(last_vol and not np.isnan(vol20.iloc[-1]) and vol20.iloc[-1] > 0 and last_vol >= 2 * vol20.iloc[-1])
    else:
        rng = H[-1] - Lo[-1]; vol_expand = bool(rng >= 1.5 * a)   # range-expansion proxy on volumeless feeds
    breakout_ok = beyond_pivot and vol_expand

    # --- no overhead resistance within 3% of the breakout ---
    overhead = [L for L in struct_levels if (pivot < L <= pivot * 1.03) if bull] if bull else \
               [L for L in struct_levels if (pivot * 0.97 <= L < pivot)]
    no_overhead = len(overhead) == 0

    # --- risk & targets ---
    last_ctr = contractions[-1] if contractions else None
    stop = (last_ctr["lo"] if bull else last_ctr["hi"]) if last_ctr else None
    base_low = float(min(Lo[base_start:])) if bull else float(max(H[base_start:]))
    base_depth = abs(leg1_extreme - base_low)
    target_base = round(pivot + sign * base_depth, 5)
    target_leg1 = round(pivot + sign * leg1_len, 5)

    # --- leg count / 3rd-leg check (threshold zigzag, NOT every minor swing) ---
    def count_trend_legs(closes, thr):
        """Completed impulse legs in the bias direction; only reversals >= thr split a leg."""
        if len(closes) < 2: return 0
        legs = 0; ext = closes[0]; dirn = 0
        for x in closes[1:]:
            if dirn >= 0 and x >= ext: ext, dirn = x, 1
            elif dirn <= 0 and x <= ext: ext, dirn = x, -1
            elif dirn == 1 and x <= ext - thr:            # up-leg ended (reversed down)
                if bull: legs += 1
                ext, dirn = x, -1
            elif dirn == -1 and x >= ext + thr:           # down-leg ended (reversed up)
                if not bull: legs += 1
                ext, dirn = x, 1
        return legs
    prior_closes = list(df["close"].values[max(0, base_start - TREND_LOOKBACK):base_start + 1])
    prior_legs = count_trend_legs(prior_closes, 3 * a)    # major advances before the base
    major = max(prior_legs, 1)
    leg_estimate = 2 * major + (1 if beyond_pivot else 0) # leg1 + base(leg2) + breakout(leg3) = 3 when major==1
    extended = major >= 2                                 # >=2 prior advances -> breakout is a late (>=5th) leg
    is_third_leg = bool(prior_trend_ok and contractions_ok and beyond_pivot and not extended)

    checklist = {
        "prior_trend_established": bool(prior_trend_ok),
        "base_2plus_contractions": bool(contractions_ok),
        "volume_dryup_50pct": (vol_dryup if has_vol else "N/A (no volume)"),
        "breakout_close_above_pivot_2x_vol": bool(breakout_ok),
        "no_overhead_within_3pct": bool(no_overhead),
        "stop_below_last_contraction": round(stop, 5) if stop else None,
    }
    # gate: must be the 3rd leg AND a confirmed breakout; volume conditions enforced only where volume exists
    vol_conditions = True if not has_vol else (bool(vol_dryup) and breakout_ok)
    gate = bool(is_third_leg and breakout_ok and contractions_ok and prior_trend_ok and no_overhead
                and vol_conditions and not extended)

    return {"asset_class": cls, "bull": bull, "price": round(price, 5), "has_volume": has_vol,
            "prior_trend": {"prior_extreme": round(prior_ext, 5), "leg1_high" if bull else "leg1_low": round(leg1_extreme, 5),
                            "move_pct": round(move_pct * 100, 1), "leg1_length": round(leg1_len, 5), "ok": bool(prior_trend_ok)},
            "contractions": contractions, "n_contractions": n_contractions, "pivot": round(pivot, 5),
            "breakout": {"beyond_pivot": bool(beyond_pivot), "exceeds_leg1": bool(exceeds_leg1),
                         "volume_expansion": vol_expand, "confirmed": bool(breakout_ok),
                         "last_close": round(last_close, 5)},
            "overhead_levels_within_3pct": [round(x, 5) for x in overhead],
            "risk_stop": round(stop, 5) if stop else None,
            "targets": {"base_depth_projection": target_base, "leg1_projection": target_leg1},
            "leg_count_estimate": leg_estimate, "is_third_leg": is_third_leg, "extended": bool(extended),
            "checklist": checklist, "gate_cleared": gate}

# ---------- main --------------------------------------------------------------
def infer_cls(ticker, s1):
    if s1 and s1.get("resolved", {}).get("cls"): return s1["resolved"]["cls"]
    t = ticker.upper()
    if t.endswith("=X"): return "FOREX"
    if t.endswith("=F"): return "COMMODITY"
    if t.startswith("^") or t.endswith(".NYB"): return "INDEX"
    return "STOCK"

def main():
    try:
        s7 = json.load(open("step7_smc.json")); s3 = json.load(open("step3_indicators.json"))
        s2 = json.load(open("step2_mtf.json"))
    except Exception:
        print("[FATAL] step2/3/7 json missing - run prior steps. GATE: BLOCKED"); sys.exit(2)
    if not s7.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-7 gate NOT cleared. GATE: BLOCKED"); sys.exit(2)
    try: s1 = json.load(open("step1_context.json"))
    except Exception: s1 = None

    ticker = s7["ticker"]; pretty = s7["pretty"]; bias = s3["bias"]; bull = bias == "Bullish"
    cls = infer_cls(ticker, s1)
    print(f"[STEP8] {pretty} ({ticker}) | class {cls} | bias {bias}")

    rng, base_int = ("60d", "15m") if INTRADAY else ("2y", "1d")
    df = ohlc(ticker, rng, base_int)
    if df is None or len(df) < 60:
        print(f"[FATAL] insufficient {base_int} data for VCP. GATE: BLOCKED"); sys.exit(2)
    struct_levels = []
    for z in s2.get("confluence_zones", []): struct_levels.append(float(z["level"]))
    for r in s2.get("timeframes", []):
        for k in ("support", "resistance", "event_level"):
            if r.get(k): struct_levels.append(float(r[k]))

    res = analyze(df, cls, struct_levels, bull)
    res.update({"ticker": ticker, "pretty": pretty, "bias": bias})
    json.dump(res, open("step8_vcp.json", "w"), indent=2, default=str)

    cl = res["checklist"]; yn = lambda b: "Y" if b is True else ("-" if b is False else str(b))
    L = [f"# STEP 8 - VCP + 3rd-Leg Breakout: {pretty}", f"_class {cls} | bias **{bias}** | price {res['price']}_\n",
         "## Prior Trend (Leg 1)",
         f"- move {res['prior_trend']['move_pct']}% from {res['prior_trend']['prior_extreme']} "
         f"(threshold {'30% (stock)' if cls=='STOCK' else '6xATR (non-stock)'}) -> {yn(res['prior_trend']['ok'])}",
         "\n## Base Contractions (Leg 2)"]
    if res["contractions"]:
        L.append("| # | High | Low | Depth% |"); L.append("|---|------|-----|--------|")
        for i, ctr in enumerate(res["contractions"], 1):
            L.append(f"| {i} | {ctr['hi']} | {ctr['lo']} | {ctr['depth_pct']} |")
    else:
        L.append("- no clean contraction sequence detected")
    L.append(f"- contractions: {res['n_contractions']} | pivot (buy point): **{res['pivot']}**")
    L.append("\n## Breakout (Leg 3)")
    b = res["breakout"]
    L.append(f"- close {b['last_close']} {'>' if bull else '<'} pivot {res['pivot']}: {yn(b['beyond_pivot'])} | "
             f"exceeds Leg-1 extreme: {yn(b['exceeds_leg1'])} | volume expansion: {yn(b['volume_expansion'])} -> confirmed {yn(b['confirmed'])}")
    L.append("\n## Entry Checklist")
    L.append(f"- prior trend established: {yn(cl['prior_trend_established'])}")
    L.append(f"- base with >=2 contractions: {yn(cl['base_2plus_contractions'])}")
    L.append(f"- volume dry-up >=50%: {yn(cl['volume_dryup_50pct'])}")
    L.append(f"- breakout close>pivot on >=2x vol: {yn(cl['breakout_close_above_pivot_2x_vol'])}")
    L.append(f"- no overhead resistance within 3%: {yn(cl['no_overhead_within_3pct'])}" +
             (f" (found {res['overhead_levels_within_3pct']})" if res['overhead_levels_within_3pct'] else ""))
    L.append(f"- risk stop (below last contraction): {cl['stop_below_last_contraction']}")
    L.append(f"\n## Targets\n- base-depth projection: {res['targets']['base_depth_projection']} | "
             f"Leg-1 projection: {res['targets']['leg1_projection']}")
    L.append(f"\n## CHECK - is this the 3rd leg?")
    L.append(f"- leg estimate: {res['leg_count_estimate']} | is 3rd leg: {yn(res['is_third_leg'])} | extended (late leg): {yn(res['extended'])}")
    if res["gate_cleared"]:
        L.append(f"\n### :white_check_mark: GATE CLEARED - confirmed 3rd-leg VCP breakout - proceed to Step 9")
    else:
        fails = [k for k, v in cl.items() if v is False]
        extra = (["not the 3rd leg"] if not res["is_third_leg"] else []) + (["extended/late leg"] if res["extended"] else [])
        L.append(f"\n### :no_entry: GATE BLOCKED - {', '.join(fails + extra) or 'breakout not confirmed'} - do NOT proceed to Step 9")
    open("STEP8_VCP.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP8_VCP.md | step8_vcp.json")
    sys.exit(0 if res["gate_cleared"] else 1)

if __name__ == "__main__":
    main()
