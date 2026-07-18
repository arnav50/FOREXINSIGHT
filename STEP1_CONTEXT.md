# STEP 1 - Asset Context: EUR/USD
_as of 2026-07-18 05:52 UTC | input `EURUSD`_

## 1. Asset Class
- **FOREX** - EUR/USD (`EURUSD=X`), base **EUR** / quote **USD**

## 2. Current Session
- **Asian**  (active: Asian)

## 3. Economic Calendar - high impact, next 48h  _(source: cache 8m old)_
- none scheduled for EUR, USD in the next 48h :white_check_mark:

## 4. HTF Correlation
- `DX-Y.NYB` expected **inverse**, measured 30d r=**-0.89** -> **CONFIRM**
- `^GSPC` expected **positive**, measured 30d r=**0.46** -> **CONFIRM**
- `GC=F` expected **positive**, measured 30d r=**0.24** -> **NEUTRAL**

## 5. Market Regime
- **TRANSITIONAL**  (ADX14=24.9, ATR%=0.51 vs med 0.61, BBW%=1.08)

## DOUBLE CHECK
- ticker: `EURUSD=X` | feed currency: **USD**
- 1 pip = 0.0001 USD
- pip/point value by lot (in USD): `{'standard(100k)': 10.0, 'mini(10k)': 1.0, 'micro(1k)': 0.1, 'nano(100)': 0.01}`
- lot sizes: standard=100k, mini=10k, micro=1k, nano=100 units
- spread: ~2.6 pip last-bar range (PROXY, not true spread)

## GATE
- PASS : 1_asset_class
- PASS : 2_session
- PASS : 3_calendar
- PASS : 4_correlation
- PASS : 5_regime
- PASS : dc_double_check

### :white_check_mark: GATE CLEARED - proceed to Step 2