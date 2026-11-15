# Easee Solar Charging

A Home Assistant configuration for smart EV charging with an Easee charging station. The live controller and supporting automations are implemented in Home Assistant YAML.

---

## Overview

The Easee built-in schedule is **disabled**. The Home Assistant automation writes directly to the charger when the car is connected and required control inputs are valid. Invalid or unavailable inputs produce a persistent notification and no new charger command.

**Cutover safety:** On an existing installation, stop or disable any previous Node-RED Easee writes before enabling the Home Assistant controller. Never run two controllers against the same charger. The active branch no longer includes the Node-RED flow; restore it from the backup branch if a rollback is needed, and disable HA writes before enabling the previous controller.

There are three modes selectable from the Home Assistant UI:

- **Default**  the permanent mode: uses separate minimum-current settings inside and outside a configurable weekday/weekend schedule, with automatic solar ramp-up when the house is exporting energy.
- **Boost**  session-only: charges at maximum speed immediately, regardless of schedule or solar. Resets to Default when the car unplugs.
- **Solar only**  session-only: follows solar export only, pausing completely when there is nothing to give. Resets to Default when the car unplugs.

Every 10 seconds the Home Assistant controller evaluates the current mode and adjusts the Easee dynamic current limit.

Two physical buttons on a Shelly Pro 2 relay provide convenient local control, with LEDs indicating the active mode.

When a car connects to the charger, a Home Assistant automation asks the phones currently at home to choose a mode. The first choice applies; if nobody responds, the current mode is left unchanged.

---

## Modes

### Default (permanent)

This is the normal, always-on behaviour. It combines scheduled charging with opportunistic solar charging:

The Home Assistant controller tracks **combined P1 + aggregate home-battery power** (net household power) by default. The `use_home_batteries` constant can disable battery input; when disabled, home-battery power is treated as 0 W and control uses P1 alone. Every 10 seconds it calculates whether the house needs to import more, export less, or stay balanced—accounting for both grid flow and battery charge/discharge state when enabled. The charger is adjusted in small 1 A steps to reach a target net power position, preventing oscillation when conditions stabilize.

1. **Inside a schedule window** — `input_number.easee_inside_schedule_min_a` is the shared minimum current for every active schedule block. From there:
   - If combined `netPower` is **below `TARGET_NET_W`** (more surplus than the target), the current ramps **up** toward `input_number.easee_solar_max_a`.
   - If combined `netPower` is **above `TARGET_NET_W`** (more import or less export than the target), the current ramps **down** toward the inside-schedule minimum.
   - Small adjustments (< 1 A) are ignored to prevent jitter — only moves of ≥1 A are applied, allowing transient spikes to settle.

2. **Outside every schedule window** — `input_number.easee_outside_schedule_min_a` is used as the current floor instead of always using 0 A. At its default of 0 A, solar+battery tracking runs with **EV-minimum hysteresis** (`CAR_MIN_A`, default 6 A):
   - The car either charges at ≥ `CAR_MIN_A` or not at all — values 1–5 A are never commanded (the car ignores them anyway).
   - **OFF → ON**: only when surplus can sustain `CAR_MIN_A` (i.e. `idealDeltaA ≥ CAR_MIN_A`, meaning ≥ 1380 W of net export beyond target).
   - **ON → OFF**: only when the unclamped ideal target drops to 0 or below (real sustained deficit).
   - Between those thresholds the charging state is retained; while charging, the setpoint can still ramp toward the target by up to `MAX_CHANGE_PER_CYCLE` per cycle. This avoids rapid start/stop cycling.
   - A nonzero outside-schedule minimum of at least `CAR_MIN_A` is a hard floor and can therefore cause grid import when solar/battery surplus is insufficient.

The active windows come from one Home Assistant Schedule helper, `schedule.easee_charging_schedule`. It supports different time blocks for each weekday, so a single helper covers both weekday and weekend schedules. `input_number.easee_inside_schedule_min_a` controls the inside-schedule minimum, and `input_number.easee_outside_schedule_min_a` controls the floor outside those windows.

