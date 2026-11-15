# Easee Smart-Charging Design and Migration Plan

- **Status:** In progress — Step 1 accepted; deployment preflight pending; Step 2 not started
- **Created:** 2026-11-13
- **Last updated:** 2026-11-15
- **Scope:** Maintain the accepted Home Assistant controller, verify its server deployment, then add provider-independent smart charging in gated phases.

## Overview and current status

The migration has two goals: preserve the existing charging behavior in Home Assistant, then add tariff- and forecast-aware scheduling without weakening the P1/Marstek live-control loop. The Home Assistant implementation of Step 1 was accepted, and the repository is organized into feature-specific packages.

The latest server trace still showed the former `schedule_floor_raw` input, while the repository controller now expects separate inside- and outside-schedule minima. Treat this as a deployment-preflight issue: confirm the server is loading the current packages and only one Easee controller before planner work begins.

**Step 2 remains not started.** This documentation update is not authorization to implement it. Begin Step 2 only after the user explicitly says they are ready and its entry gates pass.

## Current repository and deployment status

- [configuration.yaml](./configuration.yaml) is a paste-in package-loader reference, not a replacement for the server's full configuration.
- [packages/easee_charging_entities.yaml](./packages/easee_charging_entities.yaml) defines site mappings, template sensors, and helpers.
- [packages/easee_mode_scripts.yaml](./packages/easee_mode_scripts.yaml) defines the charging-mode scripts.
- [packages/easee_charging_controller_automations.yaml](./packages/easee_charging_controller_automations.yaml) contains settings initialization, the live controller, and disconnect reset automations.
- [packages/easee_mode_controls_automations.yaml](./packages/easee_mode_controls_automations.yaml) contains Shelly and mobile-notification automations.
- The server's `automations.yaml` is the standard automation-list include; preserve unrelated automations in that file.
- [ui.yaml](./ui.yaml) contains the Lovelace card.
- [readme.md](./readme.md) documents setup and known configuration caveats.

Home Assistant packages group Easee configuration by feature and YAML domain. Add the package loader under the server's existing `homeassistant:` key; do not create a duplicate root key. Package `automation` and `template` lists can coexist with the server's corresponding lists. Keep unrelated automations in the server's `automations.yaml` or give another feature its own package.

### Deployment preflight

The latest supplied trace appears to be from an older server-side controller: it snapshots `schedule_floor_raw` and `input_number.easee_schedule_floor_a`, while the repository controller uses `inside_schedule_min_raw` and `outside_schedule_min_raw`. Before Step 2:

1. Copy the current package files to the server and merge the package loader into the existing configuration.
2. Remove only obsolete Easee controller entries and duplicate Easee definitions; retain unrelated automations and templates.
3. Confirm exactly one loaded automation has ID `easee_home_assistant_charging_controller`.
4. Validate the Home Assistant configuration, reload or restart as appropriate, then inspect a fresh trace for the current inside/outside helper names.

If any check fails, resolve the loaded configuration first. Do not start planner work.

## Scope and guardrails

### In scope

- Preserve the current P1/Marstek balancing, Easee limit handling, weekly schedule, mode behavior, helper initialization, notifications, and disconnect cleanup.
- Keep site-specific device/entity mappings centralized, fixed constants clearly grouped, and semi-static/user-adjustable values as Home Assistant entities.
- Add manual car profiles, per-session inputs, ENGIE tariff normalization, direct Open-Meteo forecast inputs, and a 15-minute planner.
- Keep the approximately 10-second live controller authoritative for immediate current changes.
- Keep all configuration and non-UI setup portable and documented.

### Out of scope

- Vehicle integrations or automatic SoC retrieval.
- Historical household-load or PV-production modeling.
- A user-facing tariff-cost, plan, or solar-use report/dashboard.
- An all-in energy-bill calculation.
- Node-RED as an active runtime dependency.
- A second live controller or shadow-current path.

Planner output may be evaluated offline or in simulation before live integration; this is not a shadow controller and must not write to Easee.

## Requirements traceability

