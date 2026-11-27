# ADR-016: Observe Real Planner Output Before Live Control

## Status
Superseded in part by [ADR-020](ADR-020-combined-plan-adjustment.md) for user-facing plan and cost previews; the read-only and single-writer boundary remains accepted.

## Context
Step 3 provides a deterministic planner, but its earlier Home Assistant call used synthetic inputs and did not verify the complete flow from the active session, tariff adapter, and solar forecast. Connecting it directly to the live controller would change charging behavior before the user had reviewed results based on real data. The existing controller must remain the sole Easee writer until that evidence is accepted.

The charger session-energy sensor may already have a nonzero value when the user manually arms a Smart session. Because the entered starting SoC represents the battery state at that moment, energy delivered before arming must not be subtracted from the remaining target.

## Decision
Split Step 4 into two gated phases:

1. **Step 4A — observation:** Assemble the active session, vehicle/site limits, normalized tariff response, and solar forecast; invoke the planner; and record the result in `sensor.easee_smart_charging_plan` history. Update on startup, session changes, normalized forecast updates, and every 15 minutes while a session is active. The sensor state is the current interval's allocated AC energy in kWh; attributes retain the plan, source metadata, inputs, and errors. This path makes no Easee writes and does not add a dashboard card.
2. **Step 4B — live integration:** Only after Home Assistant validation and the user's acceptance of several days of actual-input history may the planner output be connected to the existing live controller. Preserve the single-writer invariant and existing P1/home-battery balancing behavior.

At Start, capture the mapped charger session-energy counter in `input_text.easee_session_energy_baseline_kwh` before setting the Smart-session flag. The planner uses the nonnegative difference between the current counter and this baseline as measured AC energy delivered during the manually tracked session. An unavailable or decreasing counter is invalid and must make the plan unavailable rather than silently count pre-session energy or substitute zero.

## Consequences
### Positive
- The user can inspect actual tariff, forecast, and session inputs in planner history before charging behavior changes.
- The existing live controller remains the sole Easee writer throughout Step 4A.
- Energy delivered before the manually entered starting SoC is not credited toward the target.

### Negative
- Step 4 completion is gated on deployment validation and several days of history review.
- A reset or unavailable charger energy counter prevents a valid plan until the source becomes reliable.

### Neutral
- The observation entity is available in Home Assistant history and Developer Tools; it is not added to the end-user dashboard.
- Step 4A status or planner errors do not change the live charging limit.

## Alternatives Considered
- **Connect the planner to the controller immediately:** Rejected because the user requested real-input history review before actuation.
- **Keep validating with synthetic inputs only:** Rejected because it does not prove that the real adapter and session data are assembled correctly.
- **Use the raw session-energy reading without a baseline:** Rejected because charging may have started before the user arms the Smart session.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-015: Implement the energy planner in YAML/Jinja](ADR-015-offline-yaml-energy-planner.md)

## Implementation Notes
- [x] Add the read-only input-assembly script and planner-history sensor.
- [x] Capture and subtract the charger-energy baseline at Smart-session start.
- [ ] Validate the package in Home Assistant and review several days of actual-input history.
- [ ] Begin Step 4B only after the user accepts the observation evidence.

## Metadata
**Created:** 2026-11-16
**Author:** Repository maintainers
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md), [Algorithm and Data Flow](../algorithm.md)
**Constraints Referenced:** Single Easee writer; read-only observation before actuation; measured-energy baseline; YAML/Jinja-first.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
