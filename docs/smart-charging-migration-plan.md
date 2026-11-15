# Easee Smart-Charging Design and Migration Plan

- **Status:** In progress — Step 1 accepted; deployment preflight pending; Step 2 not started
- **Version:** 1.0
- **Last updated:** 2026-11-15
- **Author:** Repository maintainers
- **Scope:** Maintain the accepted Home Assistant controller, verify its server deployment, then add provider-independent smart charging in gated phases.

## Overview and current status

The migration has two goals: preserve the existing charging behavior in Home Assistant, then add tariff- and forecast-aware scheduling without weakening the P1/Marstek live-control loop. The Home Assistant implementation of Step 1 was accepted, and the repository is organized into feature-specific packages.

Deployment preflight remains pending because the trace supplied for diagnosis showed the former `schedule_floor_raw` input, while the repository controller expects separate inside- and outside-schedule minima. Confirm the server is loading the current packages and only one Easee controller before planner work begins.

**Step 2 remains not started.** This documentation update is not authorization to implement it. Begin Step 2 only after the user explicitly says they are ready and its entry gates pass.

## Current repository and deployment status

- [configuration.yaml](../configuration.yaml) is a paste-in package-loader reference, not a replacement for the server's full configuration.
- [packages/easee_charging_entities.yaml](../packages/easee_charging_entities.yaml) defines site mappings, template sensors, and helpers.
- [packages/easee_mode_scripts.yaml](../packages/easee_mode_scripts.yaml) defines the charging-mode scripts.
- [packages/easee_charging_controller_automations.yaml](../packages/easee_charging_controller_automations.yaml) contains settings initialization, the live controller, and disconnect reset automations.
- [packages/easee_mode_controls_automations.yaml](../packages/easee_mode_controls_automations.yaml) contains Shelly and mobile-notification automations.
- The server's `automations.yaml` is the standard automation-list include; preserve unrelated automations in that file.
- [ui.yaml](../ui.yaml) contains the Lovelace card.
- [readme.md](../readme.md) documents setup and known configuration caveats.

Home Assistant packages group Easee configuration by feature and YAML domain. Add the package loader under the server's existing `homeassistant:` key; do not create a duplicate root key. Package `automation` and `template` lists can coexist with the server's corresponding lists. Keep unrelated automations in the server's `automations.yaml` or give another feature its own package.

### Deployment preflight

The trace supplied for diagnosis appears to be from an older server-side controller: it snapshots `schedule_floor_raw` and `input_number.easee_schedule_floor_a`, while the repository controller uses `inside_schedule_min_raw` and `outside_schedule_min_raw`. Before Step 2:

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

