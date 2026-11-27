# ADR-015: Implement the Offline Energy Planner in YAML/Jinja

## Status
Superseded in part by [ADR-019](ADR-019-spread-equal-price-charging.md)

## Context
Step 3 requires a deterministic 15-minute energy envelope using the normalized tariff and solar inputs, explicit vehicle AC ceilings, session SoC, departure, and measured delivered energy. The planner must remain offline and must not add another Easee writer. The YAML-first policy in ADR-008 requires a YAML/Jinja prototype before considering a Python runtime.

## Decision
Implement `script.easee_plan_charging_energy_offline` as a stateless Home Assistant YAML/Jinja script. Its `planner_input` mapping accepts UTC session timestamps, usable vehicle capacity, starting and target SoC, measured AC energy delivered during the session, the vehicle's maximum AC power, charging efficiency and energy reserve, site PV capacity and inverter limit, and normalized tariff and solar responses. The planner reads no provider-specific entities and issues no Home Assistant action or service call.

Validate availability, units, timestamps, freshness, interval continuity, and numeric bounds before planning. Return `ready`, `target_met`, `infeasible`, or `unavailable`; only `ready` contains a usable energy envelope. On an infeasible target, return no partial envelope and report the unmet battery energy.

Estimate gross PV power as `min(pv_capacity_kwp × irradiance_w_m2 / 1000, pv_inverter_limit_kw)`. Use `min(estimated_pv_kw / maximum_ac_power_kw, 1)` as the modeled solar fraction and rank by the weighted import/injection price. This uses injection price as the opportunity cost of charging with forecast solar rather than introducing a manually selected price weight. It is an estimate of gross PV generation, not household surplus; live P1 and aggregate home-battery feedback remain authoritative.

Start with an installer-tunable 90% AC-to-battery efficiency estimate and 1.0 kWh battery-side reserve. Add the reserve to the target energy, cap it at the remaining battery capacity, and do not add it when the starting SoC already meets the target. Require the reserved energy to fit by departure; do not introduce a separate time buffer. Replans use measured delivered AC energy, never previously planned energy.

An armed target session may use intervals outside the weekly schedule, consistent with the migration plan. This script remains disconnected from all automations and Easee writes during Step 3. Use Python only for deterministic local tests of the YAML/Jinja template; no Python planner runtime or user-facing plan/cost/solar-use report is added.

## Consequences
### Positive
- The planner stays in the Home Assistant configuration and consumes provider-neutral, validated inputs.
- Repeated calls can account for measured charging progress without assuming a planned interval was delivered.
- The explicit status and envelope contract can be tested before Step 4 integration.

### Negative
- The gross-PV opportunity-cost estimate does not know household load or battery behavior and may overstate PV available to the vehicle.
- The script does not schedule its own replans; Step 4 must define safe triggers and connect the energy envelope to the existing live controller.
- The initial efficiency and reserve values are estimates that should be tuned if measured vehicle/site data becomes available.

### Neutral
- The internal response includes interval-level scoring details for deterministic validation, but no dashboard report is created.

## Alternatives Considered
- Implement the planner in Python from the start; rejected because the YAML/Jinja prototype can express and pass deterministic tests.
- Rank only by import price; rejected because it ignores the opportunity cost of exporting forecast solar.
- Use a manually chosen solar-versus-grid price weight; rejected because the normalized import and injection prices provide the relevant value directly.
- Connect the planner to Easee during offline validation; rejected because this phase must have no planner-to-Easee write path.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-005: Normalize tariff inputs behind provider adapters](ADR-005-provider-neutral-tariff-inputs.md)
- [ADR-008: Prefer Home Assistant YAML with a limited Python fallback](ADR-008-home-assistant-yaml-first.md)
- [ADR-012: Use Open-Meteo as a best-effort forecast](ADR-012-best-effort-open-meteo-forecast.md)

## Implementation Notes
- [x] Keep the planner in a separate Home Assistant package and disconnected from the live controller.
- [x] Define a stable request/result contract and validate stale, malformed, and incomplete inputs.
- [x] Add static installer defaults and deterministic local tests for the energy envelope.
- [x] Record that gross forecast PV is an opportunity-cost estimate, not guaranteed household surplus.
- [x] Amendment (2026-11-19): subtract a static YAML household base load (`site_household_base_load_w`, 400 W) from gross PV before computing the solar fraction and solar energy, and from P1 net import in the accumulated session-cost estimate. Variable household load and battery behavior remain unmodeled.

## Metadata
**Created:** 2026-11-16
**Author:** Repository maintainers
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md), [Algorithm and Data Flow](../algorithm.md)
**Constraints Referenced:** YAML/Jinja-first; offline-only; no second Easee writer; measured-energy replanning; no user-facing planning report.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
