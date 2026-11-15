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

The Home Assistant controller tracks **combined P1 + battery power** (net household power) by default. The `use_marstek_battery` constant can disable battery input; when disabled, battery power is treated as 0 W and control uses P1 alone. Every 10 seconds it calculates whether the house needs to import more, export less, or stay balanced—accounting for both grid flow and battery charge/discharge state when enabled. The charger is adjusted in small 1 A steps to reach a target net power position, preventing oscillation when conditions stabilize.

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

---

## Architecture

```
[Every 10s / connected status stable for 10s]
    ↓
[HA automation: validate mode, site mapping, P1 + Marstek, schedule, helpers]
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

Site-specific device IDs and external entity IDs are grouped in the `input_text` mapping in `packages/easee_charging_entities.yaml`. The controller keeps fixed control constants in `packages/easee_charging_controller_automations.yaml`; UI-adjustable amperage settings remain Home Assistant number helpers, and schedule windows remain in the Schedule helper.

---

## Customising the parameters

### Weekly schedule

Create one Schedule helper in Home Assistant named **Easee Charging Schedule**. Use its weekly editor to define blocks for each day, including different weekday and weekend times. Its entity ID should be `schedule.easee_charging_schedule`; keep this ID when moving homes so the HA controller and dashboard need no edits. The helper uses Home Assistant's configured timezone.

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

Both schedule minimums are floors, not caps. A nonzero outside-schedule value of at least `CAR_MIN_A` can cause grid import. If either value is below `CAR_MIN_A`, EV-minimum hysteresis applies instead. On first setup, the initialization automation seeds all six amperage settings and marks `input_boolean.easee_charging_settings_initialized` on. On an existing installation where that marker is already on, the renamed inside-schedule helper starts at its 0 A minimum; set it once to the desired value (the last supplied state of the old helper was 6 A). The new outside-schedule helper also starts at 0 A. Later UI changes are restored across Home Assistant restarts and are not overwritten.

### Fixed tweakable constants

The HA controller constants are grouped in the `variables` block at the start of `easee_home_assistant_charging_controller` in `packages/easee_charging_controller_automations.yaml`:

| Constant | Current value | Purpose |
|---|---:|---|
| `phase_voltage_v` | 230 | Converts the P1/Marstek power difference to an ampere adjustment. |
| `target_net_power_w` | -100 | Desired combined P1-minus-Marstek power. |
| `max_change_per_cycle_a` | 1 | Limits the change on each 10-second controller run. |
| `car_minimum_current_a` | 6 | EV start/stop hysteresis threshold. |
| `use_marstek_battery` | `true` | Set to `false` when no Marstek battery power is available; P1 alone is then used. |

Keep these fixed control constants together. Amperage floors and ceilings remain user-adjustable Home Assistant helpers; site-specific IDs belong in the mapping block in `packages/easee_charging_entities.yaml`.

**Finding your device ID**: in Home Assistant go to *Settings → Devices & Services → Easee*, open your charger device, and copy the device ID from the URL into `input_text.easee_site_charger_device_id`.

### Central site mapping

Edit only the `input_text` site-mapping block near the start of `packages/easee_charging_entities.yaml` when adapting the setup to another home. These mapping helpers are created from YAML; no manual helper setup is needed. They hold integration-provided IDs, while template sensors expose stable internal entities so automations and the dashboard do not repeat home-specific entity IDs. The weekly Schedule helper is the only UI-created exception.

| Mapping helper | Value to configure |
|---|---|
| `input_text.easee_site_charger_device_id` | Easee device ID used by `easee.set_circuit_dynamic_limit`. |
| `input_text.easee_site_charger_status_entity` | Source Easee charger-status entity. |
| `input_text.easee_site_charger_power_entity` | Source Easee charger-power entity; wrapper normalizes to kW and rounds to two decimals. It omits `device_class: power` so Home Assistant preserves kW instead of converting the display to W. |
| `input_text.easee_site_charger_session_energy_entity` | Source Easee session-energy entity; wrapper normalizes to kWh and rounds to one decimal place; the source sensor remains unchanged. |
| `input_text.easee_site_p1_power_entity` | Source P1 instantaneous import/export power entity in W. |
| `input_text.easee_site_marstek_power_1_entity` / `input_text.easee_site_marstek_power_2_entity` | Power entities for the two Marstek meter plugs, in W. |
| `input_text.easee_site_shelly_device_id` | Device ID reported by the Shelly `shelly.click` event. |
| `input_text.easee_site_shelly_output_0_entity` / `_1_entity` | Shelly output switch entities used for the mode LEDs. |

Unavailable or non-numeric power sources make the corresponding internal sensor unavailable. The controller then notifies and skips the charger write instead of assuming missing power is zero.

---

## Configuration layout

The Easee setup uses Home Assistant [packages](https://www.home-assistant.io/docs/configuration/packages/) to keep the feature together while making each file's YAML domain clear from its name:

| File | Purpose |
|---|---|
| `configuration.yaml` | Copy/paste snippet for enabling the `packages/` directory; merge it into your server's existing file, do not replace that full file. |
| `packages/easee_charging_entities.yaml` | Central site mapping, Easee/Marstek template sensors, and charging helpers. |
| `packages/easee_mode_scripts.yaml` | Scripts that select the Easee charging modes. |
| `packages/easee_charging_controller_automations.yaml` | Settings initialization, the 10-second controller, and disconnect reset automations. |
| `packages/easee_mode_controls_automations.yaml` | Shelly button/LED and mobile mode-selection automations. |
| `automations.yaml` | Standard automation list include for unrelated or standalone automations. |
| `ui.yaml` | Lovelace card with mode buttons, stable internal charger sensors, schedule, and editable charging settings. Paste into a manual card. |

Merge the snippet in this repository's `configuration.yaml` into your server's existing `configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