| ID | Requirement | Chunk(s) | Implementation / validation phase(s) | Completion evidence |
|---|---|---|---|---|
| R1 | Preserve current charging, P1/Marstek balancing, modes, schedule behavior, and cleanup. | C1, C5 | Step 1 baseline; Step 4 regression validation | Accepted HA baseline plus passing mode/schedule/P1/Marstek/disconnect checks after integration. |
| R2 | Centralize site mappings and keep the setup portable and clearly documented. | C1, C6 | Step 1; Step 5 portability validation | Stable mapping wrappers, setup documentation, and second-home setup requiring no planner/control edits. |
| R3 | Support manual car selection, start/target SoC, departure time, and explicit session start. | C3, C5 | Step 2 implementation; Step 4 session validation | Helper/dashboard checks and traces showing only a valid explicit Start arms Smart mode. |
| R4 | Normalize tariff and solar-forecast data into timestamped planning inputs. | C3 | Step 2 | Adapter checks confirm units, local-time intervals, source, freshness, and explicit unavailable states. |
| R5 | Plan 15-minute charging opportunities against price, solar, vehicle limits, and deadline. | C4 | Step 3 | Offline tests cover target feasibility, price ranking, solar preference, limits, and deadline behavior. |
| R6 | Preserve Smart, Solar-only, Boost, schedule, and missing-data guarantees. | C1, C5 | Step 1 baseline; Step 4 integration validation | Mode tests confirm scheduled fallback for Smart, no-grid Solar-only, and immediate Boost. |
| R7 | Avoid vehicle integrations, historical estimates, and user-facing cost/plan reports; use YAML where maintainable. | C3, C4, C6 | Steps 2, 3, and 5 | Changed-file review confirms excluded features; implementation-language rationale and setup remain documented. |
| R8 | Reject invalid inputs explicitly, validate each phase, and allow only one active Easee writer. | C1–C6 | Preflight and every phase | Gate evidence, invalid-input checks, and single-writer confirmation are recorded at each handoff. |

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
| [ADR-001](./adr/ADR-001-port-current-behavior.md) | Port current behavior before smart scheduling |
| [ADR-002](./adr/ADR-002-direct-ha-controller-cutover.md) | Use a direct Home Assistant controller cutover |
| [ADR-003](./adr/ADR-003-planner-and-live-controller.md) | Separate the 15-minute planner from live current control |
| [ADR-004](./adr/ADR-004-charging-mode-contract.md) | Define charging mode and schedule behavior |
| [ADR-005](./adr/ADR-005-provider-neutral-tariff-inputs.md) | Normalize tariff inputs behind provider adapters |
| [ADR-006](./adr/ADR-006-open-meteo-and-pv-model.md) | Use Open-Meteo with a simple aggregate PV model |
| [ADR-007](./adr/ADR-007-manual-car-profiles-and-session-ui.md) | Use manual car profiles and a dashboard session form |
| [ADR-008](./adr/ADR-008-home-assistant-yaml-first.md) | Prefer Home Assistant YAML with a limited Python fallback |
| [ADR-009](./adr/ADR-009-home-assistant-packages.md) | Group Easee configuration with Home Assistant packages |
| [ADR-010](./adr/ADR-010-separate-schedule-minima.md) | Configure separate inside- and outside-schedule minima |

## Inputs and decisions to close

| Input or decision | Supplied/known | Required before |
|---|---|---|
| Home electrical service | 3x220 V | Confirm per-car effective AC power/current and charger/circuit limit before energy feasibility is calculated. |
| VW ID.3 | 58 kWh; 1- or 2-phase capability; 11 kW onboard rating on 3 phases | Confirm usable capacity and effective AC power/current on 3x220 V. |
| Peugeot e-Expert | 68 kWh; 1-phase capability; 11 kW onboard rating on 3 phases | Confirm usable capacity and effective AC power/current on 3x220 V. |
| ENGIE tariff periods | Existing import and injection price sensors; three rate categories | Supply exact weekday/weekend and time boundaries before mapping future intervals. Keep them as YAML constants. |
| PV system | 8 kW AC inverter; multiple arrays approximated as southwest/20 degrees; no historical data | Supply total installed PV panel DC capacity in kWp before estimating forecast power. |
| Open-Meteo | Direct API preferred; planner intervals are 15 minutes | Verify actual radiation variable resolution and forecast horizon before using it. |
| Mode selector label | Existing internal `Default` mode | Decide before Step 4 whether the UI label becomes “Smart” while retaining the internal value, or the internal option is renamed. |
| Solar-only forecast loss | Solar-only must never import grid energy | No open behavior decision: notify and retain no-grid control; never use a potentially grid-importing schedule fallback. |
| Planner runtime | Home Assistant YAML preferred | Consider local Python only if YAML/Jinja cannot express and test the optimizer reliably; document any added setup. |

## Phased execution plan

The plan is expressed in Markdown: the requirement traceability table maps requirements to chunks, phases, and completion evidence; the chunk inventory and dependency map show sequencing. Every phase below defines its boundary, objectives, prerequisites, outputs, exit criteria, pre-flight/post-phase gates, failure behavior, checkpoint, and state handoff. Step 2 remains blocked pending explicit authorization and its input-readiness gate.

