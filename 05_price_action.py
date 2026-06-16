"""STEP 5 - Price Action Structure.
Reads step4_candles.json (+ chain) and REFUSES to run unless Step-4 gate cleared.

MARKET STRUCTURE  : map HH/HL or LH/LL, classify trend, find last BOS (confirmed vs
                    fake-out) and CHOCH (first opposing BOS after a trend).
CLASSIC PATTERNS  : Double Top/Bottom (neckline + 2nd-peak volume), Head & Shoulders /
                    Inverse (measured target), Triangles (asc/desc/sym), Wedges
                    (rising/falling), Flags/Pennants (volume dry-up), Rectangles/Channels.
TRENDLINES        : >=3 touches to validate, angle noted, log-vs-linear reminder.

  CHECK: is the pattern COMPLETE (broken out, not still forming) AND (where volume
         exists) does volume confirm the breakout?

Usage:  python 05_price_action.py
Output: STEP5_STRUCTURE.md + step5_structure.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: analyse lower timeframes

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
TFS = ([("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None), ("15M", "15m", "60d", None)] if INTRADAY else
       [("Daily", "1d", "1y", None), ("4H", "60m", "730d", "4h"), ("1H", "60m", "60d", None)])
WINDOW = 70   # bars of recent geometry to analyse per TF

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

# ---------- market structure (HH/HL/LH/LL, BOS, CHOCH) -----------------------
def market_structure(df, piv, tol):
    highs = [(i, p) for i, p, t in piv if t == "H"]
    lows  = [(i, p) for i, p, t in piv if t == "L"]
    labels = []
    for j in range(1, len(highs)):
        labels.append((highs[j][0], "HH" if highs[j][1] > highs[j-1][1] else "LH", round(highs[j][1], 5)))
    for j in range(1, len(lows)):
        labels.append((lows[j][0], "HL" if lows[j][1] > lows[j-1][1] else "LL", round(lows[j][1], 5)))
    labels.sort()
    recent = [lab for _, lab, _ in labels[-4:]]
    up = recent.count("HH") + recent.count("HL"); dn = recent.count("LH") + recent.count("LL")
    trend = "uptrend" if up > dn else ("downtrend" if dn > up else "ranging")

    # last structural break: did price close beyond the prior swing extreme?
    close = df["close"].values; last = close[-1]
    prev_sh = highs[-1][1] if highs else None        # most recent confirmed swing high
    prev_sl = lows[-1][1] if lows else None
    brk = {"type": "none", "dir": None, "level": None, "status": None}
    # bullish break of the last swing high
    if prev_sh is not None and last > prev_sh:
        was_up = trend == "uptrend"
        brk = {"type": "BOS" if was_up else "CHOCH", "dir": "bull", "level": round(prev_sh, 5),
               "status": "confirmed"}
    elif prev_sl is not None and last < prev_sl:
        was_dn = trend == "downtrend"
        brk = {"type": "BOS" if was_dn else "CHOCH", "dir": "bear", "level": round(prev_sl, 5),
               "status": "confirmed"}
    else:
        # fake-out: recent bars pierced a swing extreme but price closed back inside
        look = df.tail(6)
        if prev_sh is not None and look["high"].max() > prev_sh and last < prev_sh:
            brk = {"type": "BOS/CHOCH", "dir": "bull", "level": round(prev_sh, 5), "status": "fake-out (pierced, closed back)"}
        elif prev_sl is not None and look["low"].min() < prev_sl and last > prev_sl:
            brk = {"type": "BOS/CHOCH", "dir": "bear", "level": round(prev_sl, 5), "status": "fake-out (pierced, closed back)"}
    return {"trend": trend, "labels": labels[-8:], "last_swing_high": round(prev_sh, 5) if prev_sh else None,
            "last_swing_low": round(prev_sl, 5) if prev_sl else None, "last_break": brk}

# ---------- trendline fit -----------------------------------------------------
def fit(points):
    xs = np.array([p[0] for p in points], float); ys = np.array([p[1] for p in points], float)
    if len(xs) < 2: return 0.0, ys[0] if len(ys) else 0.0
    m, b = np.polyfit(xs, ys, 1)
    return float(m), float(b)

def touches(points, m, b, tol):
    return sum(1 for x, y in points if abs(y - (m * x + b)) <= tol)

# ---------- classic chart patterns -------------------------------------------
def classic_patterns(df, piv, tol, has_vol, vavg, atr_v):
    pats = []
    highs = [(i, p) for i, p, t in piv if t == "H"]
    lows  = [(i, p) for i, p, t in piv if t == "L"]
    close = df["close"].values; last = close[-1]; n = len(df)
    def volnote(i):
        if not has_vol or np.isnan(vavg.iloc[i]) or vavg.iloc[i] <= 0: return "N/A", False
        rr = df["volume"].iloc[i] / vavg.iloc[i]; return f"{'above' if rr>=1 else 'below'} avg ({rr:.2f}x)", rr >= 1.2

    # --- Double Top / Bottom ---
    if len(highs) >= 2:
        (i1, p1), (i2, p2) = highs[-2], highs[-1]
        if abs(p1 - p2) <= tol:
            trough = min([p for i, p, t in piv if t == "L" and i1 < i < i2], default=None)
            if trough:
                complete = last < trough; vn, vok = volnote(i2)
                pats.append({"name": "Double Top", "dir": "bear", "neckline": round(trough, 5),
                             "target": round(trough - (p2 - trough), 5), "complete": complete,
                             "vol": vn + " (2nd peak)", "vol_confirms": vok and complete,
                             "status": "broke neckline" if complete else "forming (neckline intact)"})
    if len(lows) >= 2:
        (i1, p1), (i2, p2) = lows[-2], lows[-1]
        if abs(p1 - p2) <= tol:
            peak = max([p for i, p, t in piv if t == "H" and i1 < i < i2], default=None)
            if peak:
                complete = last > peak; vn, vok = volnote(i2)
                pats.append({"name": "Double Bottom", "dir": "bull", "neckline": round(peak, 5),
                             "target": round(peak + (peak - p2), 5), "complete": complete,
                             "vol": vn + " (2nd trough)", "vol_confirms": vok and complete,
                             "status": "broke neckline" if complete else "forming (neckline intact)"})

    # --- Head & Shoulders / Inverse ---
    if len(highs) >= 3:
        (ia, a), (ib, b_), (ic, c_) = highs[-3], highs[-2], highs[-1]
        if b_ > a and b_ > c_ and abs(a - c_) <= 2 * tol:
            necks = [p for i, p, t in piv if t == "L" and ia < i < ic]
            if necks:
                neck = float(np.mean(necks)); complete = last < neck; vn, vok = volnote(ic)
                pats.append({"name": "Head & Shoulders", "dir": "bear", "neckline": round(neck, 5),
                             "target": round(neck - (b_ - neck), 5), "complete": complete,
                             "vol": vn, "vol_confirms": vok and complete,
                             "status": "broke neckline" if complete else "forming"})
    if len(lows) >= 3:
        (ia, a), (ib, b_), (ic, c_) = lows[-3], lows[-2], lows[-1]
        if b_ < a and b_ < c_ and abs(a - c_) <= 2 * tol:
            necks = [p for i, p, t in piv if t == "H" and ia < i < ic]
            if necks:
                neck = float(np.mean(necks)); complete = last > neck; vn, vok = volnote(ic)
                pats.append({"name": "Inverse Head & Shoulders", "dir": "bull", "neckline": round(neck, 5),
                             "target": round(neck + (neck - b_), 5), "complete": complete,
                             "vol": vn, "vol_confirms": vok and complete,
                             "status": "broke neckline" if complete else "forming"})

    # --- Triangles / Wedges / Channels / Rectangles (trendline geometry) ---
    rh = [(i, p) for i, p in highs if i >= n - WINDOW][-4:]
    rl = [(i, p) for i, p in lows if i >= n - WINDOW][-4:]
    if len(rh) >= 2 and len(rl) >= 2:
        mh, bh = fit(rh); ml, bl = fit(rl)
        th, tl = touches(rh, mh, bh, tol), touches(rl, ml, bl, tol)
        span = max(rh[-1][0], rl[-1][0]) - min(rh[0][0], rl[0][0])
        flat = lambda m: abs(m * span) < 0.25 * atr_v
        gap0 = (mh * min(rh[0][0], rl[0][0]) + bh) - (ml * min(rh[0][0], rl[0][0]) + bl)
        gap1 = (mh * (n - 1) + bh) - (ml * (n - 1) + bl)
        converging = 0 < gap1 < 0.6 * gap0 if gap0 > 0 else False
        upper_now, lower_now = mh * (n - 1) + bh, ml * (n - 1) + bl
        name = direction = None
        if flat(mh) and ml > 0 and not flat(ml):       name, direction = "Ascending Triangle", "bull"
        elif flat(ml) and mh < 0 and not flat(mh):     name, direction = "Descending Triangle", "bear"
        elif mh < 0 and ml > 0:                          name, direction = "Symmetrical Triangle", "neutral"
        elif mh > 0 and ml > 0 and converging:           name, direction = "Rising Wedge", "bear"
        elif mh < 0 and ml < 0 and converging:           name, direction = "Falling Wedge", "bull"
        elif abs(mh - ml) < 0.3 * (abs(mh) + abs(ml) + 1e-9):
            if flat(mh): name, direction = "Rectangle / Range", "neutral"
            else:        name, direction = ("Ascending Channel" if mh > 0 else "Descending Channel"), ("bull" if mh > 0 else "bear")
        if name:
            broke_up = last > upper_now + 0.1 * atr_v; broke_dn = last < lower_now - 0.1 * atr_v
            complete = broke_up or broke_dn
            bdir = "bull" if broke_up else ("bear" if broke_dn else None)
            vn, vok = volnote(n - 1)
            valid = th >= 3 and tl >= 3
            pats.append({"name": name, "dir": direction, "breakout_dir": bdir,
                         "upper_touches": th, "lower_touches": tl,
                         "trendline_valid_3touch": valid, "complete": complete,
                         "upper": round(upper_now, 5), "lower": round(lower_now, 5),
                         "angle_high_per_bar": round(mh, 5), "angle_low_per_bar": round(ml, 5),
                         "vol": vn, "vol_confirms": vok and complete,
                         "status": ("broke out " + (bdir or "")) if complete else "still forming (inside lines)"})

    # --- Flag / Pennant (impulse + consolidation + volume dry-up) ---
    if n >= 25:
        imp = df.iloc[-25:-8]; cons = df.iloc[-8:]
        move = imp["close"].iloc[-1] - imp["close"].iloc[0]
        cons_range = cons["high"].max() - cons["low"].min()
        if abs(move) > 2 * atr_v and cons_range < 1.2 * atr_v:
            dryup = (has_vol and cons["volume"].mean() < imp["volume"].mean()) if has_vol else None
            d = "bull" if move > 0 else "bear"
            broke = (last > cons["high"].max()) if d == "bull" else (last < cons["low"].min())
            pats.append({"name": "Flag / Pennant", "dir": d, "complete": bool(broke),
                         "vol": ("dry-up: yes" if dryup else ("dry-up: no" if dryup is False else "N/A")),
                         "vol_confirms": bool(broke) and (dryup is True),
                         "status": "breakout" if broke else "consolidating (forming)"})

    # --- Cup & Handle (bullish: rounded base + shallow handle <=50% of cup) ---
    if n >= 40:
        Hh = df["high"].values; Ll = df["low"].values
        m0 = max(0, n - 120); mm = n - m0
        lr = m0 + int(np.argmax(Hh[m0:m0 + mm // 2]))           # left rim = high in first half
        bot = lr + int(np.argmin(Ll[lr:n]))                     # cup bottom after left rim
        if bot > lr + 5 and bot < n - 5:
            rr = bot + int(np.argmax(Hh[bot:n]))                # right rim = high after bottom
            left_rim, bottom, right_rim = float(Hh[lr]), float(Ll[bot]), float(Hh[rr])
            depth = left_rim - bottom
            cup_bars = rr - lr
            central = (lr + 0.20 * cup_bars) <= bot <= (lr + 0.85 * cup_bars)   # rounded, not a V-spike
            rims_match = abs(right_rim - left_rim) <= 0.06 * left_rim
            if depth > 0 and cup_bars >= 18 and rr < n - 1 and central and rims_match:
                h_low = float(Ll[rr:n].min()); handle_depth = right_rim - h_low
                if handle_depth <= 0.5 * depth:                 # shallow handle
                    pivot = right_rim; complete = last > pivot
                    vn, vok = volnote(n - 1)
                    pats.append({"name": "Cup & Handle", "dir": "bull", "neckline": round(pivot, 5),
                                 "target": round(pivot + depth, 5), "complete": bool(complete),
                                 "cup_depth": round(depth, 5), "handle_depth": round(handle_depth, 5),
                                 "vol": vn, "vol_confirms": vok and complete,
                                 "status": "breakout (handle done)" if complete else "forming (in handle)"})
    return pats

# ---------- main --------------------------------------------------------------
def main():
    try:
        s4 = json.load(open("step4_candles.json")); s3 = json.load(open("step3_indicators.json"))
    except Exception:
        print("[FATAL] step3/step4 json missing - run Steps 3-4 first. GATE: BLOCKED"); sys.exit(2)
    if not s4.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-4 gate NOT cleared. GATE: BLOCKED"); sys.exit(2)

    ticker = s4["ticker"]; pretty = s4["pretty"]; bias = s3["bias"]; bull_bias = bias == "Bullish"
    print(f"[STEP5] {pretty} ({ticker}) | bias {bias}")

    h1 = None; structures = {}; all_pats = []
    for label, interval, rng, rule in TFS:
        if rule == "4h":
            if h1 is None: h1 = ohlc(ticker, "730d", "60m")
            df = resample(h1, rule) if h1 is not None else None
        elif label == "1H":
            df = h1 if h1 is not None else ohlc(ticker, rng, interval)
        else:
            df = ohlc(ticker, rng, interval)
        if df is None or len(df) < 30: continue
        a = atr(df); tol = 0.5 * a; piv = pivots(df)
        has_vol = df["volume"].notna().sum() > len(df) * 0.5 and float(df["volume"].fillna(0).sum()) > 0
        vavg = df["volume"].rolling(20).mean()
        # volume confirmation of the breaking candle (for BOS); ratio of last closed-ish bar
        last_ratio = float(df["volume"].iloc[-1] / vavg.iloc[-1]) if (has_vol and not np.isnan(vavg.iloc[-1]) and vavg.iloc[-1] > 0) else None
        ms = market_structure(df, piv, tol); structures[label] = ms
        b = ms["last_break"]
        b["vol_na"] = not has_vol
        b["vol_confirms"] = bool(has_vol and last_ratio is not None and last_ratio >= 1.2)
        b["vol"] = (f"{last_ratio:.2f}x" if last_ratio is not None else "N/A")
        print(f"  {label:6s} -> {ms['trend']:9s} | break: {b['type']} {b['dir'] or ''} {b['status'] or ''} (vol {b['vol']})")
        for p in classic_patterns(df, piv, tol, has_vol, vavg, a):
            p["tf"] = label; p["vol_na"] = not has_vol; all_pats.append(p)

    # ---- assemble signals & gate ----
    def aligns(d): return (d == "bull") == bull_bias
    # 1) confirmed BOS aligned with bias (continuation) is a structural green light
    bos_signals = [{"tf": tf, **s["last_break"]} for tf, s in structures.items()
                   if s["last_break"]["status"] == "confirmed" and aligns(s["last_break"]["dir"])]
    # 2) complete classic patterns aligned with bias
    complete_aligned = [p for p in all_pats if p.get("complete") and p["dir"] != "neutral" and aligns(p["dir"])]
    # also: a complete pattern whose *breakout* direction aligns (triangles/ranges)
    complete_aligned += [p for p in all_pats if p.get("complete") and p.get("breakout_dir")
                         and aligns(p["breakout_dir"]) and p not in complete_aligned]

    # volume rule (faithful to the brief): where volume exists, the breakout MUST be confirmed;
    # where the feed has no volume (FX =X), completeness alone suffices.
    def vol_ok(sig): return bool(sig.get("vol_na")) or bool(sig.get("vol_confirms"))
    primary = None
    for cand in complete_aligned + bos_signals:
        if vol_ok(cand): primary = cand; break
    forming = [p for p in all_pats if not p.get("complete")]
    check = primary is not None
    # is there at least a completed pattern/BOS even if volume failed? (for messaging)
    any_complete_aligned = bool(complete_aligned or bos_signals)

    out = {"ticker": ticker, "pretty": pretty, "bias": bias, "structures": structures,
           "patterns": all_pats, "confirmed_bos_aligned": bos_signals,
           "complete_aligned_patterns": complete_aligned, "forming_patterns": forming,
           "primary_signal": primary, "scale_note": "use LOG scale for Weekly/Monthly; this analysis is linear (intraday/Daily)",
           "check_complete_and_volume_confirmed": check, "gate_cleared": check}
    json.dump(out, open("step5_structure.json", "w"), indent=2, default=str)

    # ---- markdown ----
    L = [f"# STEP 5 - Price Action Structure: {pretty}", f"_bias **{bias}**_\n", "## Market Structure"]
    for tf, s in structures.items():
        b = s["last_break"]
        L.append(f"- **{tf}**: {s['trend']} | swings: {' '.join(l for _,l,_ in s['labels'])} | "
                 f"last break: **{b['type']} {b['dir'] or ''}** @ {b['level']} ({b['status']})")
    L.append("\n## Chart Patterns")
    if all_pats:
        L.append("| TF | Pattern | Dir | Status | Target/Neckline | Touches | Volume |")
        L.append("|----|---------|-----|--------|-----------------|---------|--------|")
        for p in all_pats:
            tgt = p.get("target") or p.get("neckline") or f"U {p.get('upper','-')}/L {p.get('lower','-')}"
            tch = f"{p.get('upper_touches','-')}/{p.get('lower_touches','-')}" + (" (valid)" if p.get("trendline_valid_3touch") else "")
            L.append(f"| {p['tf']} | {p['name']} | {p['dir']} | {p['status']} | {tgt} | {tch} | {p.get('vol','-')} |")
    else:
        L.append("- no classic chart patterns detected in recent geometry")
    L.append(f"\n_trendline rule: >=3 touches to validate; steep angles break faster. {out['scale_note']}_")
    L.append("\n## CHECK - pattern complete AND volume-confirmed breakout")
    if check:
        nm = primary.get("name", f"{primary.get('type')} {primary.get('dir')}")
        L.append(f"- primary signal: **{nm}** on {primary.get('tf')} ({primary.get('status')}), "
                 f"volume {primary.get('vol', 'N/A')}")
        L.append(f"\n### :white_check_mark: GATE CLEARED - complete, volume-confirmed structure aligned with {bias} - proceed to Step 6")
    else:
        why = "completed but volume did NOT confirm" if any_complete_aligned else "no completed aligned pattern/BOS (still forming or counter-bias)"
        L.append(f"- {why}")
        if forming: L.append(f"- {len(forming)} pattern(s) still forming - wait for breakout + volume")
        L.append(f"\n### :no_entry: GATE BLOCKED - {why} - do NOT proceed to Step 6")
    open("STEP5_STRUCTURE.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP5_STRUCTURE.md | step5_structure.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
