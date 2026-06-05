# STEP 1 - Asset Context: NZD/USD
_as of 2026-06-04 20:19 UTC | input `NZDUSD`_

## 1. Asset Class
- **FOREX** - NZD/USD (`NZDUSD=X`), base **NZD** / quote **USD**

## 2. Current Session
- **New York**  (active: New York)

## 3. Economic Calendar - high impact, next 48h  _(source: cache 6m old)_
- :warning: **3 high-impact event(s)** for NZD, USD:
  - `Fri 12:30 UTC` **USD** Average Hourly Earnings m/m (fc 0.3% / prev 0.2%)
  - `Fri 12:30 UTC` **USD** Non-Farm Employment Change (fc 85K / prev 115K)
  - `Fri 12:30 UTC` **USD** Unemployment Rate (fc 4.3% / prev 4.3%)

## 4. HTF Correlation
- `DX-Y.NYB` expected **inverse**, measured 30d r=**-0.76** -> **CONFIRM**
- `GC=F` expected **positive**, measured 30d r=**0.38** -> **CONFIRM**
- `^GSPC` expected **positive**, measured 30d r=**0.31** -> **CONFIRM**

## 5. Market Regime
- **RANGING**  (ADX14=13.4, ATR%=1.01 vs med 1.0, BBW%=3.09)

## DOUBLE CHECK
- ticker: `NZDUSD=X` | feed currency: **USD**
- 1 pip = 0.0001 USD
- pip/point value by lot (in USD): `{'standard(100k)': 10.0, 'mini(10k)': 1.0, 'micro(1k)': 0.1, 'nano(100)': 0.01}`
- lot sizes: standard=100k, mini=10k, micro=1k, nano=100 units
- spread: ~0.0 pip last-bar range (PROXY, not true spread)

## GATE
- PASS : 1_asset_class
- PASS : 2_session
- PASS : 3_calendar
- PASS : 4_correlation
- PASS : 5_regime
- PASS : dc_double_check

### :white_check_mark: GATE CLEARED - proceed to Step 2  *(but HIGH-IMPACT NEWS within 48h - size down / avoid event)*