"""STEP 7 - Smart Money Concepts (SMC).
Reads step6_zones.json (+ chain) and REFUSES to run unless Step-6 gate cleared.

ORDER BLOCKS : Bullish OB = last bearish candle before a strong bullish impulse (zone =
               its body). Bearish OB = last bullish candle before a strong bearish impulse.
               Fresh / Mitigated (tapped) / Breaker (violated -> flips to opposing S/R).
LIQUIDITY    : equal highs (sell-side) / equal lows (buy-side) pools; inducement &
               stop-hunt sweeps (wick through a pool, close back).
STRUCTURE    : Internal BOS (minor) vs External BOS (major); CHOCH on entry TF; AMD phase;
               Premium/Discount via the dealing-range 50% (Fib equilibrium).
ENTRY MODEL  : (1) HTF liquidity target (2) LTF manipulation/sweep (3) CHOCH on entry TF
               (4) entry at a fresh OB / demand zone with confluence.

  CHECK: has liquidity been swept before entry, AND is there a fresh, unmitigated,
         bias-aligned OB in play?

Usage:  python 07_smc.py
Output: STEP7_SMC.md + step7_smc.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: HTF=4H/1H, manipulation+entry on 15M/5M
TFS = ([("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None),
        ("15M", "15m", "60d", None), ("5M", "5m", "30d", None)] if INTRADAY else
       [("Daily", "1d", "1y", None), ("4H", "60m", "730d", "4h"),
        ("1H", "60m", "60d", None), ("15M", "15m", "60d", None)])
WINDOW = 80
IMPULSE_K = 1.3
HTF = {"4H", "1H"} if INTRADAY else {"Daily", "4H"}
LTF = {"15M", "5M"} if INTRADAY else {"1H", "15M"}
ENTRY_TF = "15M" if INTRADAY else "1H"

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

def resample(df, rule):
    g = df.set_index("date").resample(rule).agg({"open": "first", "high": "max", "low": "min",
                                                  "close": "last", "volume": "sum"}).dropna(subset=["close"])
    return g.reset_index()

def atr(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1/n, adjust=False).mean().iloc[-1])

def pivots(df, k=3):
    h, l = df["high"].values, df["low"].values
    out = []
    for i in range(k, len(df) - k):
        if h[i] == max(h[i - k:i + k + 1]) and h[i] > h[i - 1]: out.append((i, float(h[i]), "H"))
        if l[i] == min(l[i - k:i + k + 1]) and l[i] < l[i - 1]: out.append((i, float(l[i]), "L"))
    return out

def cluster(levels, tol):
    """Cluster sorted levels within tol; return [(mean, count)] for clusters of >=2 (= 'equal' pools)."""
    levels = sorted(levels); pools, grp = [], []
    for lv in levels:
        if grp and lv - grp[-1] <= tol: grp.append(lv)
        else:
            if len(grp) >= 2: pools.append((round(sum(grp)/len(grp), 5), len(grp)))
            grp = [lv]
    if len(grp) >= 2: pools.append((round(sum(grp)/len(grp), 5), len(grp)))
    return pools

# ---------- SMC structure: internal/external BOS, CHOCH, trend ---------------
def _trend(piv):
    highs = [p for _, p, t in piv if t == "H"]; lows = [p for _, p, t in piv if t == "L"]
    lab = []
    for j in range(1, len(highs)): lab.append("HH" if highs[j] > highs[j-1] else "LH")
    for j in range(1, len(lows)):  lab.append("HL" if lows[j] > lows[j-1] else "LL")
    up = lab.count("HH") + lab.count("HL"); dn = lab.count("LH") + lab.count("LL")
    return "up" if up > dn else ("down" if dn > up else "range")

def _last_break(df, piv, trend):
    highs = [(i, p) for i, p, t in piv if t == "H"]; lows = [(i, p) for i, p, t in piv if t == "L"]
    last = df["close"].iloc[-1]
    sh = highs[-1][1] if highs else None; sl = lows[-1][1] if lows else None
    if sh is not None and last > sh:
        return {"type": "BOS" if trend == "up" else "CHOCH", "dir": "bull", "level": round(sh, 5)}
    if sl is not None and last < sl:
        return {"type": "BOS" if trend == "down" else "CHOCH", "dir": "bear", "level": round(sl, 5)}
    return {"type": "none", "dir": None, "level": None}

def smc_structure(df):
    minor, major = pivots(df, 2), pivots(df, 5)
    tmin, tmaj = _trend(minor), _trend(major)
    internal = _last_break(df, minor, tmin); external = _last_break(df, major, tmaj)
    choch = internal if internal["type"] == "CHOCH" else (external if external["type"] == "CHOCH" else {"type": "none", "dir": None, "level": None})
    # dealing range (premium/discount) from major swings in window
    win = df.tail(WINDOW); hi = float(win["high"].max()); lo = float(win["low"].min())
    eq = (hi + lo) / 2; price = float(df["close"].iloc[-1])
    pd_zone = "premium" if price > eq else "discount"
    return {"trend_minor": tmin, "trend_major": tmaj, "internal_BOS": internal,
            "external_BOS": external, "choch": choch,
            "dealing_range": {"high": round(hi, 5), "low": round(lo, 5), "eq50": round(eq, 5), "zone": pd_zone}}

# ---------- order blocks ------------------------------------------------------
def order_blocks(df, tf, a, price):
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    n = len(df); body = np.abs(c - o); obs = []
    lo_i = max(6, n - WINDOW)
    for i in range(lo_i, n - 1):
        if body[i] < IMPULSE_K * a: continue
        bull_imp = c[i] > o[i]
        # OB = last opposite candle in the 4 bars before the impulse
        ob = None
        for j in range(i - 1, max(i - 5, 0) - 1, -1):
            if (bull_imp and c[j] < o[j]) or (not bull_imp and c[j] > o[j]): ob = j; break
        if ob is None: continue
        ob_lo, ob_hi = float(min(o[ob], c[ob])), float(max(o[ob], c[ob]))
        zdir = "bull" if bull_imp else "bear"
        after_c = c[ob+1:]; after_lo = l[ob+1:]; after_hi = h[ob+1:]
        marg = 0.1 * a                                   # decisive close-through, not a single-tick poke
        # breaker = protective side violated (close decisively beyond the far edge against the OB)
        if zdir == "bull":
            breaker = bool(np.any(after_c < ob_lo - marg)); tapped = bool(np.any((after_lo <= ob_hi) & (after_lo >= ob_lo)))
        else:
            breaker = bool(np.any(after_c > ob_hi + marg)); tapped = bool(np.any((after_hi >= ob_lo) & (after_hi <= ob_hi)))
        state = "Breaker" if breaker else ("Mitigated" if tapped else "Fresh")
        mid = (ob_lo + ob_hi) / 2
        near = (ob_lo - 1.2 * a) <= price <= (ob_hi + 1.2 * a)
        obs.append({"tf": tf, "dir": zdir, "low": round(ob_lo, 5), "high": round(ob_hi, 5),
                    "origin": str(df["date"].iloc[ob]), "state": state, "fresh": state == "Fresh",
                    "near_price": near, "dist_atr": round(abs(price - mid) / a, 2),
                    "note": ("now acts as opposing S/R" if state == "Breaker" else "")})
    return obs

# ---------- liquidity pools & sweeps -----------------------------------------
def liquidity(df, a, price):
    piv = pivots(df, 3); tol = 0.3 * a
    sell_side = cluster([p for _, p, t in piv if t == "H"], tol)   # equal highs (buy stops above)
    buy_side  = cluster([p for _, p, t in piv if t == "L"], tol)   # equal lows  (sell stops below)
    recent = df.tail(6); rl, rh, rc = recent["low"].values, recent["high"].values, recent["close"].values
    swept_sell = swept_buy = None
    for lv, _ in sell_side:
        if np.any((rh > lv) & (rc < lv)): swept_sell = lv          # wick above equal highs, closed back -> buy-side grab
    for lv, _ in buy_side:
        if np.any((rl < lv) & (rc > lv)): swept_buy = lv           # wick below equal lows, closed back -> sell-side grab
    nearest_above = min([lv for lv, _ in sell_side if lv > price], default=None)
    nearest_below = max([lv for lv, _ in buy_side if lv < price], default=None)
    # trendline liquidity: retail draw obvious trendlines; stops cluster just beyond them = SM targets
    n = len(df)
    def tline(points):
        pts = points[-3:]
        if len(pts) < 2: return None
        xs = np.array([i for i, p in pts], float); ys = np.array([p for i, p in pts], float)
        m, b = np.polyfit(xs, ys, 1); val = m * (n - 1) + b
        touches = sum(1 for i, p in points if abs(p - (m * i + b)) <= tol)
        return {"value": round(float(val), 5), "slope": round(float(m), 6),
                "touches": touches, "valid_3touch": touches >= 3}
    sup_tl = tline([(i, p) for i, p, t in piv if t == "L"])   # rising support: stops below = sell-side liq
    res_tl = tline([(i, p) for i, p, t in piv if t == "H"])   # falling resistance: stops above = buy-side liq
    return {"equal_highs": sell_side, "equal_lows": buy_side,
            "swept_buyside_pool_above": swept_sell, "swept_sellside_pool_below": swept_buy,
            "liquidity_above": nearest_above, "liquidity_below": nearest_below,
            "trendline_support": sup_tl, "trendline_resistance": res_tl}

# ---------- main --------------------------------------------------------------
def main():
    try:
        s6 = json.load(open("step6_zones.json")); s3 = json.load(open("step3_indicators.json"))
    except Exception:
        print("[FATAL] step3/step6 json missing - run prior steps. GATE: BLOCKED"); sys.exit(2)
    if not s6.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-6 gate NOT cleared. GATE: BLOCKED"); sys.exit(2)

    ticker = s6["ticker"]; pretty = s6["pretty"]; bias = s3["bias"]; bull_bias = bias == "Bullish"
    price = s6["price"]; print(f"[STEP7] {pretty} ({ticker}) | bias {bias} | price {price}")

    h1 = None; obs = []; liq = {}; struct = {}
    for label, interval, rng, rule in TFS:
        if rule == "4h":
            if h1 is None: h1 = ohlc(ticker, "730d", "60m")
            df = resample(h1, rule) if h1 is not None else None
        elif label == "1H":
            df = h1 if h1 is not None else ohlc(ticker, rng, interval)
        else:
            df = ohlc(ticker, rng, interval)
        if df is None or len(df) < 30: continue
        a = atr(df)
        obs += order_blocks(df, label, a, price)
        liq[label] = liquidity(df, a, price)
        struct[label] = smc_structure(df)
        print(f"  {label:6s} -> {sum(1 for x in obs if x['tf']==label)} OB(s) | "
              f"int {struct[label]['internal_BOS']['type']} / ext {struct[label]['external_BOS']['type']} | "
              f"{struct[label]['dealing_range']['zone']}")

    # ---- AMD phase (heuristic) on entry TF ----
    est = struct.get(ENTRY_TF, {})
    swept_for_long  = any(liq[tf]["swept_sellside_pool_below"] for tf in LTF if tf in liq)
    swept_for_short = any(liq[tf]["swept_buyside_pool_above"] for tf in LTF if tf in liq)
    manipulation = swept_for_long if bull_bias else swept_for_short
    choch_aligned = est.get("choch", {}).get("dir") == ("bull" if bull_bias else "bear")
    if manipulation and (choch_aligned or est.get("internal_BOS", {}).get("dir") == ("bull" if bull_bias else "bear")):
        amd = "Manipulation -> Distribution (sweep done, structure shifting in bias direction)"
    elif est.get("dealing_range", {}).get("zone") and abs(price - est["dealing_range"]["eq50"]) < 0.5 * (est["dealing_range"]["high"] - est["dealing_range"]["eq50"] + 1e-9):
        amd = "Accumulation (price near equilibrium / ranging)"
    else:
        amd = "Manipulation (liquidity grab phase)" if manipulation else "Undetermined / trending"

    # ---- bias-aligned fresh OBs in play ----
    want_dir = "bull" if bull_bias else "bear"
    aligned_fresh_obs = [o for o in obs if o["dir"] == want_dir and o["fresh"]]
    in_play = sorted([o for o in aligned_fresh_obs if o["near_price"]], key=lambda o: o["dist_atr"])

    # ---- entry model checklist ----
    htf_target = None
    for tf in ("Daily", "4H"):
        if tf in liq:
            htf_target = liq[tf]["liquidity_above"] if bull_bias else liq[tf]["liquidity_below"]
            if htf_target: break
    # premium/discount sanity: longs prefer discount, shorts prefer premium
    pd_ok = (est.get("dealing_range", {}).get("zone") == "discount") if bull_bias else (est.get("dealing_range", {}).get("zone") == "premium")
    model = {"1_htf_liquidity_target": htf_target, "2_ltf_manipulation_sweep": bool(manipulation),
             "3_choch_on_entry_tf": bool(choch_aligned), "4_fresh_OB_in_play": len(in_play) > 0,
             "premium_discount_favourable": bool(pd_ok)}

    # ---- CHECK / gate: liquidity swept AND a fresh unmitigated aligned OB in play ----
    check = bool(manipulation) and len(in_play) > 0

    out = {"ticker": ticker, "pretty": pretty, "bias": bias, "price": price,
           "structure": struct, "liquidity": liq, "order_blocks": obs,
           "aligned_fresh_obs": aligned_fresh_obs, "obs_in_play": in_play,
           "amd_phase": amd, "entry_model": model,
           "check_liquidity_swept_and_fresh_OB": check, "gate_cleared": check}
    json.dump(out, open("step7_smc.json", "w"), indent=2, default=str)

    # ---- markdown ----
    yn = lambda b: "Y" if b else "-"
    L = [f"# STEP 7 - Smart Money Concepts: {pretty}", f"_bias **{bias}** | price {price}_\n", "## Market Structure (SMC)"]
    for tf, s in struct.items():
        dr = s["dealing_range"]
        L.append(f"- **{tf}**: int-BOS {s['internal_BOS']['type']} {s['internal_BOS']['dir'] or ''} | "
                 f"ext-BOS {s['external_BOS']['type']} {s['external_BOS']['dir'] or ''} | "
                 f"CHOCH {s['choch']['type']} {s['choch']['dir'] or ''} | {dr['zone']} (eq {dr['eq50']})")
    L.append(f"\n**AMD phase:** {amd}")
    L.append("\n## Order Blocks")
    L.append("| TF | Dir | Body | State | Dist(ATR) | In-play | Note |")
    L.append("|----|-----|------|-------|:---------:|:-------:|------|")
    for o in sorted(obs, key=lambda o: (o["state"] != "Fresh", o["dist_atr"]))[:16]:
        L.append(f"| {o['tf']} | {o['dir']} | {o['low']}-{o['high']} | {o['state']} | {o['dist_atr']} | {yn(o['near_price'])} | {o['note']} |")
    L.append("\n## Liquidity")
    for tf in ("Daily", "4H", "1H", "15M"):
        if tf not in liq: continue
        q = liq[tf]
        L.append(f"- **{tf}**: liq above {q['liquidity_above']} / below {q['liquidity_below']}"
                 + (f" | swept buy-side @ {q['swept_buyside_pool_above']}" if q['swept_buyside_pool_above'] else "")
                 + (f" | swept sell-side @ {q['swept_sellside_pool_below']}" if q['swept_sellside_pool_below'] else ""))
        st_, rt_ = q.get("trendline_support"), q.get("trendline_resistance")
        if st_ or rt_:
            L.append(f"  - trendline liquidity: " +
                     (f"support TL @ {st_['value']} ({st_['touches']}t{'✓' if st_['valid_3touch'] else ''}, sell-side stops below) " if st_ else "") +
                     (f"| resistance TL @ {rt_['value']} ({rt_['touches']}t{'✓' if rt_['valid_3touch'] else ''}, buy-side stops above)" if rt_ else ""))
    L.append("\n## Smart Money Entry Model")
    L.append(f"1. HTF liquidity target: **{model['1_htf_liquidity_target']}**")
    L.append(f"2. LTF manipulation / sweep: **{yn(model['2_ltf_manipulation_sweep'])}**")
    L.append(f"3. CHOCH on entry TF ({ENTRY_TF}): **{yn(model['3_choch_on_entry_tf'])}**")
    L.append(f"4. Fresh OB in play: **{yn(model['4_fresh_OB_in_play'])}**" + (f" ({in_play[0]['tf']} {in_play[0]['low']}-{in_play[0]['high']})" if in_play else ""))
    L.append(f"   - premium/discount favourable for {bias.lower()}: {yn(model['premium_discount_favourable'])}")
    L.append("\n## CHECK - liquidity swept before entry AND fresh unmitigated OB in play")
    if check:
        o = in_play[0]
        L.append(f"- liquidity swept ({'sell-side' if bull_bias else 'buy-side'}) and fresh {o['dir']} OB {o['low']}-{o['high']} on {o['tf']} in play ({o['dist_atr']} ATR)")
        L.append(f"\n### :white_check_mark: GATE CLEARED - SMC entry conditions met - proceed to Step 8")
    else:
        why = []
        if not manipulation: why.append("no bias-aligned liquidity sweep yet")
        if not in_play: why.append("no fresh unmitigated aligned OB in play")
        L.append(f"- {'; '.join(why)}")
        L.append(f"\n### :no_entry: GATE BLOCKED - {'; '.join(why)} - do NOT proceed to Step 8")
    open("STEP7_SMC.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP7_SMC.md | step7_smc.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
