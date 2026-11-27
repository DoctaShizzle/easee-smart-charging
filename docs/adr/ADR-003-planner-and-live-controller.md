sume# ADR-003: Separate the 15-Minute Planner from Live Current Control

**Status:** Accepted

## Current applicability

The joint planner returns whole-amp windows; the controller grants current using live household readings, point eligibility and confirmed restrictions. Measured delivery, not a forecast slot, counts toward a target.

<details>
<summary>Original decision and rationale</summary>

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


## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Preserve P1 and aggregate home-battery live balancing; no second live writer.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
