"""STEP 2 - Multi-Timeframe Trend Analysis (top-down).
Reads step1_context.json and REFUSES to run unless Step-1 gate cleared.

Analyses 6 timeframes in order, each: trend (Bullish/Bearish/Sideways) + key level.
  Monthly -> primary trend + major S/R
  Weekly  -> intermediate trend + swing highs/lows
  Daily   -> trend confirmation + recent structure break
  4H      -> entry-side trend + BOS / CHOCH        (resampled from 1H)
  1H      -> refined entry zone + liquidity pools
  15M     -> precision entry trigger

  CHECK 1: do >=4 of 6 timeframes agree on direction?
  CHECK 2: is price near a major confluence level?
  -> gate Step 3 only if BOTH pass.

Usage:  python 02_mtf_trend.py            (uses ticker from step1_context.json)
        python 02_mtf_trend.py EURUSD     (override)
Output: STEP2_MTF.md + step2_mtf.json  ->  exit 0 only if both checks pass.
"""
import sys, json, time, threading, datetime as dt, os
import requests, pandas as pd, numpy as np

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: shift the TF ladder down a notch
# (label, yahoo interval, range, resample_rule)  4H is resampled from 60m (Yahoo has no native 4h)
# Swing ladder = Monthly..15M (bias from HTF).  Intraday ladder = Daily..5M (bias from Daily/4H, trigger 15M/5M).
TFS = ([("Daily", "1d", "2y", None),  ("4H", "60m", "730d", "4h"),
        ("1H", "60m", "60d", None),   ("30M", "30m", "60d", None),
        ("15M", "15m", "60d", None),  ("5M", "5m", "30d", None)] if INTRADAY else
       [("Monthly", "1mo", "10y", None), ("Weekly", "1wk", "5y", None),
        ("Daily", "1d", "2y", None),    ("4H", "60m", "730d", "4h"),
        ("1H", "60m", "60d", None),     ("15M", "15m", "60d", None)])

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
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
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

# ---------- swing structure (fractal pivots) ---------------------------------
def pivots(df, k=2):
    """Return list of (idx, price, 'H'|'L') confirmed k bars either side."""
    h, l = df["high"].values, df["low"].values
    out = []
    for i in range(k, len(df) - k):
        if h[i] == max(h[i - k:i + k + 1]) and h[i] > h[i - 1]:
            out.append((i, float(h[i]), "H"))
        if l[i] == min(l[i - k:i + k + 1]) and l[i] < l[i - 1]:
            out.append((i, float(l[i]), "L"))
    return out

def atr(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1/n, adjust=False).mean().iloc[-1])

def trend_of(df):
    """EMA20-vs-EMA50 confirmed by EMA50 slope -> Bullish / Bearish / Sideways."""
    c = df["close"]
    e20 = c.ewm(span=20, adjust=False).mean(); e50 = c.ewm(span=50, adjust=False).mean()
    a, b = e20.iloc[-1], e50.iloc[-1]
    n = min(10, len(e50) - 1)
    slope = (b - e50.iloc[-1 - n]) / n                      # avg per-bar slope of the slower EMA
    if a > b and slope > 0:   return "Bullish", a, b
    if a < b and slope < 0:   return "Bearish", a, b
    return "Sideways", a, b                                 # EMAs and momentum disagree -> transition/range

def structure(df, piv):
    """Classify structure + detect BOS / CHOCH against most recent confirmed swings."""
    highs = [(i, p) for i, p, t in piv if t == "H"]
    lows  = [(i, p) for i, p, t in piv if t == "L"]
    last = df["close"].iloc[-1]
    sh = highs[-1][1] if highs else None        # last swing high
    sl = lows[-1][1] if lows else None          # last swing low
    # prior structure from last two of each
    hh = len(highs) >= 2 and highs[-1][1] > highs[-2][1]
    hl = len(lows)  >= 2 and lows[-1][1]  > lows[-2][1]
    lh = len(highs) >= 2 and highs[-1][1] < highs[-2][1]
    ll = len(lows)  >= 2 and lows[-1][1]  < lows[-2][1]
    bull_struct, bear_struct = hh and hl, lh and ll
    event, level = "none", None
    if sh is not None and last > sh:                       # broke above last swing high
        event = "BOS-up" if bull_struct else "CHOCH-up"; level = sh
    elif sl is not None and last < sl:                     # broke below last swing low
        event = "BOS-down" if bear_struct else "CHOCH-down"; level = sl
    label = "HH/HL (bullish)" if bull_struct else ("LH/LL (bearish)" if bear_struct else "mixed/ranging")
    return {"struct": label, "event": event, "event_level": level,
            "last_swing_high": sh, "last_swing_low": sl}

