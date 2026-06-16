"""STEP 3 - Full Indicator Analysis.
Reads step2_mtf.json and REFUSES to run unless Step-2 gate cleared.
Computes indicators on the entry-side TF (default 1H) and counts how many align
with the directional bias carried over from Step 2.

  LAGGING : EMA 20/50/200 fan, MACD(12,26,9), Bollinger(20,2) squeeze, Ichimoku, VWAP(intraday)
  LEADING : RSI(14), Stochastic(14,3,3), ADX(14)+DI, CCI(20), Williams %R(14)
  VOLUME  : OBV, Volume Profile (HVN/LVN), MFI(14)   [auto-N/A if feed has no volume, e.g. FX =X]
  INITIAL VALUES at the FIRST candle of the current move (move start = last opposing swing)
  CHECK   : >= 6 indicators align with Step-2 bias.

Usage:  python 03_indicators.py            (ticker + bias from step2_mtf.json)
        python 03_indicators.py 1d          (override analysis interval)
Output: STEP3_INDICATORS.md + step3_indicators.json -> exit 0 only if CHECK passes.
"""
import sys, json, time, threading, os
import requests, pandas as pd, numpy as np
INTRADAY = os.environ.get("FI_INTRADAY") == "1"   # intraday mode: analyse a lower TF by default

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
ANALYSIS = {"60m": "60d", "1h": "60d", "1d": "2y", "15m": "60d", "5m": "30d"}  # interval -> range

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

# ---------- indicator primitives ---------------------------------------------
def ema(s, n): return s.ewm(span=n, adjust=False).mean()

def macd(c, f=12, s=26, sig=9):
    line = ema(c, f) - ema(c, s)
    signal = ema(line, sig)
    return line, signal, line - signal

def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))

def stoch(df, n=14, k=3, d=3):
    ll = df["low"].rolling(n).min(); hh = df["high"].rolling(n).max()
    raw = 100 * (df["close"] - ll) / (hh - ll).replace(0, np.nan)
    K = raw.rolling(k).mean(); D = K.rolling(d).mean()
    return K, D

def adx_di(df, n=14):
    h, l, c = df["high"], df["low"], df["close"]
    up, dn = h.diff(), -l.diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/n, adjust=False).mean()
    pdi = 100 * plus.ewm(alpha=1/n, adjust=False).mean() / atr
    mdi = 100 * minus.ewm(alpha=1/n, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1/n, adjust=False).mean(), pdi, mdi

def cci(df, n=20):
    tp = (df["high"] + df["low"] + df["close"]) / 3
    ma = tp.rolling(n).mean()
    md = (tp - ma).abs().rolling(n).mean()
    return (tp - ma) / (0.015 * md.replace(0, np.nan))

def williams_r(df, n=14):
    hh = df["high"].rolling(n).max(); ll = df["low"].rolling(n).min()
    return -100 * (hh - df["close"]) / (hh - ll).replace(0, np.nan)

def bollinger(c, n=20, k=2):
    ma = c.rolling(n).mean(); sd = c.rolling(n).std()
    up, lo = ma + k * sd, ma - k * sd
    bw = (up - lo) / ma
    return ma, up, lo, bw

def ichimoku(df):
    h, l = df["high"], df["low"]
    ten = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kij = (h.rolling(26).max() + l.rolling(26).min()) / 2
    spanA = ((ten + kij) / 2).shift(26)
    spanB = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    chikou = df["close"].shift(-26)
    return ten, kij, spanA, spanB, chikou

def obv(df):
    sign = np.sign(df["close"].diff().fillna(0))
    return (sign * df["volume"].fillna(0)).cumsum()

def mfi(df, n=14):
    tp = (df["high"] + df["low"] + df["close"]) / 3
    rmf = tp * df["volume"]
    pos = rmf.where(tp > tp.shift(), 0.0).rolling(n).sum()
    neg = rmf.where(tp < tp.shift(), 0.0).rolling(n).sum()
    return 100 - 100 / (1 + pos / neg.replace(0, np.nan))

