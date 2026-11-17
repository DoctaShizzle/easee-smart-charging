# Easee Smart-Charging Design and Migration Plan

- **Status:** In progress — Step 1 accepted; deployment preflight passed per user confirmation; Steps 2 and 3 complete; Step 4A implementation complete pending Home Assistant validation and history review; Step 4B not started
- **Version:** 1.3
- **Last updated:** 2026-11-16
- **Author:** Repository maintainers
- **Scope:** Maintain the accepted Home Assistant controller, verify its server deployment, then add provider-independent smart charging in gated phases.

## Overview and current status

The migration has two goals: preserve the existing charging behavior in Home Assistant, then add tariff- and forecast-aware scheduling without weakening the P1 and aggregate home-battery live-control loop. The Home Assistant implementation of Step 1 was accepted, and the repository is organized into feature-specific packages. The user confirmed that deployment preflight passed and authorized Step 2 on 2026-11-15; the Home Assistant trace and configuration-check evidence remain on the server.

Step 2's repository implementation follows the user-approved structure: static installation mappings/defaults, site and vehicle selectors, amperage helpers, and YAML-only PV values are centralized; per-session SoC helpers and other runtime entities live with the charging entities; vehicle profiles store explicit AC ceilings by site supply and Easee charger mode; and the tariff adapter owns its direct source IDs, schedules, and response script. Unsupported or unmeasured vehicle/supply/mode combinations are unavailable rather than inferred from phase counts. Home Assistant requires fixed numeric helper bounds and initial values, so amperage helper definitions are co-located with installation current limits. PV values have one YAML source and are exposed as read-only sensors. The planner-facing tariff contract hides provider details. The user accepted a best-effort forecast approach; the adapter requests instantaneous GTI and labels unverified model resolution instead of claiming native 15-minute data. The user also approved a 48-hour tariff source-age limit; the actual source cadence is not assumed and older values fail closed. User-provided Home Assistant results confirm the 288-sample raw forecast and 72-hour normalized horizon using `zone.home`, a successful tariff boundary response, and the complete session reset/edit-disarm behavior. Step 2 is complete; the separate phone-notification flow remains for operational validation in Step 5.

The Open-Meteo instantaneous-GTI request was checked against a public API sample; user-provided Home Assistant output records 288 returned samples and a 72-hour horizon at `zone.home`. Use the returned series as best effort and do not require proof of native model resolution. Step 2 validation is complete. Step 3 provides a tested YAML/Jinja energy planner. Step 4A now assembles real inputs into a read-only planner-history sensor; Home Assistant validation and several days of actual-input history review remain pending. Step 4B live integration stays gated until that review is accepted.

## Current repository and deployment status

- [configuration.yaml](../configuration.yaml) is a paste-in package-loader reference, not a replacement for the server's full configuration.
- [packages/easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml) centralizes static site mappings/current limits, site-supply, charger-mode, and vehicle selectors, amperage helpers, YAML-only PV values, defaults, and vehicle profile ceilings.
- [packages/easee_charging_entities.yaml](../packages/easee_charging_entities.yaml) defines the per-session SoC helpers, other runtime helpers, and stable source wrappers.
- [packages/easee_mode_scripts.yaml](../packages/easee_mode_scripts.yaml) defines the charging-mode scripts.
- [packages/easee_charging_controller_automations.yaml](../packages/easee_charging_controller_automations.yaml) contains the live controller and disconnect reset automation.
- [packages/easee_mode_controls_automations.yaml](../packages/easee_mode_controls_automations.yaml) contains Shelly and mobile-notification automations.
- [packages/easee_tariff_adapter.yaml](../packages/easee_tariff_adapter.yaml) owns the static tariff schedules and provider-neutral response script.
- [packages/easee_smart_charging_logic.yaml](../packages/easee_smart_charging_logic.yaml) contains session lifecycle logic and the Open-Meteo adapter.
- The server's `automations.yaml` is the standard automation-list include; preserve unrelated automations in that file.
- [ui.yaml](../ui.yaml) contains the Lovelace card.
- [readme.md](../readme.md) is the project overview; detailed installation, supported behavior, and algorithm documentation are split into linked guides.

Home Assistant packages group Easee configuration by feature and responsibility. Installation-time values are centralized in one package; tariff policy/response handling and session/solar logic remain separate. Add the package loader under the server's existing `homeassistant:` key; do not create a duplicate root key. Package `automation` and `template` lists can coexist with the server's corresponding lists. Keep unrelated automations in the server's `automations.yaml` or give another feature its own package.

### Deployment preflight

The trace supplied for diagnosis appeared to be from an older server-side controller: it snapshotted `schedule_floor_raw` and `input_number.easee_schedule_floor_a`, while the repository controller uses `inside_schedule_min_raw` and `outside_schedule_min_raw`. The user subsequently confirmed that the deployment preflight passed on 2026-11-15. The checks below remain the required evidence whenever the server configuration changes:

1. Copy the current package files to the server and merge the package loader into the existing configuration.
2. Remove only obsolete Easee controller entries and duplicate Easee definitions; retain unrelated automations and templates.
3. Confirm exactly one loaded automation has ID `easee_home_assistant_charging_controller`.
4. Validate the Home Assistant configuration, reload or restart as appropriate, then inspect a fresh trace for the current inside/outside helper names.

If any check fails, resolve the loaded configuration first. Do not start planner work.

## Scope and guardrails

### In scope

- Preserve the current P1 and aggregate home-battery balancing, Easee limit handling, weekly schedule, mode behavior, helper initialization, notifications, and disconnect cleanup.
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

