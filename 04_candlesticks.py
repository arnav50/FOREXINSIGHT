"""STEP 4 - Candlestick Pattern Analysis.
Reads step3_indicators.json (+ step2_mtf.json for structure levels) and REFUSES to
run unless Step-3 gate cleared. Scans recent candles across TFs for reversal &
continuation patterns, but only flags them as actionable when they sit AT A KEY
STRUCTURE LEVEL (not mid-range / open space).

For each pattern found: name, timeframe, exact price level, volume vs average,
confluence with the Step-2/3 directional bias.

  CHECK: at least one detected pattern is AT a structure level (not open space).

Usage:  python 04_candlesticks.py
Output: STEP4_CANDLES.md + step4_candles.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: scan lower timeframes

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
SCAN = ([("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None),
         ("15M", "15m", "60d", None), ("5M", "5m", "30d", None)] if INTRADAY else
        [("Daily", "1d", "1y", None), ("4H", "60m", "730d", "4h"),
         ("1H", "60m", "60d", None), ("15M", "15m", "60d", None)])
WIN = 6  # only patterns whose final candle is within the last WIN bars are actionable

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

def atr(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1/n, adjust=False).mean().iloc[-1])

def rsi(c, n=14):
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))

# ---------- pattern detection -------------------------------------------------
def detect(df):
    """Return [{name, kind, dir, i}] for patterns whose final candle i is in the last WIN bars."""
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    n = len(df)
    body = np.abs(c - o); rng = (h - l); rng_safe = np.where(rng == 0, 1e-12, rng)
    uw = h - np.maximum(o, c); lw = np.minimum(o, c) - l
    bull = c > o; bear = o > c
    tol = 0.1 * atr(df)                                   # tweezer / gap equality tolerance
    found = []
    lo_i = max(4, n - WIN)
    def add(name, kind, d, i): found.append({"name": name, "kind": kind, "dir": d, "i": int(i)})

    for i in range(lo_i, n):
        b, r = body[i], rng_safe[i]
        # --- single-candle ---
        if lw[i] >= 2 * b and uw[i] <= b and b <= 0.45 * r:
            add("Hammer / Bullish Pin Bar", "reversal", "bull", i)
        if uw[i] >= 2 * b and lw[i] <= b and b <= 0.45 * r:
            add("Shooting Star / Bearish Pin Bar", "reversal", "bear", i)
        if b <= 0.1 * r:                                  # doji family
            if lw[i] >= 0.6 * r and uw[i] <= 0.15 * r: add("Dragonfly Doji", "reversal", "bull", i)
            elif uw[i] >= 0.6 * r and lw[i] <= 0.15 * r: add("Gravestone Doji", "reversal", "bear", i)
            elif uw[i] >= 0.3 * r and lw[i] >= 0.3 * r:  add("Long-legged Doji", "reversal", "neutral", i)
            else: add("Doji", "reversal", "neutral", i)
        if b >= 0.9 * r and (uw[i] + lw[i]) <= 0.1 * r:
            add("Marubozu", "continuation", "bull" if bull[i] else "bear", i)
        # --- two-candle ---
        if i >= 1:
            if bear[i-1] and bull[i] and c[i] >= o[i-1] and o[i] <= c[i-1] and body[i] > body[i-1]:
                add("Bullish Engulfing", "reversal", "bull", i)
            if bull[i-1] and bear[i] and o[i] >= c[i-1] and c[i] <= o[i-1] and body[i] > body[i-1]:
                add("Bearish Engulfing", "reversal", "bear", i)
            # harami: small body inside prior large body
            if body[i] < 0.6 * body[i-1] and max(o[i], c[i]) <= max(o[i-1], c[i-1]) and min(o[i], c[i]) >= min(o[i-1], c[i-1]):
                add("Harami (inside)", "reversal", "bull" if bear[i-1] else "bear", i)
            if abs(h[i] - h[i-1]) <= tol and bull[i-1] and bear[i]:   # up then down, matched highs
                add("Tweezer Top", "reversal", "bear", i)
            if abs(l[i] - l[i-1]) <= tol and bear[i-1] and bull[i]:   # down then up, matched lows
                add("Tweezer Bottom", "reversal", "bull", i)
        # --- three-candle ---
        if i >= 2:
            big1 = body[i-2] > 0.6 * rng_safe[i-2]
            small2 = body[i-1] <= 0.5 * body[i-2] + 1e-12
            if big1 and bear[i-2] and small2 and bull[i] and c[i] > (o[i-2] + c[i-2]) / 2 and max(o[i-1], c[i-1]) < c[i-2]:
                add("Morning Star", "reversal", "bull", i)
            if big1 and bull[i-2] and small2 and bear[i] and c[i] < (o[i-2] + c[i-2]) / 2 and min(o[i-1], c[i-1]) > c[i-2]:
                add("Evening Star", "reversal", "bear", i)
            if all(bull[i-2:i+1]) and c[i] > c[i-1] > c[i-2] and o[i] < c[i-1] and o[i-1] < c[i-2] and \
               all(uw[j] <= 0.3 * max(body[j], 1e-9) for j in (i-2, i-1, i)):
                add("Three White Soldiers", "continuation", "bull", i)
            if all(bear[i-2:i+1]) and c[i] < c[i-1] < c[i-2] and o[i] > c[i-1] and o[i-1] > c[i-2] and \
               all(lw[j] <= 0.3 * max(body[j], 1e-9) for j in (i-2, i-1, i)):
                add("Three Black Crows", "continuation", "bear", i)
            # tasuki gap (continuation)
            if bull[i-2] and bull[i-1] and o[i-1] > c[i-2] and bear[i] and o[i] < c[i-1] and o[i] > o[i-1] and c[i] > c[i-2]:
                add("Upside Tasuki Gap", "continuation", "bull", i)
            if bear[i-2] and bear[i-1] and o[i-1] < c[i-2] and bull[i] and o[i] > c[i-1] and o[i] < o[i-1] and c[i] < c[i-2]:
                add("Downside Tasuki Gap", "continuation", "bear", i)
        # --- five-candle three-methods ---
        if i >= 4:
            hi1, lo1 = h[i-4], l[i-4]
            mid_in = all(lo1 <= h[j] and h[j] <= hi1 and lo1 <= l[j] and l[j] <= hi1 for j in (i-3, i-2, i-1))
            if bull[i-4] and body[i-4] > 0.6 * rng_safe[i-4] and mid_in and all(body[j] < body[i-4] for j in (i-3, i-2, i-1)) \
               and bull[i] and c[i] > c[i-4]:
                add("Rising Three Methods", "continuation", "bull", i)
            if bear[i-4] and body[i-4] > 0.6 * rng_safe[i-4] and mid_in and all(body[j] < body[i-4] for j in (i-3, i-2, i-1)) \
               and bear[i] and c[i] < c[i-4]:
                add("Falling Three Methods", "continuation", "bear", i)
    return found

# ---------- key levels (structure) -------------------------------------------
def key_levels(s2):
    levels = []
    for z in s2.get("confluence_zones", []):
        levels.append((float(z["level"]), f"MTF confluence ({'/'.join(z['tfs'])})"))
    for r in s2.get("timeframes", []):
        for key, lab in (("support", "support"), ("resistance", "resistance"), ("event_level", "BOS/CHOCH")):
            v = r.get(key)
            if v: levels.append((float(v), f"{r['tf']} {lab}"))
    # dedupe near-identical levels
    levels.sort(); out = []
    for lv, lab in levels:
        if out and abs(lv - out[-1][0]) / max(abs(lv), 1e-9) < 0.0005:
            out[-1] = (out[-1][0], out[-1][1] + " + " + lab)
        else:
            out.append((lv, lab))
    return out

def nearest_level(low, high, levels, tol):
    """Is any structure level inside the candle range (+/- tol)? Return (level, label, dist) or None."""
    best = None
    for lv, lab in levels:
        if low - tol <= lv <= high + tol:
            d = 0.0 if low <= lv <= high else min(abs(lv - low), abs(lv - high))
            if best is None or d < best[2]: best = (lv, lab, d)
    return best

# ---------- main --------------------------------------------------------------
def main():
    try:
        s3 = json.load(open("step3_indicators.json")); s2 = json.load(open("step2_mtf.json"))
    except Exception:
        print("[FATAL] step2/step3 json missing - run Steps 2-3 first. GATE: BLOCKED"); sys.exit(2)
    if not s3.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-3 gate NOT cleared - resolve Step 3 before Step 4. GATE: BLOCKED"); sys.exit(2)

    ticker = s3["ticker"]; pretty = s3["pretty"]; bias = s3["bias"]; bull_bias = bias == "Bullish"
    aligned_n = s3.get("aligned"); print(f"[STEP4] {pretty} ({ticker}) | bias {bias} | {aligned_n} indicators aligned")
    levels = key_levels(s2)
    if not levels:
        print("[FATAL] no structure levels from Step 2. GATE: BLOCKED"); sys.exit(2)

    h1 = None; results = []
    for label, interval, rng, rule in SCAN:
        if rule == "4h":
            if h1 is None: h1 = ohlc(ticker, "730d", "60m")
            df = resample(h1, rule) if h1 is not None else None
        elif label == "1H":
            df = h1 if h1 is not None else ohlc(ticker, rng, interval)
        else:
            df = ohlc(ticker, rng, interval)
        if df is None or len(df) < 30:
            print(f"  {label:6s} -> no data"); continue
        tf_atr = atr(df); tol = 0.15 * tf_atr            # candle must TOUCH the level (tight buffer)
        has_vol = df["volume"].notna().sum() > len(df) * 0.5 and float(df["volume"].fillna(0).sum()) > 0
        vavg = df["volume"].rolling(20).mean()
        r_ind = rsi(df["close"])
        o, hh, ll, cc = (df[k].values for k in ("open", "high", "low", "close"))
        for p in detect(df):
            i = p["i"]
            at = nearest_level(ll[i], hh[i], levels, tol)
            vol_state = "N/A"
            if has_vol and not np.isnan(vavg.iloc[i]) and vavg.iloc[i] > 0:
                ratio = df["volume"].iloc[i] / vavg.iloc[i]
                vol_state = f"{'above' if ratio >= 1 else 'below'} avg ({ratio:.2f}x)"
            dir_match = (p["dir"] == "bull" and bull_bias) or (p["dir"] == "bear" and not bull_bias)
            conf = ("aligns bias" if dir_match else ("counter-bias" if p["dir"] != "neutral" else "indecision")) \
                   + f"; RSI {round(float(r_ind.iloc[i]),1)}; {aligned_n} S3 indicators aligned"
            results.append({"tf": label, "pattern": p["name"], "kind": p["kind"], "dir": p["dir"],
                            "when": str(df["date"].iloc[i]), "price": round(float(cc[i]), 5),
                            "candle_range": [round(float(ll[i]), 5), round(float(hh[i]), 5)],
                            "at_structure": at is not None,
                            "level": (round(at[0], 5) if at else None), "level_label": (at[1] if at else None),
                            "volume": vol_state, "confluence": conf,
                            "vol_confirms": (has_vol and "above" in vol_state)})
        nfound = sum(1 for x in results if x["tf"] == label)
        print(f"  {label:6s} -> {nfound} pattern(s)")

    def aligns(r): return r["dir"] != "neutral" and (r["dir"] == "bull") == bull_bias
    at_struct = [r for r in results if r["at_structure"]]
    open_space = [r for r in results if not r["at_structure"]]
    aligned_at_struct = [r for r in at_struct if aligns(r)]
    counter_at_struct = [r for r in at_struct if not aligns(r) and r["dir"] != "neutral"]
    # actionable trigger: bias-aligned, at structure, volume-confirmed first
    actionable = sorted(aligned_at_struct, key=lambda r: not r["vol_confirms"])
    check = len(aligned_at_struct) > 0                   # need an aligned trigger AT structure, not just any pattern

    out = {"ticker": ticker, "pretty": pretty, "bias": bias, "structure_levels": [{"level": round(lv,5), "label": lab} for lv, lab in levels],
           "aligned_triggers_at_structure": actionable, "counter_bias_warnings": counter_at_struct,
           "patterns_open_space": open_space, "check_aligned_trigger_at_structure": check, "gate_cleared": check}
    json.dump(out, open("step4_candles.json", "w"), indent=2, default=str)

    # ---- markdown ----
    L = [f"# STEP 4 - Candlestick Patterns: {pretty}",
         f"_bias **{bias}** | {len(actionable)} aligned trigger(s) at structure | {len(counter_at_struct)} counter-bias warning(s) | {len(open_space)} in open space_\n"]
    if actionable:
        L += [f"## Aligned {bias} triggers AT structure", "| TF | Pattern | Type | Price | Level (label) | Volume | Confluence |",
              "|----|---------|------|-------|---------------|--------|------------|"]
        for r in actionable[:15]:
            L.append(f"| {r['tf']} | {r['pattern']} | {r['kind']} | {r['price']} | {r['level']} ({r['level_label']}) | {r['volume']} | {r['confluence']} |")
    else:
        L.append(f"## Aligned {bias} triggers AT structure\n- none - no bias-aligned candle trigger at a key level")
    if counter_at_struct:
        L += ["\n## :warning: Counter-bias patterns AT structure (caution - possible reversal against bias)",
              "| TF | Pattern | Dir | Price | Level |", "|----|---------|-----|-------|-------|"]
        for r in counter_at_struct[:10]:
            L.append(f"| {r['tf']} | {r['pattern']} | {r['dir']} | {r['price']} | {r['level']} ({r['level_label']}) |")
    if open_space:
        L.append(f"\n## Open-space patterns (ignored - not at structure): {len(open_space)}")
    L.append("\n## CHECK - bias-aligned pattern at a structure level (not open space)")
    if check:
        top = actionable[0]
        L.append(f"- top trigger: **{top['pattern']}** on {top['tf']} @ {top['level']} ({top['level_label']}), volume {top['volume']}")
        if counter_at_struct:
            L.append(f"- :warning: note {len(counter_at_struct)} counter-bias pattern(s) also at structure - confirm before entry")
        L.append(f"\n### :white_check_mark: GATE CLEARED - aligned candle trigger at structure - proceed to Step 5")
    else:
        L.append(f"\n### :no_entry: GATE BLOCKED - no bias-aligned pattern at a structure level - do NOT proceed to Step 5")
    open("STEP4_CANDLES.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP4_CANDLES.md | step4_candles.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
