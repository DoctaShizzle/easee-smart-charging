# Installation Guide

This guide deploys the Home Assistant packages, configures the site-specific inputs, and checks that the entities load. For user-visible behavior, see [Supported behavior](supported-behavior.md); for control calculations and adapter contracts, see [Algorithm and data flow](algorithm.md).

## Requirements and safety

- Home Assistant with the Easee integration and the `easee.set_circuit_dynamic_limit` action.
- The Easee, P1 meter, and (if used) aggregate home-battery entities available in Home Assistant.
- A Shelly Pro 2 and Home Assistant Companion App devices only if you want the optional physical controls and phone notifications.
- A valid `zone.home` location if you want the Open-Meteo adapter to return a forecast.

Disable the Easee built-in schedule or set it to always allow charging; Home Assistant manages the dynamic current limit. Before enabling this setup, disable any previous Node-RED or duplicate Home Assistant Easee controller. Do not run competing control systems against the same charger.

## 1. Load the packages

Copy this repository's `packages` directory into your Home Assistant configuration directory. Merge the package loader in [`configuration.yaml`](../configuration.yaml) into your existing server configuration:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

If `homeassistant:` already exists, add `packages:` under that section instead of adding a second root key. Keep your existing `automation: !include automations.yaml`, `script: !include scripts.yaml`, and `scene: !include scenes.yaml` entries. Do not replace the full server configuration with this repository's small `configuration.yaml` snippet, and do not duplicate the Easee template entities in the main configuration.

Home Assistant merges package automation and template lists. Keep entity IDs unique across packages and any existing configuration.

## 2. Configure installation inputs

Edit the site-specific mappings and static installation values in `packages/easee_installation_inputs.yaml`. Source mappings are represented by YAML-defined `input_text` entities unless noted otherwise.

| Entity or setting | What to configure |
|---|---|
| `input_text.easee_site_charger_device_id` | Easee device ID used by `easee.set_circuit_dynamic_limit`. Find it under **Settings -> Devices & Services -> Easee**, open the charger device, and copy the device ID from its URL. |
| `input_text.easee_site_charger_status_entity` | Source entity reporting the charger's connection status. |
| `input_text.easee_site_charger_power_entity` | Source charger-power entity in W or kW. |
| `input_text.easee_site_charger_session_energy_entity` | Source session-energy entity in Wh or kWh. |
| `input_text.easee_site_p1_power_entity` | P1 meter's instantaneous import/export power entity in W. Positive means importing; negative means exporting. |
| `input_text.easee_site_home_batteries_power_entity` | One aggregate home-battery power entity in W. Positive means charging; negative means discharging. The current package assumes `sensor.home_batteries_power_import`; replace it if your aggregate sensor uses a different entity ID. |
| `input_text.easee_site_shelly_device_id` | Shelly device ID included in `shelly.click` events. |
| `input_text.easee_site_shelly_output_0_entity` / `input_text.easee_site_shelly_output_1_entity` | Shelly output switch entities used for the Solar-only and Boost indicators. |
| `sensor.easee_site_electrical_system` | Set the template sensor's static YAML state to `3x220 V` or `3x400 V + N` to match the installed supply. This read-only sensor is not shown on the dashboard. |
| `input_select.easee_site_charger_mode` | Select the mode currently configured on the Easee charger: `1-phase`, `Automatic`, or `3-phase`. This selector informs the vehicle ceiling lookup; it does not change the physical charger setting. |
| `input_select.easee_session_vehicle` | Select the vehicle profile used for the current session. Add a selector option and a matching profile row together when adding a supported vehicle. |

The listed helpers and entity mappings are already defined by the packages; do not recreate them in the UI.

### Current limits, PV values, and vehicle profiles

The installation package currently defines a 32 A maximum charger current, a 6 A minimum EV start current, and the site's electrical system as static template-sensor values. Change these values in YAML if the installation differs.

PV capacity, inverter limit, household base load, and planner assumptions are YAML-only values in the attributes of `sensor.easee_installation_defaults`:

