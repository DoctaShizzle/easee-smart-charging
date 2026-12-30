# ADR-011: Store Explicit Vehicle AC Ceilings by Supply and Charger Mode

**Status:** Superseded in part

## Current applicability

Do not use explicit vehicle AC kW ceilings by supply and charger phase mode. Vehicle profiles retain supported phase counts and optional measured power calibration; the planner and controller cap current using site, point and circuit limits. Calibration affects estimated watts, not the current cap, and the vehicle's onboard charger may draw less than requested. The site supply remains a read-only installation setting (ADR-014), and each point retains its phase-mode selector. Unsupported combinations do not create an inferred grant.

<details>
<summary>Original decision and rationale</summary>

## Status
Superseded in part by ADR-014 for the static site-supply representation and by the removal of explicit vehicle AC kW ceilings. Supported phase counts and the charger-mode selector remain.

## Context

The previous profile calculation inferred maximum AC power from onboard charger rating, phase count, and a simplified 3x220 V phase capability. Home measurements do not follow that model: the VW ID.3 charges at about 7.9 kW in Easee Automatic mode and about 7.0 kW in 1-phase mode on the 3x220 V supply, while the Peugeot e-Expert reaches about 7.0 kW in 1-phase mode and does not work correctly in Automatic mode.

The effective ceiling depends on the vehicle, installed supply, and Easee charger mode. A phase-count formula cannot represent the observed behavior reliably. The owner clarified that the e-Expert's maximum AC charger rating is 11 kW; this direct correction is used instead of the earlier 22 kW example in the external analysis.

## Decision

At the time of this decision, the profile stored `usable_capacity_kwh` and explicit AC ceilings for each supported site-supply and charger-mode combination. The ceilings were selected using `input_select.easee_site_electrical_system` and `input_select.easee_site_charger_mode`, whose options are `1-phase`, `Automatic`, and `3-phase`. The explicit ceilings have since been removed; phase counts and optional `ac_power_per_amp_percent` calibration remain.

The Home Assistant charger-mode selector records which mode is configured on the Easee; it does not change the physical charger setting. Unsupported or unmeasured combinations are stored as null. The selected-vehicle maximum-power sensor is unavailable for those combinations, and session validation rejects them rather than estimating a value.

Profile values recorded when this decision was made (historical; not the current profile schema):

| Vehicle | 3x220 V, 1-phase | 3x220 V, Automatic | 3x220 V, 3-phase | 3x400 V + N, 1-phase | 3x400 V + N, Automatic | 3x400 V + N, 3-phase |
|---|---:|---:|---:|---:|---:|---:|
| VW ID.3 | 7.0 kW | 7.9 kW | Not configured | Not configured | 11 kW | 11 kW |
| Peugeot e-Expert | 7.0 kW | Not applicable | Not configured | Not configured | Not applicable | 11 kW |

These are explicit installation/profile inputs, not computed estimates. Recheck them if the site supply, Easee charger, configured current limit, vehicle, or charger mode changes.

## Consequences

### Positive

- The selected ceiling can match observed vehicle-and-charger behavior.
- The installer changes direct kW values instead of reasoning about phase wiring.
- Missing or unsupported combinations fail visibly rather than producing a plausible but incorrect estimate.

### Negative

- Each supported vehicle/supply/mode combination must be measured or otherwise confirmed.
- The user must keep the Home Assistant charger-mode selector synchronized with the physical Easee setting.
- Under the original decision, changing the installed current limit could require updating explicit profile ceilings.

### Neutral

- Usable battery capacity remains in the same profile for future planner calculations.
- Manual vehicle selection and session inputs remain unchanged.

## Alternatives Considered

- **Continue the phase-derived calculation:** rejected because the ID.3's observed Automatic result does not match the simple phase/current model.
- **Store one AC ceiling per vehicle:** rejected because the ceiling changes with site supply and Easee charger mode.
- **Build a detailed network/charger electrical model:** rejected because the current evidence does not provide enough verified parameters and the direct measured ceilings are simpler to maintain.

## Related ADRs

- [ADR-007: Manual car profiles and a dashboard session form](ADR-007-manual-car-profiles-and-session-ui.md) - superseded in part for AC-ceiling modeling.
- [ADR-009: Group Easee configuration with Home Assistant packages](ADR-009-home-assistant-packages.md)


## Metadata

**Created:** 2026-11-16  
**Author:** Project owner  
**Related Design Docs:** [Algorithm and data flow](../algorithm.md), [Installation guide](../installation.md)
**Constraints Referenced:** Use observed per-vehicle limits; do not infer unsupported phase behavior.  
**Stakeholders:** Homeowner and repository maintainer  
**Complexity:** Medium  
**Effort Estimate:** Implemented as a profile-schema and Home Assistant selector change.

</details>
