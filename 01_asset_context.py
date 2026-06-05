"""STEP 1 - Asset Identification & Market Context (institutional pre-trade gate).
Verifies 5 mandatory points + a double-check, then GATES Step 2.

  1. Asset class .... FOREX pair / Stock ticker / Commodity / Index
  2. Session ........ Asian / London / New York / Overlap (from current UTC)
  3. Calendar ....... high-impact news within next 48h (ForexFactory weekly JSON)
  4. HTF correlation  correlated basket -> measured 30d return corr, confirm/diverge
  5. Regime ......... Trending / Ranging / Volatile / Low-liquidity (ADX + ATR% + BBW)
  DOUBLE CHECK ..... ticker, pip value, lot sizing, spread

Usage:  python 01_asset_context.py EURUSD        (or GBPJPY / XAUUSD / GC=F / AAPL / US30)
Output: STEP1_CONTEXT.md  +  step1_context.json   ->  exit 0 only if GATE CLEARED.
"""
import sys, json, time, threading, datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests, pandas as pd, numpy as np

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
FF_CAL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"  # public, no key
NOW = dt.datetime.now(dt.timezone.utc)

# ---------- reference tables -------------------------------------------------
MAJORS = {"EUR", "USD", "JPY", "GBP", "CHF", "CAD", "AUD", "NZD"}
COMMODITY = {  # name/alias -> (yahoo, pretty, quote_ccy)
    "XAUUSD": ("GC=F", "Gold",        "USD"), "GOLD": ("GC=F", "Gold", "USD"),
    "XAGUSD": ("SI=F", "Silver",      "USD"), "SILVER": ("SI=F", "Silver", "USD"),
    "WTI":    ("CL=F", "WTI Crude",   "USD"), "USOIL": ("CL=F", "WTI Crude", "USD"),
    "BRENT":  ("BZ=F", "Brent Crude", "USD"), "NATGAS": ("NG=F", "Nat Gas", "USD"),
    "COPPER": ("HG=F", "Copper",      "USD"),
}
INDEX = {  # alias -> (yahoo, pretty, quote_ccy)
    "US30": ("^DJI", "Dow Jones",  "USD"), "DJI": ("^DJI", "Dow Jones", "USD"),
    "US500": ("^GSPC", "S&P 500",  "USD"), "SPX": ("^GSPC", "S&P 500", "USD"),
    "NAS100": ("^NDX", "Nasdaq 100", "USD"), "NDX": ("^NDX", "Nasdaq 100", "USD"),
    "GER40": ("^GDAXI", "DAX",     "EUR"), "DAX": ("^GDAXI", "DAX", "EUR"),
    "UK100": ("^FTSE", "FTSE 100", "GBP"), "JP225": ("^N225", "Nikkei 225", "JPY"),
    "DXY":   ("DX-Y.NYB", "Dollar Index", "USD"),
}
# correlation baskets: asset -> [(yahoo, sign)]  sign=+1 expected positive, -1 inverse
CORR_BASKET = {
    "FOREX": lambda b, q: [("DX-Y.NYB", -1 if q == "USD" else (+1 if b == "USD" else 0)),
                           ("GC=F", +1), ("^GSPC", +1)],
    "COMMODITY": [("DX-Y.NYB", -1), ("^GSPC", +1), ("CL=F", +1)],
    "INDEX": [("^GSPC", +1), ("^VIX", -1), ("DX-Y.NYB", -1)],
    "STOCK": [("^GSPC", +1), ("^VIX", -1)],
}

_l = threading.local()
def sess():
    if not hasattr(_l, "s"):
        _l.s = requests.Session(); _l.s.headers.update({"User-Agent": UA})
    return _l.s

# ---------- 1. asset class & ticker resolution -------------------------------
def resolve(raw):
    """raw user symbol -> dict(asset_class, yahoo, pretty, base, quote, is_jpy)."""
    s = raw.upper().replace("/", "").replace("-", "").replace("=X", "").strip()
    if s in COMMODITY:
        y, p, q = COMMODITY[s];  return dict(cls="COMMODITY", yahoo=y, pretty=p, base=None, quote=q)
    if s in INDEX:
        y, p, q = INDEX[s];      return dict(cls="INDEX", yahoo=y, pretty=p, base=None, quote=q)
    if raw.upper() in ("DXY", "DX-Y.NYB"):
        return dict(cls="INDEX", yahoo="DX-Y.NYB", pretty="Dollar Index", base=None, quote="USD")
    # FX: 6 letters both halves recognised currencies
    if len(s) == 6 and s[:3] in MAJORS and s[3:] in MAJORS:
        base, quote = s[:3], s[3:]
        return dict(cls="FOREX", yahoo=f"{s}=X", pretty=f"{base}/{quote}",
                    base=base, quote=quote)
    # fallback: equity ticker
    return dict(cls="STOCK", yahoo=raw.upper(), pretty=raw.upper(), base=None, quote="USD")