Step 3 planner output was evaluated offline and with synthetic inputs. Step 4A now observes real data without writing to Easee; only a separately accepted Step 4B may consume it in the live controller.

## Requirements traceability

| ID | Requirement | Chunk(s) | Implementation / validation phase(s) | Completion evidence |
|---|---|---|---|---|
| R1 | Preserve current charging, P1 and aggregate home-battery balancing, modes, schedule behavior, and cleanup. | C1, C5 | Step 1 baseline; Step 4B regression validation | Accepted HA baseline plus passing mode/schedule/P1/home-battery/disconnect checks after integration. |
| R2 | Centralize site mappings and keep the setup portable and clearly documented. | C1, C6 | Step 1; Step 5 portability validation | Stable mapping wrappers, setup documentation, and second-home setup requiring no planner/control edits. |
| R3 | Support manual car selection, start/target SoC, departure time, and explicit session start. | C3, C5 | Step 2 implementation; Step 4B session validation | Helper/dashboard checks and traces showing only a valid explicit Start arms Smart mode. |
| R4 | Normalize tariff and solar-forecast data into timestamped planning inputs. | C3 | Step 2 | Adapter checks confirm units, local-time intervals, source, freshness, and explicit unavailable states. |
| R5 | Plan 15-minute charging opportunities against price, solar, vehicle limits, and deadline. | C4 | Step 3 | Offline tests cover target feasibility, price ranking, solar preference, limits, and deadline behavior. |
| R6 | Preserve Smart, Solar-only, Boost, schedule, and missing-data guarantees. | C1, C5 | Step 1 baseline; Step 4B integration validation | Mode tests confirm scheduled fallback for Smart, no-grid Solar-only, and immediate Boost. |
| R7 | Avoid vehicle integrations, historical estimates, and user-facing cost/plan reports; use YAML where maintainable. | C3, C4, C6 | Steps 2, 3, and 5 | Changed-file review confirms excluded features; implementation-language rationale and setup remain documented. |
| R8 | Reject invalid inputs explicitly, validate each phase, and allow only one active Easee writer. | C1–C6 | Preflight and every phase | Gate evidence, invalid-input checks, and single-writer confirmation are recorded at each handoff. |

## Current design

- The accepted baseline uses Home Assistant packages for static installation inputs, runtime entities, mode scripts, controller automations, and mode controls; smart-charging session/solar logic and the tariff adapter are separate packages.
- The Home Assistant live controller preserves P1 and aggregate home-battery balancing and is the only intended Easee limit writer. The active branch does not require the Node-RED flow.
- Default mode uses separate `input_number.easee_inside_schedule_min_a` and `input_number.easee_outside_schedule_min_a` helpers; the outside minimum defaults to 0 A and both use the existing settings-initialization marker.
- Boost and Solar-only remain distinct modes. The repository implementation is accepted, but the latest trace means the target server's loaded configuration still needs the deployment preflight above.

## Target design

### Components

| Component | Responsibility |
|---|---|
| Installation inputs | Centralize static Easee/P1/home-battery/Shelly mappings and limits, site/vehicle selectors, amperage helpers, YAML-only PV values, defaults, and vehicle facts. |
| Runtime entities | Define per-session SoC helpers, runtime boolean/mode/datetime helpers, and stable wrappers. |
| Stable entity wrappers | Expose internal entities for the live controller without repeating site-specific source IDs. |
| Session helpers and dashboard | Store selected car, start SoC, target SoC, departure date/time, and armed/active state; expose a validated Start action. |
| Tariff adapter | Read the six direct ENGIE import/injection entities and YAML time bands behind one provider-neutral interval response script. |
| Solar adapter | Fetch and validate Open-Meteo forecast data, then estimate aggregate PV output using configured system properties. |
| 15-minute planner | Allocate energy or a charging envelope to intervals based on price, solar opportunity, deadline, and limits. |
| Live controller | Continue P1 and aggregate home-battery feedback at the existing cadence and apply the planner's active-slot limit without surrendering immediate control. |
| Notifications | Prompt for session setup and report missing, stale, invalid, or infeasible inputs when user action is required. |

### Data flow

1. The session form supplies the selected car, start/target SoC, and departure time.
2. Provider adapters produce timestamped, validated tariff and solar inputs.
3. The planner calculates a feasible 15-minute energy envelope and remaining target energy.
4. The live controller combines that envelope with current P1 and aggregate home-battery readings and writes the Easee limit.
5. Measured delivered energy feeds the next plan; forecasts never replace live balancing.

### Input contracts

**Tariff intervals**

- Local-time interval start and end.
- Import price in EUR/kWh; injection/export price when available.
- Provider/source and freshness/availability.
- Three native Home Assistant Schedule entities for the supplied peak, off-peak, and super-off-peak time rules, defined in YAML and independent of the direct price-sensor references. The rate sensors alone do not define those periods.
- Planner calls `script.easee_get_normalized_tariff_intervals` with `response_variable`; six mapped source entities remain adapter-private.

**Solar forecast**

- Direct Open-Meteo instantaneous-GTI data with timestamps, values, units, and freshness/quality metadata.
- Use the 15-minute endpoint as best effort when native model resolution is unknown; report that state explicitly and do not claim interpolated values are native 15-minute data.
- Record the returned horizon at `zone.home` when the package is loaded in Home Assistant.
- Model multiple arrays as one approximate southwest-facing array at 20 degrees, capped by the 8 kW AC inverter limit. The installed PV panel DC capacity in kWp is still required.
- Do not use historical household load or PV production. Live P1 and aggregate home-battery data remain authoritative.

