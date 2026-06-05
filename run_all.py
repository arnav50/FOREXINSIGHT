"""Run the full 01->10 pipeline on a watchlist of assets (real market data) and collect
every asset's step1-10 results into scan_results.json for the multi-asset dashboard.

Uses FI_ANALYZE_ALL=1 so every step computes its REAL analysis & gate (no forcing); the
Step-10 synthesis still enforces the 7/10 + R:R gates for the final verdict.

Usage:  python run_all.py [SYM ...]      (default = the 9-pair forex/metal watchlist)
        python 11_build_frontend.py --open   # then rebuild & view the dashboard
"""
import subprocess, sys, json, os, datetime as dt

DEFAULT = ["EURUSD", "GBPJPY", "XAUUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"]
SCRIPTS = ["02_mtf_trend.py", "03_indicators.py", "04_candlesticks.py", "05_price_action.py",
           "06_zones.py", "07_smc.py", "08_vcp.py", "09_gann.py", "10_synthesis.py"]
STEP_JSON = ["step1_context.json", "step2_mtf.json", "step3_indicators.json", "step4_candles.json",
             "step5_structure.json", "step6_zones.json", "step7_smc.json", "step8_vcp.json",
             "step9_gann.json", "step10_plan.json"]

def load(f):
    try:
        with open(f) as fh: return json.load(fh)
    except Exception: return None

def main():
    syms = [s.upper().replace("/", "") for s in (sys.argv[1:] or DEFAULT)]
    env = os.environ.copy(); env["FI_ANALYZE_ALL"] = "1"
    py = sys.executable
    # clear stale step files so a failed asset can't leak prior data
    for f in STEP_JSON:
        try: os.remove(f)
        except OSError: pass
    assets = []
    for i, sym in enumerate(syms, 1):
        print(f"[{i}/{len(syms)}] {sym} ...", end=" ", flush=True)
        r = subprocess.run([py, "01_asset_context.py", sym], env=env, capture_output=True, text=True)
        if not load("step1_context.json"):
            print("step1 failed - skipped"); continue
        for sc in SCRIPTS:
            subprocess.run([py, sc], env=env, capture_output=True, text=True)
        bundle = {f: load(f) for f in STEP_JSON}
        s10 = bundle["step10_plan.json"] or {}
        gates = sum(1 for f in STEP_JSON if (bundle[f] or {}).get("gate_cleared"))
        assets.append({"symbol": sym, "steps": bundle,
                       "score": s10.get("score"), "qualifies": bool(s10.get("qualifies")),
                       "gates": gates})
        print(f"score {s10.get('score')}/10 gates {gates}/10 "
              f"{'QUALIFIES' if s10.get('qualifies') else 'no-trade'}")
        # reset between assets so the next run starts clean
        for f in STEP_JSON:
            try: os.remove(f)
            except OSError: pass
    assets.sort(key=lambda a: (-(a["score"] or -1), -a["gates"]))
    out = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "assets": assets}
    json.dump(out, open("scan_results.json", "w"), indent=2, default=str)
    print(f"\n[OK] scan_results.json written for {len(assets)} asset(s)")
    qual = [a["symbol"] for a in assets if a["qualifies"]]
    print("QUALIFYING:", ", ".join(qual) if qual else "none (no setup meets 7/10 + R:R right now)")

if __name__ == "__main__":
    main()
