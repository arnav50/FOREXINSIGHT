"""STEP 6 - Supply & Demand Zone Analysis.
Reads step5_structure.json (+ chain) and REFUSES to run unless Step-5 gate cleared.

ZONES        : built from a strong impulse (displacement) candle.
               Demand = origin candle body-bottom -> wick-bottom (buy).
               Supply = origin candle body-top   -> wick-top   (sell).
               Classified Fresh (untested) / Tested once / Mitigated (price returned fully).
FVG / IMBALANCE: 3-candle gap where candle 1 & candle 3 do not overlap (bull vs bear).
SCORING (1-5):  +1 originates at a major-TF level | +2 fresh/untested
               +1 confirmed by FVG or liquidity sweep | +1 aligned with HTF trend.
               Only trade zones scoring 4 or 5.

  CHECK: is price approaching a FRESH, high-scoring (>=4) zone RIGHT NOW?

Usage:  python 06_zones.py
Output: STEP6_ZONES.md + step6_zones.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: map zones on lower timeframes

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
TFS = ([("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None), ("15M", "15m", "60d", None)] if INTRADAY else
       [("Daily", "1d", "1y", None), ("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None)])
WINDOW = 80
IMPULSE_K = 1.3   # displacement candle body must exceed this * ATR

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

# ---------- FVG (imbalance) ---------------------------------------------------
def find_fvgs(df):
    """3-candle gaps: bullish if low[i] > high[i-2]; bearish if high[i] < low[i-2]. Mid candle = i-1."""
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    n = len(df); out = []
    later_lo = df["low"].values; later_hi = df["high"].values
    for i in range(2, n):
        if l[i] > h[i-2]:
            lo, hi = h[i-2], l[i]
            filled = bool(np.any(later_lo[i+1:] <= lo)) if i + 1 < n else False
            out.append({"type": "bull", "lo": float(lo), "hi": float(hi), "mid": i-1, "filled": filled})
        elif h[i] < l[i-2]:
            lo, hi = h[i], l[i-2]
            filled = bool(np.any(later_hi[i+1:] >= hi)) if i + 1 < n else False
            out.append({"type": "bear", "lo": float(lo), "hi": float(hi), "mid": i-1, "filled": filled})
    return out

# ---------- structure levels from Step 2 -------------------------------------
def structure_levels(s2):
    lv = []
    for z in s2.get("confluence_zones", []): lv.append(float(z["level"]))
    for r in s2.get("timeframes", []):
        for k in ("support", "resistance", "event_level"):
            if r.get(k): lv.append(float(r[k]))
    return lv

# ---------- zone detection ----------------------------------------------------
def find_zones(df, tf, a, fvgs, struct_lv, bull_bias):
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    n = len(df); body = np.abs(c - o); tol = 0.5 * a
    zones = []
    lo_i = max(6, n - WINDOW)
    for i in range(lo_i, n - 1):                          # need bars after origin to classify
        strong = body[i] >= IMPULSE_K * a
        if not strong: continue
        bull = c[i] > o[i]
        if bull:
            z_lo, z_hi, kind, zdir = float(l[i]), float(min(o[i], c[i])), "Demand", "bull"
        else:
            z_lo, z_hi, kind, zdir = float(max(o[i], c[i])), float(h[i]), "Supply", "bear"
        # classify fresh / tested / mitigated using bars AFTER the origin candle
        after_lo, after_hi, after_c = l[i+1:], h[i+1:], c[i+1:]
        touched = np.any((after_hi >= z_lo) & (after_lo <= z_hi))       # re-entered zone band
        if zdir == "bull":
            mitigated = bool(np.any(after_c < z_lo))                    # closed fully below demand
        else:
            mitigated = bool(np.any(after_c > z_hi))                    # closed fully above supply
        # count distinct re-entries (rough): transitions into the band
        inband = (after_hi >= z_lo) & (after_lo <= z_hi)
        entries = int(np.sum(inband[1:] & ~inband[:-1])) + (1 if (len(inband) and inband[0]) else 0)
        state = "Mitigated" if mitigated else ("Fresh" if entries == 0 else ("Tested once" if entries == 1 else "Tested x%d" % entries))
        fresh = state == "Fresh"
        # FVG / sweep confirmation
        has_fvg = any(f["type"] == zdir and i - 1 <= f["mid"] <= i + 1 for f in fvgs)
        if zdir == "bull":
            sweep = bool(l[i] < np.min(l[max(0, i-6):i]) and c[i] > o[i]) if i >= 1 else False
        else:
            sweep = bool(h[i] > np.max(h[max(0, i-6):i]) and c[i] < o[i]) if i >= 1 else False
        # scoring
        major = any(abs(((z_lo + z_hi) / 2) - L) <= tol for L in struct_lv)
        htf_aligned = (zdir == "bull") == bull_bias
        score = (1 if major else 0) + (2 if fresh else 0) + (1 if (has_fvg or sweep) else 0) + (1 if htf_aligned else 0)
        zones.append({"tf": tf, "kind": kind, "dir": zdir, "low": round(z_lo, 5), "high": round(z_hi, 5),
                      "origin": str(df["date"].iloc[i]), "state": state, "fresh": fresh,
                      "fvg": has_fvg, "sweep": sweep, "major_level": major, "htf_aligned": htf_aligned,
                      "score": score, "_mid": (z_lo + z_hi) / 2, "_atr": a})
    return zones

# ---------- main --------------------------------------------------------------
def main():
    try:
        s5 = json.load(open("step5_structure.json")); s3 = json.load(open("step3_indicators.json"))
        s2 = json.load(open("step2_mtf.json"))
    except Exception:
        print("[FATAL] step2/3/5 json missing - run prior steps. GATE: BLOCKED"); sys.exit(2)
    if not s5.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-5 gate NOT cleared. GATE: BLOCKED"); sys.exit(2)

    ticker = s5["ticker"]; pretty = s5["pretty"]; bias = s3["bias"]; bull_bias = bias == "Bullish"
    print(f"[STEP6] {pretty} ({ticker}) | bias {bias}")
    struct_lv = structure_levels(s2)

    h1 = None; all_zones = []; all_fvgs = []; price = None
    for label, interval, rng, rule in TFS:
        if rule == "4h":
            if h1 is None: h1 = ohlc(ticker, "730d", "60m")
            df = resample(h1, rule) if h1 is not None else None
        elif label == "1H":
            df = h1 if h1 is not None else ohlc(ticker, rng, interval)
        else:
            df = ohlc(ticker, rng, interval)
        if df is None or len(df) < 30: continue
        if label == "1H" or price is None: price = float(df["close"].iloc[-1])
        a = atr(df); fvgs = find_fvgs(df.tail(WINDOW).reset_index(drop=True))
        # recompute FVG mids on full-index frame for zone matching
        fvgs_full = find_fvgs(df)
        zones = find_zones(df, label, a, fvgs_full, struct_lv, bull_bias)
        all_zones += zones
        # keep recent unfilled FVGs for reporting
        for f in fvgs_full[-12:]:
            if not f["filled"]:
                all_fvgs.append({"tf": label, **{k: f[k] for k in ("type", "lo", "hi")}, "status": "open"})
        print(f"  {label:6s} -> {len(zones)} zone(s), {sum(1 for f in fvgs_full if not f['filled'])} open FVG(s)")

    # ---- approaching-now logic ----
    def approaching(z):
        a = z["_atr"]; mid = z["_mid"]
        if z["dir"] == "bull":     # demand below price: approaching if price within 1 ATR above the zone, or inside
            return (z["low"] - 0.15 * a) <= price <= (z["high"] + a)
        else:                      # supply above price: approaching if price within 1 ATR below, or inside
            return (z["low"] - a) <= price <= (z["high"] + 0.15 * a)
    for z in all_zones:
        z["approaching_now"] = approaching(z)
        z["distance_atr"] = round(abs(price - z["_mid"]) / z["_atr"], 2)

    tradeable = [z for z in all_zones if z["score"] >= 4]                      # only trade 4-5
    aligned_tradeable = [z for z in tradeable if z["htf_aligned"]]
    # gate: a FRESH, score>=4, HTF-aligned zone that price is approaching RIGHT NOW
    triggers = sorted([z for z in aligned_tradeable if z["fresh"] and z["approaching_now"]],
                      key=lambda z: (-z["score"], z["distance_atr"]))
    check = len(triggers) > 0

    for z in all_zones: [z.pop(k, None) for k in ("_mid", "_atr")]
    out = {"ticker": ticker, "pretty": pretty, "bias": bias, "price": price,
           "zones": sorted(all_zones, key=lambda z: (-z["score"], z["distance_atr"])),
           "open_fvgs": all_fvgs, "tradeable_zones_4_5": tradeable,
           "approaching_triggers": triggers, "check_approaching_fresh_high_zone": check, "gate_cleared": check}
    json.dump(out, open("step6_zones.json", "w"), indent=2, default=str)

    # ---- markdown ----
    L = [f"# STEP 6 - Supply & Demand Zones: {pretty}", f"_bias **{bias}** | price {price}_\n", "## Zones (sorted by score)",
         "| TF | Type | Range | State | Score | FVG | Sweep | MajorLvl | Aligned | Dist(ATR) | Approaching |",
         "|----|------|-------|-------|:-----:|:---:|:-----:|:--------:|:-------:|:---------:|:-----------:|"]
    for z in sorted(all_zones, key=lambda z: (-z["score"], z["distance_atr"]))[:18]:
        yn = lambda b: "Y" if b else "-"
        L.append(f"| {z['tf']} | {z['kind']} | {z['low']}-{z['high']} | {z['state']} | **{z['score']}** | "
                 f"{yn(z['fvg'])} | {yn(z['sweep'])} | {yn(z['major_level'])} | {yn(z['htf_aligned'])} | "
                 f"{z['distance_atr']} | {yn(z['approaching_now'])} |")
    if all_fvgs:
        L.append("\n## Open FVGs (price magnetically drawn to fill)")
        for f in all_fvgs[:10]:
            L.append(f"- {f['tf']} {f['type']} FVG {round(f['lo'],5)}-{round(f['hi'],5)}")
    L.append("\n## CHECK - price approaching a fresh, high-scoring (>=4) zone now")
    L.append(f"- tradeable zones (score>=4): {len(tradeable)} | aligned & fresh & approaching now: {len(triggers)}")
    if check:
        t = triggers[0]
        L.append(f"- trigger: **{t['kind']} zone {t['low']}-{t['high']}** on {t['tf']}, score {t['score']}, {t['distance_atr']} ATR away")
        L.append(f"\n### :white_check_mark: GATE CLEARED - fresh score-{t['score']} {t['kind'].lower()} zone in play - proceed to Step 7")
    else:
        if aligned_tradeable:
            L.append(f"- {len(aligned_tradeable)} high-score aligned zone(s) exist but price is NOT approaching one right now (wait for price to reach it)")
        else:
            L.append("- no fresh, high-scoring, bias-aligned zone available")
        L.append(f"\n### :no_entry: GATE BLOCKED - no fresh high-score zone being approached now - do NOT proceed to Step 7")
    open("STEP6_ZONES.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP6_ZONES.md | step6_zones.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