# ---------- 2. trading session (UTC) -----------------------------------------
def session(now):
    """Forex session windows in UTC; flag overlaps."""
    h = now.hour + now.minute / 60
    tokyo  = 0 <= h < 9          # 00:00-09:00
    london = 7 <= h < 16         # 07:00-16:00
    ny     = 12 <= h < 21        # 12:00-21:00
    active = [n for n, on in (("Asian", tokyo), ("London", london), ("New York", ny)) if on]
    if "London" in active and "New York" in active: label = "Overlap (London/NY)"
    elif "Asian" in active and "London" in active:  label = "Overlap (Asian/London)"
    elif active:                                    label = active[0]
    else:                                           label = "Off-hours / Low-liquidity"
    return label, active

# ---------- 3. economic calendar (next 48h, high impact) ---------------------
CAL_CACHE, CAL_TTL_MIN = "ff_calendar_cache.json", 30   # share one fetch across many assets / dodge 429s

def _load_cache():
    try:
        c = json.load(open(CAL_CACHE))
        age = (NOW.replace(tzinfo=None) - dt.datetime.fromisoformat(c["fetched_utc"])).total_seconds() / 60
        return c["events"], age
    except Exception:
        return None, None

def calendar(currencies, now):
    events, err, src = None, "", ""
    cached, age = _load_cache()
    if cached is not None and age is not None and age < CAL_TTL_MIN:
        events, src = cached, f"cache {age:.0f}m old"
    else:
        for a in range(4):                               # transient blips must not falsely block the gate
            try:
                r = sess().get(FF_CAL, timeout=20); r.raise_for_status()
                events = r.json(); src = "live"
                json.dump({"fetched_utc": now.replace(tzinfo=None).isoformat(), "events": events},
                          open(CAL_CACHE, "w"))
                break
            except Exception as e:
                err = str(e); time.sleep(1 + a)
        if events is None and cached is not None:        # 429/down -> fall back to last good fetch
            events, src = cached, f"STALE cache {age:.0f}m old (live failed: {err[:40]})"
    if events is None:
        return None, f"fetch failed, no cache: {err}"
    end = now + dt.timedelta(hours=48)
    out = []
    for ev in events:
        if str(ev.get("impact", "")).lower() != "high":
            continue
        ccy = ev.get("country", "")
        if currencies and ccy not in currencies:
            continue
        try:
            t = dt.datetime.fromisoformat(ev["date"]).astimezone(dt.timezone.utc)
        except Exception:
            continue
        if now <= t <= end:
            out.append({"when": t.strftime("%a %H:%M UTC"), "ccy": ccy,
                        "event": ev.get("title", ""), "forecast": ev.get("forecast", ""),
                        "previous": ev.get("previous", "")})
    out.sort(key=lambda x: x["when"])
    return out, src

# ---------- OHLC fetch (shared) ----------------------------------------------
def ohlc(ticker, rng="60d", interval="1d"):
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
            meta = res.get("meta", {})
            return df.sort_values("date").reset_index(drop=True), meta
        except Exception:
            time.sleep(0.5 * (a + 1))
    return None, {}

# ---------- 4. HTF correlation -----------------------------------------------
def correlation(asset, base_df):
    cls = asset["cls"]
    basket = CORR_BASKET["FOREX"](asset["base"], asset["quote"]) if cls == "FOREX" else CORR_BASKET.get(cls, [])
    basket = [(t, s) for t, s in basket if t and s != 0 and t != asset["yahoo"]]
    bd = base_df.copy(); bd["date"] = bd["date"].dt.normalize()  # align on calendar date
    base_ret = bd.set_index("date")["close"].pct_change().dropna()
    def one(item):
        tkr, sign = item
        df, _ = ohlc(tkr, "60d", "1d")
        if df is None or len(df) < 20: return None
        df["date"] = df["date"].dt.normalize()
        r = df.set_index("date")["close"].pct_change().dropna()
        j = pd.concat([base_ret, r], axis=1, join="inner").dropna()
        if len(j) < 15: return None
        corr = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
        expected = "positive" if sign > 0 else "inverse"
        agrees = (corr > 0) == (sign > 0)
        # confirm if the *measured* relationship matches the *expected* one and is meaningful
        verdict = "CONFIRM" if (agrees and abs(corr) >= 0.3) else \
                  ("DIVERGE" if (not agrees and abs(corr) >= 0.3) else "NEUTRAL")
        return {"ticker": tkr, "expected": expected, "corr30d": round(corr, 2), "verdict": verdict}
    rows = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for fu in as_completed([ex.submit(one, b) for b in basket]):
            r = fu.result()
            if r: rows.append(r)
    return rows

