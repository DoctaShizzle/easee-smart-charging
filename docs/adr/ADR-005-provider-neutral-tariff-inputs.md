# ADR-005: Normalize Tariff Inputs Behind Provider Adapters

## Status
Accepted

## Context
The planner needs import prices for each interval and may use injection prices to compare charging against exporting solar. Tariff sensors and rate-period rules differ by provider and should not be embedded in the optimizer.

## Decision
Add provider-specific adapters that expose a common per-interval representation. Implement the current ENGIE three-rate contract first using the existing import and injection price sensors; keep its entity IDs and peak/off-peak/super-off-peak time rules in the site mapping and clearly grouped YAML constants. The planner consumes normalized intervals, not ENGIE-specific entities.

Do not add an all-in bill-cost model or a user-facing cost report in this scope. Supporting another provider requires its own adapter; provider independence does not mean automatic support for every provider.

## Consequences
### Positive
- The planner can remain provider-neutral.
- Provider-specific entity IDs and time-band rules are isolated and easier to port.

### Negative
- The ENGIE time-band boundaries must be supplied and validated independently; the price sensors alone do not define them.
- A new provider requires a separately implemented and tested adapter.

### Neutral
- Import prices rank charging opportunities; injection prices may represent the value of exporting energy when useful.

## Alternatives Considered
- Read ENGIE entities and period assumptions directly in the planner; rejected because it couples the algorithm to one provider.
- Add an all-in bill and cost-reporting model; rejected as outside the requested charging-control scope.

## Related ADRs
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)
- [ADR-006: Open-Meteo and PV model](ADR-006-open-meteo-and-pv-model.md)

## Implementation Notes
- [ ] Obtain and encode the ENGIE weekday/weekend time-band boundaries.
- [ ] Validate interval units, local-time boundaries, source, and freshness.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../../smart-charging-migration-plan.md)
**Constraints Referenced:** Keep provider-specific logic outside the planner; do not add cost reporting.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
