# ADR-001: Port Current Behavior Before Smart Scheduling

**Status:** Completed

## Current applicability

Porting the controller before adding scheduling was a sequencing decision, not an installer prerequisite. Validate the deployed circuit using the commissioning guide.

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
The existing charging behavior depends on Node-RED, while the proposed tariff and solar planner adds substantial new algorithmic complexity. Combining the controller migration and optimizer in one change would make regressions harder to isolate and the resulting setup less portable.

## Decision
Port and validate the existing charging behavior in Home Assistant before implementing smart scheduling. Do not add tariff optimization or solar forecasting until the Home Assistant baseline passes its parity criteria.

## Consequences
### Positive
- Separates migration risk from optimization risk.
- Establishes a portable Home Assistant baseline for future homes.

### Negative
- Smart scheduling is deferred until the existing behavior is validated.
- Parity must be checked across modes, schedule boundaries, P1 and aggregate home-battery inputs, and disconnect handling.

### Neutral
- Node-RED is not a target runtime dependency after the direct replacement.

## Alternatives Considered
- Add smart charging to Node-RED and migrate both later; rejected because it increases the future migration scope.
- Rewrite the existing controller and smart planner together; rejected because it combines unrelated sources of risk.

## Related ADRs
- [ADR-002: Direct Home Assistant controller cutover](ADR-002-direct-ha-controller-cutover.md)
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)


## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Preserve current behavior before changing the algorithm; keep the active setup Home Assistant-only.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
