# Algorithm and Data Flow

This document describes the live feedback controller, input adapters, and target planner.

For user-visible behavior, see [Supported behavior](supported-behavior.md). For setup, see the [installation guide](installation.md).

## Live controller

The `easee_home_assistant_charging_controller` automation runs every 10 seconds and after relevant startup or charger-state events. It only acts after the charger has remained in a connected/active state for 10 seconds. Its required inputs are the configured charger device ID, P1 power, aggregate home-battery power (unless disabled in the controller constants), the current setpoint, charger current limit, and valid settings for the selected mode.

### Power signals and target

- P1 power is in watts: positive means importing from the grid; negative means exporting.
- Aggregate home-battery power is in watts: positive means charging; negative means discharging.
- `use_home_batteries` is `true` by default. When enabled, the controller computes:

```text
net_power_w = p1_power_w - home_batteries_power_w
```

The controller aims for `target_net_power_w = -100 W`. When `use_home_batteries` is set to `false`, the battery term is treated as 0 W and control uses P1 alone. The power error is converted to an ideal current correction using `phase_voltage_v = 230 V`. Corrections smaller than 1 A are ignored; other corrections are rounded to whole amps and limited to at most 1 A per 10-second cycle. The last commanded value, stored in `input_number.easee_dynamic_current`, is the starting point for the next cycle.

These are control-loop tuning values and are separate from the vehicle's configured AC ceiling.

### Mode limits and EV-minimum hysteresis

| Mode | Lower bound | Upper bound |
|---|---|---|
| Default | Inside-schedule minimum when `schedule.easee_charging_schedule` is on; outside-schedule minimum otherwise | Default solar maximum, but never below the selected floor |
| Boost | Not used for feedback balancing | Configured Boost maximum, applied directly |
| Solar only | Configured Solar-only minimum | Configured Solar-only maximum |

The configured car-start threshold is 6 A. A selected floor at or above that threshold is enforced even when the feedback correction points lower, so it can require grid import.

When the applicable floor is below 6 A:

- If the charger is off, it starts only when the ideal correction can support at least 6 A.
- If it is already charging, a proposed 1-5 A target is held at 6 A. It stops when the unrounded target reaches zero or below.
- At the default target and voltage, the off-to-on threshold corresponds to about 1,480 W of net export (`-100 W - 6 A * 230 V`).

The controller writes the resulting limit through `easee.set_circuit_dynamic_limit` and saves the command as the next setpoint. If a required value fails validation, it emits a persistent notification and performs no new limit write.

After the charger remains outside the active states for 10 seconds, the disconnect-reset automation returns the mode to Default, sets the local setpoint to 0 A, and sends a 0 A limit to Easee when the charger device ID is available.

Selecting Default through its mode script sets the local setpoint helper to 6 A before the next controller cycle.

## Vehicle AC-ceiling lookup

The vehicle profile in `packages/easee_installation_inputs.yaml` stores usable capacity and explicit AC ceilings for each supported combination of site supply and Easee charger mode. The controller does not derive these ceilings from phase counts. The read-only `sensor.easee_site_electrical_system` supplies the installation's static electrical system, while `input_select.easee_site_charger_mode` selects the profile entry exposed as `sensor.easee_selected_vehicle_maximum_ac_power`.

| Vehicle | Usable capacity | 3x220 V, 1-phase | 3x220 V, Automatic | 3x220 V, 3-phase | 3x400 V + N, 1-phase | 3x400 V + N, Automatic | 3x400 V + N, 3-phase |
|---|---:|---:|---:|---:|---:|---:|---:|
| VW ID.3 | 58 kWh | 7.0 kW | 7.9 kW | Not configured | 7.4 kW | 11 kW | 11 kW |
| Peugeot e-Expert | 68 kWh | 7.0 kW | Not applicable | Not configured | 7.4 kW | 11 kW | 11 kW |

On 3x220 V, `Automatic` uses the reported observed ceiling for the ID.3 and is unavailable for the e-Expert; 3-phase remains unconfigured for both. On 3x400 V + N, both profiles use 7.4 kW in 1-phase and 11 kW in Automatic or 3-phase. Other unsupported combinations are stored as null, so the selected-vehicle sensor becomes unavailable rather than showing an inferred value. The charger-mode selector records the mode currently configured on the Easee; changing the Home Assistant selector does not change the charger's physical setting.

## Tariff adapter

`script.easee_get_normalized_tariff_intervals` combines the three YAML-defined tariff schedules with six directly configured ENGIE price sources (import and export for each band). It returns provider-neutral 15-minute intervals and can be called with a `response_variable`.

The adapter:

- Accepts EUR/kWh or common cent/kWh units and normalizes prices to EUR/kWh.
- Requires all six source values to be available, numeric, supported-unit, timestamped, and no older than 48 hours.
- Requires exactly one of peak, off-peak, or super-off-peak to match each interval.
- Uses the Home Assistant timezone to evaluate schedule blocks; the intended site timezone is `Europe/Brussels`.
- Rejects invalid ranges and requests longer than seven days. The start defaults to now and the end defaults to the session departure helper.
- Returns source timestamps and explicit errors. Invalid input produces `unavailable` with no usable interval list.

The weekly charging schedule is not one of these tariff bands. The planner-observation script calls this adapter, but the live controller does not read tariff data.

## Solar forecast adapter

`packages/easee_smart_charging_logic.yaml` requests `minutely_15.global_tilted_irradiance_instant` from Open-Meteo using the coordinates of `zone.home`, a 20-degree tilt, a 45-degree azimuth, the `Europe/Brussels` timezone, and 288 requested 15-minute samples (about 72 hours). This uses instantaneous tilted irradiance rather than the hourly value averaged over the preceding hour.