When either applicable schedule minimum is at least `CAR_MIN_A`, it is guaranteed in that schedule state. If it is set below `CAR_MIN_A`, the EV-minimum hysteresis applies instead; the charger will not be commanded to charge at 1–5 A.

### Boost (session-only)

Sets the dynamic current limit to `input_number.easee_boost_max_a` (recommended starting value 32 A) immediately and keeps it there. The schedule and solar tracking are ignored. When the car unplugs, the mode automatically resets to **Default**.

> Note: because the Easee built-in schedule is disabled, the old "override schedule" button is not used here. The Home Assistant automation owns the current limit.

### Solar only (session-only)

Tracks solar export using `input_number.easee_solar_only_min_a` and `input_number.easee_solar_only_max_a`. With the recommended 0 A minimum, the car pauses when surplus cannot sustain the EV minimum. It resumes only when combined net power reaches the start threshold, `TARGET_NET_W - (CAR_MIN_A × PHASE_VOLTAGE)`. With the current defaults, that is `-1,480 W`, not merely any grid export. When the car unplugs, the mode automatically resets to **Default**.

---

## Auto-reset on car disconnect

When the Easee charger status changes to a non-connected state (e.g. car unplugged, standby), the active controller resets:
1. Resets `input_select.easee_charging_mode` to **Default**.
2. Resets `input_number.easee_dynamic_current` to **0 A** (off), ready for the next session.
3. Sends 0 A to the Easee circuit dynamic limit.

This means pressing **Boost** or **Solar only** is always a "this session" decision; you never have to remember to reset it.

---

## Shelly Pro 2 Integration