**Vehicle and session**

| Car | Usable capacity | 3x220 V, 1-phase | 3x220 V, Automatic | 3x220 V, 3-phase | 3x400 V + N, 1-phase | 3x400 V + N, Automatic | 3x400 V + N, 3-phase |
|---|---:|---:|---:|---:|---:|---:|---:|
| VW ID.3 | 58 kWh | 7.0 kW | 7.9 kW | Not configured | 7.4 kW | 11 kW | 11 kW |
| Peugeot e-Expert | 68 kWh | 7.0 kW | Not applicable | Not configured | 7.4 kW | 11 kW | 11 kW |

Vehicle AC ceilings are explicit profile values selected by the installed supply and the Easee mode (`1-phase`, `Automatic`, or `3-phase`). They are not derived from phase counts. On 3x400 V + N, both vehicles are configured for 7.4 kW in 1-phase and 11 kW in Automatic or 3-phase. On the current 3x220 V supply, Automatic is supported for the ID.3 and not applicable to the e-Expert; 3-phase ceilings remain unavailable until confirmed. Enter session values manually; do not add vehicle integrations.

### Mode and missing-data behavior

- **Default / Smart:** With no active target, the weekly schedule remains a hard allowed window. With an active target, plan toward the requested SoC by departure; grid energy is allowed when required and feasible, and the planner may use slots outside the weekly window.
- **Smart input loss:** If required tariff or forecast data is missing or stale, notify and return to existing scheduled behavior. The target is not guaranteed during fallback.
- **Solar-only:** Best-effort progress without grid import; preserve the existing P1 and aggregate home-battery balancing behavior. If forecast data is missing, notify and retain the live no-grid control. Never fall back to a schedule that could import grid energy.
- **Boost:** Charge immediately at the configured maximum, without tariff or forecast scheduling.
- **Session setup:** On plug-in, continue scheduled behavior and notify the user. The notification links to a dashboard form for car, SoC, and departure inputs. Only Start arms the session and switches it to Smart.
- Invalid or infeasible session inputs must not silently start a plan. The mobile notification is a prompt/link, not a general dropdown-and-slider form.
- Resolve whether the UI should display “Smart” while retaining the internal `Default` mode value, or rename the internal option, before changing selector compatibility.

### Configuration conventions

- Put site-specific IDs, static current limits, selectors, amperage helpers, and YAML-only PV values in one documented installation-input package; have automations, templates, and Lovelace use stable internal entities.
- Keep fixed algorithm constants clearly grouped; represent the static ENGIE rate bands as YAML-defined native Schedule entities.
- Store explicit vehicle AC ceilings for each supported site-supply and Easee-mode combination; keep unknown combinations unavailable instead of deriving them from phase counts.
- Keep per-session SoC values in runtime helpers.
- Keep `input_number` bounds and initial values fixed; co-locate installation-adjusted values with installation inputs and runtime/session state with runtime entities.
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
| [ADR-011](./adr/ADR-011-explicit-vehicle-ac-ceilings.md) | Store explicit vehicle AC ceilings by supply and charger mode |

## Inputs and decisions to close

| Input or decision | Supplied/known | Required before |
|---|---|---|
| Home electrical service | 3x220 V | Supplied; select ceilings from the explicit vehicle/supply/charger-mode profile. |
| Easee charger mode | 1-phase, Automatic, or 3-phase | Select in Home Assistant to match the mode currently configured on the charger; this selector does not change the charger itself. |
| VW ID.3 | 58 kWh usable | Configured ceilings: 7.0 kW on 3x220 V 1-phase, 7.9 kW on 3x220 V Automatic, 7.4 kW on 3x400 V + N 1-phase, and 11 kW on 3x400 V + N Automatic/3-phase. 3x220 V 3-phase remains unconfigured. |
| Peugeot e-Expert | 68 kWh usable; 11 kW maximum | Configured ceilings: 7.0 kW on 3x220 V 1-phase; Automatic is not applicable and 3-phase remains unconfigured on 3x220 V. On 3x400 V + N, ceilings are 7.4 kW in 1-phase and 11 kW in Automatic/3-phase. |
| ENGIE tariff periods | Existing import/injection price sources and supplied weekday/weekend boundaries | Encoded as three YAML Schedule entities; verify the mapped sensor units and update cadence. |
| PV system | 9 kWp DC; 8 kW AC inverter; aggregate southwest/20-degree model; no historical data | Supplied and stored as Home Assistant profile helpers. |
| Open-Meteo | Direct API; instantaneous GTI; 288 15-minute samples requested | Use returned samples as best effort; after loading in Home Assistant, record the actual horizon for `zone.home`. No native-resolution verification flag or status is required. |
| ENGIE source freshness | Adapter rejects prices older than 48 hours | The user approved this as the maximum source age; the integration's actual reporting cadence is not assumed. |
| Mode selector label | Existing internal `Default` mode | Decide before Step 4B whether the UI label becomes “Smart” while retaining the internal value, or the internal option is renamed. |
| Solar-only forecast loss | Solar-only must never import grid energy | No open behavior decision: notify and retain no-grid control; never use a potentially grid-importing schedule fallback. |
| Planner runtime | Home Assistant YAML preferred | Consider local Python only if YAML/Jinja cannot express and test the optimizer reliably; document any added setup. |

## Phased execution plan

