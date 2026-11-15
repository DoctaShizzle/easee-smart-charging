# ADR-005: Normalize Tariff Inputs Behind Provider Adapters

## Status
Accepted

## Context
The planner needs import prices for each interval and may use injection prices to compare charging against exporting solar. Tariff sensors and rate-period rules differ by provider and should not be embedded in the optimizer.

## Decision
Add provider-specific adapters that expose a common per-interval representation. Implement the current ENGIE three-rate contract first using the existing import and injection price sensors. Configure all six ENGIE source entity IDs directly beside the peak, off-peak, and super-off-peak Schedule entities and tariff response script in `packages/easee_tariff_adapter.yaml`; do not create separate helper mappings for them.

The planner calls only `script.easee_get_normalized_tariff_intervals`, passing a requested time range and capturing the returned mapping with `response_variable`. The response contains timestamped 15-minute intervals, normalized import/export prices, source metadata, and explicit errors. The script owns schedule lookup, source validation, unit conversion, and the 48-hour freshness policy; the planner must not read provider entities directly. Invoke the script entity directly because `script.turn_on` is asynchronous and does not return a response. A future ENGIE integration service can replace the adapter internals while preserving this planner contract.

Do not add an all-in bill-cost model or a user-facing cost report in this scope. Supporting another provider requires its own adapter; provider independence does not mean automatic support for every provider.

## Consequences
### Positive
- The planner can remain provider-neutral.
- Provider-specific entity IDs and time-band rules are isolated in the adapter and easier to port.
- One script call can return a slot or interval range without exposing six tariff entities to planner logic.

### Negative
- The ENGIE time-band boundaries must be supplied and validated independently; the price sensors alone do not define them.
- A new provider requires a separately implemented and tested adapter.

### Neutral
- Import prices rank charging opportunities; injection prices may represent the value of exporting energy when useful.

## Alternatives Considered
- Read ENGIE entities and period assumptions directly in the planner; rejected because it couples the algorithm to one provider.
- Use a current-slot template sensor as the planner interface; rejected because it cannot answer arbitrary future interval requests.
- Add Pyscript/AppDaemon immediately; deferred because the response-script contract is implementable with native Home Assistant YAML.
- Add an all-in bill and cost-reporting model; rejected as outside the requested charging-control scope.

## Related ADRs
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)
- [ADR-006: Open-Meteo and PV model](ADR-006-open-meteo-and-pv-model.md)

## Implementation Notes
- [x] Encode the supplied weekday/weekend time bands as YAML Schedule entities.
- [x] Normalize supported EUR/kWh and cent/kWh sources into 15-minute EUR/kWh intervals and report source timestamps.
- [x] Keep schedule policy, the six direct ENGIE source IDs, and the response script together in the dedicated tariff package.
- [x] Record the user-approved 48-hour maximum source age; older data remain unavailable.
- [ ] Validate the script response and local-time boundaries on the deployed Home Assistant instance.
- [ ] Validate missing/stale-source behavior on the deployed Home Assistant instance.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** Keep provider-specific logic outside the planner; do not add cost reporting.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