| Attribute | Current value | Exposed read-only sensor |
|---|---:|---|
| `site_pv_capacity_kwp` | 9 kWp | `sensor.easee_site_pv_capacity` |
| `site_pv_inverter_limit_kw` | 8 kW | `sensor.easee_site_pv_inverter_limit` |
| `site_household_base_load_w` | 400 W | `sensor.easee_site_household_base_load` |
| `planner_ev_ac_to_battery_efficiency_percent` | 90% initial estimate | `sensor.easee_planner_charging_efficiency` |
| `planner_ev_target_energy_margin_kwh` | 0 kWh | `sensor.easee_planner_energy_reserve` |

The efficiency estimates how much of the AC energy delivered to the car is stored in the EV traction battery after onboard-charger and vehicle charging losses; it is not home-battery DC/AC conversion efficiency. At 90%, each 1 kWh measured at the charger contributes an estimated 0.9 kWh to the car battery.

The 1 kWh margin is extra energy stored in the EV battery above the requested target SoC, not a reserve for the home's batteries. It makes the planner aim up to 1 kWh beyond the requested battery-energy increase, but the goal is capped at 100% SoC. Both settings are installer-tunable estimates.

The same defaults sensor contains the vehicle profile table. Each profile stores `usable_capacity_kwh` and `max_ac_power_kw_by_supply_and_charger_mode`; no phase-based ceiling is calculated. The current supported ceilings are:

| Vehicle | 3x220 V, 1-phase | 3x220 V, Automatic | 3x220 V, 3-phase | 3x400 V + N, 1-phase | 3x400 V + N, Automatic | 3x400 V + N, 3-phase |
|---|---:|---:|---:|---:|---:|---:|
| VW ID.3 | 7.0 kW | 7.9 kW | Not configured | 7.4 kW | 11 kW | 11 kW |
| Peugeot e-Expert | 7.0 kW | Not applicable | Not configured | 7.4 kW | 11 kW | 11 kW |

The values are direct profile inputs for the vehicle, site supply, and Easee mode; update them if those installation conditions change. On 3x400 V + N, both profiles use 7.4 kW in 1-phase and 11 kW in Automatic or 3-phase. On the current 3x220 V supply, the e-Expert must use 1-phase; Automatic is not applicable and 3-phase is unconfigured for both vehicles. A null/unconfigured combination makes `sensor.easee_selected_vehicle_maximum_ac_power` unavailable, and session validation will reject that combination rather than estimating a ceiling.

### Adjustable current settings

The six UI-adjustable amperage helpers are seeded once from `sensor.easee_installation_defaults` by the controller package. Their current first-setup defaults are:

| Helper | Range | First-setup default |
|---|---:|---:|
| `input_number.easee_inside_schedule_min_a` | 0-32 A | 6 A |
| `input_number.easee_outside_schedule_min_a` | 0-32 A | 0 A |
| `input_number.easee_solar_max_a` | 0-32 A | 32 A |
| `input_number.easee_boost_max_a` | 0-32 A | 32 A |
| `input_number.easee_solar_only_min_a` | 0-32 A | 0 A |
| `input_number.easee_solar_only_max_a` | 0-32 A | 32 A |

`input_boolean.easee_charging_settings_initialized` prevents the initializer from overwriting later UI changes. If this marker is already on during an upgrade and a helper is new or renamed, set that helper's desired value manually. A nonzero minimum of at least 6 A is a hard floor and may draw grid power.

## 3. Create the weekly charging schedule

In **Settings -> Devices & Services -> Helpers**, create one Schedule helper named **Easee Charging Schedule** with entity ID `schedule.easee_charging_schedule`. Configure its weekday and weekend time blocks in the weekly editor. It is the only schedule helper created in the UI; the tariff schedules are loaded from YAML.

Set Home Assistant's timezone to `Europe/Brussels`. The tariff adapter evaluates its schedule blocks in the Home Assistant timezone.

The three static tariff schedule entities are:

| Entity | Weekday blocks | Weekend blocks |
|---|---|---|
| `schedule.easee_tariff_peak` | 07:00-11:00, 17:00-22:00 | None |
| `schedule.easee_tariff_off_peak` | 00:00-01:00, 11:00-17:00, 22:00-end of day | 00:00-01:00, 07:00-11:00, 17:00-end of day |
| `schedule.easee_tariff_super_off_peak` | 01:00-07:00 | 01:00-07:00, 11:00-17:00 |