| ID | Requirement | Planned coverage |
|---|---|---|
| R1 | Preserve current charging, P1/Marstek balancing, modes, schedule behavior, and cleanup. | Step 1; regression checks in Step 4 |
| R2 | Centralize site mappings and keep the setup portable and clearly documented. | Step 1; Step 5 portability check |
| R3 | Support manual car selection, start/target SoC, departure time, and explicit session start. | Step 2; Step 4 |
| R4 | Normalize tariff and solar-forecast data into timestamped planning inputs. | Step 2 |
| R5 | Plan 15-minute charging opportunities against price, solar, vehicle limits, and deadline. | Step 3 |
| R6 | Preserve Smart, Solar-only, Boost, schedule, and missing-data guarantees. | Step 4 |
| R7 | Avoid vehicle integrations, historical estimates, and user-facing cost/plan reports; use YAML where maintainable. | Steps 2–5 |
| R8 | Reject invalid inputs explicitly, validate each phase, and allow only one active Easee writer. | Deployment preflight and every implementation phase |

## Current design

- The accepted baseline uses Home Assistant packages for Easee entities/helpers/templates, mode scripts, controller automations, and mode-control automations.
- The Home Assistant live controller preserves P1/Marstek balancing and is the only intended Easee limit writer. The active branch does not require the Node-RED flow.
- Default mode uses separate `input_number.easee_inside_schedule_min_a` and `input_number.easee_outside_schedule_min_a` helpers; the outside minimum defaults to 0 A and both use the existing settings-initialization marker.
- Boost and Solar-only remain distinct modes. The repository implementation is accepted, but the latest trace means the target server's loaded configuration still needs the deployment preflight above.

## Target design

### Components

| Component | Responsibility |
|---|---|
| Site configuration | Centralize Easee, charger, P1, Marstek, Shelly, and tariff source IDs; expose stable internal entities. |
| Session helpers and dashboard | Store selected car, start SoC, target SoC, departure date/time, and armed/active state; expose a validated Start action. |
| Tariff adapter | Convert ENGIE import/injection prices and their time bands into provider-neutral local-time intervals. |
| Solar adapter | Fetch and validate Open-Meteo forecast data, then estimate aggregate PV output using configured system properties. |
| 15-minute planner | Allocate energy or a charging envelope to intervals based on price, solar opportunity, deadline, and limits. |
| Live controller | Continue P1/Marstek feedback at the existing cadence and apply the planner's active-slot limit without surrendering immediate control. |
| Notifications | Prompt for session setup and report missing, stale, invalid, or infeasible inputs when user action is required. |

### Data flow

1. The session form supplies the selected car, start/target SoC, and departure time.
2. Provider adapters produce timestamped, validated tariff and solar inputs.
3. The planner calculates a feasible 15-minute energy envelope and remaining target energy.
4. The live controller combines that envelope with current P1/Marstek readings and writes the Easee limit.
5. Measured delivered energy feeds the next plan; forecasts never replace live balancing.

### Input contracts

**Tariff intervals**

- Local-time interval start and end.
- Import price in EUR/kWh; injection/export price when available.
- Provider/source and freshness/availability.
- ENGIE peak, off-peak, and super-off-peak time rules as clearly grouped YAML constants. The rate sensors alone do not define those periods.

**Solar forecast**

- Direct Open-Meteo API data with timestamps, forecast values, and freshness/quality metadata.
- Verify that the API provides suitable 15-minute radiation data for the required location and horizon; do not treat interpolated hourly data as true 15-minute observations.
- Model multiple arrays as one approximate southwest-facing array at 20 degrees, capped by the 8 kW AC inverter limit. The installed PV panel DC capacity in kWp is still required.
- Do not use historical household load or PV production. Live P1 and Marstek data remain authoritative.

**Vehicle and session**

| Car | Supplied capacity | Supplied charging notes |
|---|---:|---|
| VW ID.3 | 58 kWh | 1- or 2-phase capability on the 3x220 V service; 11 kW onboard rating is for 3-phase charging. |
| Peugeot e-Expert | 68 kWh | 1-phase capability on the 3x220 V service; 11 kW onboard rating is for 3-phase charging. |

