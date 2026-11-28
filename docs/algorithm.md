# Algorithm and Data Flow

The controller answers three different questions: **When should each car charge?** The planner uses forecast prices, solar and departure times. **What can each point draw now?** The live controller uses meter readings and confirmed limits. **What did each session receive?** Session accounting uses measured charger power, not the plan or the last command. For dashboard actions see [Supported behavior](supported-behavior.md); for entity mappings see [Installation](installation.md).

## Vehicle limits and energy demand

The [installation inputs](../packages/easee_installation_inputs.yaml) map each selected vehicle, supply type and charger phase mode to two values: maximum AC power in kW and effective phase count. The phase selector describes the physical setup; it does not switch the charger. An unknown combination is not assumed to be three-phase. Sharing uses a single circuit amp budget, not the identities of the lines feeding each point.

The model uses `watts_per_amp = 230 × phase_count`. For example, 6 A on one phase represents 1,380 W; 6 A on three phases represents 4,140 W. On a single enabled point, Smart planning separates the vehicle's power ceiling from its whole-amp command: a 7 kW vehicle may be offered 31 A, but the model credits at most 7 kW (1.75 kWh per full quarter). Site, point and circuit amp limits are never rounded up. With multiple points, the planner rounds each profile ceiling down and conservatively bounds the **sum** of simultaneous grants. It does not claim extra capacity because two cars might be on different lines.

For an armed Smart session, starting SoC is a manual observation. If target SoC is above starting SoC, the [planner](../packages/easee_charging_planner.yaml) calculates:

```text
battery_goal_kWh = min(usable_capacity_kWh × (target_pct - start_pct) / 100 + margin_kWh,
                       usable_capacity_kWh × (100 - start_pct) / 100)
remaining_AC_kWh = max(0, battery_goal_kWh / efficiency_fraction - estimated_AC_equivalent_since_Arm_kWh)
```

At or below starting SoC the goal is zero; the margin does not create demand. For example, a 60 kWh profile going from 40% to 70%, with zero margin and 90% efficiency, needs 20 kWh AC. If 5 kWh AC has been measured since Arm, the next plan requests 15 kWh. This estimates a battery target; it does not measure battery SoC.

## Forecast inputs: one timeline for both cars

| Source | Contract used by the planner |
|---|---|
| [Tariff adapter](../packages/easee_tariff_adapter.yaml) | `script.easee_get_normalized_tariff_intervals` returns intervals for a requested start and end (up to seven days). At each quarter-hour it selects exactly one provider band by local weekday/time, using the mapped import and export rates for that band. It converts supported cent/kWh units to EUR/kWh; a negative price is not a missing value. Each row has UTC bounds, local bounds, band, both prices and their source timestamps. Invalid units, missing/overlapping bands or a price source older than 48 hours produce `unavailable`, errors and no intervals. These bands are independent of the weekly charging schedule. |
| [Solar adapter](../packages/easee_solar_adapter.yaml) | Open-Meteo is polled every 15 minutes for up to 288 quarter-hour samples of instantaneous tilted irradiance at `zone.home`, using the installation tilt and azimuth. `sensor.easee_normalized_solar_forecast` exposes UTC intervals, W/m², source update time and actual coverage. A requested 72-hour forecast is not a promise of 72 usable hours. The planner requires fresh data (at most 30 minutes old) and matching interval bounds; a missing interval is not zero sunshine. |

The planner joins the two series by timestamp, clips the first interval to **now** and the last to the latest requested departure, and splits intervals at intermediate departures. Forecast watts available to **all EVs together** are `max(0, min(PV_capacity_kWp × irradiance_W_per_m², inverter_limit_W) - household_base_load_W)`. For example, 5 kWp at 600 W/m² with a 2,500 W inverter and 400 W base load gives 2,100 W to share, not 2,100 W per car. Forecast solar is used for scheduling and cost; it is never substituted for live meter readings.

## Joint Smart planning

Connected, unarmed points get separate proposed plans after a live evaluation. Each proposal includes just that candidate alongside armed demands; none of its allocations go to the writer. `peak_grid_kw` is the maximum active EV charging watts less solar watts assigned in the same window, floored at zero and converted to kW. A short minimum-current window therefore shows its active power, not its energy averaged over a quarter hour.