def vwap_intraday(df):
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df["date"].dt.date
    cum_v = df["volume"].groupby(day).cumsum()
    cum_pv = (tp * df["volume"]).groupby(day).cumsum()
    return cum_pv / cum_v.replace(0, np.nan)

def volume_profile(df, bins=24):
    lo, hi = df["low"].min(), df["high"].max()
    edges = np.linspace(lo, hi, bins + 1)
    mid = (df["high"] + df["low"]) / 2
    idx = np.clip(np.digitize(mid, edges) - 1, 0, bins - 1)
    vol = df["volume"].fillna(0).values
    prof = np.zeros(bins)
    for i, v in zip(idx, vol): prof[i] += v
    centers = (edges[:-1] + edges[1:]) / 2
    if prof.sum() == 0: return None, None
    hvn = float(centers[int(prof.argmax())])
    traded = prof > 0
    lvn = float(centers[np.where(traded, prof, prof.max() + 1).argmin()])
    return round(hvn, 5), round(lvn, 5)

# ---------- pivots & divergence ----------------------------------------------
def pivots(df, k=3):
    h, l = df["high"].values, df["low"].values
    out = []
    for i in range(k, len(df) - k):
        if h[i] == max(h[i - k:i + k + 1]) and h[i] > h[i - 1]: out.append((i, "H"))
        if l[i] == min(l[i - k:i + k + 1]) and l[i] < l[i - 1]: out.append((i, "L"))
    return out

def divergence(df, ind, k=3, lookback=80):
    sub = df.iloc[-lookback:].reset_index(drop=True)
    iv = ind.iloc[-lookback:].reset_index(drop=True).values
    piv = pivots(sub, k)
    highs = [(i, sub["high"].values[i]) for i, t in piv if t == "H"]
    lows  = [(i, sub["low"].values[i])  for i, t in piv if t == "L"]
    res = []
    if len(highs) >= 2:
        (i1, p1), (i2, p2) = highs[-2], highs[-1]
        if not np.isnan(iv[i1]) and not np.isnan(iv[i2]):
            if p2 > p1 and iv[i2] < iv[i1]: res.append("regular bearish")
            if p2 < p1 and iv[i2] > iv[i1]: res.append("hidden bearish")
    if len(lows) >= 2:
        (i1, p1), (i2, p2) = lows[-2], lows[-1]
        if not np.isnan(iv[i1]) and not np.isnan(iv[i2]):
            if p2 < p1 and iv[i2] > iv[i1]: res.append("regular bullish")
            if p2 > p1 and iv[i2] < iv[i1]: res.append("hidden bullish")
    return ", ".join(res) if res else "none"

def series_pivots(s, k=3):
    """Local maxima/minima of a 1-D indicator series (for indicator-trendlines)."""
    v = s.values; out = []
    for i in range(k, len(v) - k):
        seg = v[i - k:i + k + 1]
        if np.isnan(v[i]) or np.isnan(seg).all(): continue
        if v[i] == np.nanmax(seg) and v[i] > v[i - 1]: out.append((i, "H"))
        if v[i] == np.nanmin(seg) and v[i] < v[i - 1]: out.append((i, "L"))
    return out

def rsi_trendline_break(r, lookback=60):
    """Trendline through the last two RSI peaks (resistance) / troughs (support); flag a break."""
    sub = r.iloc[-lookback:].reset_index(drop=True)
    piv = series_pivots(sub, 3)
    highs = [(i, float(sub.iloc[i])) for i, t in piv if t == "H"]
    lows = [(i, float(sub.iloc[i])) for i, t in piv if t == "L"]
    now = len(sub) - 1; cur = float(sub.iloc[-1]); prev = float(sub.iloc[-2])
    res = []
    if len(highs) >= 2:
        (i1, v1), (i2, v2) = highs[-2], highs[-1]
        if v2 < v1 and i2 > i1:                                  # descending RSI resistance line
            m = (v2 - v1) / (i2 - i1)
            if cur > m * (now - i2) + v2 and prev <= m * (now - 1 - i2) + v2:
                res.append("broke falling RSI trendline (bullish)")
    if len(lows) >= 2:
        (i1, v1), (i2, v2) = lows[-2], lows[-1]
        if v2 > v1 and i2 > i1:                                  # ascending RSI support line
            m = (v2 - v1) / (i2 - i1)
            if cur < m * (now - i2) + v2 and prev >= m * (now - 1 - i2) + v2:
                res.append("broke rising RSI trendline (bearish)")
    return ", ".join(res) if res else "none"