These tariff bands are fixed YAML policy and are separate from the editable weekly charging schedule.
The read-only `sensor.easee_current_tariff` reports the active band and is unavailable unless exactly one tariff schedule is active.

## 4. Configure ENGIE and Open-Meteo sources

### ENGIE prices

Edit the six import/export source entity IDs directly in `packages/easee_tariff_adapter.yaml`; they are not configured through installation mapping helpers. Each source must be numeric, timestamped, no older than 48 hours, and use EUR/kWh or a supported cent/kWh unit. The adapter exposes the result through `script.easee_get_normalized_tariff_intervals`. The source integration's actual update cadence is not assumed.

### Solar forecast

The REST sensor reads latitude and longitude from `zone.home`; ensure the Home Assistant zone has the correct location and that the server uses `Europe/Brussels`. The adapter requests instantaneous tilted irradiance at 15-minute intervals.

After loading the package, inspect `sensor.easee_normalized_solar_forecast` and `sensor.easee_open_meteo_raw_solar_forecast`. The normalized sensor shows the returned coverage in hours (for example, 72 hours); the raw sensor shows the sample count (for example, 288 samples). Check the actual start, end, and horizon for `zone.home`; use the returned forecast as best effort without manually verifying native model resolution.

The tariff and forecast adapters feed a read-only planner observation. It is not connected to the live charging controller; the existing controller remains the sole Easee writer.

### Planner observation

After loading the planner package, `sensor.easee_smart_charging_plan` has the current interval's phase-aware whole-amp target current as its state in A. Its attributes retain planner status, inputs, source metadata, errors, and the full envelope with allocated AC energy, exact required current, target current/power, and planned active duration/start/end for each slot. Small allocations below the EV start-current rate use the minimum current for a shorter planned duration. It evaluates on session start/stop, normalized forecast updates, and every 15 minutes while a Smart session is active. Inspect it in Home Assistant Developer Tools or History; it is intentionally not added to the Lovelace card and remains read-only in Step 4A.

The Start script snapshots `sensor.easee_charger_integrated_energy` in `input_text.easee_session_energy_baseline_kwh` and initializes the restorable `input_text.easee_session_energy_checkpoint`. Confirm that the mapped charger power reports valid W or kW (Start requires a numeric reading; a steady value is fine) and that the integral updates every 10 seconds. `sensor.easee_session_estimated_battery_energy` integrates subsequent AC energy at the configured efficiency and corrects it on changed Easee session-counter readings. The counter is assumed battery-side and approximately current on arrival; both assumptions are unverified, and delayed reports can lower or raise the estimate. Counter resets preserve the estimate, duplicate reports do not reset integration, and missing reports leave power integration running. Accumulated cost continues using the raw integral independently.

Before deploying this change, stop any existing Smart session. After Home Assistant's configuration check and a restart, arm a new session to initialize its checkpoint, entering the car's SoC as read at the actual arming time rather than before any earlier charging. During the test, compare the car's SoC with `estimated_soc_percent` on `sensor.easee_session_estimated_battery_energy` in Developer Tools. Its `checkpoint` records the last counter, matching integral, corrected battery anchor, and last correction; the active plan's inputs also retain battery energy and its AC equivalent. Copy those attributes before Stop. A reset of the raw integral below its Start baseline still returns Smart control to the weekly schedule.

With a connected car and no active session, use the two dashboard sliders to preview a proposed target SoC and later departure. Confirm the feasibility/cost preview changes with each control; Arm revalidates and accepts the current proposal only if the plan is ready or the target is already met. A proposal beyond available tariff or solar coverage must report unavailable, not feasible.

The accumulated cost estimate uses `sensor.p1_meter_power_import_energy_import` and `sensor.p1_meter_power_import_energy_export`. Confirm both entities exist, report numeric cumulative energy in Wh or kWh, and have recent reports. The estimate samples every 15 minutes; a briefly unavailable or stale reading skips that sample, while counter decreases or no usable sample for over 45 minutes invalidate it. It attributes net whole-home P1 flow above the YAML household base load to the EV approximately, so it is not an exact EV bill and excludes the Belgian capacity tariff. Forward cost is a forecast using PV surplus above the household base load and does not guarantee that surplus.

