# ADR-020: Combine Plan Adjustment With a State-Aware UI

## Status
Accepted

## Context
The user considers several observed planner sessions realistic, but wants better handling of unreachable targets, estimates of session costs, and notifications when a session is armed or stopped. The original departure is a real-world commitment: automatically extending it as far as the forecast horizon would hide an important choice. The user wants to adjust both the planned SoC and departure together without showing every option all the time.

The supplied P1 import/export energy counters measure the whole home, including household loads and the home battery; they are not EV-specific meters. The charger meter reports delivered AC energy but not its grid/solar source.

## Decision
- Keep starting SoC distinct from the target and retain a zero-delay reference departure internally. Both proposal sliders update the displayed session inputs immediately; manual departure edits establish a new reference and reset the delay to zero. Offer one combined dashboard preview, including feasibility and estimated cost as the controls change, without a duplicate Proposed departure row. Arm revalidates the displayed departure without adding the delay again.
- Let the user explicitly choose any later departure; never silently defer it to the full forecast horizon. The economy end of the SoC/cost choice uses forecast solar as a baseline, not a guarantee of no grid import.
- Replace separate `Eco`, `Balance`, and `Max` notification choices with the combined sliders. An infeasibility notification links to the dashboard, where the resulting SoC, departure, feasibility, and cost are previewed before acceptance. Offer only physically possible alternatives and clearly distinguish a partial target from a later full target.
- Keep the UI state-aware: when the charger is disconnected, show neither Arm nor Stop; when connected, present the action and other controls appropriate to the session state. Surface unavailable states and preserve recovery for an active session whose charger state is unavailable.
- Send arm and Stop information to the same phones at home used by the existing mode notification. Actionable choices link to the dashboard for joint slider adjustments.
- Show an estimated EV cost accumulated so far and the estimated remaining plan cost. Use the P1 and charger readings only with explicit attribution assumptions; do not claim they provide an exact EV-specific bill. Handle missing readings, resets, stale prices, and tracking gaps explicitly.
- Remain in read-only Step 4A: previews, selections, and notifications do not write to Easee. Home Assistant retesting and user acceptance remain prerequisites for Step 4B.

This supersedes only the no-user-facing-plan-display part of [ADR-016](ADR-016-observe-planner-before-live-control.md); its observation-first and single-writer boundaries remain unchanged. The dashboard remains focused on end-user decisions rather than raw tariff or forecast diagnostics.

## Consequences
### Positive
- The user can assess SoC, departure, and cost as one proposed plan rather than accepting an unexplained automatic delay.
- Controls and notifications provide the information relevant to the current session.
- Meter-based cost estimates can reflect observed charging progress without being mistaken for an exact EV bill.

### Negative
- Joint controls, infeasible-target handling, and counter-based cost estimation require explicit contracts and additional Home Assistant testing.
- Whole-home P1 measurements cannot identify the EV's exact grid/solar share, and forecast PV is not household surplus.

## Alternatives Considered
- **One SoC slider with a separately chosen automatic later completion:** Rejected because the user needs to control how much later the target can move.
- **Separate on-time and later-only slider workflows:** Rejected in favor of jointly adjusting SoC and departure for one plan.
- **Separate Eco, Balance, and Max actions:** Rejected in favor of adjusting a single combined plan with the two sliders.
- **Automatically extend to the end of the forecast:** Rejected because it could move the departure much later than the user intends.
- **Treat P1 consumption as the EV's actual cost:** Rejected because the meter includes the rest of the home and battery.
- **Show all controls at all times:** Rejected because irrelevant session actions and alternatives overwhelm the dashboard.

## Related ADRs
- [ADR-007: Manual car profiles and a dashboard session form](ADR-007-manual-car-profiles-and-session-ui.md)
- [ADR-013: Remove the session-input confirmation gate](ADR-013-remove-session-confirmation-gate.md)
- [ADR-016: Observe real planner output before live control](ADR-016-observe-planner-before-live-control.md)
- [ADR-019: Spread equal-price charging over available time](ADR-019-spread-equal-price-charging.md)

## Implementation Notes
- [x] Set proposal controls to target SoC from start SoC + 1% to 100% in 1% steps and a later-only departure delay in whole hours up to the solar forecast end (at most 24 hours), using template number sliders with dynamic bounds; planner coverage remains the effective forecast/tariff limit.
- [x] Estimate forward cost from forecast gross-PV energy at export price and remaining energy at import price. Estimate accumulated cost from charger energy and clamped net whole-home P1 flow; reject stale/missing readings, resets, stale tariffs, and gaps over 30 minutes. This is approximate, not an EV-specific bill.
- [x] Implement and locally test proposal previews, explicit revalidation on Arm, cost estimates, home-phone notifications, and reactive dashboard controls without an Easee write.
- [ ] Retest several sessions in Home Assistant and obtain acceptance before Step 4B.

## Metadata
**Created:** 2026-11-19  
**Related Design Docs:** [Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