def liquidity_pools(df, piv, price, tol):
    """Equal highs/lows (stops rest here) clustered within tol; nearest above & below price."""
    highs = sorted({round(p, 6) for i, p, t in piv if t == "H"})
    lows  = sorted({round(p, 6) for i, p, t in piv if t == "L"})
    def cluster(levels):
        pools, grp = [], []
        for lv in levels:
            if grp and lv - grp[-1] <= tol: grp.append(lv)
            else:
                if len(grp) >= 2: pools.append(round(sum(grp)/len(grp), 5))
                grp = [lv]
        if len(grp) >= 2: pools.append(round(sum(grp)/len(grp), 5))
        return pools
    eqh = [p for p in cluster(highs) if p > price]
    eql = [p for p in cluster(lows)  if p < price]
    buy_side  = min(eqh) if eqh else (min([h for h in highs if h > price], default=None))
    sell_side = max(eql) if eql else (max([l for l in lows  if l < price], default=None))
    return {"buy_side_liquidity": buy_side, "sell_side_liquidity": sell_side}

# ---------- per-timeframe analysis -------------------------------------------
def analyse(label, df, daily_atr):
    if df is None or len(df) < 30:
        return {"tf": label, "trend": "Sideways", "key_level": None, "note": "insufficient bars"}
    piv = pivots(df)
    trend, e20, e50 = trend_of(df)
    st = structure(df, piv)
    price = float(df["close"].iloc[-1])
    o = {"tf": label, "trend": trend, "price": round(price, 5),
         "ema20": round(e20, 5), "ema50": round(e50, 5), **st}
    # nearest S/R from this TF's swings (feeds confluence)
    sup = max([p for i, p, t in piv if t == "L" and p < price], default=st["last_swing_low"])
    res = min([p for i, p, t in piv if t == "H" and p > price], default=st["last_swing_high"])
    o["support"], o["resistance"] = (round(sup, 5) if sup else None), (round(res, 5) if res else None)
    # tailor the headline "key level" per the brief
    if label in ("Monthly", "Weekly"):
        o["key_level"] = f"S {o['support']} / R {o['resistance']}"
    elif label == "Daily":
        o["key_level"] = (f"{st['event']} @ {st['event_level']}" if st["event"] != "none"
                          else f"structure {st['struct']}")
    elif label == "4H":
        o["key_level"] = (f"{st['event']} @ {st['event_level']}" if st["event"] != "none"
                          else f"no BOS/CHOCH ({st['struct']})")
    elif label == "1H":
        lp = liquidity_pools(df, piv, price, 0.5 * daily_atr)
        o.update(lp); o["key_level"] = f"BSL {lp['buy_side_liquidity']} / SSL {lp['sell_side_liquidity']}"
    else:  # 15M
        o["key_level"] = f"trigger near S {o['support']} / R {o['resistance']}"
    return o

# ---------- confluence (CHECK 2) ---------------------------------------------
def confluence(rows, price, atr_band):
    """Cluster all S/R levels across TFs; a zone needs levels from >=2 TFs. Price 'near' if within 1 ATR."""
    W = {"Monthly": 3, "Weekly": 3, "Daily": 2, "4H": 1.5, "1H": 1, "30M": 0.8, "15M": 0.5, "5M": 0.3}
    pts = []
    for r in rows:
        for lv in (r.get("support"), r.get("resistance"), r.get("event_level")):
            if lv: pts.append((float(lv), r["tf"]))
    pts.sort()
    zones, grp = [], []
    for lv, tf in pts:
        if grp and lv - grp[-1][0] <= atr_band: grp.append((lv, tf))
        else:
            if len({t for _, t in grp}) >= 2: zones.append(grp)
            grp = [(lv, tf)]
    if len({t for _, t in grp}) >= 2: zones.append(grp)
    out = []
    for g in zones:
        center = round(sum(l for l, _ in g) / len(g), 5)
        tfs = sorted({t for _, t in g}, key=lambda x: list(W).index(x))
        out.append({"level": center, "tfs": tfs, "weight": round(sum(W[t] for _, t in g), 1),
                    "dist_atr": round(abs(center - price) / atr_band, 2) if atr_band else None})
    out.sort(key=lambda z: z["dist_atr"] if z["dist_atr"] is not None else 9)
    near = [z for z in out if z["dist_atr"] is not None and z["dist_atr"] <= 1.0]
    return out, near

