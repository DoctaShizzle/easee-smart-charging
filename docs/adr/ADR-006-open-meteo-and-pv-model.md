# ADR-006: Use Open-Meteo with a Simple Aggregate PV Model

## Status
Accepted

## Context
The planner uses 15-minute intervals, while the Home Assistant Open-Meteo integration exposes hourly forecasts. The home's multiple PV arrays can be approximated as one aggregate array, but the inverter rating alone does not specify the panel array's DC capacity.

## Decision
Attempt direct Open-Meteo API calls for suitable 15-minute solar-radiation data and verify the actual variables, resolution, location coverage, and forecast horizon before relying on them. Approximate the PV system as one southwest-facing array at 20 degrees, capped by the 8 kW AC inverter limit. Use installed DC panel capacity when supplied. Do not use historical household-load or PV-production data.

Live P1 and Marstek readings remain authoritative for immediate balancing; the forecast is an estimate, not a guarantee of available surplus.

## Consequences
### Positive
- The forecast input can align with the planner's interval size when the API provides suitable data.
- The aggregate model avoids adding historical-data infrastructure.

### Negative
- Forecast production is approximate and depends on the still-unknown installed DC capacity.
- The API may not provide genuine 15-minute radiation data for the required location or horizon; interpolated hourly data must not be treated as true 15-minute data.

### Neutral
- The known 8 kW value is an AC output cap, not the PV panel nameplate capacity.

## Alternatives Considered
- Use only the Home Assistant integration's hourly forecast; rejected for the intended 15-minute planner unless verified data proves sufficient.
- Estimate production from historical household or PV data; rejected because the user does not want historical data used.

## Related ADRs
- [ADR-003: Planner and live controller](ADR-003-planner-and-live-controller.md)
- [ADR-005: Provider-neutral tariff inputs](ADR-005-provider-neutral-tariff-inputs.md)

## Implementation Notes
- [ ] Confirm total installed PV panel capacity in kWp.
- [ ] Verify and document Open-Meteo variables, temporal resolution, and horizon.
- [ ] Keep live P1/Marstek balancing authoritative.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../../smart-charging-migration-plan.md)
**Constraints Referenced:** No historical load/production data; 8 kW AC inverter cap; use verified forecast resolution.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** High
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
