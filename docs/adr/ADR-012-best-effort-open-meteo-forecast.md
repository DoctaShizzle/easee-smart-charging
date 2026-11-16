# ADR-012: Use Open-Meteo as a Best-Effort Forecast

## Status
Accepted

## Context
The Open-Meteo adapter requested instantaneous tilted irradiance at 15-minute intervals but also exposed a `best_effort_ready` status and a helper requiring the user to verify native 15-minute source resolution. The user clarified that the returned forecast should be used as best effort without a separate status or manual verification step.

## Decision
Continue requesting `minutely_15.global_tilted_irradiance_instant` for `zone.home` and use valid returned data as best effort. Do not expose a forecast-status sensor or a native-resolution verification helper, and do not claim that evenly spaced timestamps prove native model resolution.

Keep payload integrity checks for matching timestamp/value arrays, numeric values, 15-minute spacing, `W/m²` units, and freshness. If the returned payload is missing, stale, malformed, or fails these checks, the normalized forecast is unavailable. The raw forecast sensor reports the returned sample count; the normalized forecast sensor reports coverage in hours and exposes the timestamped irradiance intervals.

This decision supersedes only the manual native-resolution verification and status behavior in ADR-006. The API source, instantaneous-GTI request, aggregate PV model, and live P1/home-battery priority remain unchanged.

## Consequences

### Positive
- The forecast can be used without a confusing status label or manual verification switch.
- The dashboard clarifies that 288 samples represent about 72 hours of coverage, while irradiance values are in the normalized intervals.

### Negative
- The forecast may be interpolated or lower-confidence at the requested spacing; the system does not claim native 15-minute source resolution.
- Missing, stale, malformed, or non-15-minute data still cannot be used as normalized intervals.

### Neutral
- The forecast remains an input adapter and does not yet control the live charger.

## Alternatives Considered
- **Keep the verification helper and status sensor:** Rejected because the user wants the adapter to use the best available forecast without requiring a manual model-resolution decision.
- **Remove all payload validation:** Rejected because malformed, stale, or incorrectly-unitized data should not be presented as a usable normalized forecast.

## Related ADRs
- [ADR-003: Separate the 15-minute planner from live current control](ADR-003-planner-and-live-controller.md)
- [ADR-006: Use Open-Meteo with a simple aggregate PV model](ADR-006-open-meteo-and-pv-model.md)

## Implementation Notes
- [x] Remove the native-resolution verification helper and user-facing forecast-status sensor.
- [x] Preserve payload shape, unit, interval, and freshness checks.
- [x] Label the raw sample count and normalized forecast horizon in the dashboard.
- [ ] Reload in Home Assistant and confirm both forecast entities are available with their expected units and attributes.

## Metadata
**Created:** 2026-11-16
**Author:** Project owner
**Related Design Docs:** [Smart-charging algorithm](../algorithm.md), [Installation guide](../installation.md)
**Constraints Referenced:** Best-effort forecast use; no manual native-resolution verification; live P1 and aggregate home-battery readings remain authoritative.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Low
**Effort Estimate:** Not independently estimated.