The deadline is the start of the selected departure minute, even if a restored Home Assistant helper contains hidden seconds. Forecast cost has two components: `grid_cost_eur` for imported energy and `solar_cost_eur` for export income forgone. Both use the prices in the intervals actually allocated.

**Inputs.** An armed Default point contributes its key, remaining AC kWh, future departure, whole-amp ceiling and watts per amp. Preview adds the proposed point to the calculation without publishing it or changing any limits. Arm evaluates again and requires a valid connection, matching session inputs and a measured baseline. The scheduling calculation itself reads no entities and calls no charger: it takes these point requests, priority, circuit and minimum amps, and 1–288 contiguous intervals with solar watts and both prices.

**Allocation.** Within each interval a car is either off or at a legal whole-amp setting at or above the EV minimum. The planner can divide an interval between settings. For example, on one phase a 6 A window lasting five minutes delivers 0.115 kWh; that is the same energy as 2 A for fifteen minutes, but only the first is a usable EV command.

**One enabled point:** allocate cheaper energy first, then spread energy at the cutoff price over the available slot durations. Prefer adjacent whole-amp levels, giving later slots the extra amps when solar conditions are equal. Below the EV minimum, run at the minimum for a shorter window. A newly connected second car does not select this algorithm: it is the number of enabled points in the installation, not current plug status, that selects it.

**Multiple enabled points:** for the first two eligible demands the planner considers pairs of legal grants before each deadline. It first places energy by marginal price: grid energy costs the import price; forecast solar costs the export income forgone. In Balanced mode, if that placement would leave too little time for the second target, it tries moving the first car's energy to windows that sacrifice less of the second car's possible delivery. For example, a later-departing car can use a later window instead of occupying the only window available to the earlier departure. A named priority protects that eligible point's placement first. With three or more demands, remaining requests use residual amps and solar in ranked deadline order; this is a heuristic, not a guarantee of global feasibility or lowest cost.

**Output and refresh.** `sensor.easee_shared_plan` publishes an evaluation timestamp, shared errors and a `points` map. Inspect the point's own status, not just the sensor state. An allocation includes `required_kwh`, `planned_kwh`, `unmet_kwh`, `solar_kwh`, `grid_kwh`, `cost_eur`, energy by slot, and the current slot's `first_slot_windows` (start, end, amps) and `slot_kwh`. Forecast cost sums `solar_kWh × export_price + grid_kWh × import_price` over the allocation. An infeasible plan describes best effort, not the cost of reaching the full target.

The published plan refreshes at startup, every 15 minutes and on relevant session, delivery, forecast, price and priority changes. The writer only uses a Smart decision for a matching active session, device, vehicle and phase mode, in Default, with valid measured delivery and an evaluation no older than 20 minutes.

### Reading a point in `sensor.easee_shared_plan`

The old single-charger sensor's state was the current slot's target in amps, with a detailed row for every slot. The shared sensor's state is a **status**, not a current. Open `points` and select the charger key (for example `primary`). The new snapshot does not publish per-slot tariff rows or exact future switching times.

| Point field | How to read it |
|---|---|
| `evaluated_ts`, `departure_ts`, `session_id` | Unix timestamps in seconds: the evaluation time, departure deadline and activation timestamp identifying this session. Use HA's local timezone when comparing with the dashboard. |
| `baseline_delivered_kwh`, `required_kwh` | Corrected AC-equivalent session progress at evaluation, and AC energy **still needed** at that time. The baseline has already been deducted; do not subtract it again. |
| `start_ts`, `end_ts`, `first_slot_windows` | Bounds of the **current planning interval**, not the whole session. Each window inside it has its own start (inclusive), end (exclusive) and planned amps. `floor_a` is a plan value, not charger readback; use the windows and remaining slot energy to interpret it. |
| `slot_kwh`, `slot_energy_kwh` | AC energy assigned to the current interval, and a sparse map of interval index to allocated AC kWh. Index `0` is the current (possibly partial) interval; subsequent indices follow the planning timeline. An omitted index has no allocation. Indices are relative to this evaluation and shift when replanned. |
| `max_a`, `watts_per_amp`, `peak_grid_kw` | The point's planning ceiling, modeled watts per amp, and highest estimated **EV grid power** across its plan. None is a measured current or a household peak. |
| `planned_kwh`, `unmet_kwh`, energy and cost split | Total remaining AC allocated and any shortfall. `grid_kwh` and `solar_kwh` split that allocation; `cost_eur` sums `grid_cost_eur` and `solar_cost_eur`. These are forecasts, not the session's accumulated cost. |