The plan is expressed in Markdown: the requirement traceability table maps requirements to chunks, phases, and completion evidence; the chunk inventory and dependency map show sequencing. Every phase below defines its boundary, objectives, prerequisites, outputs, exit criteria, pre-flight/post-phase gates, failure behavior, checkpoint, and state handoff. Step 2 is authorized and its repository implementation is complete; its completion gate remains open for external forecast and Home Assistant validation.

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
- Preserve the 10-second controller cadence, connected-state gating, P1 and aggregate home-battery calculation, battery setting, modes, limits, and disconnect cleanup.
- Centralize site mappings and stable entities; retain one-time helper initialization and document setup.
- Remove Node-RED as a required runtime and use a direct single-writer cutover.

**Prerequisites**
- Existing behavior and its mode/schedule rules are documented.

**Outputs**
- Home Assistant Easee packages, dashboard references, and migration/setup documentation.
- A Home Assistant controller that preserves the accepted baseline behavior.

**Pre-flight validation gate — direct cutover safety**
- Confirm the existing behavior and its source IDs are recorded, and the Home Assistant package set is ready.
- Stop Node-RED Easee writes before enabling Home Assistant writes.
- Allow exactly one controller to write the Easee limit.
- **On failure:** Stop before cutover, record the failed check and evidence, and remediate. Do not enable a second writer.

**Exit criteria**
- [x] The user accepted Step 1.
- [x] Representative mode, schedule, P1, aggregate home-battery, and disconnect behavior has a documented parity basis.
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

**Status:** Passed per user confirmation on 2026-11-15; **Chunk:** C2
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
- [x] Home Assistant configuration validation passes.
- [x] A fresh trace snapshots `inside_schedule_min_raw` and `outside_schedule_min_raw`.
- [x] Exactly one loaded automation has ID `easee_home_assistant_charging_controller`.
- [x] Unrelated automations and template features remain present.

**Evidence note:** These checks are recorded as passed based on the user's confirmation. The server-side validation result, trace, and loaded-automation list were not copied into the repository.

**Post-phase validation gate**
- Re-run Home Assistant configuration validation after the final server edit/reload.
- Inspect a new controller trace and verify the current inside/outside helper snapshot, expected controller ID, and no competing Easee writer.
- **On failure:** Keep Step 2 blocked, record the failed evidence, and correct the loaded configuration before proceeding.

**Checkpoint — deployment preflight to Step 2**
- **Save:** Repository package revision and paths copied, package-loader location, legacy entries removed, configuration-check result, loaded controller ID, fresh trace reference, decisions/constraints, remaining open inputs, preflight status, and next action.
- **Restore:** Restore the last server configuration that passed validation, changing only the recorded Easee/package files and preserving unrelated automations/templates.
- **Verify:** Re-run configuration validation and confirm exactly one controller and a fresh trace using current helper names.
- **Rollback:** If consistency cannot be proven, leave Step 2 blocked and keep the last validated server configuration.

**State transfer to Step 2:** Carry the user-confirmed package/configuration validation, single-controller confirmation, and fresh trace from 2026-11-15. On 2026-11-16, the user reported no configuration errors or unusual logs, permanent Node-RED decommissioning, and PV sensors showing 9 kWp/8 kW. Vehicle/PV values and ENGIE rate boundaries are supplied; subsequent Home Assistant output confirms the selected-vehicle ceiling entity, forecast sensors and 72-hour horizon, and tariff response script.

### Step 2 — Add session helpers and normalize provider inputs

**Status:** Complete; Home Assistant forecast, tariff, and session lifecycle checks passed; **Chunk:** C3
**Phase boundary:** Start from the user-confirmed passing deployment preflight, explicit Step 2 authorization, and supplied profile/tariff inputs. End only when the session helpers and normalized adapters are validated; no planner may consume unverified data.
**Requirements:** R3, R4, R7, R8.

**Objectives**
- Define one static vehicle profile row per car and use explicit AC ceilings for supported supply/mode combinations; keep session values in helpers.
- Centralize static installation mappings/current limits, site-supply, charger-mode, and vehicle selectors, amperage helpers, YAML-only PV values, defaults, and vehicle ceiling profiles; keep per-session SoC helpers with the charging entities and seed automations beside their logic.
- Implement the ENGIE tariff adapter and direct Open-Meteo input adapter behind provider-neutral contracts.

**Prerequisites**
- Deployment preflight passed per user confirmation on 2026-11-15.
- The user explicitly authorized Step 2.
- Vehicle capacities and supported supply/mode AC ceilings, tariff bands, and PV values have been supplied.

**Outputs**
- Centralized installation inputs plus session helpers and a Lovelace form with validation and automatic disarming after edits.
- Three YAML-defined tariff schedules and one response script with normalized intervals, source/unit/age metadata, and explicit failures.
- A direct Open-Meteo REST adapter and normalized instantaneous-irradiance intervals used as best effort without a manual native-resolution verification step.

**Pre-flight validation gate — authorization and input readiness**
- Deployment preflight and explicit authorization are user-confirmed; vehicle, tariff-band, and PV inputs are supplied and encoded.
- Keep any adapter inactive when its required source is missing or stale. Use valid returned Open-Meteo data as best effort; malformed, stale, incorrectly unitized, or non-15-minute payloads remain unavailable, without a separate native-resolution verification step.
- **On failure:** Do not start Step 2, or keep the affected adapter inactive. Record the missing input/evidence; do not invent values or silently use a placeholder.