The REST sensor refreshes every 15 minutes with a 20-second request timeout. Its state is the number of returned samples (the current request asks for 288, shown as `samples`). The normalized sensor state is the returned coverage horizon in hours (for example, 72 hours); its `intervals` attribute contains timestamped irradiance values in `W/m²`. The adapter uses valid returned data as best effort without a manual native-resolution verification flag or a separate status sensor. The normalized sensor is unavailable when the payload is missing, malformed, stale, has unsupported units, or lacks 15-minute timestamp spacing; evenly spaced timestamps are not treated as proof of native model resolution.

The adapter normalizes irradiance intervals for the target planner; forecast values do not connect directly to the live current controller.

## Target planner

`script.easee_plan_charging_energy` accepts one `planner_input` mapping and returns a deterministic 15-minute energy envelope. It is stateless: every call recomputes from the supplied measured energy and current inputs.

The request includes:

- `now_utc` and `departure_utc` timestamps.
- `usable_capacity_kwh`, `start_soc_percent`, and `target_soc_percent` from the selected vehicle/session.
- `measured_ac_energy_delivered_kwh`, actual charger-delivered AC energy since the manual Smart session was armed; the session-start counter baseline excludes energy delivered beforehand, and planned energy is never treated as delivered.
- `maximum_ac_power_kw` for the selected vehicle, supply, and charger mode.
- `charging_efficiency_percent` and `energy_reserve_kwh` from the static installation inputs. The efficiency models AC energy delivered to the EV versus energy stored in its traction battery, including onboard-charger and vehicle charging losses; it does not describe home-battery inverter losses. The energy reserve is an extra EV battery-side target margin, not reserve capacity in the home's batteries.
- `pv_capacity_kwp` and `pv_inverter_limit_kw` from the site installation inputs.
- The normalized `tariff` response and `solar` forecast, including availability, units, timestamps, freshness limits, and contiguous intervals.

The initial installer-tunable assumptions are 90% EV AC-to-battery efficiency and a 1.0 kWh EV target-energy margin. At 90% efficiency, 1 kWh of measured AC delivery contributes an estimated 0.9 kWh to the car battery, so the planner divides the remaining battery-energy goal by 0.90 when calculating required AC energy. The 1.0 kWh margin is added to the battery energy needed to reach the requested SoC, allowing the plan to charge beyond that target by up to 1.0 kWh stored energy; it is capped at the EV battery's remaining capacity, so the plan never exceeds 100% SoC. If the target is already met at session start, the planner returns `target_met` without adding the margin. The margin must fit before departure; no separate time buffer is currently applied.

For each overlapping tariff/solar interval, the planner estimates gross PV power as `min(pv_capacity_kwp × irradiance_w_m2 / 1000, pv_inverter_limit_kw)`, then caps its estimated contribution at the vehicle's AC ceiling. It ranks the interval using the resulting weighted price:

```text
solar_fraction = min(estimated_pv_kw / maximum_ac_power_kw, 1)
effective_price = import_price × (1 - solar_fraction) + injection_price × solar_fraction
```

This makes solar's opportunity cost depend on the normalized injection price instead of a manually selected weight. The forecast represents gross generation, not household surplus; household-load history is unavailable, so the score is only a best-effort opportunity estimate. The live P1 and aggregate home-battery controller remain authoritative for real-time power balance.

An armed target session may use intervals outside the weekly charging schedule, as defined by the migration policy; the planner therefore ranks all covered intervals through departure. No-target weekly schedule behavior remains separate from this planner.

Results use `ready`, `target_met`, `infeasible`, or `unavailable` status. A ready result gives each interval's maximum and allocated AC energy, priority rank, import/injection rates, estimated solar fraction, and effective price. An infeasible result has no usable envelope and reports the unmet battery energy; stale, malformed, missing, or non-contiguous inputs return `unavailable` with explicit errors.

## Planner observation

`script.easee_evaluate_smart_session_plan` assembles an active session from the manual session helpers and selected vehicle profile, reads the installed site limits, invokes the normalized tariff adapter, and passes the normalized solar-forecast sensor attributes into the planner. At Smart-session Start, the mapped charger session-energy counter is saved in `input_text.easee_session_energy_baseline_kwh`; the planner receives the current counter minus that baseline. An unavailable or decreasing counter is invalid, so pre-arm energy is never silently counted against the manual starting SoC.

The trigger-based `sensor.easee_smart_charging_plan` evaluates on Home Assistant startup, session start/stop, normalized forecast updates, and every 15 minutes. Its state is the first/current interval's allocated AC energy in kWh (0 when the target is met); its attributes preserve the planner status, source timestamps and metadata, input snapshot, errors, and complete energy envelope. The sensor is for Home Assistant history and Developer Tools, is not added to Lovelace, and does not issue or trigger an Easee write. The existing controller remains the only Easee writer until a separately accepted live-integration phase consumes planner output.

## Session validation boundary

The Start script validates the selected supported vehicle, PV capacity and inverter values, configured vehicle AC ceiling for the selected supply and charger mode, SoC range/order, future departure, and connected charger status. On success it records an active session and returns the mode to Default.

## Related documentation

- [Supported behavior](supported-behavior.md)
- [Installation guide](installation.md)
- [Smart-charging migration plan](smart-charging-migration-plan.md)
- [ADR-012: Use Open-Meteo as a best-effort forecast](adr/ADR-012-best-effort-open-meteo-forecast.md)
- [ADR-015: Implement the energy planner in YAML/Jinja](adr/ADR-015-offline-yaml-energy-planner.md)
- [ADR-016: Observe real planner output before live control](adr/ADR-016-observe-planner-before-live-control.md)
