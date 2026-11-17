# Supported Behavior

This page describes the behavior of the current Home Assistant runtime without the control formulas. For those details, see [Algorithm and data flow](algorithm.md). For setup and configuration, see the [installation guide](installation.md).

## Charging modes

| Mode | Current behavior |
|---|---|
| **Default** | Normal operation. The weekly charging schedule selects which minimum-current setting applies. Live household-power feedback can still increase charging outside a schedule block when surplus is available. |
| **Boost** | Requests the configured Boost current limit without following the schedule or solar-balancing target. |
| **Solar only** | Follows live household-power readings and uses its own minimum and maximum current settings. The minimum should remain at 0 A when the intent is to avoid imposing a grid-powered charging floor. |

Boost and Solar only are session modes: after a stable disconnect, the system returns to Default and clears the local and charger current limits.

## Important current-runtime boundaries

- The weekly schedule is **not currently a hard off-window** in Default mode. It selects the inside- or outside-schedule minimum; it does not prevent solar-following behavior outside the schedule. In particular, the default outside-schedule minimum is 0 A, so the controller can still start charging from surplus outside scheduled blocks.
- A nonzero minimum of at least the vehicle's 6 A start threshold is enforced as a floor and can cause grid import when household surplus is insufficient.
- Solar only uses live feedback, not the Open-Meteo forecast. With a 0 A minimum it does not force a positive current floor, but the controller's periodic, ramp-limited response means this implementation should not be treated as a strict zero-grid-import guarantee during sudden changes.
- The tariff and solar adapters feed a read-only planner observation, but planner results do not change the live charging limit.

The hard schedule window for no-target operation and the strict Solar-only no-grid guarantee are target behaviors in the [migration plan](smart-charging-migration-plan.md) and [charging-mode ADR](adr/ADR-004-charging-mode-contract.md); they must not be assumed to be active until implemented and validated.

## Planner observation

While a Smart session is active, Home Assistant combines the session, vehicle/site settings, normalized tariff intervals, and solar forecast, then records the planner result in `sensor.easee_smart_charging_plan`. The sensor updates on session changes, forecast updates, and every 15 minutes; its A state is the current interval's planned whole-amp target current, while attributes contain status, inputs, source metadata, errors, and the full envelope with allocated kWh, target current, estimated power, and planned active window. For a small allocation below the EV start-current rate, the plan uses the start-current setpoint for a shorter duration. With no active session its `plan_status` is `no_session` and its state is unknown.

The planner spreads equally priced energy over available time to reduce the charging current, while retaining cheaper forecast solar and grid opportunities. Actual costs and grid peaks can differ from the forecast.

This entity is read-only observation, not a charging control. The planned current and duration are estimates for the interval; the charger session-energy counter tracks actual delivered AC kWh since the session baseline, and planned energy is not counted as delivered. The planner uses the latest forecast but does not compare actual PV with forecast in Step 4A. Its history is available in Home Assistant and Developer Tools; it is not shown on the end-user dashboard and it does not write to Easee. The existing charging controller remains the sole Easee writer.

## Charging schedule and settings

The UI-created `schedule.easee_charging_schedule` provides weekly blocks. In Default mode, `input_number.easee_inside_schedule_min_a` applies while the schedule is on and `input_number.easee_outside_schedule_min_a` applies while it is off. The remaining amperage helpers set the Default solar cap, Boost limit, and Solar-only minimum and maximum.

The three YAML-defined tariff schedules are separate from the weekly charging schedule. They provide peak, off-peak, and super-off-peak bands to the tariff adapter; they do not currently constrain the live controller.

## Controls and notifications

- The Lovelace card provides mode buttons, charging settings, session inputs, and status.
- A configured Shelly Pro 2 can toggle Solar only and Boost with its two buttons. Its two outputs indicate those modes; both outputs are off in Default.
- When a car connects, Companion App phones whose device trackers are `home` receive Default, Boost, and Solar-only actions and a link to the dashboard session form. The first valid response is applied while the car remains connected. If no eligible phone is home, nobody responds within 24 hours, or the car disconnects first, the mode is unchanged.
- Running the mode-choice automation manually sends a 10-minute test notification and does not change the mode. Old mode-choice notifications are cleared on Home Assistant startup.

## Manual session form

The Smart Charging Session form collects a vehicle, starting SoC, target SoC, and departure time.

- Start rejects incomplete or invalid values, or a disconnected charger, with a persistent notification and does not arm a session.
- A valid Start sets the session-active flag and returns the charging mode to Default. The entered values are saved with the session.
- Start snapshots the charger session-energy counter so the planner counts only energy delivered after the manual starting SoC was entered.
- Departure is kept at minute precision, with seconds set to `00`; correcting seconds alone does not disarm a session.
- The read-only `binary_sensor.easee_smart_session_active` reports whether a session is active.
- Stop clears the session flag, resets start SoC to 0%, target SoC to 100%, and departure to the current local date/time, then returns the mode to Default. The departure is no longer in the future, so a new future departure must be entered before the next Start.
- The edit-invalidation automation disarms an active session when a watched input changes. Stop and start again after changing session values, site supply, charger mode, or the selected profile.
- A stable disconnect also clears the session flags.

The supported vehicle profiles are the VW ID.3 and Peugeot e-Expert. The selected AC ceiling is read from the profile entry for the chosen site supply and Easee charger mode; see [Algorithm and data flow](algorithm.md). The UI selector records the mode configured on the charger but does not change that hardware setting.

## Missing or invalid control inputs

The live controller validates the charger mapping, power readings, current setpoint, schedule state, and mode-specific settings before it writes a new current limit. If a required value is unavailable or invalid, it posts a persistent notification and skips that update rather than substituting a guessed value. The previously applied charger limit may remain until a valid update or disconnect reset.

## Related documentation

- [Installation guide](installation.md)
- [Algorithm and data flow](algorithm.md)
- [Smart-charging migration plan](smart-charging-migration-plan.md)
