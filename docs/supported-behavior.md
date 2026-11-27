# Supported Behavior

This page describes the behavior of the current Home Assistant runtime without the control formulas. For those details, see [Algorithm and data flow](algorithm.md). For setup and configuration, see the [installation guide](installation.md).

The Proposed plan section also shows **Estimated peak EV grid power** beside the forecast costs. This is the highest planned active charging rate minus forecast PV surplus (after household base load), floored at zero. It can help assess potential capacity-tariff impact, but is not a prediction of the billed monthly peak: it excludes other household loads and home-battery activity and is not a quarter-hour average. Partial-slot charging still uses its active charging rate. It shows zero when the target is already met. The forecast cost and peak rows are hidden while the plan is infeasible, unavailable, or past its departure. The capacity tariff itself is not calculated or included in the forecast total.

## Charging modes

| Mode | Current behavior |
|---|---|
| **Default** | Normal operation. The weekly charging schedule selects which minimum-current setting applies. Live household-power feedback can still increase charging outside a schedule block when surplus is available. An armed Smart session replaces the schedule minimum with its plan (see [Smart session control](#smart-session-control)). |
| **Boost** | Requests the configured Boost current limit without following the schedule or solar-balancing target. |
| **Solar only** | Follows live household-power readings and uses its own minimum and maximum current settings. The minimum should remain at 0 A when the intent is to avoid imposing a grid-powered charging floor. |

Boost and Solar only are session modes: after a stable disconnect, the system returns to Default and clears the local and charger current limits. The selected mode is restored after a Home Assistant restart; an unknown or unavailable charger status does not count as a disconnect.

## Important current-runtime boundaries

- The weekly schedule is **not currently a hard off-window** in Default mode. It selects the inside- or outside-schedule minimum; it does not prevent solar-following behavior outside the schedule. In particular, the default outside-schedule minimum is 0 A, so the controller can still start charging from surplus outside scheduled blocks.
- A nonzero minimum of at least the vehicle's 6 A start threshold is enforced as a floor and can cause grid import when household surplus is insufficient.
- Solar only uses live feedback, not the Open-Meteo forecast. With a 0 A minimum it does not force a positive current floor, but the controller's periodic, ramp-limited response means this implementation should not be treated as a strict zero-grid-import guarantee during sudden changes.
- An armed Smart session steers Default mode only. Boost and Solar only ignore the plan while selected.

The hard schedule window for no-target operation and the strict Solar-only no-grid guarantee are target behaviors in the [migration plan](smart-charging-migration-plan.md) and [charging-mode ADR](adr/ADR-004-charging-mode-contract.md); they must not be assumed to be active until implemented and validated.

## Planner observation

While a Smart session is active, Home Assistant combines the session, vehicle/site settings, normalized tariff intervals, and solar forecast, then records the planner result in `sensor.easee_smart_charging_plan`. The sensor updates on session changes, forecast updates, and every 15 minutes; its A state is the current interval's planned whole-amp target current, while attributes contain status, inputs, source metadata, errors, and the full envelope with allocated kWh, target current, estimated power, planned active window, and forecast grid/export cost components. For a small allocation below the EV start-current rate, the plan uses the start-current setpoint for a shorter duration. With no active session its `plan_status` is `no_session` and its state is unknown.

The planner spreads equally priced energy over available time to reduce the charging current, while retaining cheaper forecast solar and grid opportunities. Actual costs and grid peaks can differ from the forecast.

The planner itself makes no charging decisions. The planned current and duration are estimates for the interval; integrated charger power estimates delivered AC kWh since the session baseline, and planned energy is not counted as delivered. Each 15-minute replan uses the latest forecast and estimated delivery. An infeasible plan retains a maximum-delivery envelope and estimated cost, clearly labeled best effort. The plan's history is available in Home Assistant and Developer Tools. The existing charging controller remains the sole Easee writer.

## Smart session control

While a Smart session is armed and the mode is Default, the controller follows the plan instead of the weekly schedule. The dashboard explains the current decision:

- **Following plan:** during a planned slot, the current is held at least at the slot's planned current until that slot's energy has been delivered. Extra solar surplus can still raise it. Outside planned slots, only solar surplus charges the car.
- **Target reached:** all charging, including solar, pauses until the car is unplugged or **Stop Smart Session** is pressed. Phones at home are notified.
- **Target not reachable:** phones are notified and the car charges at its maximum until departure.
- **Using the weekly schedule:** if the plan is missing, outdated, or unusable, the schedule applies and the target is not guaranteed. A notification appears if this lasts 2 minutes.
- **Departure:** if the target has not been reached at the departure time, the session stops automatically and the usual Stop notification reports the estimated cost.

Selecting Boost or Solar only keeps the session armed but overrides the plan while selected, and hides the Smart Charging Session card (including Stop) until Default is selected again. The card is also hidden while the charger reports `disconnected` (no car plugged in); other statuses, including unavailable, keep it visible. An armed session survives a Home Assistant restart: the session flag, inputs, energy baseline, start time, and cost samples are restored, and a departure that passed during the restart stops the session at startup.

The battery-energy estimate uses power integration at the configured efficiency between Easee counter updates. Each changed reading corrects that estimate immediately under the unverified assumption that Easee session energy is battery-side and approximately current when received. Delayed readings can move the estimate down or up; resets preserve tracked energy, and duplicate reports do not discard ongoing integration. Reaching the estimated battery goal pauses Default-mode charging without waiting for the next 15-minute plan. Actual car SoC is not measured; accumulated cost stays based on the separate raw AC integral.

## Proposed plans and cost estimates

The proposal also refreshes when the selected vehicle profile or its calculated AC limit changes, including when those sensors become ready after startup; moving a slider is not required to clear an initialization-related warning.

The two proposal slider rows disable the more-info tap action so releasing a drag outside the slider does not open the entity dialog.

When a car is connected and no Smart session is active, the dashboard shows a proposed target-SoC slider and a departure-delay slider. Both write directly into the displayed session inputs and update `sensor.easee_smart_charging_proposal` with feasibility and separate estimated grid cost and forgone export value. The target slider starts just above start SoC and is kept at least 1% above it. The delay slider moves in whole hours from a stored reference departure, up to 24 hours or the last whole hour covered by the solar forecast, whichever comes first. Moving it back toward 0 h reverses the delay without compounding previous edits. Manually editing Session Departure establishes a new reference and resets the delay to 0 h; restarting Home Assistant also resets the reference to the displayed departure. There is no separate Proposed departure row. Requests beyond the validated tariff/solar horizon are unavailable rather than treated as feasible. The preview shows the plan status as a green (ready or already met), red (not reachable, or departure in the past), or orange (unavailable) alert with one readable reason; a past departure gets its own `departure_passed` status instead of the planner's cascading input errors. Arm revalidates the displayed departure without adding the delay again and refuses to start unless the plan is feasible or already met.

Forward cost is a forecast using PV surplus above the configured household base load, not a promise of grid-free charging or an exact bill. `sensor.easee_session_estimated_cost` shows the approximate accumulated session estimate and separates grid expenditure from forgone export value in its attributes. It uses charger-delivered energy and net changes in whole-home P1 import/export counters, minus the household base load for each sample. The estimate can still be affected by variable household demand and the home battery; it excludes the Belgian capacity tariff. The cost status helper and persistent notification identify unsupported meter units, counter decreases, or no usable meter and tariff sample for over 45 minutes. A briefly unavailable or stale reading (for example while integrations load after a restart) skips that sample, and the next valid sample covers the interval. Otherwise the accumulated estimate becomes unavailable rather than silently treating missing energy as free. A new session is required to restart tracking. While a session is active, the Smart Charging Session card shows the remaining grid cost, forgone export value and total from the active plan, plus the accumulated estimate and tracking status, as normal rows. An unavailable charger status is shown as an orange alert.

## Charging schedule and settings

The UI-created `schedule.easee_charging_schedule` provides weekly blocks. In Default mode, `input_number.easee_inside_schedule_min_a` applies while the schedule is on and `input_number.easee_outside_schedule_min_a` applies while it is off. The remaining amperage helpers set the Default solar cap, Boost limit, and Solar-only minimum and maximum.

The three YAML-defined tariff schedules are separate from the weekly charging schedule. They provide peak, off-peak, and super-off-peak bands to the tariff adapter; they do not currently constrain the live controller.

## Controls and notifications

- The Lovelace card provides mode buttons, charging settings, session inputs, and status.
- A configured Shelly Pro 2 can toggle Solar only and Boost with its two buttons. Its two outputs indicate those modes; both outputs are off in Default.
- When a car connects, Companion App phones whose device trackers are `home` receive Default, Boost, and Solar-only actions and a link to the dashboard session form. The first valid response is applied while the car remains connected. If no eligible phone is home, nobody responds within 24 hours, or the car disconnects first, the mode is unchanged.
- Running the mode-choice automation manually sends a 10-minute test notification and does not change the mode. Old mode-choice notifications are cleared on Home Assistant startup.
- Arm and Stop send session target and available cost details to the same eligible phones at home. An unreachable proposal sends a dashboard link; the sliders replace separate Eco/Balance/Max choices.
- Arm is hidden unless the charger is confirmed connected and the session is inactive. Stop is shown only during an active session and hidden on a confirmed disconnect; if charger status becomes unavailable during an active session, Stop remains as a recovery action.

## Manual session form

The Smart Charging Session form collects a vehicle, starting SoC, target SoC, and departure time. The proposal sliders can lower the target SoC or delay departure before accepting the plan.

- While a session is active, the dashboard displays the vehicle, starting SoC, target SoC, and departure as read-only values. Stop the session to edit them there; edits through other Home Assistant controls can still disarm the session.
- Start revalidates the current proposal against the planner. Incomplete values, a disconnected charger, an infeasible target, or unavailable planner inputs produce a notification and do not arm a session.
- A feasible Start copies the selected proposal into the session target/departure helpers, sets the session-active flag, returns the charging mode to Default, and sends a phone notification with the target and forecast cost components.
- Start snapshots integrated charger power so the planner estimates energy delivered after the manual starting SoC was entered. Easee session-counter resets and brief power-reading gaps do not interrupt tracking; only a reset of the integral itself ends energy tracking for that session and returns Smart control to the weekly schedule.
- Departure is kept at minute precision, with seconds set to `00`; correcting seconds alone does not disarm a session.
- The read-only `binary_sensor.easee_smart_session_active` reports whether a session is active.
- Stop samples and reports the available cost estimate, clears the session flag, resets start SoC to 0%, target SoC to 100%, and departure to the current local date/time, then returns the mode to Default. The departure is no longer in the future, so a new future departure must be entered before the next Start. Reaching the requested SoC is not measured by this integration.
- The edit-invalidation automation disarms an active session when a watched input changes. Stop and start again after changing session values, site supply, charger mode, or the selected profile.
- After a confirmed disconnect lasts 10 seconds, an active session is cleared and phones at home receive the Stop cost-estimate notification identifying the unplug. The final estimate may be unavailable if meter data is missing or reset. Other stable inactive charger statuses still clear the session without an unplug notification. An unknown or unavailable charger status (for example while the Easee integration loads after a restart) keeps the session; an unplug during that time is handled once the status reports again.

The supported vehicle profiles are the VW ID.3 and Peugeot e-Expert. The selected AC ceiling is read from the profile entry for the chosen site supply and Easee charger mode; see [Algorithm and data flow](algorithm.md). The UI selector records the mode configured on the charger but does not change that hardware setting.

## Missing or invalid control inputs

The live controller validates the charger mapping, power readings, current setpoint, schedule state, and mode-specific settings before it writes a new current limit. If a required value is unavailable or invalid, it posts a persistent notification and skips that update rather than substituting a guessed value. The previously applied charger limit may remain until a valid update or disconnect reset.

## Related documentation

- [Installation guide](installation.md)
- [Algorithm and data flow](algorithm.md)
- [Smart-charging migration plan](smart-charging-migration-plan.md)