### Checkpoint record convention

At every phase boundary, including the final handoff, update the phase status and next action in this plan. When work spans sessions, save a matching checkpoint in the active Copilot session's `checkpoints/` folder. Each snapshot records completed work and changed file paths, decisions and constraints, open questions, validation results with trace/test references, the current/next phase, and the next actions. Keep project decisions in the ADRs and use this plan as the durable requirement/phase index.

Before restoring, inspect the current worktree and compare it with the saved paths and baseline. Restore only files owned by that phase; preserve unrelated or pre-existing changes. Verify the recovered files and repeat the relevant pre-flight checks before resuming.

### Chunk inventory

| Chunk | Work | Requirement IDs | Depends on | Primary phase |
|---|---|---|---|---|
| C1 | Port existing behavior to Home Assistant and remove Node-RED as a required runtime. | R1, R2, R6, R8 | — | Step 1 (complete) |
| C2 | Reconcile deployed packages and verify the single controller with a fresh trace. | R8 | C1 | Deployment preflight |
| C3 | Add session helpers/car profiles and normalized ENGIE/Open-Meteo inputs. | R3, R4, R7, R8 | C2; required external inputs listed below | Step 2 |
| C4 | Build and validate the 15-minute planner offline, without Easee writes. | R5, R7, R8 | C3 | Step 3 |
| C5 | Integrate planning/session behavior with the live controller and existing modes. | R1, R3, R6, R8 | C1, C2, C4 | Step 4 |
| C6 | Verify live operation, portability, and final documentation. | R2, R7, R8 | C5 | Step 5 |

### Step 1 — Port existing behavior to Home Assistant

**Status:** Complete; **Chunk:** C1
**Phase boundary:** Start from the documented Node-RED behavior and its inputs. End with the accepted Home Assistant baseline and pass its behavior, safety, and documentation state to deployment preflight.
**Requirements:** R1, R2, R6, R8.

**Objectives**
- Preserve the 10-second controller cadence, connected-state gating, P1/Marstek calculation, battery setting, modes, limits, and disconnect cleanup.
- Centralize site mappings and stable entities; retain one-time helper initialization and document setup.
- Remove Node-RED as a required runtime and use a direct single-writer cutover.

**Prerequisites**
- Existing behavior and its mode/schedule rules are documented.

**Outputs**
- Four domain-labeled Easee packages, dashboard references, and migration/setup documentation.
- A Home Assistant controller that preserves the accepted baseline behavior.

**Pre-flight validation gate — direct cutover safety**
- Confirm the existing behavior and its source IDs are recorded, and the Home Assistant package set is ready.
- Stop Node-RED Easee writes before enabling Home Assistant writes.
- Allow exactly one controller to write the Easee limit.
- **On failure:** Stop before cutover, record the failed check and evidence, and remediate. Do not enable a second writer.

**Exit criteria**
- [x] The user accepted Step 1.
- [x] Representative mode, schedule, P1, Marstek, and disconnect behavior has a documented parity basis.
- [x] Invalid or unavailable required inputs do not produce a new charger-limit command.
- [x] No shadow controller or second live Easee writer was introduced.

**Post-phase validation gate**
- Confirm the accepted package/dashboard configuration and setup documentation match the phase outputs.
- Record configuration-check and representative behavior evidence available for the accepted baseline; do not imply an HA runtime check was run if none was recorded.
- **On failure:** Stop progression, record the failing check/evidence in the checkpoint, and remediate or mark the phase blocked. Step 1 is recorded as accepted; new deployment discrepancies are handled in deployment preflight.