Confirm usable capacity and effective AC power/current for each vehicle on the 3x220 V installation. Do not assume either car can charge at 11 kW. Enter session values manually; do not add vehicle integrations.

### Mode and missing-data behavior

- **Default / Smart:** With no active target, the weekly schedule remains a hard allowed window. With an active target, plan toward the requested SoC by departure; grid energy is allowed when required and feasible, and the planner may use slots outside the weekly window.
- **Smart input loss:** If required tariff or forecast data is missing or stale, notify and return to existing scheduled behavior. The target is not guaranteed during fallback.
- **Solar-only:** Best-effort progress without grid import; preserve the existing P1/Marstek balancing behavior. If forecast data is missing, notify and retain the live no-grid control. Never fall back to a schedule that could import grid energy.
- **Boost:** Charge immediately at the configured maximum, without tariff or forecast scheduling.
- **Session setup:** On plug-in, continue scheduled behavior and notify the user. The notification links to a dashboard form for car, SoC, and departure inputs. Only Start arms the session and switches it to Smart.
- Invalid or infeasible session inputs must not silently start a plan. The mobile notification is a prompt/link, not a general dropdown-and-slider form.
- Resolve whether the UI should display “Smart” while retaining the internal `Default` mode value, or rename the internal option, before changing selector compatibility.

### Configuration conventions

- Put site-specific IDs in one documented mapping area and have automations, templates, and Lovelace use stable internal entities.
- Define fixed algorithm and ENGIE time-band constants clearly at the start of the relevant YAML sections.
- Keep semi-static values, such as vehicle capacities/limits and PV system properties, as Home Assistant entities; keep per-session values in helpers.
- Keep constants separate from editable values. A required unavailable input must fail explicitly; do not substitute a plausible-looking default.
- Do not assume YAML anchors provide shared scope across separate packages and Lovelace files.

## Related ADRs

The plan describes the current design and remaining work; accepted rationale and alternatives are recorded separately.

| ADR | Decision |
|---|---|
| [ADR-001](./docs/adr/ADR-001-port-current-behavior.md) | Port current behavior before smart scheduling |
| [ADR-002](./docs/adr/ADR-002-direct-ha-controller-cutover.md) | Use a direct Home Assistant controller cutover |
| [ADR-003](./docs/adr/ADR-003-planner-and-live-controller.md) | Separate the 15-minute planner from live current control |
| [ADR-004](./docs/adr/ADR-004-charging-mode-contract.md) | Define charging mode and schedule behavior |
| [ADR-005](./docs/adr/ADR-005-provider-neutral-tariff-inputs.md) | Normalize tariff inputs behind provider adapters |
| [ADR-006](./docs/adr/ADR-006-open-meteo-and-pv-model.md) | Use Open-Meteo with a simple aggregate PV model |
| [ADR-007](./docs/adr/ADR-007-manual-car-profiles-and-session-ui.md) | Use manual car profiles and a dashboard session form |
| [ADR-008](./docs/adr/ADR-008-home-assistant-yaml-first.md) | Prefer Home Assistant YAML with a limited Python fallback |
| [ADR-009](./docs/adr/ADR-009-home-assistant-packages.md) | Group Easee configuration with Home Assistant packages |
| [ADR-010](./docs/adr/ADR-010-separate-schedule-minima.md) | Configure separate inside- and outside-schedule minima |

## Inputs and decisions to close

