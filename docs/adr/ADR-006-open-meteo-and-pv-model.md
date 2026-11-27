# ADR-006: Use Open-Meteo with a Simple Aggregate PV Model

**Status:** Superseded in part

## Current applicability

Keep the aggregate PV model and instantaneous irradiance request. Orientation, DC capacity and inverter limit are installation inputs; the returned forecast is best effort, without a separate native-resolution gate (ADR-012).

<details>
<summary>Original decision and rationale</summary>

## Status
Superseded in part by [ADR-012](ADR-012-best-effort-open-meteo-forecast.md)

## Context
The planner uses 15-minute intervals, while the Home Assistant Open-Meteo integration exposes hourly forecasts. The home's multiple PV arrays can be approximated as one aggregate array, but the inverter rating alone does not specify the panel array's DC capacity.

## Decision
Use a Home Assistant REST sensor to request Open-Meteo `minutely_15.global_tilted_irradiance_instant` at the coordinates of `zone.home`, with 20-degree tilt, southwest-facing azimuth, Brussels time, and 288 requested 15-minute samples. This avoids treating the API's hourly GTI average over the preceding hour as an instantaneous value. Validate units, timestamp spacing, and freshness; until native source resolution is verified, expose the series as `best_effort_ready` with `native_resolution_verified: false` rather than claiming native 15-minute data. The user accepts this best-effort input, while the actual horizon and source-model coverage remain location-specific. Approximate the PV system as one southwest-facing array at 20 degrees, capped by the 8 kW AC inverter limit. Use installed DC panel capacity when supplied. Do not use historical household-load or PV-production data.

Live P1 and aggregate home-battery readings remain authoritative for immediate balancing; the forecast is an estimate, not a guarantee of available surplus.

## Consequences
### Positive
- The forecast input can align with the planner's interval size when the API provides suitable data.
- The aggregate model avoids adding historical-data infrastructure.

### Negative
- Forecast production is approximate and depends on the installed 9 kWp DC capacity and the 8 kW AC inverter cap.
- The API may not provide genuine 15-minute radiation data for the required location or horizon; interpolated hourly data must not be treated as true 15-minute data.

### Neutral
- The known 8 kW value is an AC output cap, not the PV panel nameplate capacity.

## Alternatives Considered
- Use only the Home Assistant integration's hourly forecast; rejected for the intended 15-minute planner unless verified data proves sufficient.
- Estimate production from historical household or PV data; rejected because the user does not want historical data used.

## Related ADRs
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)
- [ADR-005: Provider-neutral tariff inputs](ADR-005-provider-neutral-tariff-inputs.md)


## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Algorithm and data flow](../algorithm.md)
**Constraints Referenced:** No historical load/production data; 8 kW AC inverter cap; label unverified model resolution as best effort and do not claim native 15-minute data.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.

</details>