If `homeassistant:` already exists, add `packages:` under that section instead of creating a second root key. Keep your existing `automation: !include automations.yaml`, `script: !include scripts.yaml`, and `scene: !include scenes.yaml` entries; package automations and scripts are merged alongside those includes. Home Assistant merges list-based package domains such as `automation` and `template`; entity-keyed helpers and scripts must have unique IDs.

The main configuration can keep its existing solar/PV `template:` list. The Easee entities package defines one `template:` key, including the combined `sensor.marstek_power_import`; Home Assistant merges that list with the main configuration. Do not duplicate the Easee or Marstek template entities in the main configuration.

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

1. Copy the `packages` folder into your Home Assistant configuration directory and merge the package loader above into your existing `configuration.yaml`.
2. Remove the old Easee `input_text`, `input_number`, `input_boolean`, `input_select`, inline `script`, and Easee/Marstek template definitions from the server's `configuration.yaml`; keep unrelated integrations and solar/PV template sensors. The package now provides the combined Marstek power sensor.
3. Remove the seven Easee automations from the server's existing `automations.yaml` to avoid loading duplicate automation IDs. Keep any unrelated automations there; the repository's `automations.yaml` contains `[]` as a replacement when there are no other entries.
4. Update the package's YAML-defined `input_text` site-mapping values for the Easee device ID, source entities, and Shelly ID/entities.
5. In **Settings → Devices & Services → Helpers**, create the **Easee Charging Schedule** helper with entity ID `schedule.easee_charging_schedule` and configure weekday/weekend blocks.
6. Ensure each phone runs the Home Assistant Companion App and has a Mobile App `device_tracker` that reports `home`; the automation discovers these devices automatically.
7. Before reloading Home Assistant or enabling the new automations, stop/disable Node-RED's Easee writes. This is a direct replacement; do not run both writers together.
8. Check the Home Assistant configuration, restart, and review persistent notifications and automation traces. The initialization automation seeds the six amperage settings once on first setup; later user changes are preserved. The new outside-schedule helper defaults to its 0 A minimum.
9. Add the card in `ui.yaml` to a Lovelace dashboard (Edit dashboard → Add card → Manual → paste YAML).
10. **Disable the Easee schedule** in the Easee app (or set it to always allow charging; the HA automation manages limits through the dynamic current limit API).

## Rollback

The Node-RED flow is intentionally absent from this branch; recover it from the backup branch if a rollback is needed. Before restoring or enabling any previous controller, first disable the HA charging-controller and disconnect-reset automations. Never leave two controllers writing to Easee.

---

## How solar + battery control works

The HA controller runs every 10 seconds and reads P1 power (grid), the Marstek battery power sensor, the Home Assistant setpoint helper, schedule state, and amperage settings. `use_marstek_battery` defaults to `true` in the controller constants; if set to `false`, the controller uses 0 W for battery power instead. Its combined-power calculation is:

### P1 Power (grid)
- **Positive** = the house is importing from the grid
- **Negative** = the house is exporting to the grid (solar surplus)

### Battery Power (Marstek)
- **Positive** = batteries are charging (consuming household power)
- **Negative** = batteries are discharging (supplying household power)

### Combined Net Power
```
netPower = P1 − Battery
```

This interpretation means:
- P1 = −500W (exporting) + Battery = +300W (charging) → netPower = −800W (strong export signal → increase charger)
- P1 = +500W (importing) + Battery = −300W (discharging) → netPower = +800W (strong import signal → decrease charger)

### Adjustment Logic

Every 10 seconds, the controller uses the **setpoint helper** (`input_number.easee_dynamic_current`)—what we commanded last cycle—together with the latest P1 and Marstek readings.

It calculates the ideal adjustment:

```
netPower = p1Power − marstek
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