For the Step 4A observation period, confirm that an active session produces a usable plan with current tariff and forecast metadata, that target current, planned duration, and energy allocations are plausible for both full and partial intervals, that remaining and accumulated cost labels are clear, and that history refreshes over several days. The observer does not apply the plan to Easee; do not connect it to live control until the user accepts the history.

## 5. Configure phone and Shelly controls (optional)

For mode-choice notifications, each phone should run the Home Assistant Companion App, allow notifications, disable aggressive battery restrictions for the app, and have a Mobile App `device_tracker` that reports `home`. The automation discovers eligible phones; it does not require phone IDs in its YAML.

For physical controls, configure the Shelly device ID and two output entity IDs in the installation package. The Shelly integration must emit `shelly.click` events for the configured device.

## 6. Add the dashboard

Open a Lovelace dashboard, choose **Edit dashboard -> Add card -> Manual**, and paste the contents of [`ui.yaml`](../ui.yaml). The card provides mode controls, charger readings, amperage settings, the weekly schedule, session inputs, vehicle AC limit, and site configuration. Tariff and forecast adapter entities are implementation details and are not displayed on the end-user card; inspect them through Home Assistant Developer Tools when validating the adapters.

The session SoC, boolean, mode, datetime, and internal energy-baseline helpers are already defined in `packages/easee_charging_entities.yaml`; do not create them separately in the UI.

## 7. Validate the deployment

1. Run Home Assistant's configuration check, then restart or reload packages as appropriate.
2. Review logs and persistent notifications. Confirm the package entities, three tariff schedules, session scripts, and forecast sensors exist.
3. Confirm exactly one active Easee control setup is operating and that no legacy Node-RED writer remains enabled. Inspect a fresh trace for `easee_home_assistant_charging_controller`.
4. Confirm the mapped charger, P1, and aggregate home-battery values are numeric and use the units/sign conventions documented above. For cost tracking, confirm both supplied cumulative P1 entities report Wh/kWh and recent timestamps.
5. On a 3x220 V site, confirm the selected AC limit matches the selected vehicle/mode: 7.0 kW for either vehicle in 1-phase, 7.9 kW for the ID.3 in Automatic, and unavailable for the e-Expert in Automatic or either vehicle in the unconfigured 3-phase mode. Confirm the PV sensors show the configured values.
6. Confirm all six tariff sources are available and fresh, and that `script.easee_get_normalized_tariff_intervals` loads.
7. Wait for a forecast refresh, inspect its status and actual horizon, and keep native-resolution verification off unless established.
8. Test feasible and infeasible slider proposals, explicit Arm acceptance, cost display, home-phone notifications, and the connected/disconnected/unavailable dashboard states described in [Supported behavior](supported-behavior.md). Arm revalidates but still does not apply target charging to Easee.
9. During Step 4A, inspect `sensor.easee_smart_charging_plan` in History over several days and verify it remains read-only. The baseline controller remains the sole Easee writer.

If a required live-control input is invalid, the controller reports it and skips a new charger write rather than using a default reading.

## Package map

| File | Responsibility |
|---|---|
| `configuration.yaml` | Package-loader snippet to merge into the server configuration. |
| `packages/easee_installation_inputs.yaml` | Site mappings, electrical-system, charger-mode and vehicle selectors, amperage helpers/defaults, current limits, PV values, and vehicle profiles. |
| `packages/easee_charging_entities.yaml` | Session helpers, internal energy-baseline helper, runtime mode and boolean helpers, and stable source wrappers. |
| `packages/easee_mode_scripts.yaml` | Scripts that select the charging modes. |
| `packages/easee_charging_controller_automations.yaml` | Live controller, disconnect reset, and one-time amperage initialization. |
| `packages/easee_mode_controls_automations.yaml` | Shelly controls, mode LEDs, and Companion App mode-choice notifications. |
| `packages/easee_tariff_adapter.yaml` | YAML tariff schedules, direct ENGIE source IDs, and normalized tariff response script. |
| `packages/easee_smart_charging_logic.yaml` | Vehicle AC ceiling, session lifecycle, PV validation, and Open-Meteo forecast logic. |
| `packages/easee_charging_planner.yaml` | Target-session energy planner, read-only input assembly, and planner-history sensor. |
| `automations.yaml` | Standard list include for unrelated or standalone automations; keep the existing server include. |
| `ui.yaml` | Manual Lovelace card. |