**Checkpoint — Step 1 to deployment preflight**
- **Save:** Package/dashboard paths, centralized site mapping, helper defaults, baseline behavior and decisions/constraints, open follow-ups, validation evidence, Step 1 status, and the next action. Record the revision or saved diff that identifies the accepted baseline.
- **Restore:** Recover only the recorded Step 1 artifacts; inspect the worktree first and preserve unrelated changes.
- **Verify:** Confirm restored files match the checkpoint and Home Assistant configuration validation passes before enabling the controller.
- **Rollback:** Disable Home Assistant writes before restoring any prior controller from the user's backup branch.

**State transfer to deployment preflight:** Carry the accepted package configuration, mapping, helper names/defaults, baseline scenarios, and unresolved deployment checks. Record the handoff in this plan and the active session checkpoint; preflight compares it against the server's loaded configuration.

### Deployment preflight — Verify the deployed Home Assistant configuration

**Status:** Pending; **Chunk:** C2
**Phase boundary:** Start from the accepted repository packages. End only when the server loads the current definitions, has exactly one Easee controller, and produces a fresh trace using the current helpers; pass that evidence to Step 2.
**Requirements:** R8.

**Objectives**
- Reconcile the server's loaded configuration with the accepted repository packages.
- Resolve the stale controller trace before adding planner behavior.

**Prerequisites**
- Step 1 implementation is accepted.

**Outputs**
- A validated server configuration with one Easee controller and a fresh trace using the current helper inputs.

**Pre-flight validation gate — server configuration consistency**
- Merge the package loader under the existing `homeassistant:` key.
- Remove legacy Easee definitions and duplicate controller entries without deleting unrelated automations.
- Confirm exactly one loaded automation has ID `easee_home_assistant_charging_controller`.
- Confirm no active controller refers to `schedule_floor_raw` or `input_number.easee_schedule_floor_a`.
- **On failure:** Stop, record the failed check and trace/config evidence, then remediate or mark preflight blocked. Do not start planner work.

**Exit criteria**
- [ ] Home Assistant configuration validation passes.
- [ ] A fresh trace snapshots `inside_schedule_min_raw` and `outside_schedule_min_raw`.
- [ ] Exactly one loaded automation has ID `easee_home_assistant_charging_controller`.
- [ ] Unrelated automations and template features remain present.

**Post-phase validation gate**
- Re-run Home Assistant configuration validation after the final server edit/reload.
- Inspect a new controller trace and verify the current inside/outside helper snapshot, expected controller ID, and no competing Easee writer.
- **On failure:** Keep Step 2 blocked, record the failed evidence, and correct the loaded configuration before proceeding.

**Checkpoint — deployment preflight to Step 2**
- **Save:** Repository package revision and paths copied, package-loader location, legacy entries removed, configuration-check result, loaded controller ID, fresh trace reference, decisions/constraints, remaining open inputs, preflight status, and next action.
- **Restore:** Restore the last server configuration that passed validation, changing only the recorded Easee/package files and preserving unrelated automations/templates.
- **Verify:** Re-run configuration validation and confirm exactly one controller and a fresh trace using current helper names.
- **Rollback:** If consistency cannot be proven, leave Step 2 blocked and keep the last validated server configuration.

**State transfer to Step 2:** Carry the validated package revision, package-loader location, configuration result, single-controller confirmation, and fresh trace reference. PV capacity, car limits/capacities, ENGIE periods, and Open-Meteo data resolution remain open until verified in Step 2.

### Step 2 — Add session helpers and normalize provider inputs

**Status:** Not started; **Chunk:** C3
**Phase boundary:** Start only after deployment preflight passes, the user explicitly authorizes Step 2, and the required input owners/sources are confirmed. End with validated session helpers and normalized adapters ready for offline planning; no planner may consume unverified data.
**Requirements:** R3, R4, R7, R8.

**Objectives**
- Define manual car profiles and per-session helpers for car, SoC, departure, and session state.
- Define semi-static PV/vehicle values as Home Assistant entities; keep fixed period/algorithm constants grouped.
- Implement the ENGIE tariff adapter and direct Open-Meteo input adapter behind provider-neutral contracts.

