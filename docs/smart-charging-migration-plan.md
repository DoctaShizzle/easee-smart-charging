# Easee Smart-Charging Design and Migration Plan

- **Status:** Steps 1–4A were accepted or completed; Steps 4B and 5 were closed for the single-charger installation. Stages 6A and 6B were implemented together in the repository. Live two-charger commissioning and acceptance remain open.
- **Version:** 2.0
- **Last updated:** 2026-11-27
- **Author:** Repository maintainers
- **Scope:** Maintain the accepted Home Assistant controller, verify its server deployment, add provider-independent smart charging in gated phases, then extend control to multiple Easee chargers on one circuit with an optional persistent charger priority.

This plan preserves phase history, including package names and handoffs as they stood at the time. For the deployed file layout and commissioning procedure, use the [installation guide](installation.md). Record live results against the Step 6 checklists below; local tests alone do not close them.

## Migration history

The migration has two goals: preserve the existing charging behavior in Home Assistant, then add tariff- and forecast-aware scheduling without weakening the P1 and aggregate home-battery live-control loop. The Home Assistant implementation of Step 1 was accepted, and the repository is organized into feature-specific packages. The user confirmed that deployment preflight passed and authorized Step 2 on 2026-11-15; the Home Assistant trace and configuration-check evidence remain on the server.

Step 2's repository implementation follows the user-approved structure: static installation mappings/defaults, site and vehicle selectors, amperage helpers, and YAML-only PV values are centralized; per-session SoC helpers and other runtime entities live with the charging entities; vehicle profiles store explicit AC ceilings by site supply and Easee charger mode; and the tariff adapter owns its direct source IDs, schedules, and response script. Unsupported or unmeasured vehicle/supply/mode combinations are unavailable rather than inferred from phase counts. Home Assistant requires fixed numeric helper bounds and initial values, so amperage helper definitions are co-located with installation current limits. PV values have one YAML source and are exposed as read-only sensors. The planner-facing tariff contract hides provider details. The user accepted a best-effort forecast approach; the adapter requests instantaneous GTI and labels unverified model resolution instead of claiming native 15-minute data. The user also approved a 48-hour tariff source-age limit; the actual source cadence is not assumed and older values fail closed. User-provided Home Assistant results confirm the 288-sample raw forecast and 72-hour normalized horizon using `zone.home`, a successful tariff boundary response, and the complete session reset/edit-disarm behavior. Step 2 is complete; the separate phone-notification flow remains for operational validation in Step 5.

The Open-Meteo instantaneous-GTI request was checked against a public API sample; user-provided Home Assistant output records 288 returned samples and a 72-hour horizon at `zone.home`. Use the returned series as best effort and do not require proof of native model resolution. Step 2 validation is complete. Step 3 provides a tested YAML/Jinja energy planner. Step 4A assembles real inputs into a read-only planner-history sensor, and the user considers estimates from several sessions realistic. The requested cost estimates, notifications, combined plan adjustment, and reactive dashboard were implemented and retested, and the user accepted Step 4A on 2026-11-19. Step 4B connects the armed session's plan to the live controller in Default mode. After the power-calculation corrections, the user reported reaching the requested SoC exactly and closed this phase for now.

The user reports that the single-charger setup works and accepts it as the Step 5 baseline. Once a second charger is commissioned on the same circuit, Stage 6A must prove that either point can be held independently before enabling mixed modes. One controller will own the shared circuit budget and enforce each point's cap; Easee will balance within those limits. Stage 6B adds persistent priority only between cars that are eligible to use the same capacity.

## Single-charger repository and deployment baseline

- [configuration.yaml](../configuration.yaml) is a paste-in package-loader reference, not a replacement for the server's full configuration.
- [packages/easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml) centralizes static site mappings/current limits, site-supply, charger-mode, and vehicle selectors, amperage helpers, YAML-only PV values, defaults, and vehicle profile ceilings.
- [packages/easee_charging_entities.yaml](../packages/easee_charging_entities.yaml) defines the per-session SoC helpers, other runtime helpers, and stable source wrappers.
- [packages/easee_mode_scripts.yaml](../packages/easee_mode_scripts.yaml) defines the charging-mode scripts.
- [packages/easee_charging_controller_automations.yaml](../packages/easee_charging_controller_automations.yaml) contains the live controller and disconnect reset automation.
- [packages/easee_mode_controls_automations.yaml](../packages/easee_mode_controls_automations.yaml) contains Shelly and mobile-notification automations.
- [ENGIE Flex Time adapter](../packages/easee_tariff_adapter_engie_flex_time/easee_tariff_adapter.yaml) owns the three-band schedules and provider-neutral response script; [ENGIE day/night adapter](../packages/easee_tariff_adapter_engie_day_night/easee_tariff_adapter.yaml) is the alternative two-band variant.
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
- Present a concise session-plan and cost preview, accumulated EV-cost estimate, and state-aware session controls.
- Keep the approximately 10-second live controller authoritative for immediate current changes.
- Keep all configuration and non-UI setup portable and documented.

### Out of scope

- Vehicle integrations or automatic SoC retrieval.
- Historical household-load or PV-production modeling.
- A detailed tariff/forecast diagnostic dashboard or solar-use report.
- An all-in energy-bill calculation.
- Node-RED as an active runtime dependency.
- A second live controller or shadow-current path.
- Chargers on more than one Easee circuit or site, and a Home Assistant per-charger current allocator replacing Easee's circuit balancing.

Step 3 evaluated the planner offline. Step 4A observed real data without writing to Easee; Step 4B integrated the accepted plan into the live controller.

## Requirements traceability

