# ADR-018: Plan Settable Current Targets and Active Durations in Step 4A

## Status
Accepted

## Context
Step 4A previously exposed a phase-aware minimum-current floor for each allocated energy slot. A floor alone does not describe how long to hold that current, so applying it for a full interval can deliver more than a small `allowed_energy_kwh` allocation. The planner already knows the actual remaining time in a partial current interval, the EV start-current threshold, the vehicle/site power limits, and the allocated AC energy.

The user wants the plan to show the whole-amp current limit intended for Easee, while retaining the read-only Step 4A boundary. The finer-grained live feedback may raise that planned baseline when measured solar surplus is higher than forecast. Actual delivered energy is available from the charger session-energy counter, but it does not identify whether energy came from PV or the grid.

## Decision
- For each allocated slot, calculate `required_current_a` from allocated AC energy and the slot's actual available duration.
- Produce a whole-amp `target_current_a`, rounded up from the required current, raised to the configured EV start-current threshold for positive allocations, and capped at the installed whole-amp charger limit. Zero allocation has a 0 A target.
- Calculate `target_power_kw` using the target current, phase count, and nominal phase voltage, capped by the vehicle and site power limits. Use the same effective site/vehicle power ceiling when calculating slot energy capacity.
- Calculate `planned_active_duration_seconds` from the allocated AC energy and estimated power at the target current. `planned_charge_start_utc` is the available slot start; the planned end is the start plus the calculated active duration. For partial current intervals, only the remaining interval duration is available.
- When a positive allocation is below the EV minimum-current rate for the entire slot, use the EV minimum-current setpoint for a shorter planned active window rather than holding it for the full slot. Zero-energy slots target 0 A and have no active window.
- Set the read-only `sensor.easee_smart_charging_plan` state to the first/current slot's `target_current_a`; preserve per-slot energy, current, estimated power, and active-window fields in its attributes.
- Keep Step 4A observational; the computed current is not sent to Easee in this phase. In Step 4B, apply the accepted target/window through the single live controller, use measured delivered energy to stop or replan rather than relying on estimated duration alone, and allow real-time feedback to increase current above the planned baseline when actual surplus is higher than forecast.

These are nominal planning calculations based on 230 V per phase and the configured vehicle power ceiling. Actual voltage, vehicle draw, current ramping, and charger-energy reporting may differ; Step 4B must reconcile those differences from measured delivery.

This decision supersedes in part [ADR-017](ADR-017-phase-aware-minimum-current-floor.md): the phase-aware mapping and site power cap remain, while its floor-only output and deferred partial-slot/minimum-current calculation are replaced by this target-current-and-duration schedule.

## Consequences
### Positive
- The planner now describes a concrete whole-amp target and planned active window for every allocated interval.
- Partial current intervals use only their remaining time.
- Small energy allocations do not imply holding the EV minimum current for the full slot.
- Step 4A remains disconnected from Easee writes, so real-input history can still be reviewed before live integration.

### Negative
- The duration is an estimate, not a guarantee of delivered kWh; actual vehicle power, voltage, feedback ramping, and meter resolution can change delivery.
- Step 4B must stop or replan using measured energy, especially when real-time solar feedback raises current above the planned target.

### Neutral
- The planner's target is the baseline current limit for an allocated slot. The live feedback controller may raise it, but Step 4A itself makes no charger command.
- The session-energy counter tracks total charger-delivered AC energy and cannot attribute it to PV versus grid.

## Alternatives Considered
- **Keep only a per-slot minimum-current floor:** Rejected because a current floor without an active duration can exceed a partial energy allocation when held for an entire slot.
- **Lower the whole-amp target instead of shortening its duration:** Rejected because Easee/EV operation has a minimum start current and the continuous average current may not be a valid setpoint.
- **Use the estimated duration as the only live stop condition:** Rejected because actual power and live feedback can change; Step 4B must reconcile against measured charger energy.
- **Issue the target current to Easee during Step 4A:** Rejected because Step 4A remains observation-only until its Home Assistant history is accepted.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-016: Observe real planner output before live control](ADR-016-observe-planner-before-live-control.md)
- [ADR-017: Include phase-aware minimum-current floors in Step 4A](ADR-017-phase-aware-minimum-current-floor.md)

## Implementation Notes
- [x] Add per-slot target current, estimated power, active duration, and planned start/end fields.
- [x] Handle partial current intervals and below-minimum energy allocations in the planner.
- [x] Update the sensor state and Step 4A/4B documentation without adding a charger write path.
- [ ] Validate the package in Home Assistant and review several days of actual-input history.
- [ ] Apply the accepted schedule in Step 4B with measured-energy stopping/replanning and real-time feedback.

## Metadata
**Created:** 2026-11-16
**Author:** Repository maintainers
**Related Design Docs:** [Smart-Charging Migration Plan](../smart-charging-migration-plan.md), [Algorithm and Data Flow](../algorithm.md)
**Constraints Referenced:** Whole-amp Easee limit; vehicle and site power ceilings; EV minimum-current threshold; partial-slot timing; read-only observation before actuation; measured-energy reconciliation; single Easee writer.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Planner calculation is part of Step 4A; live application remains in Step 4B.
