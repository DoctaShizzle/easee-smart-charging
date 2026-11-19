# ADR-003: Separate the 15-Minute Planner from Live Current Control

## Status
Accepted

## Context
Tariffs and solar forecasts are useful for choosing when to charge, but they are estimates and cannot replace fast feedback from the P1 meter and aggregate home-battery power sensor. The existing controller adjusts charging current approximately every 10 seconds.

## Decision
Plan charging energy or an allowed charging envelope in 15-minute intervals. Keep the existing fast P1 and aggregate home-battery feedback authoritative for current adjustments, and feed measured delivered energy into subsequent plans. A planned slot is not a fixed-amperage command.

During planner validation, test planner output without connecting it to the Easee command path. This is offline or simulated validation, not a second live controller.

## Consequences
### Positive
- Tariffs and forecasts influence scheduling without replacing real-time balancing.
- Replanning can correct for energy that was not actually delivered.

### Negative
- The planner and live controller need a clear interface for slot energy limits and actual energy feedback.
- Forecast and controller timing must be reconciled at slot boundaries.

### Neutral
- The initial live-control cadence remains approximately 10 seconds.

## Alternatives Considered
- Apply one fixed current for each 15-minute slot; rejected because it would discard the existing real-time feedback behavior.
- Let the planner write directly to Easee during validation; rejected because validation must not create another live writer.

## Related ADRs
- [ADR-002: Direct Home Assistant controller cutover](ADR-002-direct-ha-controller-cutover.md)
- [ADR-005: Provider-neutral tariff inputs](ADR-005-provider-neutral-tariff-inputs.md)
- [ADR-006: Open-Meteo and PV model](ADR-006-open-meteo-and-pv-model.md)

## Implementation Notes
- [x] Define and test the planner-to-controller energy-envelope interface. `sensor.easee_smart_charging_control` turns the plan's envelope into one floor/target/fallback decision; the controller stays the only Easee writer.
- [x] Validate the planner offline before connecting it to the live controller (Step 3, then Step 4A observation accepted 2026-11-19).

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** Preserve P1 and aggregate home-battery live balancing; no second live writer.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