| ID | Requirement | Chunk(s) | Implementation / validation phase(s) | Completion evidence |
|---|---|---|---|---|
| R1 | Preserve current charging, P1 and aggregate home-battery balancing, modes, schedule behavior, and cleanup. | C1, C5 | Step 1 baseline; Step 4B regression validation | Accepted HA baseline plus passing mode/schedule/P1/home-battery/disconnect checks after integration. |
| R2 | Centralize site mappings and keep the setup portable and clearly documented. | C1, C6 | Step 1; Step 5 portability validation | Stable mapping wrappers, setup documentation, and second-home setup requiring no planner/control edits. |
| R3 | Support manual car selection, start/target SoC, departure time, and explicit session start. | C3, C5 | Step 2 implementation; Step 4B session validation | Helper/dashboard checks and traces showing only a valid explicit Start arms Smart mode. |
| R4 | Normalize tariff and solar-forecast data into timestamped planning inputs. | C3 | Step 2 | Adapter checks confirm units, local-time intervals, source, freshness, and explicit unavailable states. |
| R5 | Plan 15-minute charging opportunities against price, solar, vehicle limits, and deadline. | C4 | Step 3 | Offline tests cover target feasibility, price ranking, solar preference, limits, and deadline behavior. |
| R6 | Preserve Smart, Solar-only, Boost, schedule, and missing-data guarantees. | C1, C5 | Step 1 baseline; Step 4B integration validation | Mode tests confirm scheduled fallback for Smart, no-grid Solar-only, and immediate Boost. |
| R7 | Avoid vehicle integrations, historical household-load/PV modeling, and all-in bill calculations; use YAML where maintainable. | C3, C4, C6 | Steps 2, 3, and 5 | Changed-file review confirms excluded features; implementation-language rationale and setup remain documented. |
| R8 | Reject invalid inputs explicitly, validate each phase, and allow only one active Easee writer. | C1–C8 | Preflight and every phase | Gate evidence, invalid-input checks, and single-writer confirmation are recorded at each handoff. |
| R9 | Estimate planned and accumulated EV-session cost using the available tariff, forecast, charger, and P1 data, clearly identifying uncertainty. | C7, C8 | Step 4A | Tests and HA sessions verify cost components, metering gaps, reset handling, and accurate labels. |
| R10 | Let users jointly adjust planned SoC and departure, preview feasible outcomes and costs, and resolve unreachable requests explicitly. | C7, C8 | Step 4A | Tests and HA checks verify both sliders, feasible/partial/later options, user confirmation, and limits. |
| R11 | Notify phones at home on arming/stopping and show only session controls relevant to the charger and session state. | C8 | Step 4A | HA checks verify recipients, notification content, response handling, and state-dependent dashboard visibility. |
| R12 | Support independent modes, caps, sessions, notifications and costs on one circuit; Easee balances within the limits set by one writer. | C9 | Stage 6A | Mixed-mode HA traces prove point isolation, safe write ordering and recovery; plans and costs do not double-count shared capacity, solar or import. |
| R13 | Persist the selected priority and rank only eligible requests; never override a point's mode. | C10 | Stage 6B | A priority Solar-only car at night reserves nothing; competing plans respect the residual budget, and Balanced and restart behavior are verified. |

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
| Session helpers and dashboard | Store the selected car, start/desired SoC, departure, and session state; preview a jointly adjusted SoC/time plan and expose relevant validated controls. |
| Tariff adapter | Read the six direct ENGIE import/injection entities and YAML time bands behind one provider-neutral interval response script. |
| Solar adapter | Fetch and validate Open-Meteo forecast data, then estimate aggregate PV output using configured system properties. |
| 15-minute planner | Allocate energy or a charging envelope to intervals based on price, solar opportunity, deadline, and limits. |
| Live controller | Continue P1 and aggregate home-battery feedback at the existing cadence and apply the planner's active-slot limit without surrendering immediate control. |
| Notifications | Prompt home users for session setup, report arm/stop details, and surface missing, invalid, or infeasible inputs and available alternatives. |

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
| VW ID.3 | 58 kWh | 7.4 kW | 7.9 kW | Not configured | 7.4 kW | 11 kW | 11 kW |
| Peugeot e-Expert | 68 kWh | 7.0 kW | Not applicable | Not configured | 7.4 kW | 11 kW | 11 kW |

Vehicle AC ceilings are explicit profile values selected by the installed supply and the Easee mode (`1-phase`, `Automatic`, or `3-phase`). They are not derived from phase counts. On 3x400 V + N, both vehicles are configured for 7.4 kW in 1-phase and 11 kW in Automatic or 3-phase. On the current 3x220 V supply, Automatic is supported for the ID.3 and not applicable to the e-Expert; 3-phase ceilings remain unavailable until confirmed. Enter session values manually; do not add vehicle integrations.

### Mode and missing-data behavior

- **Default / Smart:** With no active target, the weekly schedule selects the inside or outside current minimum; live surplus can charge the car in either period. With an active target, the plan replaces that minimum and may schedule grid energy outside the weekly window to reach the requested SoC by departure.
- **Smart input loss:** If required tariff or forecast data is missing or stale, notify and return to existing scheduled behavior. The target is not guaranteed during fallback.
- **Solar-only:** Best-effort progress without grid import; preserve the existing P1 and aggregate home-battery balancing behavior. If forecast data is missing, notify and retain the live no-grid control. Never fall back to a schedule that could import grid energy.
- **Boost:** Charge immediately at the configured maximum, without tariff or forecast scheduling.
- **Session setup:** On plug-in, continue scheduled behavior and notify the user. The notification links to a dashboard form for car, SoC, and departure inputs. Only Start arms the session and switches it to Smart.
- Invalid or infeasible session inputs must not silently start a plan. The fixed-departure adjustment lowers only the affected point's target after a fresh joint feasibility check; an unarmed proposal still requires Arm. An already armed session continues and notifies the user of each applied reduction. See [supported behavior](supported-behavior.md). The mobile notification is a prompt/link, not a general dropdown-and-slider form.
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
| [ADR-020](./adr/ADR-020-combined-plan-adjustment.md) | Combine plan adjustment with a state-aware UI |

## Inputs and decisions to close

