# STEP 1 - Asset Context: NZD/USD
_as of 2026-06-16 16:33 UTC | input `NZDUSD`_

## 1. Asset Class
- **FOREX** - NZD/USD (`NZDUSD=X`), base **NZD** / quote **USD**

## 2. Current Session
- **New York**  (active: New York)

## 3. Economic Calendar - high impact, next 48h  _(source: cache 20m old)_
- :warning: **5 high-impact event(s)** for NZD, USD:
  - `Wed 18:00 UTC` **USD** Federal Funds Rate (fc 3.75% / prev 3.75%)
  - `Wed 18:00 UTC` **USD** FOMC Economic Projections (fc - / prev -)
  - `Wed 18:00 UTC` **USD** FOMC Statement (fc - / prev -)
  - `Wed 18:30 UTC` **USD** FOMC Press Conference (fc - / prev -)
  - `Wed 22:45 UTC` **NZD** GDP q/q (fc 0.8% / prev 0.2%)

## 4. HTF Correlation
- `GC=F` expected **positive**, measured 30d r=**0.46** -> **CONFIRM**
- `^GSPC` expected **positive**, measured 30d r=**0.47** -> **CONFIRM**
- `DX-Y.NYB` expected **inverse**, measured 30d r=**-0.73** -> **CONFIRM**

## 5. Market Regime
- **RANGING**  (ADX14=16.5, ATR%=0.96 vs med 1.01, BBW%=3.48)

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