| Input or decision | Supplied/known | Required before |
|---|---|---|
| Home electrical service | 3x220 V | Confirm per-car effective AC power/current and charger/circuit limit before energy feasibility is calculated. |
| VW ID.3 | 58 kWh; 1- or 2-phase capability; 11 kW onboard rating on 3 phases | Confirm usable capacity and effective AC power/current on 3x220 V. |
| Peugeot e-Expert | 68 kWh; 1-phase capability; 11 kW onboard rating on 3 phases | Confirm usable capacity and effective AC power/current on 3x220 V. |
| ENGIE tariff periods | Existing import and injection price sensors; three rate categories | Supply exact weekday/weekend and time boundaries before mapping future intervals. Keep them as YAML constants. |
| PV system | 8 kW AC inverter; multiple arrays approximated as southwest/20 degrees; no historical data | Supply total installed PV panel DC capacity in kWp before estimating forecast power. |
| Open-Meteo | Direct API preferred; planner intervals are 15 minutes | Verify actual radiation variable resolution and forecast horizon before using it. |
| Mode selector label | Existing internal `Default` mode | Decide whether the UI label becomes “Smart” while retaining the internal value, or whether the internal option is renamed. |
| Solar-only forecast loss | Solar-only must never import grid energy | No open behavior decision: notify and retain no-grid control; never use a potentially grid-importing schedule fallback. |
| Planner runtime | Home Assistant YAML preferred | Consider local Python only if YAML/Jinja cannot express and test the optimizer reliably; document any added setup. |

## Phased execution plan

The following YAML is the authoritative execution sequence, including entry gates, outputs, exit criteria, checkpoints, state handoffs, dependencies, and rollback rules.

