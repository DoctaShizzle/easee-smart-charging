# Investigation note: ID.3 reached 95% when Smart estimated 100%

**2026-11-29 | Working hypothesis, not a confirmed meter interpretation.** For the reported session, Easee showed about **24 kWh**, Smart showed about **27 kWh of AC-equivalent progress**, and the car showed **95%** when Smart estimated **100%**. The session ran at **90% efficiency**; **92%** is the later configuration. The ID.3 profile uses **58 kWh** usable capacity and **zero target margin**.

## Why the counter correction is suspect

Between Easee reports, [Smart tracking](../packages/easee_charging_sessions.yaml) integrates charger power as AC energy. Once it has a counter baseline, an advancing Easee counter **replaces** the estimate for that interval with `counter delta / efficiency`. This treats the counter as energy already stored in the battery. If Easee instead measures AC delivered **to the car**, before onboard charging losses, that division overstates progress. [Easee's observation reference](https://developer.easee.com/docs/charger-observation-ids) calls it "Session accumulated energy (kWh)"; it does not identify it as battery energy.

Assuming the two totals cover the same interval and the counter measures charger-side AC:

| Calculation | Reported session: 90% | Later configuration: 92% |
|---|---:|---:|
| Battery gain implied by 24 kWh from Easee | 24 x 0.90 = 21.60 kWh | 24 x 0.92 = 22.08 kWh |
| Battery gain Smart credits for 27 kWh AC-equivalent | 27 x 0.90 = 24.30 kWh | 27 x 0.92 = 24.84 kWh |
| Difference on a 58 kWh battery | 2.70 kWh = 4.7 percentage points | 2.76 kWh = 4.8 percentage points |
| What the correction alone would credit for exactly 24 kWh of anchored counter increments | 24 / 0.90 = **26.67 kWh AC-equivalent** | 24 / 0.92 = **26.09 kWh AC-equivalent** |

Using the session's actual 90% accounts for **another 0.58 kWh AC-equivalent** compared with the 92% calculation. **26.67 kWh rounds to 27 kWh**; the direction and size fit the observation better than the later setting does. That is not proof: both readings were approximate, Easee counts from plug-in while Smart counts from Arm, the first changed report may only establish the baseline, and Smart can integrate power after the final Easee report.

## How to verify on the next session

After the first counter baseline is established, capture two consecutive advancing Easee reports: their timestamps and raw kWh, the **uncorrected** power integral at both reports, and Smart progress immediately before and after the correction. Compare **deltas over that same interval**, not end totals. Record the efficiency in effect and the car's displayed SoC at Arm and when Smart declares the target reached.

If the counter and uncorrected AC integral repeatedly advance together (e.g. both by 2.00 kWh), but Smart credits `2.00 / 0.90 = 2.22 kWh` for the interval, that supports reconciling AC kWh **one-for-one** and applying efficiency only when estimating battery gain. Verify the measurement basis before changing the formula or tuning efficiency.