**Prerequisites**
- Deployment preflight passes.
- The user explicitly authorizes starting Step 2.

**Outputs**
- Session helpers and a validated dashboard input contract.
- Timestamped, normalized tariff and solar inputs with explicit units, freshness, and failure state.

**Pre-flight validation gate — authorization and input readiness**
- Confirm the deployment-preflight exit criteria pass and the user has explicitly said to begin Step 2.
- Verify vehicle, tariff, PV, and forecast values required by each adapter to be activated.
- **On failure:** Do not start Step 2, or keep the affected adapter inactive. Record the missing input/evidence; do not invent values or silently use a placeholder.

**Exit criteria**
- [ ] Usable car capacity and effective AC limit are confirmed for each supported vehicle.
- [ ] ENGIE weekday/weekend rate boundaries and installed PV DC capacity are supplied.
- [ ] Open-Meteo radiation resolution and forecast horizon are verified for the home's location.
- [ ] Every planner input has a unit, source, timestamp/availability rule, and failure behavior.
- [ ] No planner input relies on a silent placeholder or inferred default.

**Post-phase validation gate**
- Validate helper/profile definitions and adapter outputs against their units, interval boundaries, freshness rules, and invalid/unavailable behavior.
- Confirm each R3/R4/R7 output is covered by recorded checks and the baseline controller remains independent of the new inputs.
- **On failure:** Stop before Step 3, record the failed check and evidence, and remediate or mark Step 2 blocked.

**Checkpoint — Step 2 to Step 3**
- **Save:** Changed helper/dashboard/adapter paths; profile schema; provider contracts; verified tariff bands and forecast assumptions; decisions/constraints; unresolved questions; input validation results; current phase status; and next action.
- **Restore:** Disable or revert only the new Step 2 input/helper artifacts while retaining the accepted Step 1 controller and unrelated changes.
- **Verify:** Re-run configuration validation and confirm the baseline controller behaves independently of the new inputs; rerun adapter checks after restoring.
- **Rollback:** Do not enable a planner that consumes missing or unverified inputs.

**State transfer to Step 3:** Carry normalized intervals, verified vehicle/PV/site limits, input freshness/failure rules, and recorded adapter evidence. Resolve any critical missing values before planner tests; record the implementation and open decisions in this plan and the active session checkpoint.

### Step 3 — Validate the rolling planner offline

**Status:** Not started; **Chunk:** C4
**Phase boundary:** Start from validated Step 2 contracts and source data. End when the planner passes deterministic offline tests and its interface is accepted, without any planner-to-Easee write path.
**Requirements:** R5, R7, R8.

**Objectives**
- Build a 15-minute horizon from now through the requested departure.
- Estimate remaining energy using the selected car, start/target SoC, delivered energy, and reserve/efficiency margin.
- Rank feasible intervals by ENGIE price and forecast solar while respecting schedule and charging limits.
- Re-plan when a slot completes or session, tariff, forecast, or delivered-energy inputs materially change.

**Prerequisites**
- Step 2 input contracts and critical source data are validated.

**Outputs**
- An explainable planner with a stable energy-envelope interface and offline test results.
- A documented choice between YAML/Jinja and a small local Python planner.

**Pre-flight validation gate — offline-only boundary**
- Confirm Step 2 exit criteria pass, required normalized inputs are available, and workspace changes can be distinguished from unrelated work.
- Confirm planner outputs are disconnected from all Easee write services.
- **On failure:** Stop before implementing or running the planner, record the missing prerequisite/evidence, and remediate or mark Step 3 blocked.

**Exit criteria**
- [ ] Tests cover targets already met, feasible and infeasible targets, deadline reserve, local-time/DST boundaries, price ranking, solar preference, and stale/invalid inputs.
- [ ] Simulations use measured delivered energy rather than assuming planned current was achieved.
- [ ] No user-facing plan, cost, or solar-use report is added.
- [ ] Planner output has not been connected to any Easee write.