# ---------- 5. market regime -------------------------------------------------
def _adx(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    up, dn = h.diff(), -l.diff()
    plus = np.where((up > dn) & (up > 0), up, 0.0)
    minus = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/n, adjust=False).mean()
    pdi = 100 * pd.Series(plus, index=df.index).ewm(alpha=1/n, adjust=False).mean() / atr
    mdi = 100 * pd.Series(minus, index=df.index).ewm(alpha=1/n, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1/n, adjust=False).mean(), atr

def regime(df):
    if df is None or len(df) < 30:
        return {"regime": "UNKNOWN", "note": "insufficient bars"}
    adx, atr = _adx(df)
    last_adx = float(adx.iloc[-1])
    atr_pct = float(atr.iloc[-1] / df["close"].iloc[-1] * 100)
    atr_med = float((atr / df["close"]).median() * 100)
    ma20 = df["close"].rolling(20).mean(); sd20 = df["close"].rolling(20).std()
    bbw = float((4 * sd20.iloc[-1]) / ma20.iloc[-1] * 100)              # bollinger width %
    bbw_med = float(((4 * sd20) / ma20).median() * 100)
    volatile = atr_pct > 1.6 * atr_med or bbw > 1.5 * bbw_med
    if last_adx >= 25:   reg = "TRENDING"
    elif last_adx < 18:  reg = "RANGING"
    else:                reg = "TRANSITIONAL"
    if volatile:         reg += " + VOLATILE"
    return {"regime": reg, "adx14": round(last_adx, 1), "atr_pct": round(atr_pct, 2),
            "atr_pct_median": round(atr_med, 2), "bbw_pct": round(bbw, 2)}

# ---------- DOUBLE CHECK: pip / lot / spread ---------------------------------
def pip_and_lots(asset, intraday, meta):
    cls, quote = asset["cls"], asset["quote"]
    if cls == "FOREX":
        is_jpy = quote == "JPY"
        pip = 0.01 if is_jpy else 0.0001
        lots = {"standard(100k)": pip * 100_000, "mini(10k)": pip * 10_000,
                "micro(1k)": pip * 1_000, "nano(100)": pip * 100}  # pip value in QUOTE ccy
        pv = {k: round(v, 4) for k, v in lots.items()}
        pip_def = f"1 pip = {pip} {quote}"
    else:
        pip = None; pv = {"unit": "1 point = 1.0 " + quote + " per unit/contract (instrument-specific)"}
        pip_def = "N/A (point-based instrument)"
    # spread proxy: no free bid/ask -> use most-recent intraday bar range as a *rough* proxy
    spread_note = "bid/ask unavailable on free feed"
    if intraday is not None and len(intraday):
        last = intraday.iloc[-1]
        rng = float(last["high"] - last["low"])
        if cls == "FOREX" and pip:
            spread_note = f"~{rng / pip:.1f} pip last-bar range (PROXY, not true spread)"
        else:
            spread_note = f"~{rng:.4f} {quote} last-bar range (PROXY, not true spread)"
    return {"pip_definition": pip_def, "pip_value_by_lot": pv,
            "lot_sizes": "standard=100k, mini=10k, micro=1k, nano=100 units",
            "spread": spread_note, "yahoo_currency": meta.get("currency", "?")}