| Input or decision | Supplied/known | Required before |
|---|---|---|
| Home electrical service | 3x220 V | Supplied; select ceilings from the explicit vehicle/supply/charger-mode profile. |
| Easee charger mode | 1-phase, Automatic, or 3-phase | Select in Home Assistant to match the mode currently configured on the charger; this selector does not change the charger itself. |
| VW ID.3 | 58 kWh usable | Configured ceilings: 7.4 kW on 3x220 V 1-phase, 7.9 kW on 3x220 V Automatic, 7.4 kW on 3x400 V + N 1-phase, and 11 kW on 3x400 V + N Automatic/3-phase. 3x220 V 3-phase remains unconfigured. |
| Peugeot e-Expert | 68 kWh usable; 11 kW maximum | Configured ceilings: 7.0 kW on 3x220 V 1-phase; Automatic is not applicable and 3-phase remains unconfigured on 3x220 V. On 3x400 V + N, ceilings are 7.4 kW in 1-phase and 11 kW in Automatic/3-phase. |
| ENGIE tariff periods | Existing import/injection price sources and supplied weekday/weekend boundaries | Encoded as three YAML Schedule entities; verify the mapped sensor units and update cadence. |
| PV system | 9 kWp DC; 8 kW AC inverter; aggregate southwest/20-degree model; no historical data | Supplied and stored as Home Assistant profile helpers. |
| Open-Meteo | Direct API; instantaneous GTI; 288 15-minute samples requested | Use returned samples as best effort; after loading in Home Assistant, record the actual horizon for `zone.home`. No native-resolution verification flag or status is required. |
| ENGIE source freshness | Adapter rejects prices older than 48 hours | The user approved this as the maximum source age; the integration's actual reporting cadence is not assumed. |
| P1 cumulative import/export | `sensor.p1_meter_power_import_energy_import` and `sensor.p1_meter_power_import_energy_export` supplied by the user | Implementation accepts Wh/kWh, samples every 15 minutes, checks reported freshness and monotonic counters, and invalidates gaps over 30 minutes. Confirm deployed units, update behavior, and entity IDs in Home Assistant. These are whole-home meters, not EV-specific meters. |
| Accumulated EV cost | Estimate so far from P1 and charger readings, plus a remaining-plan estimate. | Implemented as a clearly approximate net-home-flow attribution and tariff-weighted estimate; counter resets, gaps, stale prices, and missing data invalidate the total. Home Assistant testing must confirm meter behavior; never present it as an exact EV bill. |
| Combined plan controls | Adjust SoC and departure together, with forecast solar at the economy end; use sliders instead of Eco/Balance/Max choices. | Implemented: target SoC 0–100% by 1%; departure delay in whole hours, later only, bounded by the solar forecast (at most 24 hours); the target slider starts above start SoC. The planner rejects proposals outside validated tariff/solar coverage; default target mirrors the entered target and delay defaults to zero. |
| Mode selector label | Existing internal `Default` mode | Decide before Step 4B whether the UI label becomes “Smart” while retaining the internal value, or the internal option is renamed. |
| Solar-only forecast loss | Solar-only must never import grid energy | No open behavior decision: notify and retain no-grid control; never use a potentially grid-importing schedule fallback. |
| Planner runtime | Home Assistant YAML preferred | Consider local Python only if YAML/Jinja cannot express and test the optimizer reliably; document any added setup. |
| Charging-mode scope with several chargers | One circuit limit, one mode and dynamic cap per point | **Revised 2026-11-27:** the ID.3 may remain plugged in on Solar only while the Peugeot uses overnight Default or an armed Smart schedule. Priority changes neither mode. |
| Dynamic circuit current on all phases | The Easee setting text states that phase 2 uses the phase 1 value when not set separately | Accepted: `current_p1` limits every phase. Confirm once the second charger is installed; otherwise send `current_p2`/`current_p3` too. |
| Easee balancing below the combined minimum | Easee documents native circuit balancing | Check once the second charger is installed: how Easee shares a circuit limit below twice the EV minimum current (one charger waits, or both stall). |
| Priority options | Balanced or one named charger | Stage 6B: one site-level selector; the choice is restored after restart and kept until someone changes it. |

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
| C7 | Define and implement session cost estimates and combined feasible/partial/later plan previews. | R3, R5, R8, R9, R10 | C4; cost and slider contracts | Step 4A |
| C8 | Add home-phone session notifications and state-aware dashboard interactions. | R3, R8, R9, R10, R11 | C7 | Step 4A |
| C9 | Prove point isolation; add independent modes, caps and sessions, shared-resource planning and metering, and serialized limit writes. | R8, R12 | C6 | Stage 6A |
| C10 | Apply persistent priority to competing eligible demand using the existing Stage 6A caps. | R8, R13 | C9 | Stage 6B |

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

**Status:** Step 4A accepted by the user on 2026-11-19. Step 4B implemented and closed for now on 2026-11-27; see the session evidence and regression checklist below. **Chunks:** C5, C7, C8.
**Phase boundary:** Step 4A starts from the accepted planner and records its results with real session, tariff, and forecast data while making no Easee writes. It ends only after Home Assistant validation and user acceptance of several days of history. Step 4B then connects the accepted plan to the existing controller and ends with live mode/session checks.
**Requirements:** R1, R3, R6, R8, R9, R10, R11.
**Decision records:** [ADR-016 — Observe real planner output before live control](./adr/ADR-016-observe-planner-before-live-control.md); [ADR-020 — Combined plan adjustment and state-aware UI](./adr/ADR-020-combined-plan-adjustment.md).

#### Step 4A — Observe real planner inputs and output

**Objectives**
- Assemble the active session, vehicle/site limits, normalized tariff response, and solar forecast for each planner evaluation.
- Calculate a phase-aware, whole-amp target current and planned active duration for each allocated slot while retaining its AC-energy allocation, exact required current, and target power in the envelope.
- Allocate cheaper forecast solar and grid energy first, then spread equally priced energy over available time to reduce the planned charging current.
- Handle partial current intervals using only their available time; for allocations below the EV minimum-current rate, use the minimum settable current for a shorter planned active window.
- Record the current slot's target current in `sensor.easee_smart_charging_plan` history, alongside the planned active window, full energy envelope, planner status, source timestamps, and input metadata.
- Capture the charger session-energy counter when Smart is armed and count only energy delivered after that point; invalid or reset counters must fail closed.
- Estimate a session's planned cost, estimated EV cost accumulated so far, and remaining cost, with transparent tariff, solar, and metering assumptions.
- Send arm and Stop notifications to the same eligible phones at home as the existing mode prompt, including the relevant target and cost information.
- For an unreachable request, offer explicit feasible alternatives and a dashboard preview where SoC and departure can be adjusted together before accepting a plan.
- Make the session UI responsive to charger and session state rather than showing all controls and options at all times.
- Keep the observer read-only; the existing live controller remains the sole Easee writer.

**Requested Step 4A extension**