**Post-phase validation gate**
- Run and record deterministic planner tests for all exit-criterion cases.
- Inspect the call path/configuration to confirm planner output cannot write to Easee during this phase.
- Confirm the implementation-language decision and scope exclusions are documented.
- **On failure:** Stop before Step 4, record the failing test/check and evidence, and remediate or mark Step 3 blocked.

**Checkpoint — Step 3 to Step 4**
- **Save:** Planner/source/test paths, normalized input fixtures, expected outcomes, test command/results, interface and language decisions, constraints, open issues, phase status, and next action.
- **Restore:** Revert only planner-phase changes to the Step 2 checkpoint; leave the accepted live controller and unrelated changes untouched.
- **Verify:** Rerun planner tests and confirm no planner-to-Easee write path exists.
- **Rollback:** Discard unaccepted planner output and retain the accepted Step 1 charging behavior.

**State transfer to Step 4:** Carry the accepted planner interface, implementation, normalized test cases, deterministic test evidence, and remaining limitations. Keep the planner disconnected until Step 4 passes its live-controller pre-flight gate.

### Step 4 — Integrate the planner with the live controller and modes

**Status:** Not started; **Chunk:** C5
**Phase boundary:** Start from the accepted offline planner and a valid server preflight. End with one integrated controller whose Smart, Solar-only, Boost, schedule, and safety behavior passes live integration checks; hand it to operational/portability verification.
**Requirements:** R1, R3, R6, R8.

**Objectives**
- Apply the planner's current-slot energy envelope to the existing live controller.
- Keep P1/Marstek balancing, battery-neutral behavior, hysteresis, dead band, and current ramp active.
- Add target-session behavior and explicit handling for missing data, infeasible targets, invalid profiles, and disconnection.

**Prerequisites**
- Step 3 offline planner results are accepted.
- The Home Assistant deployment preflight still passes.

**Outputs**
- One integrated Home Assistant controller and a tested session lifecycle.
- Smart fallback, Solar-only no-grid, and immediate Boost behavior.

**Pre-flight validation gate — live-controller safety**
- Confirm Step 3 is accepted and its offline planner tests pass.
- Re-run deployment preflight and confirm exactly one controller can write to Easee.
- Confirm Solar-only's no-grid guard does not depend on forecast availability.
- Confirm the workspace baseline and planned Step 4-owned files are recorded.
- **On failure:** Keep planner output disconnected, record failed checks/evidence, and remediate or mark Step 4 blocked. Do not introduce a second writer.

**Exit criteria**
- [ ] Smart uses grid energy only as needed and feasible; missing tariff/forecast data notifies and returns to schedule.
- [ ] Solar-only never imports from the grid, including when its forecast is missing.
- [ ] Boost remains immediate and independent of planning.
- [ ] No-target weekly schedule enforcement and existing P1/Marstek control remain intact.
- [ ] Actual delivered energy updates remaining target energy and subsequent plans.

**Post-phase validation gate**
- Validate Home Assistant configuration and traces across Smart target/no-target, missing-input fallback, Solar-only with/without forecast, Boost, schedule, and session cleanup.
- Confirm measured energy updates the next plan and there is exactly one active Easee writer.
- **On failure:** Stop before Step 5, record the failing scenario and evidence, and remediate or mark Step 4 blocked.

**Checkpoint — Step 4 to Step 5**
- **Save:** Planner interface/version, integrated controller/session paths, mode/session traces, validation results, sole-writer evidence, decisions/constraints, remaining issues, phase status, and next action.
- **Restore:** Disable planner integration and recover only Step 4-owned files from the Step 3 checkpoint; preserve unrelated work.
- **Verify:** Validate configuration and confirm a single controller before re-enabling live control; rerun the affected mode/session checks.
- **Rollback:** Disable the integrated controller before any restore; never run two Easee writers concurrently.

