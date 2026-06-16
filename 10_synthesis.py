"""STEP 10 - Trade Setup Synthesis & Execution Plan.
Aggregates Steps 1-9 (reads each step's json), scores the 10-point confluence table,
and - if >=7/10 - builds the full trade plan: direction, entry, stop (beyond structure),
T1/T2/T3 with R:R, position size vs account risk, the move-initiation baseline,
invalidation conditions, and the 5-point pre-order double-check.

  THRESHOLD: 7/10 confluence points AND R:R(T1) >= 1:2 AND pre-order checks pass.

Usage:  python 10_synthesis.py [account_size=10000] [risk_pct=1]
Output: STEP10_PLAN.md + step10_plan.json -> exit 0 only if the setup qualifies.
"""
import sys, json, time, threading, datetime as dt, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: 15M entry candle, 1H-ATR-scaled risk

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]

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

def load(name):
    try: return json.load(open(name))
    except Exception: return {}

def atr_of(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1/n, adjust=False).mean().iloc[-1])

# ---------- entry-candle indicator baseline ----------------------------------
def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def baseline(df):
    c = df["close"]
    macd = ema(c, 12) - ema(c, 26); hist = macd - ema(macd, 9)
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1/14, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rsi = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    ll = df["low"].rolling(14).min(); hh = df["high"].rolling(14).max()
    k = (100 * (c - ll) / (hh - ll).replace(0, np.nan)).rolling(3).mean()
    h, l = df["high"], df["low"]
    plus = pd.Series(np.where((h.diff() > -l.diff()) & (h.diff() > 0), h.diff(), 0.0), index=df.index)
    minus = pd.Series(np.where((-l.diff() > h.diff()) & (-l.diff() > 0), -l.diff(), 0.0), index=df.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    pdi = 100 * plus.ewm(alpha=1/14, adjust=False).mean() / atr; mdi = 100 * minus.ewm(alpha=1/14, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan); adx = dx.ewm(alpha=1/14, adjust=False).mean()
    has_vol = df["volume"].notna().sum() > len(df) * 0.5 and float(df["volume"].fillna(0).sum()) > 0
    vol_ratio = None; vwap_rel = None
    if has_vol:
        v20 = df["volume"].rolling(20).mean()
        if v20.iloc[-1] and not np.isnan(v20.iloc[-1]): vol_ratio = round(float(df["volume"].iloc[-1] / v20.iloc[-1]), 2)
        tp = (df["high"] + df["low"] + df["close"]) / 3
        day = df["date"].dt.date; vwap = (tp * df["volume"]).groupby(day).cumsum() / df["volume"].groupby(day).cumsum().replace(0, np.nan)
        vwap_rel = round(float(c.iloc[-1] - vwap.iloc[-1]), 5)
    # candle type
    o, hi, lo, cl = (df[k2].iloc[-1] for k2 in ("open", "high", "low", "close"))
    body = abs(cl - o); rng = hi - lo + 1e-12; uw = hi - max(o, cl); lw = min(o, cl) - lo
    if body <= 0.1 * rng: ctype = "doji"
    elif lw >= 2 * body and uw <= body: ctype = "hammer / bullish pin"
    elif uw >= 2 * body and lw <= body: ctype = "shooting star / bearish pin"
    elif body >= 0.9 * rng: ctype = "marubozu (" + ("bull" if cl > o else "bear") + ")"
    else: ctype = ("bullish" if cl > o else "bearish") + " candle"
    return {"rsi": round(float(rsi.iloc[-1]), 1), "macd_hist": round(float(hist.iloc[-1]), 5),
            "adx": round(float(adx.iloc[-1]), 1), "stoch_k": round(float(k.iloc[-1]), 1),
            "price_vs_vwap": vwap_rel, "volume_vs_20avg": vol_ratio, "candle_type": ctype}

# ---------- structure level harvest ------------------------------------------
def levels_from(s2, s8, s9, s5):
    lv = []
    for z in s2.get("confluence_zones", []): lv.append((float(z["level"]), "MTF confluence"))
    for r in s2.get("timeframes", []):
        for k, lab in (("support", "support"), ("resistance", "resistance"), ("event_level", "BOS/CHOCH")):
            if r.get(k): lv.append((float(r[k]), f"{r['tf']} {lab}"))
    for key in ("base_depth_projection", "leg1_projection"):
        v = (s8.get("targets") or {}).get(key)
        if v: lv.append((float(v), f"VCP {key}"))
    for g in (s9.get("square_of_9") or {}).values():
        for one in g:
            if one.get("resistance"): lv.append((float(one["resistance"]), f"Sq9 {one['deg']}R"))
            if one.get("support"): lv.append((float(one["support"]), f"Sq9 {one['deg']}S"))
    return lv

# ---------- main --------------------------------------------------------------
def main():
    account = float(sys.argv[1]) if len(sys.argv) > 1 else float(os.environ.get("FI_ACCOUNT", 10000.0))
    risk_pct = float(sys.argv[2]) if len(sys.argv) > 2 else float(os.environ.get("FI_RISK_PCT", 1.0))
    s1, s2, s3 = load("step1_context.json"), load("step2_mtf.json"), load("step3_indicators.json")
    s4, s5, s6 = load("step4_candles.json"), load("step5_structure.json"), load("step6_zones.json")
    s7, s8, s9 = load("step7_smc.json"), load("step8_vcp.json"), load("step9_gann.json")
    if not s3:
        print("[FATAL] step3_indicators.json missing - run the pipeline first. GATE: BLOCKED"); sys.exit(2)

    ticker = s3.get("ticker") or s2.get("ticker"); pretty = s3.get("pretty") or ticker
    bias = s3.get("bias", "Bullish"); long = bias == "Bullish"
    print(f"[STEP10] {pretty} ({ticker}) | bias {bias} | account ${account:.0f} risk {risk_pct}%")

    # ticker-consistency guard: a step json from a DIFFERENT asset (stale/mixed run) would
    # corrupt the stop/targets/score. Ignore any step whose ticker doesn't match the primary.
    named = {"step2": s2, "step4": s4, "step5": s5, "step6": s6, "step7": s7, "step8": s8, "step9": s9}
    stale = []
    for nm, sd in named.items():
        if sd.get("ticker") and sd["ticker"] != ticker:
            stale.append(f"{nm}={sd['ticker']}"); sd.clear()      # drop -> treated as missing/0
    if stale:
        print(f"[WARN] ignoring stale/mismatched step json(s): {', '.join(stale)} (primary {ticker})")

    # ---- live entry candle + ATR ----
    # swing: entry candle = 1H, risk scaled to the DAILY ATR.  intraday: entry candle = 15M,
    # risk scaled to the 1H ATR so stops/targets stay intraday-sized (not daily-wide).
    entry_int = "15m" if INTRADAY else "60m"
    df1h = ohlc(ticker, "60d", entry_int) if ticker else None
    daily_atr = float(s2.get("daily_atr") or 0) or (None)
    if df1h is None or len(df1h) < 30:
        print("[FATAL] cannot fetch entry-TF data. GATE: BLOCKED"); sys.exit(2)
    entry = float(df1h["close"].iloc[-1])
    base = baseline(df1h)
    if not daily_atr:
        daily_atr = atr_of(df1h) * (12 if INTRADAY else 3)   # rough daily proxy from the entry TF
    atrv = daily_atr
    if INTRADAY:                                              # use the 1H ATR as the intraday risk unit
        df_h1 = ohlc(ticker, "60d", "60m")
        atrv = atr_of(df_h1) if (df_h1 is not None and len(df_h1) > 20) else daily_atr / 3.0

    # ---- confluence scoring (1 pt each) ----
    htf_set = ("Daily", "4H", "1H") if INTRADAY else ("Monthly", "Weekly", "Daily")
    def htf_aligned():
        tally = s2.get("tally", {}); direction = tally.get("direction");
        if not direction: return False
        cnt = sum(1 for r in s2.get("timeframes", []) if r.get("tf") in htf_set
                  and r.get("trend") == direction)
        return cnt >= 2
    def fresh_zone_4():
        for z in s6.get("zones", []):
            if z.get("score", 0) >= 4 and z.get("fresh") and z.get("htf_aligned"): return True
        return bool(s6.get("tradeable_zones_4_5"))
    def vol_confirm():
        if (s5.get("primary_signal") or {}).get("vol_confirms"): return True
        if (s8.get("breakout") or {}).get("volume_expansion"): return True
        # volumeless feed: count step3 volume-proxy alignment as not-applicable -> use VWAP/OBV aligned
        for ind in s3.get("indicators", []):
            if ind.get("name") in ("OBV", "VWAP(intraday)", "MFI(14)") and ind.get("aligned") is True: return True
        return False
    table = [
        ("HTF trend aligned", htf_aligned()),
        (">=4/6 timeframes agree (S2)", bool(s2.get("check1_mtf_agreement"))),
        (">=6 indicators confirm (S3)", bool(s3.get("check_min6_align") or (s3.get("aligned", 0) >= 6))),
        ("Candlestick at key level (S4)", bool(s4.get("gate_cleared"))),
        ("Price action pattern (S5)", bool(s5.get("gate_cleared"))),
        ("Fresh S/D zone score>=4 (S6)", fresh_zone_4()),
        ("SMC sweep + fresh OB (S7)", bool(s7.get("gate_cleared"))),
        ("VCP + 3rd-leg breakout (S8)", bool(s8.get("gate_cleared"))),
        ("Gann angle + time cycle (S9)", bool(s9.get("gate_cleared"))),
        ("Volume confirmation on breakout", vol_confirm()),
    ]
    score = sum(1 for _, ok in table if ok)

    # ---- stop: collect protective-structure candidates, keep only VALID ones ----
    # (a stop on the wrong side of entry, or too close, breaks R:R and position size)
    sign = 1 if long else -1
    min_dist = 0.4 * atrv                                    # stop must be at least this far from entry
    cands = []                                               # (level, source)
    for o in (s7.get("obs_in_play") or []):
        cands.append((o["low"] if long else o["high"], f"{o['tf']} order block"))
    for z in (s6.get("approaching_triggers") or []):
        cands.append((z["low"] if long else z["high"], f"{z['tf']} {z.get('kind','zone')}"))
    if s8.get("risk_stop"): cands.append((float(s8["risk_stop"]), "VCP last contraction"))
    for tf in s5.get("structures", {}).values() if isinstance(s5.get("structures"), dict) else []:
        v = tf.get("last_swing_low") if long else tf.get("last_swing_high")
        if v: cands.append((float(v), "swing structure"))
    for r in s2.get("timeframes", []):
        for k in ("support",) if long else ("resistance",):
            if r.get(k): cands.append((float(r[k]), f"{r['tf']} {k}"))
    # valid = correct side AND at least min_dist away
    valid = [(lv, src) for lv, src in cands if (long and lv <= entry - min_dist) or (not long and lv >= entry + min_dist)]
    if valid:
        stop_level, stop_src = (max(valid, key=lambda x: x[0]) if long else min(valid, key=lambda x: x[0]))  # tightest valid
    else:
        stop_level, stop_src = entry - sign * 1.5 * atrv, "1.5xATR (no valid structure)"
    stop = round(stop_level - sign * 0.20 * atrv, 5)         # buffer BEYOND the structure
    if abs(stop - round(stop)) < 1e-6: stop = round(stop - sign * 0.05 * atrv, 5)   # off exact round number
    risk_per_unit = abs(entry - stop)

    # ---- targets from structure (>=1:2), capped to a sane distance, filled with R-multiples ----
    max_dist = 6 * atrv                                      # ignore far-fetched levels (e.g. distant Sq9 rings)
    lv = levels_from(s2, s8, s9, s5)
    side_levels = sorted([(p, lab) for p, lab in lv
                          if (p > entry if long else p < entry) and abs(p - entry) <= max_dist],
                         key=lambda x: x[0] if long else -x[0])
    # candidates = structure levels (>=1.8R) + R-multiple ladder; sort by DISTANCE so T1<T2<T3
    cand = []
    for p, lab in side_levels:
        rr = abs(p - entry) / risk_per_unit if risk_per_unit else 0
        if rr >= 1.8: cand.append((abs(p - entry), round(p, 5), round(rr, 2), lab))
    for mult in (2, 3, 5):
        cand.append((mult * risk_per_unit, round(entry + sign * mult * risk_per_unit, 5), float(mult), f"{mult}R projection"))
    cand.sort(key=lambda x: x[0])
    targets = []
    for dist, p, rr, lab in cand:
        if not targets or abs(p - targets[-1]["price"]) > 0.3 * atrv:
            targets.append({"price": p, "rr": rr, "basis": lab})
        if len(targets) >= 3: break

    # ---- position sizing ----
    risk_amount = account * risk_pct / 100.0
    cls = (s1.get("resolved") or {}).get("cls", s8.get("asset_class", "STOCK"))
    sizing = {}
    if cls == "FOREX":
        r = (s1.get("resolved") or {}); quote = r.get("quote", "USD"); pip = 0.01 if quote == "JPY" else 0.0001
        # pip value per std lot must be in the ACCOUNT currency (USD), not the quote currency
        pv_quote = pip * 100000                              # pip value in QUOTE ccy per 100k lot
        if quote == "USD":
            pv_usd = pv_quote                                # xxxUSD -> already USD ($10, or $1000 for JPY-quote n/a)
        elif ticker.upper().startswith("USD"):
            pv_usd = pv_quote / entry                        # USDxxx -> quote/USD rate = the pair price
        else:                                                # cross (e.g. GBPJPY): convert via USD{quote}=X
            rate_df = ohlc(f"USD{quote}=X", "5d", "1d")
            rate = float(rate_df["close"].iloc[-1]) if rate_df is not None and len(rate_df) else None
            pv_usd = (pv_quote / rate) if rate else pv_quote
        pips = risk_per_unit / pip
        lots = risk_amount / (pips * pv_usd) if pips and pv_usd else 0
        units = int(round(lots * 100000))
        min_lot = 0.01                                           # typical broker micro-lot floor (1,000 units)
        sizing = {"type": "FX", "stop_pips": round(pips, 1), "pip_value_per_std_lot_usd": round(pv_usd, 2),
                  "lots_standard": round(lots, 4), "units": units,
                  "below_broker_min": (0 < lots < min_lot)}
    else:
        shares = risk_amount / risk_per_unit if risk_per_unit else 0
        notional = shares * entry
        sizing = {"type": "shares/contracts", "qty": round(shares, 2), "notional": round(notional, 2),
                  "pct_of_account": round(notional / account * 100, 1),
                  "leverage_required": (round(notional / account, 1) if notional > account else None)}

    # ---- pre-order double-check ----
    def news_within_4h():
        cal = s1.get("calendar_48h")
        if cal is None: return None                          # unavailable -> manual
        if not cal: return False
        now = dt.datetime.now(dt.timezone.utc)
        for e in cal:
            try:
                hhmm = e["when"].split()[1]; t = dt.datetime.strptime(hhmm, "%H:%M").time()
                for d in range(0, 7):                        # next occurrence of that weekday/time
                    cand = (now + dt.timedelta(days=d)).replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
                    if e["when"].split()[0] == cand.strftime("%a") and 0 <= (cand - now).total_seconds() <= 4 * 3600:
                        return True
            except Exception: continue
        return False
    rr1 = targets[0]["rr"] if targets else 0
    news = news_within_4h()
    is_round = abs(stop - round(stop)) < 1e-6
    checks = {
        "1_news_next_4h": ("MANUAL - calendar unavailable" if news is None else ("FAIL - high-impact news <4h" if news else True)),
        "2_position_size_vs_risk": (risk_pct <= 2.0),
        "3_stop_beyond_structure_not_round": (stop_src is not None and not is_round and "no structure" not in stop_src),
        "4_rr_at_least_1_2": (rr1 >= 2.0),
        "5_no_correlated_double_risk": "MANUAL - verify open correlated positions",
    }
    hard_ok = (checks["2_position_size_vs_risk"] and checks["3_stop_beyond_structure_not_round"]
               and checks["4_rr_at_least_1_2"] and checks["1_news_next_4h"] is not False)
    qualifies = score >= 7 and rr1 >= 2.0 and hard_ok

    plan = {
        "ticker": ticker, "pretty": pretty, "bias": bias, "direction": "LONG" if long else "SHORT",
        "asset_class": cls, "account": account, "risk_pct": risk_pct,
        "confluence_table": [{"item": n, "scored": ok} for n, ok in table], "score": score, "threshold": 7,
        "entry": round(entry, 5), "stop": stop, "stop_reason": stop_src, "risk_per_unit": round(risk_per_unit, 5),
        "targets": targets, "position_sizing": sizing, "risk_amount": round(risk_amount, 2),
        "move_initiation_baseline": base,
        "invalidation": [
            f"price closes beyond stop {stop}",
            "volume drops <0.5x average during the move",
            "opposing SMC liquidity sweep forms",
            "MACD and RSI both diverge against the trade",
            "key indicator flips to opposite signal on >=3 timeframes",
        ],
        "pre_order_checks": checks, "qualifies": qualifies, "gate_cleared": qualifies,
    }
    json.dump(plan, open("step10_plan.json", "w"), indent=2, default=str)

    yn = lambda b: "Y" if b is True else ("-" if b is False else str(b))
    L = [f"# STEP 10 - Trade Plan: {pretty}", f"_{bias} | account ${account:.0f} | risk {risk_pct}%_\n",
         "## Confluence Score", "| # | Confirmation | Scored |", "|---|--------------|:------:|"]
    for i, (n, ok) in enumerate(table, 1): L.append(f"| {i} | {n} | {yn(ok)} |")
    L.append(f"\n**SCORE: {score}/10** (threshold 7) -> {'QUALIFIES' if score>=7 else 'below threshold'}")
    L.append("\n## Trade Plan")
    L.append(f"- Direction: **{'LONG' if long else 'SHORT'}**")
    L.append(f"- Entry: **{round(entry,5)}**")
    L.append(f"- Stop: **{stop}** (reason: {stop_src}) | risk/unit {round(risk_per_unit,5)}")
    for i, t in enumerate(targets, 1):
        L.append(f"- T{i}: **{t['price']}** (R:R 1:{t['rr']}) [{t['basis']}]")
    if sizing.get("type") == "FX":
        L.append(f"- Size: **{sizing['lots_standard']} std lots** ({sizing['units']:,} units) | stop {sizing['stop_pips']} pips | ${risk_amount:.2f} risk")
        if sizing.get("below_broker_min"):
            L.append(f"  - ⚠ Below typical broker minimum (0.01 lot / 1,000 units): at ${account:.0f} account & {risk_pct}% risk this size isn't tradeable at most brokers. Trade the 0.01-lot minimum (raises real risk above {risk_pct}%) or grow the account.")
    else:
        L.append(f"- Size: **{sizing['qty']} units** (notional {sizing['notional']}, {sizing['pct_of_account']}% of account) | ${risk_amount:.0f} risk")
    L.append("\n## Move-Initiation Baseline (entry candle)")
    L.append(f"- RSI {base['rsi']} | MACD hist {base['macd_hist']} | ADX {base['adx']} | Stoch K {base['stoch_k']}")
    L.append(f"- price vs VWAP: {base['price_vs_vwap']} | volume vs 20avg: {base['volume_vs_20avg']}x | candle: {base['candle_type']}")
    L.append("\n## Invalidation (exit immediately if)")
    for inv in plan["invalidation"]: L.append(f"- {inv}")
    L.append("\n## Pre-Order Double-Check")
    for k, v in checks.items(): L.append(f"- {k}: {yn(v)}")
    L.append("\n## DECISION")
    if qualifies:
        L.append(f"### :white_check_mark: TRADE QUALIFIES - score {score}/10, R:R 1:{rr1}, checks pass - place order per plan")
    else:
        reasons = []
        if score < 7: reasons.append(f"score {score}/10 < 7")
        if rr1 < 2.0: reasons.append(f"T1 R:R 1:{rr1} < 1:2")
        if not hard_ok: reasons.append("a pre-order check failed")
        L.append(f"### :no_entry: NO TRADE - {'; '.join(reasons)}")
    open("STEP10_PLAN.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP10_PLAN.md | step10_plan.json")
    sys.exit(0 if qualifies else 1)

if __name__ == "__main__":
    main()