**Exit criteria**
- [x] Usable capacities and explicit AC ceilings are recorded for the supported vehicle/supply/mode combinations; unmeasured combinations fail unavailable rather than being estimated.
- [x] Supplied ENGIE weekday/weekend boundaries and 9 kWp PV capacity are encoded; the 8 kW inverter cap is recorded.
- [x] Open-Meteo requests instantaneous GTI and uses valid returned data as best effort without claiming native source resolution or requiring a verification flag.
- [x] Load the adapter in Home Assistant, confirm the raw and normalized forecast sensors update, and record the actual horizon at `zone.home` (288 samples; 72 hours).
- [x] Planner inputs expose units, sources, timestamps/availability, and explicit failure states; the tariff adapter's 48-hour source-age limit is surfaced.
- [x] No unverified forecast or missing price is silently replaced with a usable value.
- [x] The user approved the explicit 48-hour maximum source age; older or invalid price sources fail unavailable.
- [x] Load the package in Home Assistant and pass configuration validation; verify the new entities, schedules, and scripts are created.

**Repository-level checks completed:** all seven Home Assistant packages and the Lovelace card parse as YAML without duplicate keys; 145 Jinja templates compile with Home Assistant-specific filters stubbed; all 672 weekly quarter-hour starts map to exactly one tariff band; a synthetic tariff request returns correctly banded and unit-normalized intervals, while a source older than 48 hours fails closed; explicit profile lookups return 7.0 kW for either vehicle in 3x220 V 1-phase, 7.9 kW for the ID.3 in 3x220 V Automatic, and the configured values for 3x400 V + N, while unsupported combinations are unavailable; YAML PV values of 9 kWp and 8 kW are exposed through read-only sensors and required by session validation; and watched session, site, charger-mode, or profile edits disarm an active session. A synthetic 288-sample instantaneous-GTI payload was previously verified to normalize into contiguous 900-second intervals spanning 72 hours, and a public API sample returned 288 instant-GTI values in W/m² at 900-second spacing. These checks do not replace Home Assistant configuration/runtime validation or the location-specific forecast-horizon check.

User-provided Home Assistant runtime evidence: the raw forecast reports 288 samples; the normalized forecast reports 72.0 hours from 2026-11-16T09:45:00Z to 2026-11-19T09:45:00Z with 15-minute W/m² intervals; and the tariff script returned `ready`, `available: true`, `errors: []`, fresh 29-second sources, and `super_off_peak` followed by `peak` across 07:00. The user confirms the active boolean follows Arm/Stop, Stop resets start SoC to 0%, target SoC to 100%, and departure to the current time, and changing start SoC while active disarms the session. A focused local Jinja/native-result simulation matches the tariff boundary response. No phone push was reported during these session tests; the session-state actions do not send phone notifications, and the separate on-connect notification remains for Step 5 operational validation.

**Post-phase validation gate**
- **Passed per user-provided Home Assistant results:** tariff interval boundaries/source freshness, forecast intervals/units/horizon, Arm/Stop active-state behavior, Stop resets, and edit-to-disarm behavior.
- **Passed per repository/runtime checks:** R3/R4/R7 outputs are covered, and the baseline controller remains independent of the new inputs.
- **Passed:** the raw forecast sample count, normalized interval horizon/validity, and actual horizon at `zone.home` are recorded; no manual native-resolution proof is required.
- The phone notification flow was not part of these session checks; the separate on-connect notification remains in Step 5 operational validation.
- **On failure:** Stop before Step 3, record the failed check and evidence, and remediate or mark Step 2 blocked.

**Checkpoint — Step 2 to Step 3**
- **Save:** Changed helper/dashboard/adapter paths; profile schema; provider contracts; verified tariff bands and forecast assumptions; decisions/constraints; unresolved questions; input validation results; current phase status; and next action.
- **Restore:** Disable or revert only the new Step 2 input/helper artifacts while retaining the accepted Step 1 controller and unrelated changes.
- **Verify:** Re-run configuration validation and confirm the baseline controller behaves independently of the new inputs; rerun adapter checks after restoring.
- **Rollback:** Do not enable a planner that consumes missing or unverified inputs.

**State transfer to Step 3:** Carry normalized intervals, verified vehicle/PV/site limits, input freshness/failure rules, and Home Assistant adapter/session evidence. Step 2 is complete; the offline planner and its tests are recorded below.

### Step 3 — Validate the rolling planner offline

**Status:** Complete; deterministic offline tests passed; **Chunk:** C4
**Phase boundary:** Start from validated Step 2 contracts and source data. End when the planner passes deterministic offline tests and its interface is accepted, without any planner-to-Easee write path.
**Requirements:** R5, R7, R8.

**Objectives**
- Build a 15-minute horizon from now through the requested departure.
- Estimate remaining energy using the selected car, start/target SoC, measured delivered energy, EV target-energy margin, and AC-to-battery efficiency.
- Allocate forecast solar and grid energy by price and spread equally priced energy, subject to the selected vehicle AC ceiling and departure.
- Recompute from measured delivered energy whenever the planner runs; Step 4A adds read-only observation triggers and Step 4B may connect plans to live control.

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
- [x] Tests cover targets already met, feasible and infeasible targets, EV target-energy margin feasibility by departure, local-time/DST boundaries, price ranking, solar preference from injection rates, and stale/invalid inputs.
- [x] Simulations use measured delivered AC energy rather than assuming planned energy was achieved.
- [x] No user-facing plan, cost, or solar-use report is added.
- [x] Planner output has not been connected to any Easee write.

**Repository-level checks completed:** `python -m unittest discover -s tests -v` passes 31 deterministic cases. The tests cover target feasibility, measured-energy replanning, price and solar priority, equal-price current spreading, partial intervals, minute-precision departure, stale/invalid inputs, and the absence of a planner-to-Easee write path. PyYAML parsing also passes for all eight Home Assistant package YAML files. The planner remains YAML/Jinja; Python is used only for its local tests.