**Example: why arming may not change the amps.** A one-phase car needs 17.84 kWh AC at 02:11:30, with equally cheap grid energy until 07:00 and a 09:00 departure. Spreading that demand over the cheap time takes about 16.13 A at 230 V. The first 210 seconds at 16 A contribute 0.21467 kWh; a full quarter at 16 A contributes 0.92 kWh, and one at 17 A contributes 0.9775 kWh. The planner uses mostly 16 A, with later upgrades. If the weekly minimum was also 16 A, the **number** initially stays the same, but the **reason** changes: a valid armed plan replaces the schedule floor; it does not inherit it. Later replans use measured delivery, so future allocations can change.

## Live control: floors, surplus and priority

The [controller](../packages/easee_charging_controller_automations.yaml) runs every ten seconds and on relevant events. It builds a *floor* (current allowed to use grid energy) and a *ceiling* (maximum request) for each point before sharing the circuit. A floor is a request, not guaranteed capacity.

| Point condition | Live request |
|---|---|
| Ordinary Default, or no usable Smart plan | The weekly schedule selects the inside/outside minimum. Measured surplus can add current up to the Default solar limit without reducing an eligible floor. An off-schedule interval is not a ban on charging. |
| Default with a ready plan | The planned floor applies only inside an active window and only while measured delivery since the plan baseline is below the slot allocation. Otherwise the floor is zero. Surplus can still charge the car. |
| Armed target infeasible / reached | Infeasible requests the point ceiling as best effort until departure. A reached target holds Default at zero, including solar, until Stop or unplug. Easee reporting `completed` permits no draw but does not confirm the requested SoC. |
| Boost / Solar only | Boost requests its configured current immediately. Solar only has **zero grid floor** and can receive only measured surplus, up to its configured maximum. Neither follows the Smart plan while selected. |

**One enabled point.** Default and Solar only correct the last circuit command by at most 1 A per cycle using `(battery_power - P1_import_power - 100) / 230`. Corrections smaller than 1 A are ignored. Mode ceilings, eligible floors and target holds apply immediately. Without a floor, a stopped point needs surplus for the full EV minimum to start; when reducing below the minimum, it holds there until the unrounded correction would bring the command to zero. Boost bypasses feedback and requests its configured current, bounded by the site, point and circuit limits. A vehicle's actual draw can be lower than the current offered.

**Multiple enabled points: surplus accounting.** P1 power is positive on import; aggregate battery power is positive while charging. The starting pool in watts is `battery_power - P1_import_power - 100`, leaving a 100 W export reserve. For example, 1,000 W of battery charging and 500 W of grid export give a starting pool of 1,400 W. This treats power flowing into the home battery as available to the EV; discharge reduces availability.

Two corrections prevent double counting. First, add back eligible EV watts **above** the previously grid-funded floor when both charger and P1 measurements are recent enough to reflect the command, funding and mode changes. Otherwise an EV already consuming surplus would appear to have lost its own supply. Second, deduct watts granted to new grid floors but not yet reflected in measured floor consumption. Otherwise the other car could claim the same watts before the meter catches up. One shared watt pool and one amp budget are spent across all points.

**Grant order.** The named priority point gets its eligible floor and first use of surplus within its ceiling; priority cannot create a Solar-only grid floor. Among the rest, active Smart-window floors precede ordinary floors, then remaining surplus is shared. Within groups, allocation proceeds round-robin: starting from zero costs the entire EV minimum at once; subsequent grants cost one amp. Key order rotates every five minutes so two waiting cars need not switch every ten seconds when only one can start. Non-Boost increases above the floor are limited relative to the previous command. Actual current can still be lower because the vehicle and Easee also limit delivery.

