"""STEP 9 - Gann Theory Analysis.
Reads step8_vcp.json (+ chain) and REFUSES to run unless Step-8 gate cleared.

GANN ANGLES : 1x1 (45deg, balance), 2x1 (strong bull), 1x2 (weak), plus 4x1/3x1/1x3/1x4,
              drawn FROM the most recent major high AND major low. Slope unit = ATR per bar
              (Gann price-per-time scaling, documented).
SQUARE OF 9 : cardinal (90deg) & ordinal (45deg) levels around current price = S/R.
GANN FAN    : from the major swing low (bull) / high (bear); which angle price rests on.
TIME CYCLES : 30/45/60/90/120/144/180/270/360 calendar days from the last major pivot.
SEASONAL    : commodity/Gold Q1 & Q4 tendencies (informational).

  CHECK: does price align with a Gann ANGLE *and* a Gann TIME CYCLE simultaneously?
         (Gann's time = price confluence.)

Usage:  python 09_gann.py
Output: STEP9_GANN.md + step9_gann.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, datetime as dt, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: anchor Gann on 1H swings

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
LOOKBACK = 252                       # ~1y of daily bars to locate the major high/low
CYCLES = [30, 45, 60, 90, 120, 144, 180, 270, 360]
RATIOS = {"4x1": 4, "3x1": 3, "2x1": 2, "1x1": 1, "1x2": 0.5, "1x3": 1/3, "1x4": 0.25}
ANGLE_TOL_ATR = 0.5                  # price within this * ATR of an angle line = "on the angle"
CYCLE_WIN = 3                        # +/- calendar days around a cycle turn = "at the cycle"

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

# ---------- Square of 9 -------------------------------------------------------
def square_of_9(price):
    sq = np.sqrt(price); out = {"cardinal": [], "ordinal": []}
    for deg in (45, 90, 135, 180, 225, 270, 315, 360):
        frac = deg / 180.0                                   # 360deg = +2 on sqrt
        up = (sq + frac) ** 2; dn = (sq - frac) ** 2 if sq > frac else None
        bucket = "cardinal" if deg % 90 == 0 else "ordinal"
        out[bucket].append({"deg": deg, "resistance": round(up, 4),
                            "support": (round(dn, 4) if dn else None)})
    return out

def sq9_angle(v):
    """Angular position of a value on the Square of 9 wheel (0-360deg); one turn = +2 on sqrt."""
    if v is None or v <= 0: return None
    s = np.sqrt(v)
    return float(((s / 2.0) % 1.0) * 360.0)

def next_square_date(price, pivot_date, now):
    """Time=price: the next date whose days-from-pivot lands on the SAME Sq9 radial as price."""
    pa = sq9_angle(price); frac = pa / 360.0
    days_now = max(1, (now - pivot_date).days)
    base = np.sqrt(days_now) / 2.0
    k = int(np.floor(base - frac)) + 1
    while (2 * (k + frac)) ** 2 < days_now: k += 1
    days_target = (2 * (k + frac)) ** 2
    return pivot_date + pd.Timedelta(days=int(round(days_target))), int(round(days_target))

# ---------- main --------------------------------------------------------------
def main():
    try:
        s8 = json.load(open("step8_vcp.json")); s3 = json.load(open("step3_indicators.json"))
    except Exception:
        print("[FATAL] step3/step8 json missing - run prior steps. GATE: BLOCKED"); sys.exit(2)
    if not s8.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-8 gate NOT cleared. GATE: BLOCKED"); sys.exit(2)

    ticker = s8["ticker"]; pretty = s8["pretty"]; bias = s3["bias"]; bull = bias == "Bullish"
    cls = s8.get("asset_class", "STOCK")
    print(f"[STEP9] {pretty} ({ticker}) | class {cls} | bias {bias}")

    df = ohlc(ticker, "60d", "60m") if INTRADAY else ohlc(ticker, "2y", "1d")
    if df is None or len(df) < 60:
        print("[FATAL] insufficient price data for Gann. GATE: BLOCKED"); sys.exit(2)
    a = atr(df); n = len(df); price = float(df["close"].iloc[-1]); now = df["date"].iloc[-1]
    seg = df.iloc[max(0, n - LOOKBACK):]
    hi_idx = int(seg["high"].idxmax()); lo_idx = int(seg["low"].idxmin())
    major_high = float(df["high"].iloc[hi_idx]); major_low = float(df["low"].iloc[lo_idx])
    high_date = df["date"].iloc[hi_idx]; low_date = df["date"].iloc[lo_idx]
    # Gann scaling: calibrate the 1x1 so the PRIMARY SWING itself is the 45deg line
    # (price range / bars between the major high & low). ATR-as-unit makes angles absurdly steep.
    unit = abs(major_high - major_low) / max(1, abs(hi_idx - lo_idx))

    # ---- angles from major low (up) and major high (down) ----
    def angle_val(anchor, anchor_idx, ratio, up):
        return anchor + (1 if up else -1) * ratio * unit * (n - 1 - anchor_idx)
    up_angles = {k: round(angle_val(major_low, lo_idx, r, True), 5) for k, r in RATIOS.items()}
    dn_angles = {k: round(angle_val(major_high, hi_idx, r, False), 5) for k, r in RATIOS.items()}
    # position vs 1x1 (the balance line)
    pos_low_1x1 = "above" if price > up_angles["1x1"] else "below"
    pos_high_1x1 = "above" if price > dn_angles["1x1"] else "below"

    # nearest angle (from both anchors) and on-angle test
    all_angles = [("low " + k, v) for k, v in up_angles.items()] + [("high " + k, v) for k, v in dn_angles.items()]
    nearest = min(all_angles, key=lambda kv: abs(price - kv[1]))
    on_angle = abs(price - nearest[1]) <= ANGLE_TOL_ATR * a

    # ---- Gann fan from the trend-defining pivot ----
    fan_anchor, fan_idx, fan_up = (major_low, lo_idx, True) if bull else (major_high, hi_idx, False)
    fan = {k: round(angle_val(fan_anchor, fan_idx, r, fan_up), 5) for k, r in RATIOS.items()}
    fan_sorted = sorted(fan.items(), key=lambda kv: kv[1])
    resting = min(fan.items(), key=lambda kv: abs(price - kv[1]))
    # which band price sits in
    below = [(k, v) for k, v in fan_sorted if v <= price]; above = [(k, v) for k, v in fan_sorted if v > price]
    band = f"{below[-1][0] if below else 'none'} <-> {above[0][0] if above else 'none'}"
    # next-angle projection: a break of the bounding angle projects price to the following angle
    proj = {}
    if above:
        nxt = above[1] if len(above) > 1 else None
        proj["break_up"] = f"break {above[0][0]} @ {above[0][1]} -> projects {nxt[0]} @ {nxt[1]}" if nxt else f"break {above[0][0]} @ {above[0][1]} -> above all fan angles"
    if below:
        prv = below[-2] if len(below) > 1 else None
        proj["break_down"] = f"break {below[-1][0]} @ {below[-1][1]} -> projects {prv[0]} @ {prv[1]}" if prv else f"break {below[-1][0]} @ {below[-1][1]} -> below all fan angles"

    # ---- Square of 9 ----
    sq9 = square_of_9(price)
    sq9_levels = [lv["resistance"] for g in sq9.values() for lv in g] + \
                 [lv["support"] for g in sq9.values() for lv in g if lv["support"]]
    near_sq9 = min(sq9_levels, key=lambda L: abs(price - L)) if sq9_levels else None
    on_sq9 = near_sq9 is not None and abs(price - near_sq9) <= max(0.5 * a, 0.0035 * price)

    # ---- time cycles from both major pivots ----
    cyc = []
    for name, pdate in (("major high", high_date), ("major low", low_date)):
        for P in CYCLES:
            turn = pdate + pd.Timedelta(days=P)
            delta = (now - turn).days
            cyc.append({"from": name, "period": P, "turn_date": str(turn.date()),
                        "days_to_turn": -delta, "active": abs(delta) <= CYCLE_WIN})
    active_cycles = [c for c in cyc if c["active"]]
    upcoming = sorted([c for c in cyc if 0 < c["days_to_turn"] <= 14], key=lambda c: c["days_to_turn"])
    time_cycle_near = len(active_cycles) > 0

    # ---- seasonal ----
    m = now.month
    if cls == "COMMODITY" and ("GC" in ticker.upper() or "GOLD" in pretty.upper()):
        seasonal = "Gold: bullish seasonal tendency" + (" (in Q1/Q4 window)" if m in (1, 2, 3, 10, 11, 12) else " (outside Q1/Q4 - neutral)")
    elif cls == "COMMODITY":
        seasonal = "Commodity: check crop/seasonal calendar (grains peak/trough at fixed dates)"
    else:
        seasonal = "Equity/FX: no strong commodity seasonal; mind 'sell in May' / year-end effects"

    # ---- Square-of-9 time=price alignment (date squares the current price) ----
    price_ang = sq9_angle(price); sq9_time = []
    for name, pdate in (("major high", high_date), ("major low", low_date)):
        days = max(1, (now - pdate).days); dang = sq9_angle(days)
        diff = min(abs(price_ang - dang), 360 - abs(price_ang - dang))
        nsd, nsdays = next_square_date(price, pdate, now)
        sq9_time.append({"from": name, "days": days, "price_angle": round(price_ang, 1),
                         "days_angle": round(dang, 1), "squared": bool(diff <= 10),
                         "next_square_date": str(nsd.date()), "next_in_days": nsdays - days})
    sq9_squared = any(s["squared"] for s in sq9_time)

    # ---- CHECK: price on a Gann angle AND a time confluence (cycle OR Sq9 time=price) ----
    price_on_gann = bool(on_angle or on_sq9)
    time_confluence = bool(time_cycle_near or sq9_squared)
    check = price_on_gann and time_confluence

    out = {"ticker": ticker, "pretty": pretty, "bias": bias, "asset_class": cls, "price": round(price, 5),
           "unit_price_per_bar(1x1_calibrated_to_primary_swing)": round(unit, 5),
           "major_high": {"price": round(major_high, 5), "date": str(high_date.date())},
           "major_low": {"price": round(major_low, 5), "date": str(low_date.date())},
           "angles_from_low": up_angles, "angles_from_high": dn_angles,
           "price_vs_1x1_from_low": pos_low_1x1, "price_vs_1x1_from_high": pos_high_1x1,
           "nearest_angle": {"name": nearest[0], "value": nearest[1], "on_angle": on_angle},
           "gann_fan": {"anchor": ("major low" if bull else "major high"), "angles": fan,
                        "resting_on": resting[0], "resting_value": resting[1], "band": band,
                        "next_angle_projection": proj},
           "square_of_9": sq9, "nearest_sq9": near_sq9, "on_sq9": on_sq9,
           "sq9_time_price": sq9_time, "sq9_squared": sq9_squared,
           "time_cycles_active": active_cycles, "time_cycles_upcoming_14d": upcoming,
           "seasonal": seasonal, "price_on_gann": price_on_gann, "time_cycle_near": time_cycle_near,
           "time_confluence": time_confluence, "check_angle_and_time": check, "gate_cleared": check}
    json.dump(out, open("step9_gann.json", "w"), indent=2, default=str)

    yn = lambda b: "Y" if b else "-"
    L = [f"# STEP 9 - Gann Theory: {pretty}", f"_class {cls} | bias **{bias}** | price {round(price,5)} | 1x1 unit {round(unit,5)}/bar (calibrated to primary swing)_\n",
         f"Major HIGH {round(major_high,5)} ({high_date.date()}) | Major LOW {round(major_low,5)} ({low_date.date()})\n",
         "## Gann Angles (1x1 = balance line)",
         f"- from LOW: 1x1 {up_angles['1x1']} (price **{pos_low_1x1}** -> {'bullish' if pos_low_1x1=='above' else 'bearish'}), "
         f"2x1 {up_angles['2x1']}, 1x2 {up_angles['1x2']}",
         f"- from HIGH: 1x1 {dn_angles['1x1']} (price **{pos_high_1x1}**), 2x1 {dn_angles['2x1']}, 1x2 {dn_angles['1x2']}",
         f"- nearest angle: **{nearest[0]} @ {nearest[1]}** (on-angle: {yn(on_angle)})",
         f"\n## Gann Fan (from {'major low' if bull else 'major high'})",
         f"- price resting nearest **{resting[0]} @ {resting[1]}**; band {band}"]
    if proj.get("break_up"):   L.append(f"- projection: {proj['break_up']}")
    if proj.get("break_down"): L.append(f"- projection: {proj['break_down']}")
    L.append(f"\n## Square of 9 (key S/R around {round(price,5)})")
    for g in ("cardinal", "ordinal"):
        for lv in sq9[g]:
            L.append(f"- {g} {lv['deg']}deg: R {lv['resistance']} / S {lv['support']}")
    L.append(f"- nearest Sq9 level {near_sq9} (on-level: {yn(on_sq9)})")
    L.append("\n## Square of 9 — Time = Price (date squares price)")
    for s in sq9_time:
        L.append(f"- from {s['from']}: {s['days']}d (∠{s['days_angle']}° vs price ∠{s['price_angle']}°) "
                 f"{'**SQUARED**' if s['squared'] else 'not squared'} · next square date {s['next_square_date']} (in {s['next_in_days']}d)")
    L.append("\n## Time Cycles (calendar days from major pivots)")
    if active_cycles:
        for c in active_cycles:
            L.append(f"- :warning: **{c['period']}d from {c['from']}** turn {c['turn_date']} (ACTIVE, {c['days_to_turn']:+d}d)")
    else:
        L.append("- no cycle turn within +/-%dd of now" % CYCLE_WIN)
    if upcoming:
        L.append("- upcoming (<=14d): " + ", ".join(f"{c['period']}d/{c['from']} in {c['days_to_turn']}d ({c['turn_date']})" for c in upcoming[:4]))
    L.append(f"\n## Seasonal\n- {seasonal}")
    L.append(f"\n## CHECK - price on a Gann angle AND a Gann time confluence (cycle or Sq9 time=price)")
    L.append(f"- price on Gann angle/Sq9: {yn(price_on_gann)} | time cycle active: {yn(time_cycle_near)} | Sq9 time=price squared: {yn(sq9_squared)}")
    if check:
        L.append(f"\n### :white_check_mark: GATE CLEARED - price+time Gann confluence - proceed to Step 10")
    else:
        why = []
        if not price_on_gann: why.append("price not on a Gann angle/Sq9 level")
        if not time_confluence: why.append("no time confluence (cycle or Sq9 time=price)")
        L.append(f"\n### :no_entry: GATE BLOCKED - {'; '.join(why)} - do NOT proceed to Step 10")
    open("STEP9_GANN.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP9_GANN.md | step9_gann.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