**Post-phase validation gate — passed**
- Deterministic planner tests pass for every exit-criterion case.
- The planner script contains no service/action call and no other Home Assistant package calls it.
- The YAML/Jinja implementation choice, installation assumptions, input/output contract, and scope exclusions are documented in [ADR-015](./adr/ADR-015-offline-yaml-energy-planner.md) and [Algorithm and data flow](./algorithm.md).
- **On failure:** Stop before Step 4A, record the failing test/check and evidence, and remediate or mark Step 3 blocked.

**Checkpoint — Step 3 to Step 4A**
- **Save:** Planner/source/test paths, normalized input fixtures, expected outcomes, test command/results, interface and language decisions, constraints, open issues, phase status, and next action.
- **Restore:** Revert only planner-phase changes to the Step 2 checkpoint; leave the accepted live controller and unrelated changes untouched.
- **Verify:** Rerun planner tests and confirm no planner-to-Easee write path exists.
- **Rollback:** Discard unaccepted planner output and retain the accepted Step 1 charging behavior.

**State transfer to Step 4A:** Carry `script.easee_plan_charging_energy`, its validated input/output contract, 90% EV AC-to-battery efficiency and 1.0 kWh EV target-energy margin installation defaults, normalized test cases, and deterministic test evidence. Keep it read-only until Step 4A validation passes and disconnected from Easee writes until Step 4B is separately accepted.

### Step 4 — Staged planner integration

**Status:** Step 4A implementation and local tests complete; Home Assistant validation and several days of history review pending; Step 4B not started; **Chunk:** C5
**Phase boundary:** Step 4A starts from the accepted planner and records its results with real session, tariff, and forecast data while making no Easee writes. It ends only after Home Assistant validation and user acceptance of several days of history. Step 4B then connects the accepted plan to the existing controller and ends with live mode/session checks.
**Requirements:** R1, R3, R6, R8.
**Decision record:** [ADR-016 — Observe real planner output before live control](./adr/ADR-016-observe-planner-before-live-control.md).

#### Step 4A — Observe real planner inputs and output

**Objectives**
- Assemble the active session, vehicle/site limits, normalized tariff response, and solar forecast for each planner evaluation.
- Calculate a phase-aware, whole-amp target current and planned active duration for each allocated slot while retaining its AC-energy allocation, exact required current, and target power in the envelope.
- Allocate cheaper forecast solar and grid energy first, then spread equally priced energy over available time to reduce the planned charging current.
- Handle partial current intervals using only their available time; for allocations below the EV minimum-current rate, use the minimum settable current for a shorter planned active window.
- Record the current slot's target current in `sensor.easee_smart_charging_plan` history, alongside the planned active window, full energy envelope, planner status, source timestamps, and input metadata.
- Capture the charger session-energy counter when Smart is armed and count only energy delivered after that point; invalid or reset counters must fail closed.
- Keep the observer read-only; the existing live controller remains the sole Easee writer.

**Triggers and output**
- Evaluate at Home Assistant startup, session start/stop, normalized forecast updates, and every 15 minutes.
- The sensor state is the current interval's whole-amp target current in A (0 when the target is met); attributes include required current, target power, allocated AC energy, planned active duration/start/end, and the full plan.
- The target current is the planned base setpoint for an allocated slot; the finer-grained live feedback may raise it when measured surplus is higher than forecast. Step 4A remains observational and does not issue this setpoint to Easee.
- Replan with the latest forecast and measured charger-delivered energy. Actual PV-versus-forecast deviation is not an input to the Step 4A planner; live feedback handling remains a Step 4B responsibility.
- Do not add a dashboard card or connect the observation result to an Easee write.

**Pre-flight validation gate**
- Confirm Step 3 planner tests pass and Home Assistant configuration validation succeeds after deployment.
- Confirm the observer calls only the normalized tariff adapter and energy planner; no planner-to-Easee action is introduced.
- Confirm the baseline live controller remains enabled as the only Easee writer.
- **On failure:** Leave planner output disconnected from live control, record failed checks/evidence, and remediate or mark Step 4A blocked.

**Exit criteria — pending Home Assistant evidence**
- [ ] Home Assistant validates and loads the package; `sensor.easee_smart_charging_plan` exists.
- [ ] Tests and Home Assistant inspection verify the integer target current, estimated power, planned duration, and start/end window for full/partial allocations, partial current intervals, zero allocations, and allocations below the EV minimum-current threshold.
- [ ] Home Assistant inspection confirms departure seconds are `00` and equally priced energy is spread across the available partial and full slots.
- [ ] With an active session, tariff and forecast source metadata and per-slot target schedules reflect actual inputs; unavailable or invalid data produces explicit planner errors.
- [ ] History refreshes at the expected cadence and records several days of results for user review.
- [ ] The user accepts the observed history before Step 4B begins.
- [ ] The observer makes no Easee writes and the baseline controller remains the sole writer.

**Checkpoint — Step 4A to Step 4B:** Save the deployed revision, configuration-check result, sensor history review, source freshness/errors, measured-energy baseline evidence, and explicit acceptance before changing any live-controller path.

#### Step 4B — Connect the accepted planner to the controller

**Prerequisites**
- Step 4A exit criteria pass and the user accepts the multi-day planner history.
- Re-run deployment preflight and confirm exactly one controller can write to Easee.