def cross(a, b):
    """Direction of most recent a-vs-b crossover within last few bars."""
    da = a - b
    if len(da) < 2 or np.isnan(da.iloc[-1]) or np.isnan(da.iloc[-2]): return "none"
    if da.iloc[-1] > 0 and da.iloc[-2] <= 0: return "bull-cross"
    if da.iloc[-1] < 0 and da.iloc[-2] >= 0: return "bear-cross"
    return "above" if da.iloc[-1] > 0 else "below"

def slope(s, n=10):
    n = min(n, len(s) - 1)
    return (s.iloc[-1] - s.iloc[-1 - n]) / n if n > 0 else 0.0

# ---------- main --------------------------------------------------------------
def main():
    try:
        s2 = json.load(open("step2_mtf.json"))
    except Exception:
        print("[FATAL] step2_mtf.json not found - run Step 2 first. GATE: BLOCKED"); sys.exit(2)
    if not s2.get("gate_cleared") and not __import__("os").environ.get("FI_ANALYZE_ALL"):
        print("[FATAL] Step-2 gate NOT cleared - resolve Step 2 before Step 3. GATE: BLOCKED"); sys.exit(2)

    ticker = s2["ticker"]; pretty = s2["pretty"]
    bias = s2["tally"]["direction"]                       # "Bullish" / "Bearish"
    bull = bias == "Bullish"
    interval = sys.argv[1] if len(sys.argv) > 1 else ("15m" if INTRADAY else "60m")
    rng = ANALYSIS.get(interval, "60d")
    print(f"[STEP3] {pretty} ({ticker}) | Step-2 bias: {bias} | analysis TF: {interval}")

    df = ohlc(ticker, rng, interval)
    if df is None or len(df) < 60:
        print("[FATAL] insufficient data for indicators. GATE: BLOCKED"); sys.exit(2)
    c = df["close"]; price = float(c.iloc[-1])
    has_vol = df["volume"].notna().sum() > len(df) * 0.5 and float(df["volume"].fillna(0).sum()) > 0

    # ---- compute everything ----
    e20, e50, e200 = ema(c, 20).iloc[-1], ema(c, 50).iloc[-1], ema(c, 200).iloc[-1] if len(df) >= 200 else np.nan
    fan = ("bull" if e20 > e50 > (e200 if not np.isnan(e200) else -np.inf) else
           "bear" if e20 < e50 < (e200 if not np.isnan(e200) else np.inf) else "mixed")
    mline, msig, mhist = macd(c)
    r = rsi(c); K, D = stoch(df); adx, pdi, mdi = adx_di(df)
    cc = cci(df); wr = williams_r(df)
    bmid, bup, blo, bbw = bollinger(c)
    bbw_pct = float((bbw.iloc[-1] <= bbw.rolling(120, min_periods=20).quantile(0.2).iloc[-1])) == 1
    ten, kij, spanA, spanB, chikou = ichimoku(df)
    cloud_top = np.nanmax([spanA.iloc[-1], spanB.iloc[-1]]); cloud_bot = np.nanmin([spanA.iloc[-1], spanB.iloc[-1]])
    cloud_flat = abs(slope(spanB.dropna(), 5)) < (0.0001 * price + 1e-9)

    vol_block = {}
    if has_vol:
        o = obv(df); m = mfi(df); vwap = vwap_intraday(df)
        hvn, lvn = volume_profile(df.tail(300))
        vol_block = {"obv_slope": round(float(slope(o, 20)), 2),
                     "obv_div": divergence(df, o),
                     "mfi": round(float(m.iloc[-1]), 1),
                     "vwap": round(float(vwap.iloc[-1]), 5),
                     "price_vs_vwap": "above" if price > vwap.iloc[-1] else "below",
                     "hvn": hvn, "lvn": lvn}

    # ---- INITIAL VALUES at move start (last opposing swing pivot) ----
    piv = pivots(df, 3)
    want = "L" if bull else "H"
    starts = [i for i, t in piv if t == want]
    mstart = starts[-1] if starts else max(0, len(df) - 20)
    initial = {"move_start_date": str(df["date"].iloc[mstart]),
               "rsi": round(float(r.iloc[mstart]), 1),
               "macd_hist": round(float(mhist.iloc[mstart]), 5),
               "adx": round(float(adx.iloc[mstart]), 1),
               "stoch_k": round(float(K.iloc[mstart]), 1),
               "stoch_d": round(float(D.iloc[mstart]), 1)}

    # ---- per-indicator readings + alignment vote vs bias ----
    def vote(is_bull_signal):  # native bool (numpy bools break the `is True`/`is False` checks)
        return bool(bool(is_bull_signal) == bull)
    macd_cross = cross(mline, msig)
    stoch_cross = cross(K, D)
    di_state = "bull" if pdi.iloc[-1] > mdi.iloc[-1] else "bear"
    inds = []
    inds.append(("EMA fan 20/50/200", f"{fan} (P {round(price,5)} vs E20 {round(e20,5)}/E50 {round(e50,5)}/E200 {round(e200,5) if not np.isnan(e200) else 'n/a'})", vote(fan == "bull") if fan != "mixed" else None))
    inds.append(("Price vs EMA200", "above" if price > e200 else "below", vote(price > e200) if not np.isnan(e200) else None))
    inds.append(("MACD(12,26,9)", f"hist {round(float(mhist.iloc[-1]),5)} ({'rising' if slope(mhist,3)>0 else 'falling'}), {macd_cross}, div={divergence(df, mhist)}", vote(mhist.iloc[-1] > 0 and slope(mhist,3) > 0)))
    inds.append(("Bollinger(20,2)", f"{'SQUEEZE' if bbw_pct else 'normal'}, price {'>upper' if price>bup.iloc[-1] else ('<lower' if price<blo.iloc[-1] else 'mid-band')}, bw {round(float(bbw.iloc[-1]),4)}", vote(price > bmid.iloc[-1])))
    ich_pos = "above cloud" if price > cloud_top else ("below cloud" if price < cloud_bot else "in cloud")
    inds.append(("Ichimoku", f"{ich_pos}, TK {cross(ten,kij)}, chikou {'confirms' if c.iloc[-1] > c.iloc[-27] else 'against'}, cloud {'flat' if cloud_flat else 'angled'}", vote(price > cloud_top) if ich_pos != "in cloud" else None))
    rsi_tl = rsi_trendline_break(r)
    inds.append(("RSI(14)", f"{round(float(r.iloc[-1]),1)} ({'OB' if r.iloc[-1]>70 else 'OS' if r.iloc[-1]<30 else 'neutral'}), div={divergence(df, r)}, TL-break={rsi_tl}", vote(r.iloc[-1] > 50)))
    inds.append(("Stochastic(14,3,3)", f"K {round(float(K.iloc[-1]),1)}/D {round(float(D.iloc[-1]),1)}, {stoch_cross}, {'OB' if K.iloc[-1]>80 else 'OS' if K.iloc[-1]<20 else 'mid'}", vote(K.iloc[-1] > D.iloc[-1])))
    inds.append(("ADX(14)+DI", f"ADX {round(float(adx.iloc[-1]),1)} ({'strong' if adx.iloc[-1]>40 else 'trend' if adx.iloc[-1]>25 else 'weak' if adx.iloc[-1]<20 else 'building'}), DI {di_state} (+DI {round(float(pdi.iloc[-1]),1)}/-DI {round(float(mdi.iloc[-1]),1)})", vote(di_state == "bull") if adx.iloc[-1] >= 20 else None))
    inds.append(("CCI(20)", f"{round(float(cc.iloc[-1]),1)} ({'>+100' if cc.iloc[-1]>100 else '<-100' if cc.iloc[-1]<-100 else 'mid'}), div={divergence(df, cc)}", vote(cc.iloc[-1] > 0)))
    inds.append(("Williams %R", f"{round(float(wr.iloc[-1]),1)} ({'OB' if wr.iloc[-1]>-20 else 'OS' if wr.iloc[-1]<-80 else 'mid'})", vote(wr.iloc[-1] > -50)))
    if has_vol:
        inds.append(("OBV", f"slope {vol_block['obv_slope']} ({'rising' if vol_block['obv_slope']>0 else 'falling'}), div={vol_block['obv_div']}", vote(vol_block["obv_slope"] > 0)))
        inds.append(("VWAP(intraday)", f"price {vol_block['price_vs_vwap']} VWAP {vol_block['vwap']}", vote(vol_block["price_vs_vwap"] == "above")))
        inds.append(("MFI(14)", f"{vol_block['mfi']} ({'buy' if vol_block['mfi']>50 else 'sell'} pressure)", vote(vol_block["mfi"] > 50)))
        inds.append(("Volume Profile", f"HVN {vol_block['hvn']} / LVN {vol_block['lvn']}", None))
    else:
        for nm in ("OBV", "VWAP(intraday)", "MFI(14)", "Volume Profile"):
            inds.append((nm, "N/A - feed has no volume (e.g. FX =X)", None))

    aligned = sum(1 for _, _, v in inds if v is True)
    against = sum(1 for _, _, v in inds if v is False)
    neutral = sum(1 for _, _, v in inds if v is None)
    check = aligned >= 6

    out = {"ticker": ticker, "pretty": pretty, "interval": interval, "bias": bias,
           "price": round(price, 5), "has_volume": has_vol,
           "indicators": [{"name": n, "reading": rd, "aligned": v} for n, rd, v in inds],
           "initial_values": initial,
           "aligned": aligned, "against": against, "neutral": neutral,
           "check_min6_align": check, "gate_cleared": check}
    json.dump(out, open("step3_indicators.json", "w"), indent=2, default=str)

    # ---- markdown ----
    L = [f"# STEP 3 - Indicator Analysis: {pretty}",
         f"_TF {interval} | Step-2 bias **{bias}** | price {round(price,5)} | volume feed: {'yes' if has_vol else 'NONE'}_\n",
         "| Indicator | Reading | Aligns? |", "|-----------|---------|:-------:|"]
    for n, rd, v in inds:
        mark = "PASS" if v is True else ("x" if v is False else "-")
        L.append(f"| {n} | {rd} | {mark} |")
    L.append(f"\n## INITIAL VALUES - first candle of the move ({initial['move_start_date']})")
    L.append(f"- RSI at move start: **{initial['rsi']}**")
    L.append(f"- MACD histogram: **{initial['macd_hist']}**")
    L.append(f"- ADX: **{initial['adx']}**")
    L.append(f"- Stoch K/D: **{initial['stoch_k']} / {initial['stoch_d']}**")
    L.append(f"- _baseline benchmark - compare against these throughout the trade_")
    L.append(f"\n## CHECK - alignment with {bias} bias")
    L.append(f"- aligned **{aligned}** | against **{against}** | neutral/NA **{neutral}**")
    if check:
        L.append(f"\n### :white_check_mark: GATE CLEARED - {aligned} indicators align (>=6) - proceed to Step 4")
    else:
        L.append(f"\n### :no_entry: GATE BLOCKED - only {aligned} align (<6) - do NOT proceed to Step 4")
    open("STEP3_INDICATORS.md", "w", encoding="utf-8").write("\n".join(L))

    print("\n".join(L).encode("ascii", "ignore").decode())
    print("\n[FILES] STEP3_INDICATORS.md | step3_indicators.json")
    sys.exit(0 if check else 1)

if __name__ == "__main__":
    main()
