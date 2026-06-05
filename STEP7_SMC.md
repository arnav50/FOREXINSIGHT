# STEP 7 - Smart Money Concepts: NZD/USD
_bias **Bearish** | price 0.5869578123092651_

## Market Structure (SMC)
- **Daily**: int-BOS none  | ext-BOS none  | CHOCH none  | premium (eq 0.58693)
- **4H**: int-BOS none  | ext-BOS none  | CHOCH none  | discount (eq 0.59059)
- **1H**: int-BOS none  | ext-BOS none  | CHOCH none  | discount (eq 0.59035)
- **15M**: int-BOS none  | ext-BOS BOS bear | CHOCH none  | discount (eq 0.58762)

**AMD phase:** Manipulation (liquidity grab phase)

## Order Blocks
| TF | Dir | Body | State | Dist(ATR) | In-play | Note |
|----|-----|------|-------|:---------:|:-------:|------|
| 4H | bear | 0.59687-0.59694 | Fresh | 6.87 | - |  |
| 15M | bear | 0.58875-0.58879 | Fresh | 11.25 | - |  |
| 4H | bull | 0.58672-0.5871 | Mitigated | 0.04 | Y |  |
| 1H | bull | 0.58672-0.58727 | Mitigated | 0.06 | Y |  |
| 1H | bull | 0.58672-0.58727 | Mitigated | 0.06 | Y |  |
| 15M | bull | 0.58685-0.58689 | Breaker | 0.53 | Y | now acts as opposing S/R |
| 4H | bull | 0.58572-0.58593 | Breaker | 0.78 | Y | now acts as opposing S/R |
| 15M | bull | 0.58661-0.58699 | Mitigated | 0.96 | Y |  |
| 15M | bull | 0.58661-0.58699 | Mitigated | 0.96 | Y |  |
| 4H | bull | 0.58758-0.58928 | Breaker | 1.01 | Y | now acts as opposing S/R |
| 15M | bull | 0.58706-0.58723 | Breaker | 1.18 | Y | now acts as opposing S/R |
| 1H | bull | 0.5861-0.58634 | Mitigated | 1.36 | Y |  |
| 15M | bull | 0.5872-0.58727 | Breaker | 1.71 | - | now acts as opposing S/R |
| 1H | bear | 0.58792-0.58796 | Breaker | 1.81 | - | now acts as opposing S/R |
| 15M | bear | 0.58654-0.58672 | Breaker | 2.03 | - | now acts as opposing S/R |
| 4H | bull | 0.5835-0.58428 | Mitigated | 2.12 | - |  |

## Liquidity
- **Daily**: liq above 0.59231 / below 0.58358 | swept buy-side @ 0.59231 | swept sell-side @ 0.59345
  - trendline liquidity: support TL @ 0.58301 (4t✓, sell-side stops below) | resistance TL @ 0.60151 (4t✓, buy-side stops above)
- **4H**: liq above 0.58793 / below 0.58197 | swept buy-side @ 0.58793 | swept sell-side @ 0.58764
  - trendline liquidity: support TL @ 0.58767 (0t, sell-side stops below) | resistance TL @ 0.58751 (3t✓, buy-side stops above)
- **1H**: liq above 0.58819 / below 0.58334 | swept buy-side @ 0.58819
  - trendline liquidity: support TL @ 0.58717 (1t, sell-side stops below) | resistance TL @ 0.58995 (2t, buy-side stops above)
- **15M**: liq above 0.58699 / below 0.5868 | swept buy-side @ 0.58699
  - trendline liquidity: support TL @ 0.58682 (3t✓, sell-side stops below) | resistance TL @ 0.58767 (0t, buy-side stops above)

## Smart Money Entry Model
1. HTF liquidity target: **0.58358**
2. LTF manipulation / sweep: **Y**
3. CHOCH on entry TF (1H): **-**
4. Fresh OB in play: **-**
   - premium/discount favourable for bearish: -

## CHECK - liquidity swept before entry AND fresh unmitigated OB in play
- no fresh unmitigated aligned OB in play

### :no_entry: GATE BLOCKED - no fresh unmitigated aligned OB in play - do NOT proceed to Step 8