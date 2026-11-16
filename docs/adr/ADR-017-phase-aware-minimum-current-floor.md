# ADR-017: Include Phase-Aware Minimum-Current Floors in Step 4A

## Status
Accepted

## Context
Step 4A observes planner results using real session, tariff, and forecast data without changing charger behavior. An energy-only history state is difficult to compare with the current limits used by the live controller, so the plan should expose the current corresponding to each slot's allocated AC energy.

The current is not an Easee command in Step 4A. Step 4B will consume the observation only after Home Assistant validation and user acceptance of several days of history. The calculation must account for the configured vehicle ceiling, charger current limit, phase topology, and the EV's minimum current for starting. Actual charger-delivered AC energy is already measured from the session-energy counter minus the baseline captured when Smart is armed.

## Decision
- Update the Step 4A sensor-state detail recorded in ADR-016; its read-only observation gate and sole-writer constraint remain unchanged.
- Store phase counts alongside each supported vehicle/supply/charger-mode AC power profile. Automatic mode uses the highest supported phase count: the VW ID.3 uses two phases on 3x220 V and three phases on 3x400 V + N; the Peugeot e-Expert has no configured Automatic mode on 3x220 V and uses three phases on 3x400 V + N.
- Cap the planner's effective AC power by both the selected vehicle ceiling and the site maximum current multiplied by phase count and the existing 230 V nominal phase-voltage constant.
- For each allocated interval, expose the calculated required current and a whole-amp minimum-current floor. Zero allocations have a zero floor; positive allocations are rounded up and raised to the configured EV start-current threshold, without exceeding the site current limit.
- Set `sensor.easee_smart_charging_plan` state to the current interval's minimum-current floor in A, while retaining per-slot allowed AC energy, required current, and minimum current in its attributes.
- Keep Step 4A read-only. Step 4B must use measured delivery and remaining slot time to handle whole-amp rounding and allocations below the EV minimum-current threshold. It may raise current above the planner floor when live feedback confirms solar surplus.

Step 4A uses the latest solar forecast to rank intervals and the measured charger-energy delta to recalculate remaining demand. It does not compare actual PV production with forecast; real-time PV response remains part of Step 4B.

## Consequences
### Positive
- Planner history can be compared directly with phase-aware current limits while preserving the original energy allocation for diagnosis.
- Site-current feasibility is reflected in the planner's maximum plannable energy.
- The existing live controller remains the sole Easee writer until Step 4B is accepted.

### Negative
- The configured 6 A start threshold and whole-amp rounding can make a slot's minimum floor deliver more energy than its allocation if held for the entire slot.
- Step 4B must reconcile current-floor control with partial intervals and measured delivery; the observation sensor alone is not safe to use as a charger setpoint.

### Neutral
- The current sensor state describes a calculated minimum floor, not actual current or delivered energy.
- The charger session-energy counter remains the source of actual delivered AC kWh, regardless of whether that energy came from PV or the grid.

## Alternatives Considered
- **Keep kWh as the sensor state and defer current calculation to Step 4B:** Rejected because the user wants to inspect the planned minimum current in Step 4A history.
- **Publish only an exact fractional current:** Rejected because the live charger limit is whole-amp and the plan needs to expose the minimum threshold that affects a future control policy; the unrounded calculation is retained separately for diagnosis.
- **Connect the calculated current to Easee during Step 4A:** Rejected because real-input history must be reviewed before live actuation.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-011: Store explicit vehicle AC ceilings by supply and charger mode](ADR-011-explicit-vehicle-ac-ceilings.md)
- [ADR-016: Observe real planner output before live control](ADR-016-observe-planner-before-live-control.md)

## Implementation Notes
- [x] Add per-profile phase-count mappings for supported vehicle/supply/mode combinations.
- [x] Calculate phase-aware slot current floors and cap planning power by the site current limit.
- [x] Expose current as the observation sensor state and preserve energy/current details in attributes.
- [ ] Validate the package in Home Assistant and review several days of actual-input history.
- [ ] Integrate the accepted floor with real-time feedback only after Step 4A is accepted.

## Metadata
**Created:** 2026-11-16
**Author:** Repository maintainers
**Related Design Docs:** [Smart-Charging Migration Plan](../smart-charging-migration-plan.md), [Algorithm and Data Flow](../algorithm.md)
**Constraints Referenced:** Phase-aware vehicle profiles; 230 V nominal phase conversion; read-only observation before actuation; measured-energy baseline; single Easee writer.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is part of Step 4A.