- **Joint plan preview:** Keep the entered starting SoC, desired SoC, and original departure distinct from the proposed plan. Provide two jointly adjustable controls for planned SoC and departure; show the proposed SoC, date/time, feasibility, and estimated cost as either changes. The economy end uses forecast solar as the baseline, not a guarantee of grid-free charging. The user must explicitly accept a changed target or later departure; an impossible target is never presented as achievable.
- **Choices:** Use the combined sliders instead of separate `Eco`, `Balance`, and `Max` notification actions. When a request is unreachable, notify the user and link to the dashboard, where changing either slider updates the proposed SoC, departure, feasibility, and cost before acceptance. A later full-charge proposal may use only the time the user permits and the available forecast.
- **Reactive presentation:** When the charger is definitively disconnected, show neither Arm nor Stop. When connected, show Arm for an inactive session and Stop for an active session; show adjustment controls and alternatives only when relevant. An unavailable charger state must be explained and must not enable an unsafe Arm. Preserve a recovery path if an active session's charger state becomes unavailable.
- **Costs:** Calculate the forward estimate from the proposed plan and maintain an estimated EV cost so far using the charger and supplied P1 cumulative import/export sensors. P1 measures the entire home, including household loads and the battery, so attribution to the EV is approximate. Distinguish forecast from accumulated estimates and grid expenditure from any forgone export income; do not claim an exact EV bill or include the Belgian capacity tariff without the necessary data.
- **Unavailable and infeasible inputs:** Validate the plan before accepting an alternative; surface stale/missing tariff, forecast, meter, and counter data explicitly. Show unavailable options rather than inventing a price, assuming a missed meter interval was free, or promising that a more expensive plan can exceed vehicle/site limits. Recheck a chosen proposal before arming.
- **Notifications:** Include vehicle, starting and proposed target SoC, departure, and available cost estimates in the arm notification; include session outcome and the available accumulated estimate on Stop. Link infeasibility notifications to the dashboard for the sliders, clear obsolete prompts as appropriate, and revalidate a proposal after inputs change.

**Extension implementation and handoff**

1. **C7 — Cost and preview contract (repository implementation complete).** The proposal uses a 0–100% target slider and a later-only departure delay in whole hours, bounded by the solar forecast (at most 24 hours). The planner validates the selected departure against current tariff and solar coverage. Forward cost splits estimated PV-surplus energy (gross PV minus the static household base load) at export price from the remainder at import price. Accumulated cost uses charger-delivered deltas and clamps net whole-home P1 import-minus-export, less the base load for the sample interval, to the EV energy delta; the remaining EV energy is assigned the export opportunity value. P1 sources must report Wh or kWh; samples are taken every 15 minutes, and missing/stale readings, counter decreases, unavailable tariff data, or sample gaps over 30 minutes invalidate the total. This attribution is approximate and excludes the Belgian capacity tariff. **Exit:** focused tests pass and code surfaces infeasibility and invalid meter history without fabricating a total.
2. **C8 — Interaction and notifications (repository implementation complete).** Both proposal sliders write into the displayed session inputs immediately. The departure delay uses a stored zero-delay reference; manual departure edits reset that reference and the delay, and moving the slider back reverses its offset. Arm re-runs the planner using the displayed departure without adding the delay again and only proceeds on `ready`/`target_met`. The UI conditionally shows Arm/Stop, preserves Stop when charger state is unavailable during an active session, and sends arm/infeasibility/Stop notifications to home phones. **Exit:** local tests and YAML parsing pass; deployed state/notification behavior still requires Home Assistant inspection.
3. **Home Assistant retest (complete; accepted 2026-11-19).** Validate configuration, confirm exact P1 entities/units/update cadence, recipients, both controls, forecast/cost outputs, disconnected/unavailable recovery, and several realistic sessions. Record and fix any failures before requesting user acceptance; Step 4B remains blocked until accepted.

**Extension checkpoints:** After C7, save the cost/preview contract, source assumptions, changed paths, tests, and remaining C8 work; after C8, save those outputs plus dashboard/notification changes and local validation. At each boundary inspect the worktree before restoring only phase-owned paths, rerun the relevant tests/configuration check, and roll back only the failed extension while preserving unrelated changes and the existing single-writer controller. Carry the saved contracts and evidence into Home Assistant retesting.

**Triggers and output**
- Evaluate at Home Assistant startup, session start/stop, normalized forecast updates, and every 15 minutes.
- The sensor state is the current interval's whole-amp target current in A (0 when the target is met); attributes include required current, target power, allocated AC energy, planned active duration/start/end, and the full plan.
- The target current is the planned base setpoint for an allocated slot; the finer-grained live feedback may raise it when measured surplus is higher than forecast. Step 4A remains observational and does not issue this setpoint to Easee.
- Replan with the latest forecast and measured charger-delivered energy. Actual PV-versus-forecast deviation is not an input to the Step 4A planner; live feedback handling remains a Step 4B responsibility.
- Show the requested end-user preview and cost without adding tariff/forecast diagnostic controls or connecting the observation result to an Easee write.

**Pre-flight validation gate**
- Confirm Step 3 planner tests pass and Home Assistant configuration validation succeeds after deployment.
- Confirm the observer calls only the normalized tariff adapter and energy planner; no planner-to-Easee action is introduced.
- Confirm the baseline live controller remains enabled as the only Easee writer.
- The cost-attribution and slider contracts are implemented as recorded above; during deployment, verify the actual P1 source entities, units, report cadence, and availability. Do not treat whole-home energy as exact EV energy.
- **On failure:** Leave planner output disconnected from live control, record failed checks/evidence, and remediate or mark Step 4A blocked.

**Exit criteria — accepted by the user on 2026-11-19**
- [x] Home Assistant validates and loads the package; `sensor.easee_smart_charging_plan` exists.
- [x] Tests and Home Assistant inspection verify the integer target current, estimated power, planned duration, and start/end window for full/partial allocations, partial current intervals, zero allocations, and allocations below the EV minimum-current threshold.
- [x] Home Assistant inspection confirms departure seconds are `00` and equally priced energy is spread across the available partial and full slots.
- [x] With an active session, tariff and forecast source metadata and per-slot target schedules reflect actual inputs; unavailable or invalid data produces explicit planner errors.
- [x] Combined SoC/time adjustment previews feasible alternatives and costs; changed goals require explicit user selection and obey the forecast and physical limits.
- [x] Accumulated EV cost is clearly estimated from available meter data, and resets, gaps, stale prices, and missing inputs do not produce a misleading total.
- [x] Home phones receive the requested arm/Stop notifications; session controls and alternatives are displayed only for relevant charger/session states.
- [x] Several additional Home Assistant sessions validate the combined preview, cost estimates, notifications, and reactive UI.
- [x] History refreshes at the expected cadence and records several days of results for user review.
- [x] The user accepts the observed history before Step 4B begins.
- [x] The observer makes no Easee writes and the baseline controller remains the sole writer.

**Checkpoint — Step 4A to Step 4B:** Save the deployed revision, configuration-check result, sensor history review, source freshness/errors, measured-energy baseline evidence, and explicit acceptance before changing any live-controller path.

#### Step 4B — Connect the accepted planner to the controller