**Objectives**
- Apply the accepted planner's per-slot target current and active window through the existing live controller. Preserve the plan's whole-amp, vehicle, charger, and site limits.
- Use the charger energy counter to reconcile delivered energy and stop or replan when the allocated AC energy has been reached; do not rely on estimated duration alone when measured power differs.
- Keep P1/home-battery feedback active above the planner target so actual solar surplus may raise charging current; account for the faster energy delivery when current is raised.
- Do not treat forecast PV as measured delivery or count planned energy as delivered.
- Keep P1 and aggregate home-battery balancing, battery-neutral behavior, hysteresis, dead band, and current ramp active.
- Add target-session behavior and explicit handling for missing data, infeasible targets, invalid profiles, and disconnection.

**Exit criteria**
- [ ] Traces verify the controller applies the planned setpoint/window and handles measured energy for full, partial, and zero allocations, including allocations below the EV minimum-current threshold.
- [ ] Real-time surplus can raise current above the planner target within vehicle/site limits, while the measured-energy stop/replan prevents the increased current from exceeding the allocation.
- [ ] Lower-than-forecast solar does not cause planned energy to be counted as delivered.
- [ ] Smart uses grid energy only as needed and feasible; missing tariff/forecast data notifies and returns to schedule.
- [ ] Solar-only never imports from the grid, including when its forecast is missing.
- [ ] Boost remains immediate and independent of planning.
- [ ] No-target weekly schedule enforcement and existing P1/home-battery control remain intact.
- [ ] Actual delivered energy updates remaining target energy and subsequent plans.

**Post-phase validation gate**
- Validate Home Assistant configuration and traces across Smart target/no-target, missing-input fallback, Solar-only with/without forecast, Boost, schedule, and session cleanup.
- Confirm measured energy updates the next plan and there is exactly one active Easee writer.
- **On failure:** Keep the accepted Step 4A observer read-only, record the failing scenario and evidence, and remediate or mark Step 4B blocked.

**Checkpoint — Step 4B to Step 5**
- **Save:** Planner interface/version, integrated controller/session paths, mode/session traces, validation results, sole-writer evidence, decisions/constraints, remaining issues, phase status, and next action.
- **Restore:** Disable planner integration and recover only Step 4B-owned files from the accepted Step 4A checkpoint; preserve unrelated work.
- **Verify:** Validate configuration and confirm a single controller before re-enabling live control; rerun the affected mode/session checks.
- **Rollback:** Disable the integrated controller before any restore; never run two Easee writers concurrently.

**State transfer to Step 5:** Carry the integrated configuration, live behavior evidence, mode/session traces, sole-writer confirmation, and documented stop/rollback procedure. Record any residual operational risks for Step 5 rather than silently treating them as passed.

### Step 5 — Verify operation, portability, documentation, and cleanup review

**Status:** Not started; **Chunk:** C6
**Phase boundary:** Start from the accepted Step 4B integration. End with a validated, documented, portable Home Assistant setup, an explicit retention/removal decision for observation-only assets, and a final resumable checkpoint.
**Requirements:** R2, R7, R8.

**Objectives**
- Observe integrated behavior under real conditions with a documented stop/rollback procedure.
- Re-check restart, unplug, notification, and session cleanup behavior.
- Validate a second-home setup by changing only documented site mappings and semi-static entities.
- Keep setup, troubleshooting, and any optional Python steps documented.
- Review Step 4A observation components and remove only those no longer needed by live operation or deliberately retained monitoring.

**Prerequisites**
- Step 4B live integration passes its acceptance tests.

**Outputs**
- A verified Home Assistant configuration, portability checklist, current setup documentation, and a recorded cleanup/retention decision.

**Pre-flight validation gate — operational acceptance**
- Confirm Step 4B exit criteria pass, the Home Assistant configuration is valid, and the sole-writer/rollback procedure is known.
- Confirm the workspace baseline and Step 5-owned documentation/setup changes are recorded.
- **On failure:** Stop before wider operation, record the missing evidence, and remediate or mark Step 5 blocked.

**Exit criteria**
- [ ] Home Assistant configuration validation passes.
- [ ] Monitoring confirms no duplicate controller and expected behavior across modes and session lifecycle.
- [ ] A second-home configuration can be prepared without editing planner/control logic.
- [ ] Node-RED is not required by the active setup; rollback does not enable it alongside Home Assistant.
- [ ] Completion evidence for every requirement R1–R8 is recorded in the traceability matrix.
- [ ] Step 4A observation components have an explicit retain/remove decision, with required baseline behavior and production tests preserved.

**Post-phase validation gate**
- Re-run Home Assistant validation and review live traces/monitoring, mode/session cleanup, portability instructions, and rollback steps.
- Confirm no vehicle integrations, historical estimates, cost reports, or plan/solar dashboards were added.
- **On failure:** Do not report completion. Record the failed check/evidence, remediate or mark Step 5 blocked, and retain the last accepted controller.

