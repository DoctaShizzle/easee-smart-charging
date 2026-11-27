# ADR-004: Define Charging Mode and Schedule Behavior

## Status
Accepted

## Context
Smart scheduling must extend the existing charging modes without losing Default's scheduled minimum and surplus following, the Solar-only no-grid intent, or immediate Boost requests.

## Decision
- **Default / Smart (clarified 2026-11-27):** With no active target session, the weekly schedule selects the inside or outside minimum. Live surplus may charge the car in either period. With an active target, the plan replaces the schedule minimum; grid energy is allowed when needed and feasible, including outside the weekly window.
- **Missing Smart inputs:** Notify and return to existing scheduled behavior when required tariff or forecast data is unavailable. The target is not guaranteed during this fallback.
- **Solar-only:** Make best-effort progress without importing from the grid and preserve the existing P1 and aggregate home-battery balancing behavior. If forecast data is unavailable, notify and keep the live no-grid control; never fall back to a schedule that could import grid energy.
- **Boost:** Charge immediately at the configured maximum, without tariff or forecast scheduling.

The display label versus internal mode value (`Default` or `Smart`) remains an implementation detail to resolve before changing mode entity compatibility.

## Consequences
### Positive
- Each mode has distinct, testable behavior.
- Solar-only's no-grid guarantee remains intact even during forecast failure.
- The existing schedule remains the baseline when no target session is active.

### Negative
- Smart-mode fallback does not guarantee the requested target.
- In Solar-only mode, the target cannot be promised when solar is insufficient.

### Neutral
- An active target may allow planned charging outside the weekly schedule.

## Alternatives Considered
- Apply Smart scheduling whenever the charger is connected, regardless of a target session; rejected because the existing weekly schedule remains the no-session behavior.
- Switch Solar-only to the schedule when its forecast is missing; rejected because that schedule could permit grid import.
- Allow tariff and forecast scheduling to control Boost; rejected because Boost remains immediate.

## Related ADRs
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)
- [ADR-007: Manual car profiles and session UI](ADR-007-manual-car-profiles-and-session-ui.md)
- [ADR-010: Separate schedule minima](ADR-010-separate-schedule-minima.md)

## Implementation Notes
- [x] The current controller retains Default, Boost, and Solar-only behavior.
- [ ] Implement and validate target-session behavior and missing-data handling. Implemented in Step 4B (planned floor; schedule fallback with notification; 0 A hold after the target is reached; vehicle maximum when infeasible; auto-stop at departure). Home Assistant session validation is pending.
- [ ] Resolve the display label versus internal mode value before changing the mode selector.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** Solar-only must not intentionally allocate grid energy; Boost requests current immediately; the no-target schedule selects a minimum rather than blocking surplus charging.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