**Prerequisites**
- Step 4A exit criteria pass and the user accepts the multi-day planner history.
- Re-run deployment preflight and confirm exactly one controller can write to Easee.

**Objectives**
- Apply the accepted planner's per-slot target current and active window through the existing live controller. Preserve the plan's whole-amp, vehicle, charger, and site limits.
- Use integrated charger power to reconcile delivered energy and stop or replan when the allocated AC energy has been reached; do not rely on estimated duration alone when measured power differs.
- Keep P1/home-battery feedback active above the planner target so actual solar surplus may raise charging current; account for the faster energy delivery when current is raised.
- Do not treat forecast PV as measured delivery or count planned energy as delivered.
- Keep P1 and aggregate home-battery balancing, battery-neutral behavior, hysteresis, dead band, and current ramp active.
- Add target-session behavior and explicit handling for missing data, infeasible targets, invalid profiles, and disconnection.

**Implementation (single-charger baseline)**
- `sensor.easee_smart_charging_control` turns the armed session's plan into one decision: `planned` (slot floor), `target_reached`, `infeasible`, `fallback`, or `inactive`. It reads only plans evaluated after the session started and within the last 20 minutes.
- A `planned` slot floor applies until the slot's allocated AC energy has been estimated from integrated charger power since evaluation, then drops to 0 A. The controller's P1/home-battery feedback may still raise the current up to the solar cap. A reset of the energy integral invalidates session tracking; a reset of the delayed charger counter alone does not.
- The controller remains the only Easee writer. In Default mode it uses the Smart floor instead of the schedule floor, and holds 0 A once the target is reached. Boost and Solar only ignore the plan.
- User decisions:
  - **Target reached:** a latch holds all Default charging, including solar surplus, at 0 A until the car is unplugged or Stop is pressed.
  - **Infeasible:** notify, then charge at the vehicle/site maximum until departure.
  - **Departure passes:** an unreached session stops automatically, using the Stop notification and cost summary.
- Phones at home are notified when the target is reached, becomes unreachable, or falls back to the schedule for 2 minutes. A fallback also raises a persistent notification, which clears once the plan is followed again.
- The dashboard explains the control decision while a session is active.

**Power-accounting follow-up:** The mapped charger counter was observed updating only every 15–30 minutes. Planning, slot control and cost sampling use integrated charger power with a session-start baseline rather than assuming planned energy was delivered. See [Supported behavior](./supported-behavior.md) for current reset and gap handling.

The 2026-11-23 follow-up also retained a maximum-delivery envelope and cost estimate for infeasible plans, with the same rounded-up, site-bounded current as a full slot. Equal-price whole-amp ties favor later equal-surplus slots without guaranteeing reduced ramping. Session arm time is recorded separately from evaluation time.

**Closure evidence, 2026-11-27:** The user reported that the corrected power calculations held in the latest session and the car reached the requested SoC exactly. This is a user-observed outcome, not automatic SoC measurement or verification of every mode or failure path. The user closed 4B for now. If a later session misses its target or exposes a control regression, reopen this section with the expected and observed behavior, plan, measured delivery and relevant HA trace.

**Regression checklist for Step 5 or reopening 4B** (unchecked means no corresponding live evidence recorded here; these are not pending closure gates):
- [ ] Traces verify the controller applies the planned setpoint/window and handles measured energy for full, partial, and zero allocations, including allocations below the EV minimum-current threshold.
- [ ] Real-time surplus can raise current above the planner target within vehicle/site limits, while the measured-energy stop/replan prevents the increased current from exceeding the allocation.
- [ ] Lower-than-forecast solar does not cause planned energy to be counted as delivered.
- [ ] Smart uses grid energy only as needed and feasible; missing tariff/forecast data notifies and returns to schedule.
- [ ] Solar-only never imports from the grid, including when its forecast is missing.
- [ ] Boost remains immediate and independent of planning.
- [ ] With no target, the schedule selects the correct minimum and existing P1/home-battery control can use surplus outside the window.
- [ ] Actual delivered energy updates remaining target energy and subsequent plans.

**Operational checks carried into Step 5**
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

**Status:** Closed for now on 2026-11-27; **Chunk:** C6.
**Closure evidence and scope:** The user confirmed that the current installation works with one charger. This accepts the operational baseline for Stage 6A, not portability to another home or completion of every trace and cleanup check below. Reopen Step 5 if single-charger behavior regresses or before claiming portability.
**Requirements:** R2, R7, R8.

**Objectives**
- Observe integrated behavior under real conditions with a documented stop/rollback procedure.
- Re-check restart, unplug, notification, and session cleanup behavior.
- Validate a second-home setup by changing only documented site mappings and semi-static entities.
- Keep setup, troubleshooting, and any optional Python steps documented.
- Review Step 4A observation components and remove only those no longer needed by live operation or deliberately retained monitoring.

**Prerequisites**
- Step 4B is closed by user acceptance; carry its unchecked live scenarios into Step 5.

**Outputs**
- A verified Home Assistant configuration, portability checklist, current setup documentation, and a recorded cleanup/retention decision.

**Pre-flight validation gate — operational acceptance**
- Confirm the accepted Step 4B baseline, identify outstanding live regression checks, validate the Home Assistant configuration, and verify the sole-writer/rollback procedure before wider operation.
- Confirm the workspace baseline and Step 5-owned documentation/setup changes are recorded.
- **On failure:** Stop before wider operation, record the missing evidence, and remediate or mark Step 5 blocked.

**Retained verification checklist** (unchecked items are not claimed as passed by this closure):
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
- `input_text.easee_session_energy_baseline_kwh` is operational session-accounting state, not a test helper. Keep it while the planner depends on the difference between integrated charger energy and its manually armed baseline; remove it only after a validated replacement provides the same post-arm energy measurement.
- `script.easee_evaluate_smart_session_plan` assembles real inputs and invokes the planner; it currently serves the history sensor and is not test-only. Retain or refactor it if Step 4B or ongoing monitoring uses it; otherwise remove it together with any now-unneeded observation sensor and update related tests/docs.
- Keep deterministic planner and input-assembly tests for behavior that remains in production. Remove only demonstrably unused test scaffolding, temporary artifacts, or development-only UI.
- Record which observation components are retained or removed and why; confirm no required behavior, documentation, tests, or single-writer guarantee is lost.

