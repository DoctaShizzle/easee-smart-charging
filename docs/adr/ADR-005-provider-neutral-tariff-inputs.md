# ADR-005: Normalize Tariff Inputs Behind Provider Adapters

**Status:** Accepted

## Current applicability

The [ENGIE Flex Time adapter](../../packages/easee_tariff_adapter_engie_flex_time/easee_tariff_adapter.yaml) owns the three schedules and six import/injection mappings in `tariff_sources`; the [ENGIE day/night adapter](../../packages/easee_tariff_adapter_engie_day_night/easee_tariff_adapter.yaml) supplies the alternative fixed-rate schedule. Installers deploy one variant under the same `easee_tariff_adapter.yaml` filename. Consumers request normalized intervals; they do not depend on ENGIE entity IDs.

<details>
<summary>Original decision and rationale</summary>

## Status
Accepted

## Context
The planner needs import prices for each interval and may use injection prices to compare charging against exporting solar. Tariff sensors and rate-period rules differ by provider and should not be embedded in the optimizer.

## Decision
Add provider-specific adapters that expose a common per-interval representation. The ENGIE Flex Time adapter uses the existing import and injection price sensors beside its three Schedule entities and tariff response script; the day/night variant provides configured rates and its two Schedule entities. Do not create separate helper mappings for source entities.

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


## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** Keep provider-specific logic outside the planner; do not add cost reporting.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