A [Shelly Pro 2](https://shelly.cloud/products/shelly-pro-2/) relay provides physical button control and LED feedback:

- **Button 1 (Input 0)**: Toggles between **Default** and **Solar only** modes.
- **Button 2 (Input 1)**: Toggles between **Default** and **Boost** modes.
- **LED 0 (Output 0)**: Lights up when mode is **Solar only**.
- **LED 1 (Output 1)**: Lights up when mode is **Boost**. Both LEDs are off in **Default** mode.

The buttons send `shelly.click` events to Home Assistant, which trigger automations that change the mode accordingly. A separate automation keeps the Shelly outputs (LEDs) in sync with the selected mode at all times, including on Home Assistant startup.

## Mode selection notification

The automation in `packages/easee_mode_controls_automations.yaml` triggers when the internal `sensor.easee_control_charger_status` changes from `disconnected` and then confirms that the car is connected. It finds `device_tracker` entities from the Home Assistant Mobile App integration that are currently `home`, then derives the corresponding `notify.mobile_app_*` targets. Phone IDs are not listed in the automation. The Companion App tracker entity ID must retain the same device suffix as its notification service.

The notification displays the current charging mode and has **Default**, **Boost**, and **Solar only** actions. The first response selects the mode and clears the prompt from the recipients. If the car disconnects or nobody chooses within 24 hours, the current mode is unchanged. Running the automation manually sends a 10-minute test notification and never changes the charging mode.

The connection notification also links to the Smart Charging Session form. The form collects a vehicle, starting and target SoC, and departure time. Until the later planner/controller integration is complete, arming the session only validates and records those inputs, then returns the mode to Default; it does not schedule charging toward the target.

---

## Architecture

```
[Every 10s / connected status stable for 10s]
    ↓
[HA automation: validate mode, site mapping, P1 + aggregate home_batteries, schedule, helpers]
    ↓
[Calculate next current]
    ↓
[easee.set_circuit_dynamic_limit]
    ↓
[input_number.easee_dynamic_current]

[Disconnected for 10s]
    ↓
[Reset mode → Default, setpoint → 0 A, Easee limit → 0 A]
```

`packages/easee_installation_inputs.yaml` contains the installation mappings and static values, the site-supply and vehicle selectors, all amperage `input_number` definitions (the six adjustable controls and live setpoint), and the YAML-only PV capacity/inverter values. The PV values are published through read-only sensors; there is no second editable helper state. Home Assistant requires `input_number` bounds and initial values to be fixed numbers, so the amperage helper definitions live beside the central current limits and defaults. Per-session SoC percentage helpers stay in `packages/easee_charging_entities.yaml` with the other runtime helpers and stable source wrappers. The one-time amperage seed automation lives with the controller. The weekly charging window remains the UI-created Schedule helper, while the three fixed tariff bands, direct ENGIE source IDs, and response script live together in `packages/easee_tariff_adapter.yaml`.

---

## Customising the parameters

### Weekly schedule

Create one Schedule helper in Home Assistant named **Easee Charging Schedule**. Use its weekly editor to define blocks for each day, including different weekday and weekend times. Its entity ID should be `schedule.easee_charging_schedule`; keep this ID when moving homes so the HA controller and dashboard need no edits. The helper uses Home Assistant's configured timezone.

The ENGIE rate bands are separate, YAML-defined Schedule entities. They are static and are not edited through the UI:

| Days | Peak | Off-peak | Super off-peak |
|---|---|---|---|
| Monday-Friday | 07:00-11:00, 17:00-22:00 | 00:00-01:00, 11:00-17:00, 22:00-24:00 | 01:00-07:00 |
| Saturday-Sunday | None | 00:00-01:00, 07:00-11:00, 17:00-24:00 | 01:00-07:00, 11:00-17:00 |

These are the fixed bands supplied for this installation. The existing weekly charging schedule remains separate and UI-editable. Set Home Assistant's timezone to `Europe/Brussels`; the tariff adapter evaluates schedule blocks in the Home Assistant timezone.

### Smart-charging profiles and session inputs

The **Smart Charging Session** dashboard section lets the user choose a car, enter starting/target SoC and departure, confirm the values, and arm or stop a session. The **Site Inputs** section selects the electrical supply and shows the PV system values. Vehicle facts are held in one static profile table in `packages/easee_installation_inputs.yaml`; a single generic calculation uses the selected car's capacity, onboard charger rating and phase count, 3x220 V phase capability, and site supply. Adding a car requires one selector option and one profile row, not another set of per-car helpers or calculation branches. No one has to calculate or enter a maximum-kW value.

| Profile | Usable battery | Onboard AC rating | Onboard phases | 3x220 V capability | Derived AC ceiling |
|---|---:|---:|---:|---|---:|
| VW ID.3 | 58 kWh | 11 kW | 3 | 2 phases | about 7.04 kW |
| Peugeot e-Expert | 68 kWh | 11 kW | 3 | 1 phase | about 3.52 kW |

The profile records onboard-charger phases separately from how many phases the vehicle supports on 3x220 V. The calculation derives per-phase current from the rated power and onboard phase count, caps it at the configured charger-current maximum, applies the lesser of the onboard and supply-supported phase counts, then caps total power at the onboard rating. For the supplied 11 kW, three-phase profiles this is about 16 A per phase: two-phase charging yields about 7.04 kW for the ID.3, while one-phase charging yields about 3.52 kW for the e-Expert. A future single-phase vehicle records its own rating and `onboard_charger_phases: 1`; it does not need a new formula. These are configuration-derived ceilings, not a guarantee of actual delivered power. The current PV profile is 9 kWp of panels behind an 8 kW AC inverter.

The session is manually armed only after the required fields are valid and **Session Inputs Confirmed** is on. Any change to the session values or site/vehicle profiles disarms the current session and clears the confirmation so the edited inputs must be reviewed and armed again. Step 2 does not connect the target to a planner or add an Easee limit writer: until that later integration, arming records the session and returns the mode to Default.

### Tariff and solar input status

The dashboard shows the three YAML tariff schedules and Open-Meteo status, not the six provider-specific price sensors. The planner requests normalized 15-minute intervals through `script.easee_get_normalized_tariff_intervals`; that adapter alone reads the six ENGIE import/injection entities configured directly in `packages/easee_tariff_adapter.yaml`, along with the schedule entities. Its response is provider-neutral and includes interval timestamps, import/export prices in EUR/kWh, band, source timestamps, and explicit errors. It accepts EUR/kWh or common cent/kWh units and rejects missing, non-numeric, unsupported-unit, or older-than-48-hour price sources. The 48-hour maximum age is the selected policy; the integration's actual update cadence is not assumed, and older sources fail closed.

The solar adapter requests `minutely_15.global_tilted_irradiance_instant` for a 20-degree, southwest-facing array and requests 288 15-minute samples (about 72 hours). This uses Open-Meteo's instantaneous GTI rather than its hourly GTI value averaged over the preceding hour. The adapter checks units, equal time/value counts, 900-second timestamp spacing, and a 30-minute maximum response age. These checks do **not** prove that the selected model provides native 15-minute values: until verified, the forecast is marked `best_effort_ready` and exposes `native_resolution_verified: false`. Turn on `input_boolean.easee_open_meteo_native_15m_verified` only after checking the source model and forecast horizon for `zone.home`; timestamps alone are insufficient evidence.

### UI-adjustable amperage settings

The following `input_number` helpers are adjustable in Home Assistant and are shown in the Lovelace card:

| Entity | Range | Recommended starting value |
|---|---:|---:|
| `input_number.easee_inside_schedule_min_a` | 0–32 A | 6 A |
| `input_number.easee_outside_schedule_min_a` | 0–32 A | 0 A |
| `input_number.easee_solar_max_a` | 0–32 A | 32 A |
| `input_number.easee_boost_max_a` | 0–32 A | 32 A |
| `input_number.easee_solar_only_min_a` | 0–32 A | 0 A |
| `input_number.easee_solar_only_max_a` | 0–32 A | 32 A |

Both schedule minimums are floors, not caps. A nonzero outside-schedule value of at least `CAR_MIN_A` can cause grid import. If either value is below `CAR_MIN_A`, EV-minimum hysteresis applies instead. On first setup, the one-time initializer in `packages/easee_charging_controller_automations.yaml` seeds all six amperage settings from the static defaults in `packages/easee_installation_inputs.yaml` and marks `input_boolean.easee_charging_settings_initialized` on. On an existing installation where that marker is already on, the renamed inside-schedule helper starts at its 0 A minimum; set it once to the desired value (the last supplied state of the old helper was 6 A). The new outside-schedule helper also starts at 0 A. Later UI changes are restored across Home Assistant restarts and are not overwritten.

### Fixed tweakable constants

The HA controller constants are grouped in the `variables` block at the start of `easee_home_assistant_charging_controller` in `packages/easee_charging_controller_automations.yaml`:

| Constant | Current value | Purpose |
|---|---:|---|
| `phase_voltage_v` | 230 | Converts the P1/home-battery power difference to an ampere adjustment. |
| `target_net_power_w` | -100 | Desired combined P1-minus-home-battery power. |
| `max_change_per_cycle_a` | 1 | Limits the change on each 10-second controller run. |
| `car_minimum_current_a` | 6 | EV start/stop hysteresis threshold. |
| `use_home_batteries` | `true` | Set to `false` when no aggregate home-battery power source is available; P1 alone is then used. |

Keep algorithm-tuning constants together in the controller. The static `sensor.easee_site_maximum_charger_current` (32 A) and `sensor.easee_site_minimum_charging_current` (6 A) values live in `packages/easee_installation_inputs.yaml`; controller checks, the vehicle-power calculation, and one-time amperage defaults read them there. Home Assistant's `input_number` `min`, `max`, and `initial` fields accept fixed numbers rather than templates. All amperage helper definitions, including the live setpoint, are therefore co-located with those limits; per-session percentages remain in the entities package. PV capacity and inverter limits are stored once as `site_pv_capacity_kwp` and `site_pv_inverter_limit_kw` attributes of `sensor.easee_installation_defaults`, then exposed as read-only sensors; edit those YAML values for another site.

**Finding your device ID**: in Home Assistant go to *Settings → Devices & Services → Easee*, open your charger device, and copy the device ID from the URL into `input_text.easee_site_charger_device_id`.

### Central site mapping

Edit `packages/easee_installation_inputs.yaml` when adapting the setup to another home. It contains site mappings and static values, the site-supply and vehicle selectors, amperage helpers, static PV values, and vehicle profile facts. The six amperage settings are UI-adjustable; the live setpoint is managed by the controller. PV capacity and inverter values are YAML-only and displayed as read-only sensors. Session SoC percentages, `input_boolean`, the charging-mode selector, `input_datetime`, and stable source wrappers remain in `packages/easee_charging_entities.yaml`; no helper setup in the UI is needed. The tariff adapter reads its six provider entities directly, while the weekly charging Schedule helper is the only UI-created exception and the three fixed tariff schedules are in YAML.

| Installation input | Value to configure |
|---|---|
| `input_text.easee_site_charger_device_id` | Easee device ID used by `easee.set_circuit_dynamic_limit`. |
| `input_text.easee_site_charger_status_entity` | Source Easee charger-status entity. |
| `input_text.easee_site_charger_power_entity` | Source Easee charger-power entity; wrapper normalizes to kW and rounds to two decimals. It omits `device_class: power` so Home Assistant preserves kW instead of converting the display to W. |
| `input_text.easee_site_charger_session_energy_entity` | Source Easee session-energy entity; wrapper normalizes to kWh and rounds to one decimal place; the source sensor remains unchanged. |
| `input_text.easee_site_p1_power_entity` | Source P1 instantaneous import/export power entity in W. |
| `input_text.easee_site_home_batteries_power_entity` | One aggregate home-battery power entity in W; positive means charging, negative means discharging. The current assumed entity is `sensor.home_batteries_power_import`; change it if your aggregate sensor uses another ID. |
| `input_text.easee_site_shelly_device_id` | Device ID reported by the Shelly `shelly.click` event. |
| `input_text.easee_site_shelly_output_0_entity` / `_1_entity` | Shelly output switch entities used for the mode LEDs. |
| `input_select.easee_site_electrical_system` | Select `3x220 V` or `3x400 V + N` for the installed supply. |
| `input_select.easee_session_vehicle` | Select a supported vehicle; update this selector and the profile table together when adding a model. |
| `sensor.easee_site_maximum_charger_current` | Static charger current limit, currently 32 A. |
| `sensor.easee_site_minimum_charging_current` | Static EV start threshold, currently 6 A. |
| `sensor.easee_site_pv_capacity` | Read-only installed PV panel capacity in kWp; set `site_pv_capacity_kwp` in `sensor.easee_installation_defaults` (currently 9). |
| `sensor.easee_site_pv_inverter_limit` | Read-only installed inverter limit in kW; set `site_pv_inverter_limit_kw` in `sensor.easee_installation_defaults` (currently 8). |

The six ENGIE import/export source entity IDs are configured directly in `packages/easee_tariff_adapter.yaml`; they are not duplicated as installer mapping helpers. Unavailable or non-numeric power sources make the corresponding internal sensor unavailable. The controller then notifies and skips the charger write instead of assuming missing power is zero.

---

## Configuration layout

The Easee setup uses Home Assistant [packages](https://www.home-assistant.io/docs/configuration/packages/) to separate installation inputs from runtime logic and keep related configuration together:

| File | Purpose |
|---|---|
| `configuration.yaml` | Copy/paste snippet for enabling the `packages/` directory; merge it into your server's existing file, do not replace that full file. |
| `packages/easee_installation_inputs.yaml` | Site/entity mappings, site and vehicle selectors, amperage helpers, static current limits/PV values, and vehicle profile facts. |
| `packages/easee_charging_entities.yaml` | Per-session SoC number, boolean/mode/datetime helpers and stable template sensors that wrap mapped sources. |
| `packages/easee_mode_scripts.yaml` | Scripts that select the Easee charging modes. |
| `packages/easee_charging_controller_automations.yaml` | The 10-second live controller, disconnect reset, and one-time current-helper initializer. |
| `packages/easee_mode_controls_automations.yaml` | Shelly button/LED and mobile mode-selection automations. |
| `packages/easee_tariff_adapter.yaml` | Three YAML tariff schedules, six direct ENGIE source IDs, and the provider-neutral response script. |
| `packages/easee_smart_charging_logic.yaml` | Vehicle-profile selection, session lifecycle, static PV validation, and Open-Meteo forecast logic. |
| `automations.yaml` | Standard automation list include for unrelated or standalone automations. |
| `ui.yaml` | Lovelace card with mode buttons, charger sensors, charging settings, session form, selected-vehicle limit, and forecast status. Paste into a manual card. |

Merge the snippet in this repository's `configuration.yaml` into your server's existing `configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

If `homeassistant:` already exists, add `packages:` under that section instead of creating a second root key. Keep your existing `automation: !include automations.yaml`, `script: !include scripts.yaml`, and `scene: !include scenes.yaml` entries; package automations and scripts are merged alongside those includes. Home Assistant merges list-based package domains such as `automation` and `template`; entity-keyed helpers and scripts must have unique IDs.

The main configuration can keep its existing solar/PV `template:` list. The Easee entities and installation-input packages define `template:` lists; Home Assistant merges them with the main configuration. Do not duplicate the Easee template entities in the main configuration.

### Adding an unrelated automation

For a one-off automation, add another list item to your existing `automations.yaml`; the file contains the list entries directly and should not have an enclosing `automation:` key. For example:

```yaml
- id: example_unrelated_automation
  alias: Example unrelated automation
  triggers:
    - trigger: state
      entity_id: binary_sensor.example
      to: "on"
  actions:
    - action: light.turn_on
      target:
        entity_id: light.example
```

If you want that feature kept in its own file, create a uniquely named package such as `packages/garden_automations.yaml` with an `automation:` list at its root. The packages directory is loaded automatically, and Home Assistant merges its automation list with the Easee packages and the standard `automations.yaml` include. Use unique automation IDs; helper and script keys must also be unique across packages.

---

## Home Assistant setup

1. **Disable the Easee schedule** in the Easee app (or set it to always allow charging; the HA automation manages limits through the dynamic current limit API).
2. Copy the `packages` folder into your Home Assistant configuration directory and merge the package loader above into your existing `configuration.yaml`.
3. Update the YAML-defined `input_text` mappings in `packages/easee_installation_inputs.yaml` for the Easee, Shelly, P1, and aggregate home-battery source entities. The current aggregate assumption is `sensor.home_batteries_power_import`; replace it if your installation uses another ID.
4. In **Settings → Devices & Services → Helpers**, create the **Easee Charging Schedule** helper with entity ID `schedule.easee_charging_schedule` and configure its weekday/weekend blocks. The three tariff Schedule entities are loaded from YAML and need no UI setup.
5. In `packages/easee_installation_inputs.yaml`, configure the charger maximum and minimum current, amperage settings, site electrical-system and vehicle selections, the static PV capacity/inverter values, and vehicle profile rows. Amperage helpers remain adjustable in Home Assistant; PV values are read-only sensors backed directly by the YAML defaults. The live current setpoint and session SoC helpers are runtime entities. One-time initialization seeds amperage values from the static defaults, and later UI adjustments are preserved. Vehicle specifications stay in the static table and are selected by model.
6. Configure the six ENGIE source entity IDs directly in `packages/easee_tariff_adapter.yaml`; the tariff adapter owns those provider-specific references.
7. Ensure Home Assistant uses the `Europe/Brussels` timezone. Keep the Open-Meteo native-resolution verification gate off until the source model, resolution, and horizon are checked for the configured `zone.home`.
8. Ensure each phone runs the Home Assistant Companion App, has notifications enabled, energy saving mode disabled, and has a Mobile App `device_tracker` that reports `home`; the automation discovers these devices automatically.
9. Check the Home Assistant configuration, restart, and review persistent notifications and automation traces.
10. Add the card in `ui.yaml` to a Lovelace dashboard (Edit dashboard → Add card → Manual → paste YAML).

---

## How solar + battery control works

The HA controller runs every 10 seconds and reads P1 power (grid), one aggregate home-battery power sensor, the Home Assistant setpoint helper, schedule state, and amperage settings. `use_home_batteries` defaults to `true` in the controller constants; if set to `false`, the controller uses 0 W for home-battery power instead. Its combined-power calculation is:

### P1 Power (grid)
- **Positive** = the house is importing from the grid
- **Negative** = the house is exporting to the grid (solar surplus)

### Aggregate Home-Battery Power
- **Positive** = batteries are charging (consuming household power)
- **Negative** = batteries are discharging (supplying household power)

### Combined Net Power
```
netPower = P1 − home_batteries_power
```

This interpretation means:
- P1 = −500W (exporting) + Battery = +300W (charging) → netPower = −800W (strong export signal → increase charger)
- P1 = +500W (importing) + Battery = −300W (discharging) → netPower = +800W (strong import signal → decrease charger)

### Adjustment Logic

Every 10 seconds, the controller uses the **setpoint helper** (`input_number.easee_dynamic_current`)—what we commanded last cycle—together with the latest P1 and aggregate home-battery readings.

It calculates the ideal adjustment:

```
netPower = p1Power − home_batteries_power
idealDeltaA = (TARGET_NET_W − netPower) / PHASE_VOLTAGE
limitedDeltaA = (abs(idealDeltaA) < 1A) ? 0 : clamp(idealDeltaA, −MAX_CHANGE_PER_CYCLE, +MAX_CHANGE_PER_CYCLE)
new_setpoint = setpoint_helper + limitedDeltaA
```

This dual approach ensures:
- **Smooth ramping**: ±1A per cycle limit based on our last command
- **Accurate feedback**: even if the charger enforces a 6A minimum when we set 0A, the next cycle reads actual power and adjusts correctly

| Condition | Action |
|---|---|
| netPower far above target (strong import) | Current decreases by 1 A (toward floor) |
| netPower far below target (strong export) | Current increases by 1 A (toward ceiling) |
| netPower close to target (within ±PHASE_VOLTAGE W) | **Current stays unchanged** — 1A dead-band prevents jitter |
| Floor limit (Default) | `input_number.easee_inside_schedule_min_a` when the schedule is active; `input_number.easee_outside_schedule_min_a` otherwise |
| Ceiling limit (Default & Solar only) | `input_number.easee_solar_max_a` and `input_number.easee_solar_only_max_a` respectively |

The **1 A dead-band** prevents oscillation when the house is close to target. Brief cloud shadows or battery fluctuations won't trigger charger changes — only sustained deviation does.

### EV-minimum hysteresis (`CAR_MIN_A`)

When the outside-schedule minimum is 0 A, the car's physical minimum charging current creates a step function outside schedule windows: it either draws ≥ `CAR_MIN_A` × `PHASE_VOLTAGE` or nothing. The algorithm uses household power readings and the last commanded setpoint to handle this minimum and avoid repeatedly starting and stopping the charger.

The setpoint is stored in `input_number.easee_dynamic_current` so the UI shows the live target and the value survives a Home Assistant restart.

**Default mode** uses `input_number.easee_inside_schedule_min_a` while the schedule is active and `input_number.easee_outside_schedule_min_a` outside it. With an outside minimum of 0 A, off-schedule charging still requires sufficient combined surplus. A nonzero outside minimum of at least `CAR_MIN_A` is enforced even without surplus and can draw from the grid.

**Solar only mode** also allows 0 A floor — the car halts completely when there is insufficient surplus, and restarts automatically when it returns.