**Final cleanup and retention review**
- `input_text.easee_session_energy_baseline_kwh` is operational session-accounting state, not a test helper. Keep it while the planner depends on the difference between the charger counter and the manually armed session; remove it only after a validated replacement provides the same post-arm energy measurement.
- `script.easee_evaluate_smart_session_plan` assembles real inputs and invokes the planner; it currently serves the history sensor and is not test-only. Retain or refactor it if Step 4B or ongoing monitoring uses it; otherwise remove it together with any now-unneeded observation sensor and update related tests/docs.
- Keep deterministic planner and input-assembly tests for behavior that remains in production. Remove only demonstrably unused test scaffolding, temporary artifacts, or development-only UI.
- Record which observation components are retained or removed and why; confirm no required behavior, documentation, tests, or single-writer guarantee is lost.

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
| Step 3 → Step 4A | Accepted planner interface and implementation, deterministic test cases/results, and known limitations. | This plan's Step 3/Step 4A sections and active session checkpoint; automated test results stay with the test artifacts. | Confirm planner tests pass and prove there is no planner-to-Easee write path. | Carry any deferred behavior decisions into Step 4A validation. |
| Step 4A → Step 4B | Deployed observation path, several days of actual-input history, source/error review, and explicit user acceptance. | This plan's Step 4A/Step 4B sections and active session checkpoint; trace and history evidence stay in Home Assistant. | Validate configuration, measured-energy baseline behavior, and observation history before connecting live control. | Do not start Step 4B until the user accepts the evidence. |
| Step 4B → Step 5 | Integrated controller, mode/session traces, single-writer evidence, and stop/rollback procedure. | This plan's Step 4B/Step 5 sections and active session checkpoint; trace IDs/results stay in Home Assistant. | Validate current configuration and rollback steps before wider operation. | Carry unresolved operational risks as open, not as passed criteria. |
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
| Step 4A — planner observation | Step 1 baseline, deployment preflight, and Step 3 | Connects real inputs to planner history while leaving the accepted controller as the sole Easee writer. |
| Step 4B — live integration | Accepted Step 4A history plus Step 1 baseline and deployment preflight | Adds planner-driven behavior after observation review while retaining the safe single-writer condition. |
| Step 5 — operational verification | Step 4B | Verifies the integrated behavior, portability, and handoff. |

The requirement-to-phase mapping is in [Requirements traceability](#requirements-traceability). Step 2 additionally depends on the confirmed vehicle capacities and AC limits, ENGIE rate boundaries, installed PV capacity, and the best-effort Open-Meteo contract listed in [Inputs and decisions to close](#inputs-and-decisions-to-close).

### Rollback strategy

- **Single-writer invariant:** At most one active automation/controller may write the Easee limit.
- **Before any restore:** Inspect the current worktree and compare it with the checkpoint; restore only phase-owned paths and preserve unrelated/pre-existing changes.
- **Configuration failure:** Stop before the next phase, record the failed check and evidence, then correct or restore the last validated Home Assistant configuration.
- **Step 4A observation failure:** Leave the observer disconnected from live control and keep the accepted Step 1 schedule/mode controller.
- **Step 4B planner failure:** Disable planner-driven control and keep only the accepted controller; do not add a fallback writer.
- **Live-controller failure:** Disable Home Assistant writes before restoring another controller from the user's backup branch; never run both writers.
- **Missing input:** Mark the dependent Smart input unavailable, notify as required, and use only the mode-specific safe fallback.
- **Unrecoverable gate failure:** Mark the phase blocked, preserve the last known-good checkpoint, and report the evidence and required remediation instead of advancing.

## Validation plan

### Current-behavior parity

- Schedule on/off and unavailable schedule state.
- P1 import/export signs; aggregate home-battery charging/discharging signs; battery enabled/disabled.
- EV minimum current start/stop thresholds and behavior around the dead band.
- Current floor/ceiling and per-cycle ramp limits.
- Default, Boost, and Solar-only transitions.
- First-run helper initialization versus restored user settings.
- Connected/disconnected state, reset of mode/setpoint/Easee limit, and startup behavior.
- Shelly button events, LED synchronization, mobile mode choices, test notification, timeout, and first-response behavior.

### Planner and integration behavior

- Step 4A history captures real session, tariff, and forecast inputs; energy accounting subtracts the counter baseline; invalid or reset counters fail closed; no Easee write is introduced.
- Target already met, target feasible, target infeasible, and departure across local-time/DST boundaries.
- Cheaper forecast solar and grid portions are prioritized, and equally priced energy is spread across available time.
- Smart uses grid fallback when needed; Solar-only does not.
- Battery-neutral P1/home-battery control remains intact.
- ENGIE time bands map correctly; missing/stale provider data triggers notification and scheduled fallback in Smart mode.
- Use valid best-effort Open-Meteo irradiance intervals for planning; missing, stale, malformed, or non-15-minute data trigger the defined unavailable-data fallback. Do not require manual proof of native source resolution.
- Solar-only remains no-grid if forecast data is unavailable; notify and retain the live no-grid controller.
- Vehicle, charger, site, EV-minimum, and safety-reserve limits are enforced.
- Notification links open the session form and invalid inputs cannot start a plan.

Use Home Assistant configuration validation and inspect fresh traces before and after deployment changes. The repository's focused Python tests cover the planner and Step 4A input assembly; keep those tests passing, and use Home Assistant history/traces for the server-only integration evidence.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Two controllers write to Easee at the same time | Enforce the single-writer invariant; disable the active writer before any rollback or controller replacement. |
| The server loads stale or duplicate configuration | Require the deployment preflight and a fresh trace using current helper names before Step 2. |
| PV forecast is approximate or unavailable | Verify resolution, require installed DC capacity, use live P1/home-battery correction, and apply the documented mode-specific fallback. |
| Tariff data is provider-specific or incomplete | Normalize through adapters; validate time-band constants and reject missing/stale intervals explicitly. |
| YAML/Jinja optimizer becomes too complex | Keep its interface stable and isolated; use a small tested local Python planner only if YAML is not maintainable/testable. |
| Home-specific IDs leak into control logic | Centralize mappings and validate the second-home setup using only documented site settings. |
| Target SoC estimate is inaccurate | Confirm usable capacity and limits, apply a configurable reserve/efficiency margin, and re-plan from measured delivered energy. |
