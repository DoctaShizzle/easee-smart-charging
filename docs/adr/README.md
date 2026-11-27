# Architecture Decision Records

Each record states what applies today. Expand the original decision to read its context, alternatives and consequences. **Completed** denotes a rollout decision, not a runtime requirement; **Superseded** means the original rule is no longer binding. For deployment, use the [installation guide](../installation.md).

| ADR | Title | Status | Date |
|---|---|---|---|
| [ADR-001](ADR-001-port-current-behavior.md) | Port current behavior before smart scheduling | Completed | 2026-11-13 |
| [ADR-002](ADR-002-direct-ha-controller-cutover.md) | Use a direct Home Assistant controller cutover | Accepted | 2026-11-13 |
| [ADR-003](ADR-003-planner-and-live-controller.md) | Separate the 15-minute planner from live current control | Accepted | 2026-11-13 |
| [ADR-004](ADR-004-charging-mode-contract.md) | Define charging mode and schedule behavior | Accepted | 2026-11-13 |
| [ADR-005](ADR-005-provider-neutral-tariff-inputs.md) | Normalize tariff inputs behind provider adapters | Accepted | 2026-11-13 |
| [ADR-006](ADR-006-open-meteo-and-pv-model.md) | Use Open-Meteo with a simple aggregate PV model | Superseded in part | 2026-11-13 |
| [ADR-007](ADR-007-manual-car-profiles-and-session-ui.md) | Use manual car profiles and a dashboard session form | Superseded in part | 2026-11-13 |
| [ADR-008](ADR-008-home-assistant-yaml-first.md) | Prefer Home Assistant YAML with a limited Python fallback | Accepted | 2026-11-13 |
| [ADR-009](ADR-009-home-assistant-packages.md) | Group Easee configuration with Home Assistant packages | Accepted | 2026-11-15 |
| [ADR-010](ADR-010-separate-schedule-minima.md) | Configure separate inside- and outside-schedule minima | Accepted | 2026-11-15 |
| [ADR-011](ADR-011-explicit-vehicle-ac-ceilings.md) | Store explicit vehicle AC ceilings by supply and charger mode | Superseded in part | 2026-11-16 |
| [ADR-012](ADR-012-best-effort-open-meteo-forecast.md) | Use Open-Meteo as a best-effort forecast | Accepted | 2026-11-16 |
| [ADR-013](ADR-013-remove-session-confirmation-gate.md) | Remove the session-input confirmation gate | Accepted | 2026-11-16 |
| [ADR-014](ADR-014-static-site-supply-sensor.md) | Represent site supply as a static installer value | Accepted | 2026-11-16 |
| [ADR-015](ADR-015-offline-yaml-energy-planner.md) | Implement the offline energy planner in YAML/Jinja | Superseded in part | 2026-11-16 |
| [ADR-016](ADR-016-observe-planner-before-live-control.md) | Observe real planner output before live control | Completed | 2026-11-16 |
| [ADR-017](ADR-017-phase-aware-minimum-current-floor.md) | Include phase-aware minimum-current floors in Step 4A | Superseded in part | 2026-11-16 |
| [ADR-018](ADR-018-plan-current-targets-and-durations-in-step-4a.md) | Plan settable current targets and active durations in Step 4A | Accepted | 2026-11-16 |
| [ADR-019](ADR-019-spread-equal-price-charging.md) | Spread equal-price charging over available time | Superseded | 2026-11-17 |
| [ADR-020](ADR-020-combined-plan-adjustment.md) | Combine plan adjustment with a state-aware UI | Superseded in part | 2026-11-19 |
| [ADR-021](ADR-021-shared-circuit-control.md) | One circuit writer and independent charging points | Accepted | 2026-11-27 |