**Checkpoint — final handoff**
- **Save:** Validated configuration revision and paths, acceptance evidence, second-home setup result, rollback sequence, decisions/constraints, remaining open questions, final phase status, and recommended next action.
- **Restore:** Recover only the recorded Step 5-owned changes from the last accepted configuration; preserve unrelated work.
- **Verify:** Re-run configuration checks and relevant controller acceptance tests, then confirm saved evidence matches the restored artifacts.
- **Rollback:** Disable Home Assistant writes before restoring any prior controller from the user's backup branch.

**Handoff to Stage 6A:** Use the working one-charger configuration as the regression and rollback baseline. Carry the unchecked items above as follow-ups; the separate two-charger commissioning and isolation gates still apply.

### Step 6 — Multiple chargers on one circuit

**Status:** Implemented together; not yet accepted on hardware. **Chunks:** C9, C10.
**Acceptance boundary:** Commission both capabilities on the same build. First verify independent point holds and recovery, then exercise Balanced and named-point priority. Leave each live check open until its result is observed.
**Requirements:** R8, R12, R13.

**Shared constraints**
- All chargers are on the same Easee circuit, so one controller serves one site. Other circuits and sites are out of scope.
- The circuit limit protects shared capacity; a dynamic cap on **each** charger enforces what its mode and session permit. Easee balances actual draw within both limits. A cap is permission, not a promise of delivered current.
- One serialized writer owns all circuit and point limit commands. Mode, session and disconnect automations change point state and request recalculation; they do not write limits or reset the shared ramp setpoint independently.
- Each point has its own Default, Boost or Solar-only mode. Smart steers only an armed point in Default. Only the optional Stage 6B priority selector is shared between points.

#### Stage 6A — Several chargers with Easee balancing

