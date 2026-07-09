# ForexInsight

An institutional-style, multi-step trade-analysis pipeline for forex, metals, commodities, and indices. It pulls **live market data** (Yahoo Finance + ForexFactory economic calendar), runs each asset through a 10-step confluence model, and bakes the results into a self-contained HTML dashboard you can open by double-click.

A setup only **qualifies** when it scores **≥ 7/10 confluence points** *and* meets a minimum **1:2 reward-to-risk** with passing pre-order checks.

---

## The 10-step pipeline

| Step | Script | What it does |
|------|--------|--------------|
| 1 | `01_asset_context.py` | Asset class, session, high-impact news (48h), HTF correlation, market regime |
| 2 | `02_mtf_trend.py` | Multi-timeframe trend alignment |
| 3 | `03_indicators.py` | Indicator analysis (RSI, ADX, ATR, etc.) |
| 4 | `04_candlesticks.py` | Candlestick pattern detection |
| 5 | `05_price_action.py` | Price action / market structure |
| 6 | `06_zones.py` | Supply & demand zones |
| 7 | `07_smc.py` | Smart Money Concepts |
| 8 | `08_vcp.py` | VCP + 3rd-leg breakout |
| 9 | `09_gann.py` | Gann theory |
| 10 | `10_synthesis.py` | Scores the 10-point confluence table and builds the trade plan |

Each step writes a `stepN_*.json` file (raw data) and a `STEPN_*.md` file (human-readable report).

---

## Requirements

- **Python 3.10+**
- Packages: `requests`, `pandas`, `numpy` (batch pipeline) + `websockets` (live mode)

Install the packages if needed:

```cmd
pip install requests pandas numpy websockets
```

---

## How to run

Open a terminal (Command Prompt / PowerShell) in the project folder:

```cmd
cd /d c:\Users\rSTAR_User\Documents\Invsestment\ForexInsight
```

> **`python` vs `py`:** run `python --version` first. If it prints a version, use `python` in the commands below. If it says *"not recognized"*, use the Windows Python launcher instead — replace `python` with `py -3.10` (e.g. `py -3.10 run_all.py`).

### 1. Run the swing scan

```cmd
python run_all.py
```

This scans the default 9-pair watchlist (EURUSD, GBPJPY, XAUUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD) in **swing** mode, sizes every plan for a **$100 account at 1% risk**, and writes `scan_results.json`.

### 2. Run the intraday scan

```cmd
python run_all.py --intraday
```

This runs the same 10-step pipeline in **intraday** mode (Daily/4H bias, 15M/5M trigger) and writes `scan_results_intraday.json`. It does **not** overwrite the swing results — the dashboard shows both.

### 3. Build and open the dashboard

```cmd
python 11_build_frontend.py --open
```

This produces `forexinsight_dashboard.html` (self-contained — opens by double-click, no server needed) and launches it in your browser. The dashboard has a top-level **📊 Swing / ⚡ Intraday** view switcher; each view leads with the best pair (entry / stop / targets) and keeps its own watchlist overview and per-pair 10-step tabs.

### Full sequence (copy-paste)

```cmd
python run_all.py
python run_all.py --intraday
python 11_build_frontend.py --open
```

Or as a one-liner:

```cmd
python run_all.py && python run_all.py --intraday && python 11_build_frontend.py --open
```

### 4. Live real-time mode (WebSocket)

The batch scan above is a snapshot — data is fresh only at the moment you ran it. For
**real-time updates**, start the live bridge:

```cmd
py -3.10 live_server.py
```

This:

1. Connects to **Yahoo's streaming WebSocket** (`wss://streamer.finance.yahoo.com`), decodes
   the live price ticks, and re-broadcasts them to the dashboard over a **local WebSocket**
   (`ws://localhost:8765`).
2. Builds + opens the dashboard, which now shows a **● LIVE** status bar, live-updating
   prices in the watchlist, and — on each trade card — the live price, live **Δ to entry / Δ to
   stop**, and **ENTRY TRIGGERED / TARGET HIT / STOP HIT** alerts as price moves.
3. Re-runs the **full 10-step analysis** (swing + intraday) in a continuous loop and reloads
   the dashboard whenever a fresh scan lands.

> **On "per-tick" re-analysis:** ticks arrive many times per second and a full 9-pair scan
> takes ~a minute of REST calls, so re-scanning on literally every tick is impossible and
> would get rate-limited. Instead, **prices stream continuously on every tick**, and the full
> re-analysis runs back-to-back in a loop with a `--min-interval` floor. That's the faithful
> "always re-analyzing from live data".

Live-mode options:

```cmd
py -3.10 live_server.py --no-open              # don't launch a browser
py -3.10 live_server.py --no-reanalyze         # stream prices only, no background re-scan
py -3.10 live_server.py --port 8765 --min-interval 30 --account 100 --risk 1
py -3.10 live_server.py EURUSD=X XAUUSD GBPJPY  # override the subscription list
```

If `live_server.py` is **not** running, the dashboard still opens as a normal static file — it
just shows the last baked scan with the live bar reading "offline". Press `Ctrl+C` to stop the
bridge.

---

## Options

**Scan specific symbols only:**

```cmd
python run_all.py EURUSD XAUUSD GBPJPY
```

**Account size & risk %** (defaults: `$100` account, `1%` risk):

```cmd
python run_all.py --account 500 --risk 1.5
```

> Sizing is reported in standard lots **and** units. When the correct 1%-risk size falls below the typical broker minimum (0.01 lot / 1,000 units), the plan flags it as **below broker minimum** — meaning it isn't tradeable as-is at most brokers on that account size.

**Write to a custom results file:**

```cmd
python run_all.py --out my_scan.json
```

**Run a single step manually** (uses the loose `stepN_*.json` files):

```cmd
python 01_asset_context.py XAUUSD
python 10_synthesis.py 100 1
```

> `10_synthesis.py [account] [risk%]` — the args override the `$100 / 1%` default. You can also set `FI_ACCOUNT` / `FI_RISK_PCT` environment variables.

---

## Supported symbols

- **Forex pairs:** `EURUSD`, `GBPJPY`, `USDJPY`, … (any 6-letter major/cross)
- **Metals & commodities:** `XAUUSD` / `GOLD`, `XAGUSD` / `SILVER`, `WTI` / `USOIL`, `BRENT`, `NATGAS`, `COPPER`
- **Indices:** `US30`, `US500`, `NAS100`, `GER40`, `UK100`, `JP225`, `DXY`

---

## Output files

| File | Description |
|------|-------------|
| `scan_results.json` | Swing scan results (from `python run_all.py`) |
| `scan_results_intraday.json` | Intraday scan results (from `python run_all.py --intraday`) |
| `forexinsight_dashboard.html` | Self-contained dashboard with Swing / Intraday views, watchlist overview + per-asset tabs |
| `stepN_*.json` | Raw per-step data (regenerated each run) |
| `STEPN_*.md` | Human-readable per-step reports |
| `ff_calendar_cache.json` | Cached ForexFactory economic calendar |

---

## Notes

- Data is fetched live, so results change with the market and require an internet connection.
- The dashboard renders all data server-side and bakes it into the HTML, so the file is fully portable.


run below cmd 
py -3.10 run_all.py
py -3.10 run_all.py
py -3.10 11_build_frontend.py --open