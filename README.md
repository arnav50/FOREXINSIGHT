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
- Packages: `requests`, `pandas`, `numpy`

Install the packages if needed:

```cmd
pip install requests pandas numpy
```

---

## How to run

Open a terminal (Command Prompt / PowerShell) in the project folder:

```cmd
cd /d c:\Users\rSTAR_User\Documents\Invsestment\ForexInsight
```

### 1. Run the analysis pipeline

```cmd
python run_all.py
```

This scans the default 9-pair watchlist (EURUSD, GBPJPY, XAUUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD) in **swing** mode and writes `scan_results.json`.

### 2. Build and open the dashboard

```cmd
python 11_build_frontend.py --open
```

This produces `forexinsight_dashboard.html` (self-contained — opens by double-click, no server needed) and launches it in your browser.

### One-liner (run, then build + open)

```cmd
python run_all.py && python 11_build_frontend.py --open
```

---

## Options

**Scan specific symbols only:**

```cmd
python run_all.py EURUSD XAUUSD GBPJPY
```

**Intraday mode** (Daily/4H bias, 15M/5M trigger) instead of swing:

```cmd
python run_all.py --intraday
```

**Run a single step manually** (uses the loose `stepN_*.json` files):

```cmd
python 01_asset_context.py XAUUSD
python 10_synthesis.py 10000 1
```

> If `python` isn't recognized, use the Python launcher: `py run_all.py` or `py -3.10 run_all.py`.

---

## Supported symbols

- **Forex pairs:** `EURUSD`, `GBPJPY`, `USDJPY`, … (any 6-letter major/cross)
- **Metals & commodities:** `XAUUSD` / `GOLD`, `XAGUSD` / `SILVER`, `WTI` / `USOIL`, `BRENT`, `NATGAS`, `COPPER`
- **Indices:** `US30`, `US500`, `NAS100`, `GER40`, `UK100`, `JP225`, `DXY`

---

## Output files

| File | Description |
|------|-------------|
| `scan_results.json` | Full multi-asset scan results (from `run_all.py`) |
| `forexinsight_dashboard.html` | Self-contained dashboard with watchlist overview + per-asset tabs |
| `stepN_*.json` | Raw per-step data (regenerated each run) |
| `STEPN_*.md` | Human-readable per-step reports |
| `ff_calendar_cache.json` | Cached ForexFactory economic calendar |

---

## Notes

- Data is fetched live, so results change with the market and require an internet connection.
- The dashboard renders all data server-side and bakes it into the HTML, so the file is fully portable.