```yaml
execution_plan:
  work_chunks:
    - id: 1
      name: Existing-behavior Home Assistant migration
    - id: 2
      name: Verify the deployed Home Assistant configuration
    - id: 3
      name: Add session helpers and normalized provider inputs
    - id: 4
      name: Validate the planner offline
    - id: 5
      name: Integrate planning with the live controller and modes
    - id: 6
      name: Verify operation, portability, and documentation

  phases:
    - id: step-1
      name: Port existing behavior to Home Assistant
      status: complete
      chunks: [1]
      objectives:
        - Preserve the 10-second controller cadence, connected-state gating, P1/Marstek calculation, battery setting, modes, limits, and disconnect cleanup.
        - Centralize site mappings and stable entities; retain one-time helper initialization and document setup.
        - Remove Node-RED as a required runtime and use a direct single-writer cutover.
      prerequisites:
        - Existing behavior and its mode/schedule rules are documented.
      outputs:
        - Four domain-labeled Easee packages, dashboard references, and migration/setup documentation.
        - A Home Assistant controller that preserves the accepted baseline behavior.
      exit_criteria:
        - Step 1 was accepted by the user.
        - Representative mode, schedule, P1, Marstek, and disconnect behavior has a documented parity basis.
        - Invalid or unavailable required inputs do not produce a new charger-limit command.
        - No shadow controller or second live Easee writer is introduced.
      checkpoint:
        save:
          - Current package and dashboard configuration.
          - Site mapping, helper defaults, and baseline test scenarios.
        restore: Restore the last accepted Home Assistant baseline from version control.
        verify: Confirm the restored package set passes configuration validation before enabling its controller.
        rollback: Disable Home Assistant writes before restoring any prior controller from the user's backup branch.
      validation_gates:
        - name: Direct cutover safety
          checks:
            - Node-RED Easee writes are stopped before Home Assistant writes are enabled.
            - Exactly one controller is allowed to write the Easee limit.
          on_failure: Stop the cutover; do not enable a second writer.

    - id: deployment-preflight
      name: Verify the deployed Home Assistant configuration
      status: pending
      chunks: [2]
      objectives:
        - Reconcile the server's loaded configuration with the accepted repository packages.
        - Resolve the stale controller trace before adding new planner behavior.
      prerequisites:
        - Step 1 implementation is accepted.
      outputs:
        - A validated server configuration with one Easee controller and a fresh trace using the current helper inputs.
      exit_criteria:
        - The package loader is merged under the existing homeassistant key.
        - Legacy Easee definitions and duplicate controller entries are removed without deleting unrelated automations.
        - Exactly one loaded automation has ID easee_home_assistant_charging_controller.
        - Configuration validation passes and a fresh trace snapshots inside_schedule_min_raw and outside_schedule_min_raw.
      checkpoint:
        save:
          - The deployed package revision and package-loader location.
          - Configuration-check result, loaded controller ID, and a concise fresh-trace result.
        restore: Restore the last server configuration that passed validation.
        verify: Re-run configuration validation and confirm the same single-controller trace.
        rollback: Keep Step 2 blocked until the stale/duplicate configuration is corrected.
      validation_gates:
        - name: Server configuration consistency
          checks:
            - No active controller refers to schedule_floor_raw or input_number.easee_schedule_floor_a.
            - The current inside/outside minima are available and only one Easee controller is loaded.
            - Unrelated automations and template features remain present.
          on_failure: Stop and fix the server package/automation set; do not start planner work.

    - id: step-2
      name: Add session helpers and normalize provider inputs
      status: not_started
      chunks: [3]
      objectives:
        - Define manual car profiles and per-session helpers for car, SoC, departure, and session state.
        - Define semi-static PV/vehicle values as Home Assistant entities and keep fixed period/algorithm constants grouped.
        - Implement the ENGIE tariff adapter and direct Open-Meteo input adapter behind provider-neutral contracts.
      prerequisites:
        - Deployment preflight passes.
        - The user explicitly authorizes starting Step 2.
      outputs:
        - Session helpers and a validated dashboard input contract.
        - Timestamped, normalized tariff and solar inputs with explicit units, freshness, and failure state.
      exit_criteria:
        - Car usable capacity and effective AC limit are confirmed for each supported vehicle.
        - ENGIE weekday/weekend rate boundaries and installed PV DC capacity are supplied.
        - Open-Meteo radiation resolution and forecast horizon are verified for the home's location.
        - Every planner input has a unit, source, timestamp/availability rule, and failure behavior.
        - No planner input relies on a silent placeholder or inferred default.
      checkpoint:
        save:
          - Helper/profile schema, provider contracts, verified tariff bands, and forecast/API assumptions.
          - Validation results for each input source.
        restore: Disable or revert the new input-adapter package while retaining the accepted Step 1 controller.
        verify: Confirm the Step 1 controller still validates and behaves independently of the new inputs.
        rollback: Do not enable a planner that consumes missing or unverified inputs.
      validation_gates:
        - name: Explicit authorization and input readiness
          checks:
            - The user has explicitly said to begin Step 2.
            - Vehicle, tariff, PV, and forecast values required by each activated adapter are verified.
          on_failure: Leave Step 2 unstarted or keep the affected adapter inactive; do not invent values.

    - id: step-3
      name: Validate the rolling planner offline
      status: not_started
      chunks: [4]
      objectives:
        - Build a 15-minute horizon from the current time to the requested departure.
        - Estimate remaining energy using the selected car, start/target SoC, delivered energy, and reserve/efficiency margin.
        - Rank feasible intervals by ENGIE price and forecast solar while respecting schedule and charging limits.
        - Re-plan when a slot completes or session, tariff, forecast, or delivered-energy inputs materially change.
      prerequisites:
        - Step 2 input contracts and critical source data are validated.
      outputs:
        - An explainable planner with a stable energy-envelope interface and offline test results.
        - A documented decision on YAML/Jinja versus a small local Python planner.
      exit_criteria:
        - Tests cover targets already met, feasible and infeasible targets, deadline reserve, local-time/DST boundaries, price ranking, solar preference, and stale/invalid inputs.
        - Simulations use measured delivered energy rather than assuming planned current was achieved.
        - No user-facing plan, cost, or solar-use report is added.
        - Planner output has not been connected to any Easee write.
      checkpoint:
        save:
          - Planner version, normalized test inputs, expected outcomes, and test results.
          - The selected implementation language and its rationale.
        restore: Revert planner code/output while leaving the Step 1 live controller unchanged.
        verify: Re-run planner tests and confirm there is still no planner-to-Easee write path.
        rollback: Discard unaccepted planner output; keep the existing Home Assistant charging behavior.
      validation_gates:
        - name: Offline planner acceptance
          checks:
            - All feasible/infeasible and failure cases have deterministic tests.
            - Planner validation is offline or simulated and does not create a second writer.
          on_failure: Do not connect planner output to the live controller.

    - id: step-4
      name: Integrate the planner with the live controller and modes
      status: not_started
      chunks: [5]
      objectives:
        - Apply the planner's current-slot energy envelope to the existing live controller.
        - Keep P1/Marstek balancing, battery-neutral behavior, hysteresis, dead band, and current ramp active.
        - Add target-session behavior and explicit handling for missing data, infeasible targets, invalid profiles, and disconnection.
      prerequisites:
        - Step 3 offline planner results are accepted.
        - The Home Assistant deployment preflight still passes.
      outputs:
        - One integrated Home Assistant controller and a tested session lifecycle.
        - Smart fallback, Solar-only no-grid, and immediate Boost behavior.
      exit_criteria:
        - Smart uses grid energy only as needed and feasible; missing tariff/forecast data notifies and returns to schedule.
        - Solar-only never imports from the grid, including when its forecast is missing.
        - Boost remains immediate and independent of planning.
        - No-target weekly schedule enforcement and existing P1/Marstek control remain intact.
        - Actual delivered energy updates remaining target energy and subsequent plans.
      checkpoint:
        save:
          - The accepted planner interface, integrated controller configuration, and mode/session traces.
          - A record of the sole active Easee writer.
        restore: Disable planner integration and return to the accepted Step 1 scheduled/mode behavior.
        verify: Validate configuration and confirm one controller writer before re-enabling live control.
        rollback: Disable the integrated controller before any restore; never run two Easee writers concurrently.
      validation_gates:
        - name: Live-controller safety
          checks:
            - Step 3 is accepted and current regression tests pass.
            - Exactly one controller can write to Easee.
            - Solar-only's no-grid guard does not depend on forecast availability.
          on_failure: Keep planner output disconnected and retain the last accepted controller.

    - id: step-5
      name: Verify operation, portability, and documentation
      status: not_started
      chunks: [6]
      objectives:
        - Observe integrated behavior under real operating conditions with a documented stop/rollback procedure.
        - Re-check restart, unplug, notification, and session cleanup behavior.
        - Validate a second-home setup by changing only the documented site mapping and semi-static entities.
        - Keep setup, troubleshooting, and any optional Python steps documented.
      prerequisites:
        - Step 4 live integration passes its acceptance tests.
      outputs:
        - A verified Home Assistant configuration, portability checklist, and current setup documentation.
      exit_criteria:
        - Home Assistant configuration validation passes.
        - Monitoring confirms no duplicate controller and expected behavior across modes and session lifecycle.
        - A second-home configuration can be prepared without editing planner/control logic.
        - Node-RED is not required by the active setup; rollback does not enable it alongside Home Assistant.
      checkpoint:
        save:
          - Validated configuration revision, acceptance results, and documented rollback sequence.
          - Final site-mapping and setup instructions.
        restore: Revert the latest integration/documentation change to the last accepted configuration.
        verify: Re-run configuration checks and the relevant controller acceptance tests.
        rollback: Disable Home Assistant writes before restoring any prior controller from the user's backup branch.
      validation_gates:
        - name: Operational acceptance
          checks:
            - Home Assistant validation and live observation pass.
            - User-facing controls and notification setup work without exposing cost/forecast reports.
            - Portability and rollback instructions are complete.
          on_failure: Keep the last accepted controller and document the failing acceptance case.

  state_transfers:
    - from: step-1
      to: deployment-preflight
      artifacts:
        - Accepted package configuration and centralized site mapping.
        - Baseline behavior, helper names/defaults, and known failure cases.
      verify: Compare the server's loaded package set and fresh trace to the accepted repository configuration.
    - from: deployment-preflight
      to: step-2
      artifacts:
        - Configuration-check result and single-controller confirmation.
        - Fresh trace showing the inside/outside schedule-minimum inputs.
      verify: Do not proceed unless both server validation and explicit user authorization are present.
    - from: step-2
      to: step-3
      artifacts:
        - Normalized tariff/forecast contracts and verified vehicle/PV/site limits.
        - Input freshness rules and failure behavior.
      verify: Revalidate units, timestamps, and source availability before planner tests.
    - from: step-3
      to: step-4
      artifacts:
        - Accepted planner implementation, interface, test cases, and simulation outcomes.
      verify: Keep planner output disconnected until offline acceptance passes.
    - from: step-4
      to: step-5
      artifacts:
        - Integrated controller, mode/session traces, and single-writer evidence.
      verify: Validate current configuration and rollback sequence before wider operation.

  rollback_strategy:
    single_writer_invariant: "At most one active automation/controller may write the Easee limit."
    configuration_failure: "Stop before the next phase; correct or restore the last validated Home Assistant configuration."
    planner_failure: "Disconnect planner output and keep the accepted Step 1 schedule/mode controller."
    live_controller_failure: "Disable Home Assistant writes before restoring any prior controller from the user's backup branch; never run both writers."
    missing_input: "Mark the dependent Smart input unavailable, notify as required, and use only the mode-specific safe fallback."

  dependency_map:
    phases:
      step-1: []
      deployment-preflight: [step-1]
      step-2: [deployment-preflight]
      step-3: [step-2]
      step-4: [step-3]
      step-5: [step-4]
    requirements:
      R1: [step-1, step-4]
      R2: [step-1, step-5]
      R3: [step-2, step-4]
      R4: [step-2]
      R5: [step-3]
      R6: [step-4]
      R7: [step-2, step-3, step-5]
      R8: [deployment-preflight, step-1, step-2, step-3, step-4, step-5]
    external_inputs:
      step-2:
        - Confirmed usable battery capacities and effective AC charging limits.
        - ENGIE weekday/weekend rate-period boundaries.
        - Installed PV panel capacity in kWp.
        - Verified Open-Meteo radiation resolution and forecast horizon.
```