**Objectives**
- **Installation inputs:** Split `packages/easee_installation_inputs.yaml` into site, circuit, and charger scopes:
  - Site: P1/home-battery mappings, supply, PV, household base load, vehicle profiles.
  - Circuit: the device used for circuit writes (the circuit's primary charger) and its limits.
  - Charger: a stable location-based key and display name, plus the device ID and the status, power, and session-energy entities.

  Two chargers use explicit, namespaced helpers and wrappers. Shared scripts take a charger key instead of duplicating logic.
- **Determine each point's demand first.** Default uses its schedule minimum, or its Smart slot when armed; a reached Smart target on Default permits 0 A even when the other car charges. Missing planner inputs return only the affected Default point to its schedule. Preserve the [deployed schedule semantics](./supported-behavior.md): outside the window, surplus can still charge a Default car. Boost requests its configured current, subject to physical limits and contention. Solar only has no grid-funded minimum or fallback.
- **Allocate residual solar once.** From one snapshot, take signed battery-adjusted net export (negative on import), add back measured Solar-only draw and the surplus-driven portion of Default draw, subtract the export reserve, and floor at zero. For Default, count only measured watts above the schedule or Smart floor applicable when that draw was measured; never add back Boost or the floor itself. If a new grid-funded grant is not yet reflected in the snapshot, deduct its incremental watts before sharing the pool. Share the result fairly between eligible surplus requests in Balanced mode, regardless of which car already draws it. Forecast alone cannot grant live solar current. Convert grants to whole amps using supported vehicle/supply/phase-mode profiles; enforce point, circuit and individual phase limits. If headroom or phase usage is unknown, do not increase the affected grant. The contract is no *intentional* grid allocation, not zero transient import.
- **Plan both deadlines together in Balanced mode.** Use one capacity and forecast-PV budget per slot. If both Smart targets can be met, preserve both before optimizing cost; revisit a tentative slot assignment rather than treating the first car's cheapest plan as fixed. Plug-in order must not turn a feasible pair into a missed deadline. Count each allocation once. Replan on connection, disconnection and material changes to demand, mode, delivery or capacity.
- **Maximum is a request, not a reservation.** An infeasible Smart session requests its maximum until departure; it does not bypass arbitration. In Balanced mode protect capacity needed for still-achievable Smart deadlines, then share remaining contested capacity fairly between eligible requests, including Boost and best-effort Smart. Boost requests current immediately, not exclusive use of the circuit. A connected car with no eligible demand takes no share. Below two EV minimums, give competing eligible cars stable turns rather than switching every 10 seconds; show why a point waits.
- **Writes and recovery.** Reuse the implemented circuit write-on-change, status/startup and five-minute refresh behavior for both types of limits. Apply and verify restrictive changes before permissive ones: establish the ID.3's local hold before opening the circuit for the Peugeot. A last-sent value is not confirmation. On stale inputs or an unconfirmed restriction, request the restrictive cap if reachable, withhold dependent increases, alert, and retry from fresh state. Do not assume a cloud outage stopped an already charging car.
- **Point lifecycle and controls.** Vehicle, mode, SoC, departure, measured-energy baseline, costs, proposal and Arm/Stop belong to one point. Confirmed unplug resets only that point to Default and clears its session; recalculate for the other car. Clear the circuit only on the last confirmed disconnect. Unknown/unavailable is not unplugged. Scope phone actions to point **and plug-in session**; reject stale replies. Show mode, session and waiting reason on each card; bind the Shelly buttons and LEDs to one named point. Show shared circuit settings once.
- **Cost attribution.** Sample shared P1 once per interval. Split the estimated EV share by each point's measured energy over the same interval; never count import twice. Mark an unresolved split unavailable if a contributing meter is missing. Label this as estimated cost, not proof of the physical source of a particular car's energy.

**Prerequisites**
- Step 5 is accepted with one charger.
- The second charger is commissioned on the same Easee circuit and visible in the Easee integration.

**Pre-flight validation gate (once the second charger is installed)**
- Confirm both chargers report the same Easee circuit, and the circuit's primary charger accepts `easee.set_circuit_dynamic_limit`.
- Confirm that one value for `current_p1` limits all phases on this circuit. If it does not, write `current_p2`/`current_p3` as well.
- Confirm each mapped `easee.set_charger_dynamic_limit` can hold its point at 0 A while the other draws, then resume without reauthorization. Test both directions. Establish how to verify the effective cap, not just service-call success or zero draw from an idle car.
- Record phase usage and sharing below twice the EV minimum. Test HA restart, charger reboot, disconnect/reconnect, delayed status and cloud loss/recovery: which caps persist, expire or reset, and how restrictions are re-established before increases.
- **On failure:** Do not enable mixed modes. Keep the second point out of service under the single-charger baseline until isolation and safe recovery can be demonstrated.

**Exit criteria**
- [ ] With both cars plugged in overnight, the ID.3 on Solar only stays at 0 A while the Peugeot charges first under the weekly schedule, then in a separate armed Smart session. Repeat in reversed plug-in order.
- [ ] In daylight, measured residual surplus can start the ID.3; a load step or lost surplus reduces its grant without cancelling the Peugeot's permitted grid draw. Exercise Boost, Smart target reached and planner fallback independently.
- [ ] Mode, Arm/Stop, notifications and delayed replies affect only the intended point and session.
- [ ] Disconnecting one charger keeps the other charging. Disconnecting the last charger resets the circuit.
- [ ] Plans fit shared PV and phase capacity in every slot; completion releases capacity, and low headroom gives stable turns without starvation.
- [ ] In Balanced mode, two Smart sessions need one slot each. Both can use the cheap slot, which fits only one car; only the later car can use the dearer slot. Both targets are met in the plan in either plug-in order.
- [ ] With Default already consuming the surplus and net export at zero, a newly eligible Solar-only point gets a fair share without reclaiming Default's floor. Repeat with a grid-funded floor increase not yet visible at the meter; no solar watt is granted twice.
- [ ] Pair an infeasible Smart session first with a feasible deadline, then with Boost. Verify the deadline remains feasible in Balanced mode and the best-effort request does not monopolize capacity against Boost.
- [ ] Cost estimates are per charger and not double-counted.
- [ ] Traces show one writer, reductions confirmed before dependent increases, blocked increases on stale/failed writes, and safe reconciliation after restart/outage without continuous redundant writes.
- [ ] A one-charger installation keeps its Step 5 behavior.

**Checkpoint — Stage 6A to Stage 6B:** Save the mapping schema, mixed-mode and hold/resume traces, phase observations, restart/outage and write-volume evidence, and the one-charger regression result.

#### Stage 6B — Persistent charger priority

**Objectives**
- **Priority selector:** Add one site-level selector with *Balanced* plus one option per charger. It has no `initial` value, so Home Assistant restores it after restart and it stays until someone changes it. *Balanced* is the Stage 6A behavior.
- **Eligibility before priority.** Use Stage 6A's mode/session request, bounded by the vehicle and available phase capacity, not the vehicle's nameplate ceiling or its instantaneous draw. A priority Solar-only car at night, a completed/disconnected car, or a Default car held at its Smart target reserves nothing. Conversely, a car temporarily throttled by Easee does not lose its eligible request just because measured draw fell. Exception: a `charging` Default car that has drawn at least 1.5 A below its confirmed offer for 5 minutes (tapering, or full while Easee still reports `charging`) keeps only its draw + 1.5 A (at least the EV minimum) and regains its whole request as soon as it draws near the offer.
- **Allocate only contested resources.** Serve eligible priority demand first. Other points share the remaining phase capacity and residual solar, subject to their own modes and minimums. When the Peugeot finishes at night, its unused grid allowance does not become solar allowance for the ID.3.
- **Writes:** Use the Stage 6A point caps, not stop/pause commands. On priority changes or return to Balanced, recompute **all** caps and confirm required reductions before increases; never leave an obsolete hold on the former non-priority point.
- **Priority planning:** Apply the same eligibility order per slot and subtract the priority allocation from shared phase capacity and forecast PV only once. Replan armed sessions on priority changes and notify if a target becomes infeasible.
- **UI:** Show the priority selector once in the overview and mark the priority charger. Explain a charger waiting on a 0 A envelope, for example "Waiting: priority charger has the available current".

**Prerequisites**
- Stage 6A exit criteria pass.
- The integration's `easee.set_charger_dynamic_limit` action works on each charger.

**Pre-flight validation gate**
- Confirm Stage 6A's mixed-mode isolation and recovery evidence still applies to the deployed configuration before enabling priority.
- **On failure:** Keep Balanced behavior only, record the evidence, and remediate or mark Stage 6B blocked.

**Exit criteria**
- [ ] With priority set, the non-priority envelopes together never exceed the circuit limit minus the priority car's demand.
- [ ] A priority Solar-only ID.3 at night does not block the Peugeot's scheduled or Smart charging. On completion, target reached or unplug, only eligible demand can consume released capacity; no cycling around the EV minimum.
- [ ] The priority selection survives a Home Assistant restart and changes only by user action.
- [ ] Changing priority confirms restrictions before any dependent increase; a failed restriction blocks the increase and explains why.
- [ ] Priority-first planning and replanning on priority change are verified in traces, with infeasible sessions notified.
- [ ] *Balanced* behaves exactly like Stage 6A.

**Post-phase validation gate (both stages)**
- Validate the Home Assistant configuration and inspect traces for each exit criterion. Confirm one writer for the circuit and its chargers.
- **On failure:** Set priority to *Balanced* or return to the last accepted stage. Record the failing scenario and keep the single-writer invariant.

**Checkpoint — Stage 6B to final handoff**
- **Save:** Revision and paths, mapping schema, priority/envelope parameters, traces, write-volume evidence, remaining issues, status, and next action.
- **Restore:** Restore only Step 6-owned changes from the last accepted stage, preserving unrelated work.
- **Verify:** Re-run configuration validation and the affected stage checks.
- **Rollback:** Follow the Step 6 rollback strategy below. Balanced still requires point caps.

**State transfer to final handoff:** Carry the multi-charger configuration, stage evidence, priority behavior, and remaining risks into the final checkpoint.

### State transfers

| Boundary | State required by the next phase | Record location | Handoff verification | Remaining/open items |
|---|---|---|---|---|
| Step 1 → Deployment preflight | Accepted package paths/revision, centralized mapping, helper names/defaults, baseline scenarios, and known failure cases. | This plan's Step 1/preflight sections and the active session checkpoint; trace details remain in Home Assistant. | Compare loaded server packages and a fresh trace with the recorded repository baseline. | Resolve the previously observed legacy schedule-floor references on the server. |
| Deployment preflight → Step 2 | Configuration-check result, one-controller confirmation, and fresh trace using current inside/outside minima. | This plan's preflight/Step 2 status and active session checkpoint; save the trace reference, not a copied credential-bearing dump. | Require valid configuration, exactly one controller, and the user's explicit Step 2 authorization. | Confirm car capacities/limits, ENGIE time bands, installed PV kWp, and API forecast resolution. |
| Step 2 → Step 3 | Normalized tariff/forecast contracts, verified vehicle/PV/site limits, freshness rules, failure behavior, and adapter test evidence. | This plan's Step 2/Step 3 sections, changed-file list, and active session checkpoint; source checks/results are referenced there. | Recheck units, timestamps, and source availability before planner tests. | Record any noncritical assumptions and do not silently fill missing required values. |
| Step 3 → Step 4A | Accepted planner interface and implementation, deterministic test cases/results, and known limitations. | This plan's Step 3/Step 4A sections and active session checkpoint; automated test results stay with the test artifacts. | Confirm planner tests pass and prove there is no planner-to-Easee write path. | Carry any deferred behavior decisions into Step 4A validation. |
| Step 4A → Step 4B | Deployed observation path, several days of actual-input history, source/error review, and explicit user acceptance. | This plan's Step 4A/Step 4B sections and active session checkpoint; trace and history evidence stay in Home Assistant. | Validate configuration, measured-energy baseline behavior, and observation history before connecting live control. | Do not start Step 4B until the user accepts the evidence. |
| Step 4B → Step 5 | Integrated controller, mode/session traces, single-writer evidence, and stop/rollback procedure. | This plan's Step 4B/Step 5 sections and active session checkpoint; trace IDs/results stay in Home Assistant. | Validate current configuration and rollback steps before wider operation. | Carry unresolved operational risks as open, not as passed criteria. |
| Step 5 → Stage 6A | Validated single-charger revision, changed-file list, requirement evidence, test/config results, setup and rollback documentation, and remaining risks. | This plan's Step 5/Step 6 sections and active session checkpoint. | Re-run configuration checks; confirm the second charger is on the same circuit. | Carry single-charger operational risks as open. |
| Stage 6A → Stage 6B | Multi-charger mapping schema, balancing/phase observations, write-volume evidence, and disconnect traces. | This plan's Stage 6A/6B sections and active session checkpoint; traces stay in Home Assistant. | Confirm Stage 6A exit criteria and the 0 A charger-limit behavior. | Keep Balanced as the fallback. |
| Stage 6B → Final handoff/resume | Validated revision, changed-file list, requirement evidence, priority behavior, setup and rollback documentation, and remaining risks. | This plan's final status and active session checkpoint. | Reopen the recorded artifacts and rerun checks if the workspace/config changed after handoff. | List follow-up work explicitly; do not mark unverified requirements complete. |

### Dependency map

#### Chunk dependencies

| Chunk | Depends on | Enables |
|---|---|---|
| C1 | — | C2 deployment preflight |
| C2 | C1 | C3 session/input work |
| C3 | C2 plus verified external inputs | C4 offline planner |
| C4 | C3 | C5 live integration |
| C5 | C1, C2, and C4 (C3 is included through C4) | C6 operational/portability verification |
| C6 | C5 | C9 multi-charger support |
| C9 | C6 | C10 charger priority |
| C10 | C9 | Final handoff and future follow-up |

#### Phase dependencies

| Phase | Must follow | What the dependency enables |
|---|---|---|
| Step 1 — HA baseline | None | Provides the accepted controller and mapping baseline. |
| Deployment preflight | Step 1 | Proves the server loads the accepted configuration and has one current controller. |
| Step 2 — session/input adapters | Deployment preflight, explicit user authorization, and confirmed external inputs | Provides trusted session, tariff, and forecast data. |
| Step 3 — offline planner | Step 2 | Provides validated input contracts for deterministic planning tests. |
| Step 4A — planner observation and interaction | Step 1 baseline, deployment preflight, Step 3, and resolved C7 cost/slider contracts | Provides read-only plans, estimated costs, notifications, and combined adjustment while leaving the accepted controller as the sole Easee writer. |
| Step 4B — live integration | Accepted Step 4A history plus Step 1 baseline and deployment preflight | Adds planner-driven behavior after observation review while retaining the safe single-writer condition. |
| Step 5 — operational verification | Step 4B | Verifies the integrated single-charger behavior and portability. |
| Stage 6A — multiple chargers | Step 5 and a second charger on the same circuit | Proves isolation, then adds independent modes, caps and sessions under one writer with Easee balancing. |
| Stage 6B — charger priority | Stage 6A | Ranks eligible requests using the existing caps, then verifies priority and rollback to Balanced. |

The requirement-to-phase mapping is in [Requirements traceability](#requirements-traceability). Step 2 additionally depends on the confirmed vehicle capacities and AC limits, ENGIE rate boundaries, installed PV capacity, and the best-effort Open-Meteo contract listed in [Inputs and decisions to close](#inputs-and-decisions-to-close).

### Rollback strategy

- **Single-writer invariant:** At most one active automation/controller may write the Easee limit.
- **Before any restore:** Inspect the current worktree and compare it with the checkpoint; restore only phase-owned paths and preserve unrelated/pre-existing changes.
- **Configuration failure:** Stop before the next phase, record the failed check and evidence, then correct or restore the last validated Home Assistant configuration.
- **Step 4A observation failure:** Leave the observer disconnected from live control and keep the accepted Step 1 schedule/mode controller.
- **Step 4B planner failure:** Disable planner-driven control and keep only the accepted controller; do not add a fallback writer.
- **Step 6 failure:** For a priority-only failure, restore Stage 6A Balanced allocations; reapply the correct caps, do not clear them. If point isolation fails, take the second point out of service, disable the multi-point writer, and restore the accepted single-point configuration. Reconcile obsolete limits only once they no longer protect an active session; confirm effective limits before resuming.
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
- Joint SoC/time changes update feasibility and cost together; unreachable choices remain explicit and respect charger, vehicle, and forecast bounds.
- Cost accounting distinguishes forecast from accumulated EV estimates, handles tariff boundaries and P1/charger meter gaps or resets, and never claims whole-home P1 data is an exact EV meter.
- Arm/Stop notifications reach eligible phones at home; connected, disconnected, unavailable, inactive, and active states show the appropriate session controls.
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
| P1 readings include non-EV loads and battery activity | Label accumulated EV costs as estimates; validate attribution and expose missing/reset meter data rather than presenting an exact bill. |
| One charger's disconnect or session reset stops the other charger | Reset the circuit only when the last charger disconnects; keep session state per charger. |
| A charger restart silently restores Easee's default circuit or charger limit | Treat caps as unconfirmed on recovery. Re-establish restrictions before increases; periodic refresh is not proof of enforcement. |
| An ineligible priority charger starves an eligible one | Reserve only mode- and session-eligible demand, not nameplate current or throttled measured draw. |
| Available capacity is below two EV minimums | Verify native behavior in Stage 6A; give stable turns to eligible cars in Balanced, and show why the other waits. |
| Two cars on one feedback loop ramp too slowly or overshoot | Verify the ramp in Stage 6A traces; tune step size only with recorded evidence. |
