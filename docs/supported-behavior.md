# Supported Behavior

## Shared-circuit charging

The [installation guide](installation.md) loads one controller regardless of the number of chargers. Each point has independent vehicle, mode, session, estimated cost and dashboard controls. The circuit has one persistent priority selection. Balanced shares contested current; priority gives an eligible request first use, but never changes a point's mode. For example, prioritizing a Solar-only car at night cannot prevent another car from charging on its schedule.

With more than one point the writer establishes local 0 A holds on startup and confirms effective caps before dependent increases. Watch the reconciliation state and persistent notifications, not just commands shown on a card. See [commissioning](installation.md#5-commission-before-unattended-use) for required live checks.

## Charging modes and the weekly schedule

| Selected mode | What the charger requests |
|---|---|
| **Default, not armed** | The weekly charging schedule selects the inside- or outside-schedule minimum. It is not an off switch: a point can use measured surplus outside a scheduled block. A minimum at or above the EV start threshold can draw from the grid, subject to shared capacity. |
| **Default, Smart armed** | The point follows its part of the joint plan instead of the schedule. See the status table below for exceptions. |
| **Boost** | Requests the configured Boost limit now, without waiting for the schedule or surplus. It does not reserve the circuit or guarantee that current. |
| **Solar only** | Uses measured household surplus up to the Solar-only maximum. It waits if surplus cannot start the EV. There is no intentional grid-funded minimum, but a sudden load change can cause transient import. |

With one enabled point, Default and Solar only adjust the single circuit command by at most 1 A per controller cycle in response to surplus. With multiple enabled points, each non-Boost point can increase by at most 1 A per cycle above its previous limit, unless an eligible floor or EV minimum requires more. This limit is per point: two points can each increase by 1 A in one cycle, raising the combined circuit command by 2 A. Starting from zero can jump directly to the EV minimum, and eligible floors can take effect immediately. Boost bypasses this ramp. See the [algorithm](algorithm.md) for allocation details.

The weekly charging schedule is separate from the provider's peak, off-peak and super-off-peak schedules. Those supply prices for planning and estimates; they are not permission to charge.

## Smart session: from plug-in to departure

1. **Enter the request on the connected point's card.** Select the vehicle, then enter its current state of charge (SoC), the desired target and a future departure. The integration does not read the car's SoC. **Charger phase mode** is always available under **Settings** below that charger's history graph. Set it to match the physical charger, even before plugging in. It does not switch phases.
2. **Preview** checks that request alongside the other armed Default requests. If the target is infeasible, the controller keeps departure fixed and lowers the target field to the highest whole percentage verified within the point's joint allocation. The red explanation shows both targets until you edit the form or arm it. This does not start charging under Smart control. When data is unavailable or no higher whole percent fits, the target stays unchanged.
3. **Arm Smart** evaluates the current form again. It requires a feasible or already-met target, a confirmed connection and a valid power-integral baseline. Success selects Default and starts estimating this point's progress from zero. A failed Arm leaves the session inactive.
4. **Adjust or override.** While armed and short of the target, edit the target or departure directly on the card; the joint plan is recalculated. To change the car or correct the starting SoC, stop and arm a new session. Switching to Boost or Solar only overrides the plan without disarming it. Energy delivered still counts; returning to Default resumes Smart control.
5. **Stop Smart** ends only this point's session and returns it to ordinary Default charging; it is not a command to stop all charging. Stop keeps the target and departure and sets starting SoC to the estimated current SoC, rounded to a whole percent, so the same request can be checked against the car and armed again. If no estimate is available, the previous starting SoC is kept. An unmet session also ends at departure. A reported disconnect that persists for 10 seconds clears the point and restores Default; this delay protects session state from a brief false unplug, not charging permission. Departure and disconnect endings set starting SoC to 0%, target to 100% and departure to now, so enter fresh values next time. Unknown or unavailable status is not an unplug: the session is retained and Stop remains available.

### Reading the Smart status

After you edit an armed target or departure, Default holds the point while its current plan still describes the old request. It does not spend the old window on the new target.

| Status on this point | What to expect |
|---|---|
| `ready` | In a planned window the point requests the planned whole amps until the window ends or its energy allocation is delivered. Measured surplus can add charging, including between planned windows. A plan is a request, not evidence that the car drew power. |
| `target_met` | The estimated target has been reached. Default holds this point at zero, even with surplus and after departure, until Stop or unplug. |
| `completed` | Easee reports the car has finished drawing power. This is **not** confirmation that it reached the entered SoC. Some cars never report `completed` when full and stay `charging` at 0 A. With two chargers, a car that draws well below its limit for 5 minutes keeps only what it uses (at least the minimum), and the rest goes to the other car. |
| `infeasible` | The charger requests best effort while a lower target is checked. A verified reduction updates only this charger's target, leaves it armed, and sends a phone notification with both percentages and the unchanged departure. If no higher whole-percent target fits, keep the goal and continue best effort rather than marking it met; a persistent infeasible result sends a warning. A later increase in capacity does not automatically raise the target again. |
| `unavailable` | Without a usable plan, Default falls back to the weekly schedule; the target is not guaranteed. Invalid live readings or an overdue P1 report block increases. An unchanged battery or charger reading alone does not. |
| `overridden` | The session remains armed but Boost or Solar only governs this point. |

### When the plan changes and how to inspect it

**The proposed plan updates automatically** while the point is connected and unarmed. Form edits, changes on the other point, forecast or price updates and the quarter-hour refresh recalculate it. Preview also allows a manual check; Arm always checks the displayed values afresh. The estimated peak EV grid power is the highest planned active charging rate less forecast surplus allocated to that EV, floored at zero. It is not a quarter-hour average or the billed household peak.

With the optional [Flemish capacity tariff](installation.md#optional-flemish-capacity-tariff) configured, Smart can pick a slower or later plan when avoiding a new whole-home monthly peak saves more than cheaper energy slots. It does not trade a reachable target for a cheaper plan or impose a live import cap. Missing meter or rate data leaves energy-price planning in effect.

Before arming, **Proposed plan** shows **Estimated extra capacity cost (whole home)** when the preview has a capacity estimate. Zero means no extra capacity cost is forecast. The estimate includes other armed Smart requests in the preview; it is not allocated to the selected car, included in its energy total, or additive across charger cards. The separate EV grid power row remains visible.

While armed in Default, **Remaining plan** shows the same line using the current shared plan, when an estimate is available. It forecasts only further increases above the plan's current monthly baseline. If charging already set a new peak, that peak becomes part of the baseline: a later zero means no further increase is expected, not that the session had no impact. **Estimated session cost** still excludes capacity charges.

The departure-delay slider adds whole hours to the displayed departure before arming. Moving it back removes the delay without compounding edits. The maximum applied delay is 24 hours, further limited by available forecast coverage. A manual departure edit establishes a new zero-delay reference; restarting HA also resets the reference to the displayed departure. Once armed, target and departure remain directly editable.

The planner uses the selected profile's usable battery capacity and its AC limit for the installed supply and charger phase mode. The supplied profiles are VW ID.3 and Peugeot e-Expert. For a target above starting SoC, the planner adds the configured battery-energy margin (capped at full capacity), allows for AC-to-battery losses, then subtracts estimated AC-equivalent progress since Arm. A target at or below starting SoC needs no additional energy. For a positive remaining request, fresh tariff and solar data must cover the planning interval through departure; missing coverage means **unavailable**, not that the car is physically incapable of meeting the target.

In Home Assistant Developer Tools, open `sensor.easee_shared_plan` and inspect `points` → `primary` or `secondary`, not just the shared sensor state:

| To answer | Inspect |
|---|---|
| Will this car make its deadline? | Its `status`, `required_kwh`, `planned_kwh` and `unmet_kwh`. For an unavailable result, check the point and shared `errors`. |
| Why is a small allocation not charging at a fraction of the EV minimum? | `slot_kwh` is energy for the current interval. `first_slot_windows` gives the actual start, end and whole-amp requests: a small allocation can run for just part of the interval. Compare these with the card's allocation reason and **Energy since Smart session start**. |
| Where does the remaining cost come from? | `solar_kwh`, `grid_kwh` and `cost_eur` describe the forecast allocation, not measured purchases. The estimate excludes capacity tariffs. |
| Is Smart expected to raise the site's monthly peak? | At the **shared** level, `capacity_tariff` shows the baseline, projected site peak and incremental cost by month. It is a forecast for the site, not a fee per car or a guarantee about the bill. |

Only the controller writes limits to Easee. See [Algorithm and data flow](algorithm.md) for how it shares current.

### Energy and cost: what the card measures

- **Energy since Smart session start** estimates charger-side AC progress from power, even when valid power stays unchanged. After the first counter anchor, each advancing Easee session-energy report replaces the preceding segment's estimate with the counter increment in kWh. A real continuity break is different from quiet reporting. After an HA restart or power-tracking gap, progress resumes from Easee's session counter within about a minute when the charger still reports the same plug session. If delivery stays unavailable, stop and re-arm using the car's current SoC. See [the calculation and recovery conditions](algorithm.md#session-measurement-and-cost-attribution).
- **Estimated current SoC** is shown during an active Smart session. It adds the estimated battery gain (`delivered AC kWh × configured efficiency`) to the manually entered starting SoC, using the selected vehicle's usable battery capacity, and caps the result at 100%. This is an estimate based on charging measurements, not SoC reported by the car; counter corrections and the configured efficiency can affect its accuracy.
- **Estimated remaining plan** looks forward: it prices predicted grid energy and the export income forgone by charging from forecast solar surplus after household base load. It is neither accumulated spending nor a prediction of the billed monthly peak.
- **Estimated cost** looks backward: it uses the household P1 import/export counters, configured base load and tariff for each sample. When both points charge, their measured energy shares divide one household estimate; the same import is not billed to both cars. A healthy charger stream keeps unchanged power and session-energy readings usable during a planned wait, but does not prove that every power change arrived. Other loads and the home battery affect this approximation. If missing readings, a counter decrease or a tariff gap prevents a reliable split, the estimate is unavailable, not zero.

## Phone notifications

An infeasible plan must persist for one minute before a phone warning; an unavailable plan must persist for two. Target reached is reported immediately. At startup old mode prompts are cleared for home phones. To test delivery and replies, run **Easee: test phone mode choices (no charging changes)** from Scripts. The first test reply or a ten-minute timeout produces a persistent result; the test never changes charging mode.

At plug-in, Companion App phones whose trackers are `home` receive mode choices for that point. Only the first valid reply for that connection within 24 hours is applied; it does not select a mode for the other charger. No reply is needed to use the dashboard. Arm reports success or refusal. During a session, target reached, infeasible and unavailable plan messages identify the affected point. Stop, departure or unplug reports AC-equivalent progress and estimated cost when available. The Stop report also states the estimated starting SoC it applied.

## Optional physical controls

A charger can have its own Shelly or operate entirely from the dashboard. On an enabled Shelly, channel 1 toggles Solar only and channel 2 toggles Boost; pressing the active mode's button returns that charger to Default. The two indicators follow that charger's mode. A persistent warning names enabled outputs that remain unavailable after 30 seconds; it clears after recovery. A charger without a Shelly sends no indicator commands.