# ---------- main + gate -------------------------------------------------------
def main():
    try:
        ctx = json.load(open("step1_context.json"))
    except Exception:
        print("[FATAL] step1_context.json not found - run 01_asset_context.py first. GATE: BLOCKED"); sys.exit(2)
    if not ctx.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-1 gate NOT cleared - resolve Step 1 before Step 2. GATE: BLOCKED"); sys.exit(2)

    ticker = sys.argv[1] if len(sys.argv) > 1 else ctx["resolved"]["yahoo"]
    pretty = ctx["resolved"]["pretty"]
    print(f"[STEP2] {pretty}  ({ticker})  - Step-1 gate cleared, proceeding")

    daily_df = ohlc(ticker, "2y", "1d")
    daily_atr = atr(daily_df) if daily_df is not None else None
    if daily_atr is None:
        print("[FATAL] could not fetch daily data for ATR scale. GATE: BLOCKED"); sys.exit(2)

    rows, h1 = [], None
    for label, interval, rng, rule in TFS:
        raw = h1 if (label == "4H" or label == "1H") and h1 is not None else ohlc(ticker, rng, interval)
        if label == "4H":
            if h1 is None: h1 = ohlc(ticker, rng, interval)
            df = resample(h1, rule) if h1 is not None else None
        elif label == "1H":
            df = h1 if h1 is not None else ohlc(ticker, rng, interval)
        elif label == "Daily":
            df = daily_df
        else:
            df = ohlc(ticker, rng, interval)
        rows.append(analyse(label, df, daily_atr))
        print(f"  {label:8s} -> {rows[-1]['trend']:8s} | {rows[-1].get('key_level')}")

    price = next((r["price"] for r in rows if r.get("price")), None)
    # CHECK 1
    bull = sum(r["trend"] == "Bullish" for r in rows)
    bear = sum(r["trend"] == "Bearish" for r in rows)
    side = sum(r["trend"] == "Sideways" for r in rows)
    agree = max(bull, bear); direction = "Bullish" if bull >= bear else "Bearish"
    check1 = agree >= 4
    # CHECK 2
    band = 0.5 * daily_atr
    zones, near = confluence(rows, price, band)
    check2 = len(near) > 0
    gate = check1 and check2

    out = {"ticker": ticker, "pretty": pretty, "asof_utc": ctx.get("asof_utc"),
           "price": price, "daily_atr": round(daily_atr, 5), "timeframes": rows,
           "tally": {"bullish": bull, "bearish": bear, "sideways": side,
                     "agree": agree, "direction": direction},
           "check1_mtf_agreement": check1, "confluence_zones": zones, "nearest_confluence": near,
           "check2_near_confluence": check2, "gate_cleared": gate}
    json.dump(out, open("step2_mtf.json", "w"), indent=2, default=str)

    # ---- markdown ----
    L = [f"# STEP 2 - Multi-Timeframe Trend: {pretty}",
         f"_price {price} | daily ATR {round(daily_atr,5)} | as of {ctx.get('asof_utc')} UTC_\n",
         "| TF | Trend | Key Level |", "|----|-------|-----------|"]
    for r in rows:
        L.append(f"| {r['tf']} | **{r['trend']}** | {r.get('key_level')} |")
    L.append(f"\n## CHECK 1 - MTF agreement")
    L.append(f"- Bullish **{bull}** / Bearish **{bear}** / Sideways **{side}**  -> dominant **{direction}** ({agree}/6)")
    L.append(f"- {'PASS' if check1 else 'FAIL'}: >=4 of 6 agree" + ("" if check1 else " - conflicting timeframes"))
    L.append(f"\n## CHECK 2 - confluence (within 1 ATR = {round(band,5)})")
    if zones:
        for z in zones[:6]:
            tag = "  <== NEAR" if z in near else ""
            L.append(f"- `{z['level']}` from {', '.join(z['tfs'])} (wt {z['weight']}, {z['dist_atr']} ATR away){tag}")
    else:
        L.append("- no multi-TF confluence zones detected")
    L.append(f"- {'PASS' if check2 else 'FAIL'}: price near a major confluence level")
    L.append(f"\n## GATE")
    if gate:
        L.append(f"### :white_check_mark: GATE CLEARED ({direction} bias) - proceed to Step 3")
    else:
        why = []
        if not check1: why.append("no >=4/6 agreement")
        if not check2: why.append("price not at confluence")
        L.append(f"### :no_entry: GATE BLOCKED - {'; '.join(why)} - do NOT proceed to Step 3")
    open("STEP2_MTF.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP2_MTF.md | step2_mtf.json")
    sys.exit(0 if gate else 1)

if __name__ == "__main__":
    main()