**State transfer to Step 5:** Carry the integrated configuration, live behavior evidence, mode/session traces, sole-writer confirmation, and documented stop/rollback procedure. Record any residual operational risks for Step 5 rather than silently treating them as passed.

### Step 5 — Verify operation, portability, and documentation

**Status:** Not started; **Chunk:** C6
**Phase boundary:** Start from the accepted Step 4 integration. End with a validated, documented, portable Home Assistant setup and a final resumable checkpoint.
**Requirements:** R2, R7, R8.

**Objectives**
- Observe integrated behavior under real conditions with a documented stop/rollback procedure.
- Re-check restart, unplug, notification, and session cleanup behavior.
- Validate a second-home setup by changing only documented site mappings and semi-static entities.
- Keep setup, troubleshooting, and any optional Python steps documented.

**Prerequisites**
- Step 4 live integration passes its acceptance tests.

**Outputs**
- A verified Home Assistant configuration, portability checklist, and current setup documentation.

**Pre-flight validation gate — operational acceptance**
- Confirm Step 4 exit criteria pass, the Home Assistant configuration is valid, and the sole-writer/rollback procedure is known.
- Confirm the workspace baseline and Step 5-owned documentation/setup changes are recorded.
- **On failure:** Stop before wider operation, record the missing evidence, and remediate or mark Step 5 blocked.

**Exit criteria**
- [ ] Home Assistant configuration validation passes.
- [ ] Monitoring confirms no duplicate controller and expected behavior across modes and session lifecycle.
- [ ] A second-home configuration can be prepared without editing planner/control logic.
- [ ] Node-RED is not required by the active setup; rollback does not enable it alongside Home Assistant.
- [ ] Completion evidence for every requirement R1–R8 is recorded in the traceability matrix.

**Post-phase validation gate**
- Re-run Home Assistant validation and review live traces/monitoring, mode/session cleanup, portability instructions, and rollback steps.
- Confirm no vehicle integrations, historical estimates, cost reports, or plan/solar dashboards were added.
- **On failure:** Do not report completion. Record the failed check/evidence, remediate or mark Step 5 blocked, and retain the last accepted controller.

**Checkpoint — final handoff**
- **Save:** Validated configuration revision and paths, acceptance evidence, second-home setup result, rollback sequence, decisions/constraints, remaining open questions, final phase status, and recommended next action.
- **Restore:** Recover only the recorded Step 5-owned changes from the last accepted configuration; preserve unrelated work.
- **Verify:** Re-run configuration checks and relevant controller acceptance tests, then confirm saved evidence matches the restored artifacts.
- **Rollback:** Disable Home Assistant writes before restoring any prior controller from the user's backup branch.

**State transfer to final handoff:** Provide the validated revision, changed-file list, requirement evidence, validation results, setup/rollback documentation, and remaining risks. Record this final checkpoint in the plan and active session checkpoint so later work can resume without assuming completion of unverified items.

### State transfers