## Validation plan

### Current-behavior parity

- Schedule on/off and unavailable schedule state.
- P1 import/export signs; Marstek charging/discharging signs; battery enabled/disabled.
- EV minimum current start/stop thresholds and behavior around the dead band.
- Current floor/ceiling and per-cycle ramp limits.
- Default, Boost, and Solar-only transitions.
- First-run helper initialization versus restored user settings.
- Connected/disconnected state, reset of mode/setpoint/Easee limit, and startup behavior.
- Shelly button events, LED synchronization, mobile mode choices, test notification, timeout, and first-response behavior.

### Planner and integration behavior

- Target already met, target feasible, target infeasible, and departure across local-time/DST boundaries.
- Lowest-cost intervals are ranked correctly; forecast solar changes the plan without fixing current for a whole slot.
- Smart uses grid fallback when needed; Solar-only does not.
- Battery-neutral P1/Marstek control remains intact.
- ENGIE time bands map correctly; missing/stale provider data triggers notification and scheduled fallback in Smart mode.
- Open-Meteo provides verified 15-minute radiation data; unavailable, stale, or lower-resolution data triggers notification and scheduled fallback in Smart mode.
- Solar-only remains no-grid if forecast data is unavailable; notify and retain the live no-grid controller.
- Vehicle, charger, site, EV-minimum, and safety-reserve limits are enforced.
- Notification links open the session form and invalid inputs cannot start a plan.

Use Home Assistant configuration validation and inspect fresh traces before and after deployment changes. The repository currently has no dedicated automated test suite. If Python is used, add focused tests for energy, price ranking, deadlines, and invalid/stale inputs.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Two controllers write to Easee at the same time | Enforce the single-writer invariant; disable the active writer before any rollback or controller replacement. |
| The server loads stale or duplicate configuration | Require the deployment preflight and a fresh trace using current helper names before Step 2. |
| PV forecast is approximate or unavailable | Verify resolution, require installed DC capacity, use live P1/Marstek correction, and apply the documented mode-specific fallback. |
| Tariff data is provider-specific or incomplete | Normalize through adapters; validate time-band constants and reject missing/stale intervals explicitly. |
| YAML/Jinja optimizer becomes too complex | Keep its interface stable and isolated; use a small tested local Python planner only if YAML is not maintainable/testable. |
| Home-specific IDs leak into control logic | Centralize mappings and validate the second-home setup using only documented site settings. |
| Target SoC estimate is inaccurate | Confirm usable capacity and limits, apply a configurable reserve/efficiency margin, and re-plan from measured delivered energy. |
