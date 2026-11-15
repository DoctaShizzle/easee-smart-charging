# ADR-007: Use Manual Car Profiles and a Dashboard Session Form

## Status
Accepted

## Context
The planner needs a vehicle capacity, starting SoC, target SoC, and departure time. The user wants to select among household vehicles and enter session data without relying on vehicle integrations.

## Decision
Define car profiles as Home Assistant configuration and collect session values manually in Home Assistant helpers and a dashboard form. A plug-in notification prompts the user to select a car, enter starting and target SoC and departure time, and press Start. Start arms the session and switches it to Smart; without Start, existing scheduled behavior continues.

The notification may link to the form but should not attempt to provide a general dropdown-and-slider interface.

Initial profiles use the supplied values:

| Car | Stated capacity | Charging note |
|---|---:|---|
| VW ID.3 | 58 kWh | 1- or 2-phase capability on the 3x220 V service; 11 kW onboard rating is for 3-phase charging. |
| Peugeot e-Expert | 68 kWh | 1-phase capability on the 3x220 V service; 11 kW onboard rating is for 3-phase charging. |

Treat capacity usability and effective AC charging limits as unverified until confirmed. Do not assume either car can charge at 11 kW on this service.

## Consequences
### Positive
- Avoids vehicle-integration dependencies.
- Keeps session setup explicit and under user control.

### Negative
- SoC and departure information must be entered for each session.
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
- [ ] Confirm usable versus gross battery capacities.
- [ ] Confirm effective maximum AC power/current for each vehicle on the 3x220 V supply.
- [ ] Implement session helpers, dashboard form, and Start action.

## Metadata
**Created:** 2026-11-13
**Author:** Project owner
**Related Design Docs:** [Easee Smart-Charging Migration Plan](../../smart-charging-migration-plan.md)
**Constraints Referenced:** No vehicle integrations; manual session setup; do not infer 3-phase charging capability.
**Stakeholders:** Homeowner and repository maintainer
**Complexity:** Medium
**Effort Estimate:** Not independently estimated; implementation work is tracked by plan phase.
