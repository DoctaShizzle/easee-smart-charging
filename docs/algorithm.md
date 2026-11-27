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
| Default | Inside-schedule minimum when `schedule.easee_charging_schedule` is on; outside-schedule minimum otherwise. During an armed Smart session, the Smart control floor replaces the schedule minimum (see [Smart-session control](#smart-session-control)). | Default solar maximum, but never below the selected floor; 0 A once a Smart-session target is reached |
| Boost | Not used for feedback balancing | Configured Boost maximum, applied directly |
| Solar only | Configured Solar-only minimum | Configured Solar-only maximum |

The configured car-start threshold is 6 A. A selected floor at or above that threshold is enforced even when the feedback correction points lower, so it can require grid import.

When the applicable floor is below 6 A:

- If the charger is off, it starts only when the ideal correction can support at least 6 A.
- If it is already charging, a proposed 1-5 A target is held at 6 A. It stops when the unrounded target reaches zero or below.
- At the default target and voltage, the off-to-on threshold corresponds to about 1,480 W of net export (`-100 W - 6 A * 230 V`).

The controller writes the resulting limit through `easee.set_circuit_dynamic_limit` only when it differs from the last value sent (`input_number.easee_circuit_limit_sent`), on startup, settings, or charger-status triggers, and on the first cycle of every 5th minute (`refresh_interval_min`). The refresh restores the limit if a charger restart has reset Easee's dynamic circuit current. The calculated limit is always saved as the next setpoint. If a required value fails validation, the controller emits a persistent notification and performs no new limit write.

After the charger reports an inactive status for 10 seconds, the disconnect-reset automation returns the mode to Default and sets the local setpoint to 0 A. An unknown or unavailable status does not count, so the mode restored after a Home Assistant restart is kept while the Easee integration loads. When the charger device ID is available, it also sends a 0 A limit to Easee and records that limit as sent.

Selecting Default through its mode script sets the local setpoint helper to 6 A before the next controller cycle.

## Vehicle AC-ceiling lookup

The vehicle profile in `packages/easee_installation_inputs.yaml` stores usable capacity and explicit AC ceilings for each supported combination of site supply and Easee charger mode. The controller does not derive these ceilings from phase counts. The read-only `sensor.easee_site_electrical_system` supplies the installation's static electrical system, while `input_select.easee_site_charger_mode` selects the profile entry exposed as `sensor.easee_selected_vehicle_maximum_ac_power`.

| Vehicle | Usable capacity | 3x220 V, 1-phase | 3x220 V, Automatic | 3x220 V, 3-phase | 3x400 V + N, 1-phase | 3x400 V + N, Automatic | 3x400 V + N, 3-phase |
|---|---:|---:|---:|---:|---:|---:|---:|
| VW ID.3 | 58 kWh | 7.0 kW | 7.9 kW | Not configured | 7.4 kW | 11 kW | 11 kW |
| Peugeot e-Expert | 68 kWh | 7.0 kW | Not applicable | Not configured | 7.4 kW | 11 kW | 11 kW |

On 3x220 V, `Automatic` uses the reported observed ceiling for the ID.3 and is unavailable for the e-Expert; 3-phase remains unconfigured for both. On 3x400 V + N, both profiles use 7.4 kW in 1-phase and 11 kW in Automatic or 3-phase. Other unsupported combinations are stored as null, so the selected-vehicle sensor becomes unavailable rather than showing an inferred value. The charger-mode selector records the mode currently configured on the Easee; changing the Home Assistant selector does not change the charger's physical setting.

The selected-vehicle profile sensor keeps the vehicle name in its state and exposes the full JSON profile in its `profile` attribute, avoiding Home Assistant's 255-character state limit. The AC-ceiling lookup and planner read that attribute.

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

The planner trims calculation whitespace before returning its mapping so multi-day evaluations fit Home Assistant's 262,144-character template-output limit; this preserves every slot and its allocation rather than truncating the forecast horizon.

### Input contract

`planner_input` is a mapping with the following required fields. Invalid or missing required data fails closed with `status: unavailable` and an explanatory `errors` list.

| Field | Type/unit | Meaning and validation |
|---|---|---|
| `now_utc` | UTC timestamp | Evaluation time; must be a valid timestamp. |
| `departure_utc` | UTC timestamp | Session deadline; must be later than `now_utc`. |
| `usable_capacity_kwh` | kWh | Usable EV battery capacity; must be positive. |
| `start_soc_percent` | % | Manually recorded session starting SoC; must be 0–100%. |
| `target_soc_percent` | % | Requested departure SoC; must be 0–100%. If already met, the planner returns `target_met`. |
| `measured_ac_energy_delivered_kwh` | kWh AC / AC-equivalent | Delivered AC energy; the active-session adapter supplies corrected battery energy divided by efficiency to retain the stateless planner's AC contract without applying losses twice. Planned energy is never counted as delivered. Must be non-negative. |
| `maximum_ac_power_kw` | kW AC | Configured AC power ceiling for the selected vehicle, site supply, and Easee charger mode; must be positive. |
| `charging_phase_count` | Phases | Number of active charging phases from the selected vehicle/supply/mode profile; must be 1, 2, or 3. Automatic mode uses the highest supported phase count for that combination. |
| `phase_voltage_v` | V | Nominal per-phase voltage used for AC power/current conversion; currently 230 V, matching the live controller. |
| `minimum_charging_current_a` | A | Positive EV charging-start threshold; the planner rounds it up to a whole amp and uses it as the minimum setpoint for positive allocations. |
| `maximum_charging_current_a` | A | Positive installed charger current limit; the planner rounds it down to a whole amp. Together with phase count and voltage, it caps effective AC power and every setpoint. |
| `charging_efficiency_percent` | % | Estimated share of charger-delivered AC energy stored in the EV traction battery; must be greater than 0% and at most 100%. It does not describe home-battery inverter losses. |
| `energy_reserve_kwh` | kWh battery | Extra EV battery-side target margin; must be non-negative and is capped at the EV's remaining capacity. It is not reserve capacity in the home's batteries. |
| `pv_capacity_kwp` | kWp | Installed PV array capacity; must be positive. |
| `pv_inverter_limit_kw` | kW | Maximum PV inverter output; must be positive. |
| `household_base_load_kw` | kW | Constant household consumption that forecast PV covers before the EV; must be non-negative. |
| `tariff` | Normalized mapping | Must be ready and available, use `EUR/kWh` and 15-minute intervals, and contain fresh source metadata and contiguous interval data through departure. |
| `solar` | Normalized mapping | Must be available, use `W/m²` and 15-minute intervals, have a fresh source timestamp, and contain contiguous interval data covering the session. |

The normalized `tariff` mapping has these relevant members:

| Member | Required data |
|---|---|
| `status`, `available` | `ready` and `true`. |
| `unit`, `interval_minutes` | `EUR/kWh` and `15`. |
| `source_max_age_seconds` | Positive freshness limit no greater than 172,800 seconds (48 hours). |
| `source_metadata` | Source records for peak, off-peak, and super-off-peak import and export prices. Each source timestamp and reported age must be valid and within the limit. |
| `errors` | Empty list; any adapter error makes the planner unavailable. |
| `intervals[]` | Non-empty, ordered, contiguous intervals covering `now_utc` through `departure_utc`. Each interval supplies `start_utc`, `end_utc`, `rate_band`, `import_price_eur_per_kwh`, and `export_price_eur_per_kwh`; durations may not exceed 15 minutes. |

The normalized `solar` mapping has these relevant members:

| Member | Required data |
|---|---|
| `available` | `true`. |
| `interval_minutes`, `irradiance_unit` | `15` and `W/m²`. |
| `source_max_age_seconds` | Positive freshness limit no greater than 1,800 seconds (30 minutes); `source_updated_at_utc` must be valid, not in the future, and within this limit. |
| `intervals[]` | Non-empty, ordered, contiguous, UTC-aligned 15-minute intervals covering `now_utc` through `departure_utc`. Each interval supplies `start_utc`, `end_utc`, and a numeric, non-negative `global_tilted_irradiance_instant_w_m2`. |

The initial installer-tunable assumptions are 90% EV AC-to-battery efficiency and a 0 kWh EV target-energy margin. At 90% efficiency, 1 kWh of measured AC delivery contributes an estimated 0.9 kWh to the car battery, so the planner divides the remaining battery-energy goal by 0.90 when calculating required AC energy. A configured margin is added to the battery energy needed to reach the requested SoC; it is capped at the EV battery's remaining capacity, so the plan never exceeds 100% SoC. If the target is already met at session start, the planner returns `target_met` without adding the margin. The margin must fit before departure; no separate time buffer is currently applied.

For each overlapping tariff/solar interval, the planner estimates gross PV power as `min(pv_capacity_kwp × irradiance_w_m2 / 1000, pv_inverter_limit_kw)` and EV-available surplus as `max(gross_pv_kw - household_base_load_kw, 0)`, capped by the effective vehicle/site AC ceiling. When the injection price does not exceed the import price, it assigns the forecast surplus energy within the slot to the injection price and the remaining slot capacity to the import price. Cheaper energy is allocated first.

When several energy portions have the same price, the planner spreads the remaining energy over their available durations to reduce charging current. It keeps cheaper allocations intact, then uses adjacent whole-amp levels where possible and assigns additional energy to lower-surplus slots first to reduce unnecessary short sunny charging windows. When surplus is equal, later slots receive whole-amp upgrades first. This tie-break does not model ramping or guarantee fewer transitions. If the average is below the EV minimum, the plan uses that minimum for shorter windows. Partial first and last intervals use their actual available duration.

If an injection price exceeds the import price, solar must still be consumed before grid energy in the same interval. The planner treats that interval as one portion at its full-power weighted price instead of incorrectly allocating its grid portion first; this is an approximation, not a guarantee of the cheapest possible schedule for inverted prices. For reference, the full-power score is:

```text
solar_fraction = min(estimated_pv_surplus_kw / effective_max_ac_kw, 1)
effective_price = import_price × (1 - solar_fraction) + injection_price × solar_fraction
```

The forecast surplus subtracts only the constant household base load; variable household demand, home-battery behavior, and actual solar generation can still change the cost, and the pricing portions assume the available slot duration rather than exact whole-amp active windows. The plan does not calculate the Belgian capacity tariff or guarantee a particular grid peak; the live P1 and aggregate home-battery controller remain authoritative for real-time power balance.

For slot capacity and current calculations, the effective AC power ceiling is the lower of the configured vehicle ceiling and `floor(maximum_charging_current_a) × charging_phase_count × phase_voltage_v / 1000`. This keeps the energy envelope within the installed charger's settable whole-amp limit. For each allocated slot, the plan derives an integer current target and the active time needed at that setpoint:

```text
required_current_a = allowed_energy_kwh × 3,600,000
                     / (slot_duration_seconds × charging_phase_count × phase_voltage_v)
target_current_a = 0, when allowed_energy_kwh is 0
target_current_a = min(floor(maximum_charging_current_a),
                       max(ceil(minimum_charging_current_a), ceil(required_current_a)))
target_power_kw = min(target_current_a × charging_phase_count × phase_voltage_v / 1000,
                      effective_max_ac_kw)
planned_active_duration_seconds = round(allowed_energy_kwh × 3,600 / target_power_kw, 3)
planned_charge_start_utc = start_utc
planned_charge_end_utc = min(end_utc, start_utc + planned_active_duration_seconds)
```

`required_current_a` is retained to three decimal places for diagnosis. `target_current_a` is the whole-amp current limit the plan calls for during that slot; it is zero when no energy is allocated. For positive allocations it is rounded up and raised to the EV start-current threshold, then capped at the installed current limit. The duration is shortened as needed so a 6 A (or other minimum) target does not run for the whole interval when its allocation is smaller than the energy that current could deliver. The start/end window also uses the actual overlap duration for a partial current interval. The end timestamp is displayed to whole-second precision; the duration attribute retains milliseconds. These durations are planning estimates, so a future controller must stop or replan from measured delivery if actual charging power differs or live solar feedback raises current.

An armed target session may use intervals outside the weekly charging schedule, as defined by the migration policy; the planner therefore considers all covered intervals through departure. No-target weekly schedule behavior remains separate from this planner.

### Planner output contract

The `script.easee_plan_charging_energy` response contains all of the following fields:

| Field | Type/unit | Meaning |
|---|---|---|
| `status` | Enum | `ready` means the target fits and an allocation is returned; `target_met` means no further energy is needed; `infeasible` means the target does not fit before departure at the configured power ceiling; `unavailable` means required input validation failed. |
| `available` | Boolean | `true` for `ready` and `target_met`; `false` for `infeasible` and `unavailable`. |
| `energy_unit` | String | `kWh AC`; the envelope and AC-energy totals use charger-delivered energy. Fields explicitly named `*_battery_energy_kwh` are battery-side. |
| `current_unit` | String | `A`; per-slot current fields use amperes. |
| `target_battery_energy_kwh` | kWh battery | Battery-side energy goal, including the configured margin and capped at the EV's physical capacity. |
| `remaining_battery_energy_kwh` | kWh battery | Battery-side energy still needed after accounting for measured AC delivery and charging efficiency. |
| `required_ac_energy_kwh` | kWh AC | AC energy still required to supply the remaining battery-side goal at the configured efficiency. |
| `max_plannable_ac_energy_kwh` | kWh AC | Sum of the maximum AC energy available across the tariff intervals before departure, including partial intervals and the site-current cap. |
| `unmet_battery_energy_kwh` | kWh battery | Battery-side target energy that cannot fit in the available horizon; zero when the target is met or feasible. |
| `energy_envelope` | Array | Chronologically ordered interval allocations for `ready` and maximum-delivery best effort for `infeasible`; empty for `target_met` or `unavailable`. |
| `errors` | Array of strings | Empty when the inputs are valid; contains explicit validation/source errors when the planner is `unavailable`. |

Each `energy_envelope` entry contains:

| Field | Type/unit | Meaning |
|---|---|---|
| `start_utc`, `end_utc` | UTC timestamps | Start and end of the tariff interval overlapping the session horizon; the first or last interval may be partial. |
| `slot_duration_seconds` | Seconds | Actual duration of the interval overlap available for this plan; partial intervals use only their remaining time. |
| `rate_band` | Enum | `peak`, `off_peak`, or `super_off_peak`. |
| `maximum_energy_kwh` | kWh AC | Slot capacity at the effective vehicle/site AC power ceiling for the slot's duration. |
| `allowed_energy_kwh` | kWh AC | Energy allocated to this slot. It may be less than the maximum or zero; it is an energy budget, not an Easee command. |
| `priority_rank` | Positive integer | Diagnostic rank by the full-power weighted price; it is not the allocation order because solar and grid portions can have different marginal prices. |
| `required_current_a` | A | Calculated average current corresponding to `allowed_energy_kwh` over this slot, before whole-amp and minimum-start-current adjustments; rounded to 0.001 A. |
| `target_current_a` | A | Whole-amp current limit the plan calls for in this slot; zero for no allocation, otherwise the rounded-up required current with the EV start-current minimum applied and capped at the site maximum. |
| `target_power_kw` | kW | Estimated AC power at `target_current_a`, capped by the vehicle and site power limits. |
| `planned_active_duration_seconds` | Seconds | Estimated time at `target_current_a` / `target_power_kw` needed to deliver `allowed_energy_kwh`; rounding to a whole amp or the EV minimum can make it shorter than the slot. |
| `planned_charge_start_utc`, `planned_charge_end_utc` | UTC timestamps or null | Planned active window within this slot. Both are null when `allowed_energy_kwh` is zero. The end timestamp is formatted to whole seconds. |
| `import_price_eur_per_kwh` | EUR/kWh | Normalized import price for the slot. |
| `export_price_eur_per_kwh` | EUR/kWh | Normalized export/injection price used as solar's opportunity cost. |
| `estimated_pv_power_kw` | kW | Forecast-derived gross PV power estimate, capped by the inverter limit. |
| `estimated_pv_surplus_kw` | kW | `estimated_pv_power_kw` minus the household base load, floored at 0; used for the solar fraction and solar energy. |
| `estimated_solar_fraction` | Fraction, 0–1 | Estimated share of the vehicle's maximum AC charging power that PV surplus could cover. |
| `effective_price_eur_per_kwh` | EUR/kWh | Full-power weighted import/export price used for diagnostic ranking and as the interval price when injection exceeds import; it is not the actual cost of the selected target. |
| `estimated_solar_energy_kwh` | kWh AC | Portion of the allocation the forecast assumes can be supplied by PV surplus; variable household load and battery behavior are not known. |
| `estimated_grid_energy_kwh` | kWh AC | Remaining allocated energy after the PV-surplus estimate. |
| `estimated_grid_cost_eur` | EUR | `estimated_grid_energy_kwh × import_price_eur_per_kwh`. |
| `estimated_forgone_export_eur` | EUR | `estimated_solar_energy_kwh × export_price_eur_per_kwh`; this is an opportunity cost, not a grid bill. |
| `estimated_net_cost_eur` | EUR | Sum of estimated grid expenditure and forgone export value. It is a forecast, not an all-in bill. |

The Step 4A sensor state is the first/current slot's `target_current_a` in A (0 when the target is met). Its attributes retain the target current, allocated AC energy, estimated power, and planned active window for every slot. The target is the whole-amp floor that the live controller applies during an armed Smart session; live surplus feedback may raise it. The planner already handles partial interval time, partial energy allocations, and the EV minimum-current threshold by shortening the planned active window.

## Planner observation

`script.easee_evaluate_smart_session_plan` assembles an active session from the manual session helpers and selected vehicle profile, reads the installed site limits, invokes the normalized tariff adapter, and passes the normalized solar-forecast sensor attributes into the planner. Home Assistant's integral sensor `sensor.easee_charger_integrated_energy` integrates charger power using the left rule and updates at least every 10 seconds while its source is valid. Start captures its value in `input_text.easee_session_energy_baseline_kwh` and initializes `input_text.easee_session_energy_checkpoint` with zero battery energy and the current Easee counter. `sensor.easee_session_estimated_battery_energy` adds subsequent power-integral increments multiplied by charging efficiency to its corrected battery-energy anchor.

For this installation, Easee's session counter is assumed to represent battery-side energy; this is an explicitly unverified assumption for a real charging-session test, not a verified Easee API guarantee. Each changed numeric counter reading replaces the battery energy estimated since the previous counter update with the counter's increment, without applying efficiency to that increment, then reanchors at the current power integral. The reading is treated as approximately current when received because its measurement timestamp is unavailable; delayed readings can therefore temporarily lower or raise the estimate. Energy already present at Smart Start is not counted again. A counter decrease preserves the live estimate and starts a new counter segment; if Start had no numeric counter, the first numeric report only establishes a baseline. Duplicate reports do not reanchor. The checkpoint restores across Home Assistant restarts, and unavailable counter readings do not overwrite it. While power is unavailable the integral pauses; a subsequent counter increment can correct the estimate, but unreported energy remains unknown. The raw power integral remains unchanged and is still used for accumulated cost sampling. An integral reset below the Start baseline still invalidates tracking.

The session departure helper is normalized to the selected local minute, with seconds `00`, after edits and restoration. Start validation, planner observation, and the tariff adapter's default departure also use that minute; an explicitly supplied tariff-adapter end time retains its seconds. Stop resets the helper to the current local minute.

The queued `automation.easee_evaluate_smart_charging_plan` evaluates on Home Assistant startup, session start/stop, normalized forecast updates, counter-checkpoint corrections, and every 15 minutes. It publishes each result in an `easee_smart_charging_plan_evaluated` event so overlapping refreshes are not dropped by trigger-based template actions. `sensor.easee_smart_charging_plan` records that result: its state is the first/current interval's planned whole-amp target (0 when the target is met); its attributes preserve the session start time, planner status, source timestamps and metadata, input snapshot, errors, and complete energy/current/window envelope. Infeasible plans retain a best-effort envelope and cost estimate without becoming eligible for Arm. The sensor remains read-only; the live controller consumes it through the Smart-session control decision below.

Step 4A recalculates from the latest forecast and measured charger-delivered energy, but does not compare actual PV generation with forecast; the 15-minute replan with measured energy corrects for that deviation.

## Smart-session control

`sensor.easee_smart_charging_control` reevaluates every minute and whenever the session, target latch, departure, plan, corrected battery energy, or energy validity changes. It accepts only a plan evaluated after the session started (as recorded in `input_datetime.easee_session_started_at`, which survives restarts) and within the last 20 minutes, and produces one decision in its state with `floor_a`, `reason`, and current-slot energy attributes:

| State | Condition | Default-mode effect |
|---|---|---|
| `inactive` | No Smart session | Schedule floor, as before |
| `target_reached` | Latched target, a current `target_met` plan, or corrected battery energy reaching a current plan's battery goal | 0 A, including solar surplus, until unplug or Stop |
| `planned` | Current `ready` plan with a slot covering now | Slot `target_current_a` as the floor until the slot's allocation is measured, then 0 A |
| `infeasible` | Current `infeasible` plan | Floor at `ceil(kW × 1000 / (phases × voltage))`, capped at the site maximum, matching the planner's full-slot current |
| `fallback` | Missing, stale, earlier-session, or unavailable plan; invalid/reset energy counter; no covering slot; departure passed | Schedule floor; the target is not guaranteed |

For the first envelope slot, which starts at the plan's evaluation time, delivered AC-equivalent energy is `corrected battery energy / efficiency − measured_ac_energy_delivered_kwh` from the plan inputs, clamped to zero after a downward correction. A later slot can apply only briefly before the next quarter-hour replan, so its allocation is used as-is. Reaching the current plan's battery goal pauses charging immediately without waiting for another planner evaluation. The controller keeps its feedback, ramp, solar cap, and EV-minimum hysteresis: measured surplus can raise the current above the floor, and a floor of 0 A leaves surplus-only charging. Boost and Solar only ignore the Smart decision. A rounded-up current limit may permit power slightly above the configured kW profile; actual power is limited by the vehicle and installation, not by this rounded conversion.

Notifications and lifecycle automations:

- **Target reached:** sets `input_boolean.easee_smart_session_target_reached` and notifies phones at home. The latch keeps charging paused even if a later replan no longer reports `target_met`. The latch clears whenever the session starts or ends.
- **Infeasible:** after 1 minute, notifies that the target cannot be reached and charging runs at the reported maximum.
- **Fallback:** after 2 minutes (except a passed departure), raises the `easee_smart_plan_fallback` persistent notification and a phone notification. The persistent notification is dismissed when the plan is followed or the target is reached.
- **Departure:** at the departure time, an active session whose target was not reached is stopped through `script.easee_stop_smart_session` with `reason: departure`, which reports the final cost estimate. A reached target remains paused until unplug or Stop.

## Proposed plans and cost estimates

The dashboard edits the proposal through template `number` sliders whose bounds follow other entities. `number.easee_proposed_target_soc` (1% steps) starts at start SoC + 1% (capped at 100%) and stores its value in `input_number.easee_session_proposed_target_soc_percent`, which writes directly into the entered `input_number.easee_session_target_soc_percent` while no session is active; entering a target updates the slider. An automation also raises a stored proposal that falls below start SoC + 1% when start SoC is raised afterwards.

`number.easee_proposed_departure_delay` stores whole-hour offsets as minutes in `input_number.easee_session_departure_delay_minutes`. The zero-delay reference is `input_datetime.easee_session_departure_reference`, not the moving displayed departure. The queued `automation.easee_sync_session_departure_delay` writes reference plus delay into `input_datetime.easee_session_departure` immediately, so the displayed time is the proposed time and no separate Proposed departure sensor is needed. Manual departure edits establish a new reference and reset the delay to zero; startup similarly uses the displayed departure as a new reference. SoC edits leave it unchanged. The slider can move both ways between the reference and the last whole hour covered by the solar forecast, capped at 24 hours after the reference. Forecast changes clamp both the stored delay and displayed departure when necessary; missing forecast coverage still makes the planner fail closed.

The proposal sensor reevaluates when either control or relevant inputs change: the queued `automation.easee_evaluate_smart_charging_proposal` runs the evaluation and publishes the result in an `easee_smart_charging_proposal_evaluated` event, which `sensor.easee_smart_charging_proposal` reads. Trigger-based template actions run in single mode and would drop a refresh that arrives during an evaluation, for example when the derived vehicle-profile sensor settles just after a vehicle is selected. The shared evaluation, planner, and tariff scripts are also queued, so concurrent proposal, observer, and Arm calls wait instead of being rejected. Preview status, costs, and Arm all use the displayed session departure without adding the offset again. Pressing Arm is explicit acceptance: the script re-runs the planner and accepts only `ready`/`target_met`. An infeasible or unavailable plan does not arm.

The proposal's forward estimate sums the planner's per-slot grid expenditure and forgone export value. Its solar split uses forecast PV surplus above the household base load, capped by the planned allocation, and does not account for variable household consumption or home-battery behavior. The grid estimate is therefore not guaranteed, and the sum excludes the Belgian capacity tariff.

`sensor.easee_session_estimated_cost` accumulates a separate, approximate session estimate from integrated charger power and the P1 cumulative import/export counters. The implementation accepts P1 units of Wh or kWh, samples every 15 minutes, checks that P1 meter updates are no older than 30 minutes, and applies fresh normalized tariff prices to each sampled interval. For each sample it estimates grid-supplied EV energy as:

```text
household_base_kwh = household_base_load_w / 1000 × sample_interval_hours
estimated_grid_kwh = clamp(P1_import_delta_kwh - P1_export_delta_kwh - household_base_kwh,
                           0, charger_delivered_delta_kwh)
estimated_solar_kwh = charger_delivered_delta_kwh - estimated_grid_kwh
estimated_cost = estimated_grid_kwh × sampled_import_price
               + estimated_solar_kwh × sampled_export_price
```

This net-home-flow attribution is only a rough estimate: the base-load deduction removes the constant household share, but variable household demand and the home battery still affect P1, and charger-energy precision and provider tariff updates may not align with sample boundaries. An unavailable or negative base load also invalidates the estimate. Counter decreases, unsupported units, and no usable meter and tariff sample for over 45 minutes invalidate the running estimate; a briefly missing or stale reading or price only skips that sample, and the next valid sample covers the whole interval. No missing interval is treated as free. A new session is required to restart tracking. The status helper and persistent notification explain unavailable estimates. Stop reports the estimate when valid and states that target attainment is not measured. Neither estimate is an exact EV bill.

## Session validation boundary

The Start script validates the selected supported vehicle, PV capacity and inverter values, configured vehicle AC ceiling for the selected supply and charger mode, SoC range/order, future departure, and connected charger status. It re-evaluates the proposed plan immediately before acceptance and refuses to arm an infeasible or unavailable proposal. On success it records an active session and returns the mode to Default.

Arm is shown only when the charger is confirmed connected and no Smart session is active. Stop is shown only for an active session and is hidden when the charger is definitively disconnected; if charger status becomes unavailable during an active session, Stop remains available for recovery. Arm and Stop notifications go to Mobile App devices whose trackers are home.

## Related documentation

- [Supported behavior](supported-behavior.md)
- [Installation guide](installation.md)
- [Smart-charging migration plan](smart-charging-migration-plan.md)
- [ADR-012: Use Open-Meteo as a best-effort forecast](adr/ADR-012-best-effort-open-meteo-forecast.md)
- [ADR-015: Implement the energy planner in YAML/Jinja](adr/ADR-015-offline-yaml-energy-planner.md)
- [ADR-016: Observe real planner output before live control](adr/ADR-016-observe-planner-before-live-control.md)
- [ADR-017: Include phase-aware minimum-current floors in Step 4A](adr/ADR-017-phase-aware-minimum-current-floor.md)
- [ADR-018: Plan settable current targets and active durations in Step 4A](adr/ADR-018-plan-current-targets-and-durations-in-step-4a.md)
- [ADR-019: Spread equal-price charging over available time](adr/ADR-019-spread-equal-price-charging.md)