## From allocation to a confirmed limit

There is **one serialized writer**. `sensor.easee_shared_distribution` describes the allocation, `input_number.easee_circuit_setpoint_a` the request, and the circuit/point last-sent helpers the commands. None proves what the device applied.

1. **Validate.** Check the inventory, device mappings and limits first. An invalid installation blocks new commands; the previous limit may remain. Invalid live inputs or an overdue P1 report trigger restrictive holds. Unchanged battery power, charger status and charger power do not expire. This cannot detect an integration frozen on a plausible value. Missing forecast data alone is different: Default can use its weekly schedule if live control is healthy.
2. **Reconcile.** At startup or recovery, request a zero circuit limit and, for multiple points, zero local limits. Leave confirmation only once live inputs are valid and each required effective charger-limit report matches the sent amps, comes from the mapped device in A and is at least as recent as the request. A confirmed unchanged point limit does not expire and is not resent on the five-minute circuit refresh. A successful service call or idle zero power is not confirmation.
3. **Apply reductions first.** Lower the circuit if needed, then restrict individual points. If any reduction or unconfirmed cap remains, stop that cycle before dependent increases. For example, moving capacity from Primary to Secondary must not raise Secondary on the assumption that Primary already obeyed its reduction.
4. **Apply increases.** After restrictions are confirmed, send point grants, then raise the circuit through the configured primary device using `current_p1` only. Both point and site per-charger ceilings apply. Writes are change-driven with a five-minute refresh. A single enabled point uses the circuit limit alone and resends after a connected status change settles for ten seconds. Ordinary single-point charging needs no Smart vehicle profile; a Smart window still does. Cloud loss does not guarantee that any existing draw has stopped; verify readback and outage recovery during [commissioning](installation.md#5-commission-before-unattended-use).

## Session measurement and cost attribution

The [session package](../packages/easee_charging_sessions.yaml) tracks **progress** separately from **cost**. For progress it integrates the previous valid charger watts on each sample or 30-second tick: `estimated_AC_kWh += watts × seconds / 3,600,000`. A quiet but still numeric on-change power sensor does not expire this estimate. A missing/invalid power reading, a missed sampling interval longer than `charger_max_age_s`, a source change or an HA restart breaks continuity. Do not equate an estimate from unchanged power with proof of billable energy.

As on the single-charger installation, the Easee session counter is assumed to measure **battery-side kWh** and a changed report is treated as current on arrival. Arm starts the estimate at zero. If the last counter report predates Arm (or is absent), the first new numeric change establishes a counter anchor without crediting a delta that might include pre-Arm charging. After pairing, a counter advance **replaces** the power estimate since the anchor: `new_AC_equivalent = anchored_AC_equivalent + battery_counter_delta / efficiency_fraction`. At 90% efficiency, a 0.90 kWh counter increase replaces that segment with 1.00 kWh AC-equivalent, not an extra 1.00 kWh on top of the estimate. The power estimate then resumes from the new anchor. Duplicates do nothing; a counter decrease during continuous tracking keeps the current estimate and starts a new counter segment.

After a restart or actual continuity break, an advancing Easee counter cannot prove the car remained in the same plug session. Stop and re-arm with the car's current SoC. Progress corrections do not change the separate measured AC integral or reconstruct missing cost samples.

**Accumulated cost uses one household sample**, distinct from remaining forecast cost. For a valid interval, take the changes in the P1 import and export energy counters and subtract the configured household base-load energy. Clamp the resulting grid share between zero and total measured charger energy; price that share at import and the remainder at forgone export. Split this cost in proportion to each point's measured energy, using interval-duration-weighted rates if a sample crosses tariff boundaries. For example, if two cars received 1 and 3 kWh over the same sample, their shares are one quarter and three quarters, not two copies of the household total.

Meter continuity, tariff coverage and comparable readings for all contributors are required. A periodic sample missing a reading or tariff leaves the estimate unavailable but retains the last valid boundary. A complete sample within 45 minutes of that boundary can recover the total. Do not bridge a counter rollback, a broken power integral or an unresolved Arm/Stop boundary. Other household loads and the home battery affect attribution; neither estimate calculates a capacity tariff or an electricity bill.