| Boundary | State required by the next phase | Record location | Handoff verification | Remaining/open items |
|---|---|---|---|---|
| Step 1 → Deployment preflight | Accepted package paths/revision, centralized mapping, helper names/defaults, baseline scenarios, and known failure cases. | This plan's Step 1/preflight sections and the active session checkpoint; trace details remain in Home Assistant. | Compare loaded server packages and a fresh trace with the recorded repository baseline. | Resolve the previously observed legacy schedule-floor references on the server. |
| Deployment preflight → Step 2 | Configuration-check result, one-controller confirmation, and fresh trace using current inside/outside minima. | This plan's preflight/Step 2 status and active session checkpoint; save the trace reference, not a copied credential-bearing dump. | Require valid configuration, exactly one controller, and the user's explicit Step 2 authorization. | Confirm car capacities/limits, ENGIE time bands, installed PV kWp, and API forecast resolution. |
| Step 2 → Step 3 | Normalized tariff/forecast contracts, verified vehicle/PV/site limits, freshness rules, failure behavior, and adapter test evidence. | This plan's Step 2/Step 3 sections, changed-file list, and active session checkpoint; source checks/results are referenced there. | Recheck units, timestamps, and source availability before planner tests. | Record any noncritical assumptions and do not silently fill missing required values. |
| Step 3 → Step 4 | Accepted planner interface and implementation, deterministic test cases/results, and known limitations. | This plan's Step 3/Step 4 sections and active session checkpoint; automated test results stay with the test artifacts. | Confirm offline acceptance and prove there is no planner-to-Easee write path before integration. | Carry any deferred behavior decisions into Step 4 prerequisites. |
| Step 4 → Step 5 | Integrated controller, mode/session traces, single-writer evidence, and stop/rollback procedure. | This plan's Step 4/Step 5 sections and active session checkpoint; trace IDs/results stay in Home Assistant. | Validate current configuration and rollback steps before wider operation. | Carry unresolved operational risks as open, not as passed criteria. |
| Step 5 → Final handoff/resume | Validated revision, changed-file list, requirement evidence, test/config results, setup and rollback documentation, and remaining risks. | This plan's final status and active session checkpoint. | Reopen the recorded artifacts and rerun checks if the workspace/config changed after handoff. | List follow-up work explicitly; do not mark unverified requirements complete. |

### Dependency map

#### Chunk dependencies

| Chunk | Depends on | Enables |
|---|---|---|
| C1 | — | C2 deployment preflight |
| C2 | C1 | C3 session/input work |
| C3 | C2 plus verified external inputs | C4 offline planner |
| C4 | C3 | C5 live integration |
| C5 | C1, C2, and C4 (C3 is included through C4) | C6 operational/portability verification |
| C6 | C5 | Final handoff and future follow-up |

#### Phase dependencies

| Phase | Must follow | What the dependency enables |
|---|---|---|
| Step 1 — HA baseline | None | Provides the accepted controller and mapping baseline. |
| Deployment preflight | Step 1 | Proves the server loads the accepted configuration and has one current controller. |
| Step 2 — session/input adapters | Deployment preflight, explicit user authorization, and confirmed external inputs | Provides trusted session, tariff, and forecast data. |
| Step 3 — offline planner | Step 2 | Provides validated input contracts for deterministic planning tests. |
| Step 4 — live integration | Step 1 baseline, deployment preflight, and Step 3 | Adds planning while retaining the accepted controller and safe single-writer conditions. |
| Step 5 — operational verification | Step 4 | Verifies the integrated behavior, portability, and handoff. |

The requirement-to-phase mapping is in [Requirements traceability](#requirements-traceability). Step 2 additionally depends on the confirmed vehicle capacities and AC limits, ENGIE rate boundaries, installed PV capacity, and verified Open-Meteo resolution listed in [Inputs and decisions to close](#inputs-and-decisions-to-close).

### Rollback strategy

- **Single-writer invariant:** At most one active automation/controller may write the Easee limit.
- **Before any restore:** Inspect the current worktree and compare it with the checkpoint; restore only phase-owned paths and preserve unrelated/pre-existing changes.
- **Configuration failure:** Stop before the next phase, record the failed check and evidence, then correct or restore the last validated Home Assistant configuration.
- **Planner failure:** Disconnect planner output and keep the accepted Step 1 schedule/mode controller; do not add a fallback writer.
- **Live-controller failure:** Disable Home Assistant writes before restoring another controller from the user's backup branch; never run both writers.
- **Missing input:** Mark the dependent Smart input unavailable, notify as required, and use only the mode-specific safe fallback.
- **Unrecoverable gate failure:** Mark the phase blocked, preserve the last known-good checkpoint, and report the evidence and required remediation instead of advancing.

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
