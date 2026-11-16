# ADR-007: Use Manual Car Profiles and a Dashboard Session Form

## Status
Superseded in part by ADR-011 for the vehicle AC-ceiling schema and calculation and by ADR-013 for the session-input confirmation gate; the manual profile selection and session-form decisions remain accepted.

## Context
The planner needs a vehicle capacity, starting SoC, target SoC, and departure time. The user wants to select among household vehicles and enter session data without relying on vehicle integrations.

## Decision
Keep one static data record per supported car in `packages/easee_installation_inputs.yaml`, selected through a Home Assistant vehicle helper. Record onboard charger rating, onboard phase count, and 3x220 V phase capability as separate facts; the latter does not imply the charger's phase count. A single generic calculation derives the car's AC power ceiling from those facts and the selected site supply; do not create per-car helper sets or ask the installer to calculate or enter maximum kW. Adding a vehicle requires one selector option and one profile record, not another calculation branch.

Collect session values manually in a dashboard form. A plug-in notification links to the form, where the user selects a car, enters starting and target SoC and departure time, confirms the inputs, and presses Start.

The notification may link to the form but should not attempt to provide a general dropdown-and-slider interface.

Initial profiles use the supplied values and explicitly record three onboard phases for each supplied 11 kW rating. For the 3x220 V service, those ratings imply approximately 16 A per phase; two-phase charging yields about 7.04 kW for the ID.3, while one-phase charging yields about 3.52 kW for the e-Expert. The generic calculation supports other onboard phase counts, caps per-phase current at the configured charger maximum, and caps total power at the onboard charger rating.

| Car | Usable capacity | Onboard AC rating | Onboard phases | 3x220 V capability | Derived AC ceiling |
|---|---:|---:|---:|---|---:|
| VW ID.3 | 58 kWh | 11 kW | 3 | 2 phases | about 7.04 kW |
| Peugeot e-Expert | 68 kWh | 11 kW | 3 | 1 phase | about 3.52 kW |

Until planner/controller integration is complete, Start only validates and records the session, then returns the charging mode to Default. It does not enforce the target or introduce another Easee limit writer. The normalized forecast uses instantaneous GTI and is explicitly marked best effort until the source model's native resolution is verified; its actual horizon at `zone.home` remains to be recorded in Home Assistant.

## Consequences
### Positive
- Avoids vehicle-integration dependencies.
- Avoids duplicated per-car helpers and calculations while keeping all vehicle facts in one installation file.
- Keeps session setup explicit and under user control.

### Negative
- SoC and departure information must be entered for each session.
- Adding a vehicle requires a YAML profile/selector update and a Home Assistant configuration reload or restart; vehicle profile facts are not edited through the UI.
- Charging feasibility depends on confirming usable capacities and actual per-car AC limits.

### Neutral
- The companion notification acts as a prompt and link; the dashboard owns validated numeric and selector inputs.

## Alternatives Considered
- Add vehicle integrations to obtain SoC automatically; rejected for this scope.
- Put a full car selector and sliders in the push notification; rejected because the notification interface cannot provide the required general form.

## Related ADRs
- [ADR-004: Charging mode contract](ADR-004-charging-mode-contract.md)
- [ADR-008: Home Assistant YAML first](ADR-008-home-assistant-yaml-first.md)

## Implementation Notes
- [x] Record the supplied usable capacities, onboard charger ratings and phase counts, and 3x220 V phase capabilities.
- [x] Implement one static profile table and derive vehicle AC ceilings with one generic calculation.
- [x] Add the manual session form, confirmation gate, validation, Start/Stop actions, and automatic confirmation invalidation when input/profile values change.
- [ ] Validate the package and session lifecycle on Home Assistant; connect target behavior only in the later planner/controller phase.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../smart-charging-migration-plan.md)
**Constraints Referenced:** No vehicle integrations; manual session setup; store onboard charger phase count separately from 3x220 V vehicle capability.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