# ---------- report + GATE -----------------------------------------------------
def main():
    raw = sys.argv[1] if len(sys.argv) > 1 else "EURUSD"
    asset = resolve(raw)
    print(f"[ASSET] '{raw}' -> {asset['cls']}  {asset['pretty']}  (yahoo: {asset['yahoo']})")

    daily, meta = ohlc(asset["yahoo"], "120d", "1d")
    intraday, _ = ohlc(asset["yahoo"], "2d", "30m")
    if daily is None:
        print(f"[FATAL] could not fetch price data for {asset['yahoo']} -> cannot verify. GATE: BLOCKED")
        sys.exit(2)

    sess_label, active = session(NOW)
    ccys = {asset["base"], asset["quote"]} - {None} if asset["cls"] == "FOREX" else \
           ({asset["quote"]} if asset["cls"] in ("INDEX", "STOCK") else {"USD"})
    cal, cal_status = calendar(ccys, NOW)
    corr = correlation(asset, daily)
    reg = regime(daily)
    dc = pip_and_lots(asset, intraday, meta)

    # ---- gate logic: every point must be resolved (not None / not UNKNOWN) ----
    checks = {
        "1_asset_class": asset["cls"] != "STOCK" or raw.isalpha(),     # resolved either way
        "2_session": True,                                             # always computed
        "3_calendar": cal is not None,                                 # None => fetch failed
        "4_correlation": len(corr) > 0,
        "5_regime": "UNKNOWN" not in reg["regime"],
        "dc_double_check": dc["yahoo_currency"] != "?",
    }
    gate = all(checks.values())
    high_news = bool(cal)

    ctx = {"input": raw, "resolved": asset, "asof_utc": NOW.strftime("%Y-%m-%d %H:%M"),
           "session": {"label": sess_label, "active": active},
           "calendar_status": cal_status, "calendar_48h": cal,
           "correlation": corr, "regime": reg, "double_check": dc,
           "checks": checks, "gate_cleared": gate, "high_impact_news_48h": high_news}
    json.dump(ctx, open("step1_context.json", "w"), indent=2, default=str)

    # ---- markdown report ----
    L = []
    L.append(f"# STEP 1 - Asset Context: {asset['pretty']}")
    L.append(f"_as of {NOW.strftime('%Y-%m-%d %H:%M')} UTC | input `{raw}`_\n")
    L.append("## 1. Asset Class")
    L.append(f"- **{asset['cls']}** - {asset['pretty']} (`{asset['yahoo']}`)"
             + (f", base **{asset['base']}** / quote **{asset['quote']}**" if asset['base'] else f", quote **{asset['quote']}**"))
    L.append("\n## 2. Current Session")
    L.append(f"- **{sess_label}**  (active: {', '.join(active) or 'none'})")
    L.append(f"\n## 3. Economic Calendar - high impact, next 48h  _(source: {cal_status})_")
    if cal is None:
        L.append(f"- :warning: calendar **unavailable** ({cal_status}) - MANUAL REVIEW REQUIRED")
    elif not cal:
        L.append(f"- none scheduled for {', '.join(sorted(ccys))} in the next 48h :white_check_mark:")
    else:
        L.append(f"- :warning: **{len(cal)} high-impact event(s)** for {', '.join(sorted(ccys))}:")
        for e in cal:
            L.append(f"  - `{e['when']}` **{e['ccy']}** {e['event']} (fc {e['forecast'] or '-'} / prev {e['previous'] or '-'})")
    L.append("\n## 4. HTF Correlation")
    if corr:
        for c in corr:
            L.append(f"- `{c['ticker']}` expected **{c['expected']}**, measured 30d r=**{c['corr30d']}** -> **{c['verdict']}**")
    else:
        L.append("- :warning: no correlation data resolved")
    L.append("\n## 5. Market Regime")
    L.append(f"- **{reg['regime']}**" + (f"  (ADX14={reg.get('adx14')}, ATR%={reg.get('atr_pct')} vs med {reg.get('atr_pct_median')}, BBW%={reg.get('bbw_pct')})" if 'adx14' in reg else f" - {reg.get('note','')}"))
    L.append("\n## DOUBLE CHECK")
    L.append(f"- ticker: `{asset['yahoo']}` | feed currency: **{dc['yahoo_currency']}**")
    L.append(f"- {dc['pip_definition']}")
    L.append(f"- pip/point value by lot (in {asset['quote']}): `{dc['pip_value_by_lot']}`")
    L.append(f"- lot sizes: {dc['lot_sizes']}")
    L.append(f"- spread: {dc['spread']}")
    L.append("\n## GATE")
    for k, v in checks.items():
        L.append(f"- {'PASS' if v else 'FAIL'} : {k}")
    if gate:
        L.append(f"\n### :white_check_mark: GATE CLEARED - proceed to Step 2"
                 + ("  *(but HIGH-IMPACT NEWS within 48h - size down / avoid event)*" if high_news else ""))
    else:
        failed = [k for k, v in checks.items() if not v]
        L.append(f"\n### :no_entry: GATE BLOCKED - unresolved: {', '.join(failed)} - do NOT proceed to Step 2")
    open("STEP1_CONTEXT.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP1_CONTEXT.md | step1_context.json")
    sys.exit(0 if gate else 1)

if __name__ == "__main__":
    main()
