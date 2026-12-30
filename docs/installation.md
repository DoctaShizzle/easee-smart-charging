# Install the Easee circuit controller

This is one YAML/Jinja controller for **one Easee circuit**, with one card and one set of session helpers per charging point. The examples call the two points `primary` and `secondary`. These are **locations**, not cars. `primary` identifies the device used for circuit commands in the example; it does not give that car priority. No generator, custom Lovelace card, HACS dashboard plugin or Python service is required.

## 1. Deploy one package directory

**English and Dutch use exactly the same [packages](../packages/), including the installation inputs.** Choose the language matching your HA installation for these **text resources only**:

| Destination in HA | English source | Nederlandse bron |
|---|---|---|
| `config/custom_templates/easee_text.jinja` (required; notifications, feedback and display values) | [English text](../languages/EN/custom_templates/easee_text.jinja) | [Nederlandse tekst](../languages/NL/custom_templates/easee_text.jinja) |
| `config/easee_names.yaml` (entity labels) | [English names](../languages/EN/easee_names.yaml) | [Nederlandse namen](../languages/NL/easee_names.yaml) |
| Manual cards, one per dashboard tab | [Overview](../languages/EN/UI/ui_en_overview.yaml), [Primary](../languages/EN/UI/ui_en_primary.yaml), [Secondary](../languages/EN/UI/ui_en_secondary.yaml) | [Overzicht](../languages/NL/UI/ui_nl_overview.yaml), [Primair](../languages/NL/UI/ui_nl_primary.yaml), [Secundair](../languages/NL/UI/ui_nl_secondary.yaml) |

The cards supply their own headings and button labels. They do not generate notifications or name entities elsewhere in HA. The packages import `easee_text.jinja` for runtime text, including phone notifications, Smart feedback and display values, so install it even for English. `easee_names.yaml` customizes the names shown in HA entity dialogs and other views without renaming entity IDs. It is optional if you prefer the built-in names; in that case omit its `customize` include too.

Create `config/custom_templates/` if needed. To use the localized entity names, add `customize: !include easee_names.yaml` under your existing `homeassistant:` key; if you already use `customize`, merge these entity entries into it instead. Do not put either resource in `config/packages/`. To switch languages later, replace **only** the selected text resources and pasted cards, check the configuration, then restart between sessions. Your hardware mappings, tariffs, point keys and packages stay in place. HA profile changes do not switch these site-wide messages or repaste stock cards. Existing notifications and recorded history are not rewritten.

Stop active Smart sessions, back up the Home Assistant configuration, and disable competing charger automations and schedules. This controller must be the only writer on the circuit.

Copy every YAML file directly in the top level of [packages](../packages) into Home Assistant's `config/packages/`, except the tariff adapter. Load that directory with `packages: !include_dir_named packages` under the existing `homeassistant:` key, as in [configuration.yaml](../configuration.yaml). Don't deploy `ui_*.yaml` cards into packages.

Choose exactly one tariff variant from the source folders: [ENGIE Flex Time](../packages/easee_tariff_adapter_engie_flex_time/easee_tariff_adapter.yaml) or [ENGIE day/night](../packages/easee_tariff_adapter_engie_day_night/easee_tariff_adapter.yaml). Copy that file into `config/packages/` and rename it to `easee_tariff_adapter.yaml`. Replace the existing adapter there; never copy both variants, since they define the same Home Assistant schedules, sensor and script. Keep the variant source folders out of `config/packages/`.

Keep exactly one copy of each Easee package in the loaded directory. Remove Easee package files not present in the deployed set, preserve unrelated packages, and keep backups **outside** that directory.

**Installer rule:** Put site, circuit and charger settings in [easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml). The selected tariff adapter translates provider schedules and prices into the intervals used by the charging planner and cost calculations.

For **one or two chargers**, deploy the [primary](../packages/easee_installation_point_primary.yaml) and [secondary](../packages/easee_installation_point_secondary.yaml) point packages unchanged. They declare runtime entities (mode, vehicle, SoC, departure, session state and sensors), not installer settings. The [session package](../packages/easee_charging_sessions.yaml) calculates the delivery and cost values those sensors display. Only copy a point package when adding a new point key.

## 2. Configure the installation

Edit [easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml). It is the installer's source of truth. No point IDs belong in the allocator or planner.

| Scope | Configure |
|---|---|
| **Site** | P1 instantaneous import power (W; import positive), aggregate home-battery power (W; charging positive), P1 cumulative import/export (`Wh` or `kWh`), electrical supply, vehicle profiles, PV DC capacity, inverter AC limit, household base load and estimated EV charging efficiency. Do not map a single battery if the reading should cover several. |
| **Circuit** | In `sensor.easee_circuit_installation`, set `primary_key` to the actual circuit primary's inventory key. Its device ID is read from that point's record, not entered twice. Set `circuit_a` to a verified whole-amp limit safe on **every** line, not the sum of phase ratings. The allocator bounds the sum of point amps; the writer sends that circuit limit as `current_p1` without separate phase overrides. |
| **Point** | One `dict(...)` record in `points`: `key`, `name`, HA Easee `device_id`, status, power (`W`/`kW`), current (`A`), session energy (`Wh`/`kWh`), online connectivity, current session ID, dynamic **charger** limit (`A`) and maximum current `max_a`. Do not use the circuit-limit or offered-current sensor for the charger limit. |
| **Controls** | The priority selector derives its options from enabled point keys and restores the user's preference. A disabled point cannot reserve capacity. Configure optional buttons and indicators in each point's `shelly` record. |

In the same inputs file, set `max` on both `easee_circuit_setpoint_a` and `easee_circuit_limit_sent` to match `circuit_a` (for example, all three are `16` for a 16 A circuit). These helpers store the requested and last-sent circuit currents; their ranges do not replace the circuit limit or each charger's `max_a`.

For a site without home batteries, set `use_home_batteries` to `false` to use P1 alone. With the default `true`, battery power must be numeric and in watts. An unchanged value does not expire, but an unavailable reading is not treated as zero. P1 still needs to report within `meter_max_age_s` (default 60 seconds); verify its normal cadence. Charger status, power and current may report only on change. When power has not reported since the last limit, mode or status change, the mapped current sensor can establish a Default priority-floor reclaim if its report is at least as recent as the mode and status. After the controller lowers the offer, it retains that current-derived floor only while the offer stays at or below it; a higher offer needs newer current feedback. Current does not replace power in surplus accounting. `charger_max_age_s` still protects Smart energy accounting against extrapolating delivery across a measurement gap.

For each enabled point, enable its Easee **Online** binary sensor and map it in `online_entity`. Check that it belongs to the same charger, is on and exposes `state_signalRConnected` and a recent `state_latestPulse`. A healthy stream lets estimated cost use unchanged power and session-energy values; if the mapping or stream is unavailable, the original direct-reading freshness checks apply and cost may become unavailable. When updating an existing installation, add these mappings without replacing its other installation inputs.

Before enabling either point at a new site, get its device ID from **Settings → Devices & services → Easee → device**, and copy its HA ID from the URL. Confirm the mapped source entities belong to that device. **Both chargers have exactly the same mapping fields in `points`.** There are no separate charger `input_text` mappings to rename or duplicate. Keep the primary's source entity names as they actually appear in Easee; they need not contain the word `primary`.

With **two or more points**, enable the **dynamic charger current limit** sensor on each Easee device and map its exact entity ID in `limit_entity`. Also enable the master's **dynamic circuit limit** sensor and map it in `circuit_limit_entity`; it must expose numeric `state_dynamicCircuitCurrentP1`, `state_dynamicCircuitCurrentP2` and `state_dynamicCircuitCurrentP3` attributes in amps. The master supplying feedback need not be the point named `primary`. Verify both chargers really share this circuit.

After a new local limit command, a matching charger report no older than the request confirms it. Identical retries retain that request time and have a separate retry clock. Once confirmed, an unchanged local limit does not expire. At startup/recovery the controller requests zero limits. If Easee skips an already-zero local command and no acknowledgement arrives within 30 seconds, the writer can check it by requesting 6 A and then 0 A, one point at a time, with 30-second acknowledgement deadlines. This requires verified circuit-wide zero on all three phases throughout the check: circuit feedback must be no older than this startup/recovery baseline and within `charger_max_age_s`. Startup uses the reconciliation helper's initialization time as its baseline; recovery uses the time the controller entered recovery. No circuit confirmation, no check or allocation. Easee reports only changed values, so a circuit already held at 0 A cannot produce a fresh report by itself. While `confirming` with valid inputs, all three circuit phases reading 0 A and that report too old, the writer briefly requests 1 A on `current_p1` and then 0 A again. This is below the minimum charging current, so no car can start, and the change produces a fresh 0 A report. Without it, a short input outage (for example a battery integration reload) while both cars are unplugged would leave the controller `confirming` indefinitely.

A failed or interrupted check leaves reconciliation `blocked`, requests zero and does not automatically repeat the 6 A check. Fresh valid zero feedback can release the block; otherwise investigate the notification and connectivity before restarting. A Home Assistant restart starts restrictive reconciliation again, including any interrupted nonzero local check. Neither a successful service call nor zero instantaneous draw proves an effective limit. Do not disable the writer mid-check or run another circuit writer.

### Change the number of chargers

No per-charger wiring map is needed. The controller assumes the points may share lines: on a 32 A circuit, a 20 A grant to Primary leaves at most 12 A for Secondary. Keep the supply type and vehicle phase mode configured so the planner can convert amps to expected energy.

**Vehicle draw per amp:** The planner and surplus allocation use a nominal conversion of `230 × phases` W per commanded line amp. For two charging branches on `3x220 V`, divide that conversion by `sqrt(3)` because their shared return carries the combined current; this gives about 265.6 W per amp on the busiest line, not 460 W/A. The confirmed 7.4 kW ID.3 1-phase profile permits 32 A (`floor(7400 / 230)`); its 7.9 kW Automatic profile permits 29 A with multiple installed points. Both remain bounded by the site, point and circuit limits. The controller rounds profile ceilings down so a whole-amp command does not exceed its configured power ceiling. Boost's maximum is not permission to exceed the vehicle power ceiling.

Some cars draw a bit below the commanded current, and a long supply cable lowers the voltage under load, so the real power can be lower. Set `ac_power_per_amp_percent` (50–120; 100 if omitted) in the vehicle's profile to the measured share, for the charger the car normally uses. The vehicle's amp ceiling still comes from its nameplate kW divided by the nominal conversion, without this percentage. To measure it:

1. Charge at a steady commanded current with the car well below its target, so it isn't tapering. For example, use Boost at a reduced limit, or a Smart window you know.
2. After 10 minutes, read the charger's Easee power and calculate `percent = kW × 1000 × 100 / (A × nominal_conversion)`. For example, 5.55 kW at 26 A on one phase is about 93%. Verify the actual active phases first; do not calibrate a two-branch profile from a session that Automatic has kept on one phase.
3. Repeat at about 6 A and at a high current, then use a value between them, weighted toward the current the car usually gets. Round it to a whole percent.

Before trusting it, confirm the Easee power reading against the grid meter. With the heat pump and other large loads quiet, a charger step should change P1 import by the same amount that the charger's power changes. If it doesn't, the charger is measuring wrongly; fix the meter question first, because this setting would only hide it. A wrong percentage doesn't stop Smart from reaching its target; delivered energy is still measured, so replans correct the remainder. But the planner then shifts more current back and forth between points.

**Changing the physical phase mode:** Set the mode in the Easee app as well as on the point card. The HA selector describes the installation; it does not operate the charger's phase switching. After deploying a conversion fix, check the HA configuration and restart HA before beginning the new test session. Automatic can retain a single-phase selection for an active session even after more current becomes available; see [Easee's phase-switching guidance](https://support.easee.com/hc/en-gb/articles/22347392285969-Charging-switched-to-1-phase-and-won-t-return-to-3-phase). Start a new session with the corrected limit available and inspect actual terminal currents and power. A charger reboot alone cannot remove an HA-commanded cap, and neither a higher command nor Automatic guarantees multiple active branches.

**Smart progress:** Map the Easee session-energy counter for each charger. Its advancing readings are treated as charger-side AC kWh and correct the power-based estimate one-for-one during uninterrupted tracking. Also enable each charger's Easee **Current session id** sensor (disabled by default) and map it in `session_id_entity`; check that it belongs to the same charger and exposes `state_currentSessionStart`. An armed session then survives an HA restart or power-tracking gap while Easee reports the same plug session, for both progress and estimated cost. Without this mapping, or after a new plug session, stop and re-arm with the car's current SoC. Unchanged, valid power alone does not require re-arming. Sessions armed before adding the mapping do not have a recorded plug session; re-arm them once.

| Number | Inventory and priority | Packages and UI |
|---|---|---|
| **One** | Set `enabled=false` in the `secondary` point record. Configure Primary's real mappings. | Leave both point files in packages; unused helpers don't grant anything. Paste only the primary card. The writer uses the circuit limit alone; no local cap readback is required. If downsizing an existing circuit, take the removed point out of service and reconcile previous local limits first. |
| **Two** | Fill both supplied records, then set `enabled=true` on the `secondary` point. | Both point packages and ready-to-paste cards are supplied. No copy/replace needed. |
| **Add another** | Copy a point record, give it a unique lower-case key (letters, digits, underscores), and replace **all** device/entity mappings. Set `shelly=dict(enabled=false)` unless this point has its own Shelly. Priority updates automatically. | Copy [easee_installation_point_primary.yaml](../packages/easee_installation_point_primary.yaml) to e.g. `easee_installation_point_garage.yaml`. Replace **all** `primary` with `garage` and `Primary` with `Garage` in that copy, including entity IDs, `unique_id` and template lookups. Copy `ui_en_primary.yaml` or `ui_nl_primary.yaml` from the chosen language's `UI/` folder with the same replacements. No loader, planner or controller edits. |

For removal, stop the point's session, select `Balanced`, take the device out of service, disable its record and remove its dashboard card. An omitted device still physically operating on the same circuit is not an unmanaged spare: its draw is outside the planner's accounting. Change inventories with charging stopped, run HA configuration validation, then restart.

### Optional Flemish capacity tariff

In the `sensor.easee_circuit_installation` attributes, map `capacity_monthly_peak_entity` to the digital meter's **Peak demand current month** and `capacity_quarter_demand_entity` to its **Average demand** for the current meter quarter. Both are whole-home grid-import readings, in `W` or `kW`. The supplied mappings use the [HomeWizard P1 integration](https://www.home-assistant.io/integrations/homewizard/#p1-meter). Use `Europe/Brussels` for the Home Assistant timezone.

Set `capacity_rate_eur_per_kw_year` to a map of tariff years to annual rates on the **same VAT basis as your energy prices**. The supplied Fluvius West rates include 6% VAT: €60.53/kW/year for 2026 and €66.20/kW/year for 2027 (rounded here). For the next year, open the relevant **Distributienettarieven elektriciteit** workbook on the [Vlaamse Nutsregulator's annual tariff page](https://www.vlaamsenutsregulator.be/elektriciteit-en-aardgas/nettarieven/hoeveel-bedragen-de-distributienettarieven). In **ELEK Overzicht laagspanning**, use **Digitale meter → Capaciteitstarief - gemiddelde maandpiek**, in your Fluvius network area's column and the appropriate VAT section. Add the new year to the map; the planner selects the entry for each quarter's local calendar year. Use the commented `capacity_rate_eur_per_kw_year: "{{ {} }}"` alternative to disable capacity-aware planning.

If the meter does not expose both readings, leave either mapping blank (`""`) or omit it. You can also omit all three capacity settings. Smart still plans using energy prices and solar; leave the separate P1 readings used for live control and energy accounting configured.

While commissioning, compare the monthly reading with [Mijn Fluvius](https://mijn.fluvius.be/) after its data updates. Check that the quarter-demand reading starts near zero at the meter's quarter boundary and that its value in kW times 0.25 hours approximately matches import since that boundary. While a Smart session is armed in Default, inspect `sensor.easee_shared_plan` → `capacity_tariff`. Expect `ready` with an estimated **site-wide** extra cost, or `disabled` if the optional inputs are blank or omitted. `meter_unavailable` or `rate_unavailable` means Smart uses energy prices alone; check the mappings, fresh meter reports, power units and tariff years. The estimate is not a live current cap or a bill.

## 3. Set up schedules, profiles and sources

1. In **Settings → Devices & services → Helpers**, create a Schedule helper with ID `schedule.easee_charging_schedule`. Set the weekly charging windows. The separate YAML tariff schedules are not user charging windows.
2. Set HA's timezone to `Europe/Brussels` and use the tariff adapter selected during deployment:
   - **Flex Time:** In the [ENGIE Flex Time adapter](../packages/easee_tariff_adapter_engie_flex_time/easee_tariff_adapter.yaml), map each band's `import_entity` to its offtake price and `export_entity` to its injection price. Values must be numeric, use a supported EUR/kWh or cent/kWh unit and be no older than 48 hours. The adapter defines when each band applies.
   - **Day/night:** The [ENGIE day/night adapter](../packages/easee_tariff_adapter_engie_day_night/easee_tariff_adapter.yaml) currently uses fixed rates: 30 ct/kWh import by day, 15 ct/kWh import by night and 0.04 EUR/kWh export in both periods. Its schedule is day 06:00–21:00 Monday–Friday; all other times, including weekends, are night. It uses the configured schedule, not the live P1 tariff-state entity; compare the schedule with the meter's T1/T2 indicator during commissioning. Change the `tariff_sources` values when your contract prices change, and update the YAML schedule if your meter's actual switching hours differ.
3. Configure `zone.home`. Under `rest` → `params` in [installation inputs](../packages/easee_installation_inputs.yaml), set the panel `tilt` in degrees from horizontal and `azimuth` in Open-Meteo degrees (0 = south, +90 = west). These are request parameters, so the first poll does not depend on the circuit sensor. After a restart, check `sensor.easee_open_meteo_raw_solar_forecast` for the requested 288 samples and `sensor.easee_normalized_solar_forecast` for actual coverage, without running `rest.reload`.
4. Select the correct vehicle and Easee phase mode **on each point card**, including for non-Smart use. The selector describes the physical charger setting; it does not change it. An unsupported profile is not permission to charge at a guessed limit. To add a vehicle, add its usable battery capacity, explicit per-supply/mode AC ceilings and confirmed phase counts in the installation file. Each point's vehicle choices are derived from that table.
5. Check site current limits, weekly inside/outside settings, Boost maximum and solar ceilings. Solar-only has **no grid-funded floor**.
6. For phone notifications, enable the Companion App notification permission and mobile device trackers that report `home`.

### Optional Shelly per charger

Primary uses the configured Shelly Pro 2. Secondary has `shelly=dict(enabled=false)` and needs no Shelly entity IDs. This setting disables only the physical buttons and indicators, not charging or dashboard controls.

To equip a point, copy Primary's `shelly` block into **that point**, set `enabled=true`, and replace `device` with the `device` value from its `shelly.click` event (not the Easee device ID). Set `solar_led` and `boost_led` to that Shelly's output switch entity IDs. Use a distinct device and two distinct outputs per enabled point. After restarting HA, press channel 1 for Solar only or channel 2 for Boost; verify only that point's mode changes. Change its mode back to Default on the dashboard and verify both indicators turn off.

## 4. Install the dashboard (manual, stock Lovelace)

Use three ordinary tabs on your existing dashboard, with one Manual card per tab. There is no tab YAML to paste.

1. Choose **Edit dashboard**. Keep your existing **EV Charging** tab, or create it with **+** in the top tab bar. Use the same **+** to add **Primary** and **Secondary** as ordinary tabs.
2. On each tab choose **Add card → Manual**, paste the entire corresponding file below, and save. If your shared overview card already works, keep it and remove only the old charger navigation buttons.

   | Tab | Manual card YAML |
   |---|---|
   | EV Charging | [English](../languages/EN/UI/ui_en_overview.yaml) / [Nederlands](../languages/NL/UI/ui_nl_overview.yaml) |
   | Primary | [English](../languages/EN/UI/ui_en_primary.yaml) / [Nederlands](../languages/NL/UI/ui_nl_primary.yaml) |
   | Secondary | [English](../languages/EN/UI/ui_en_secondary.yaml) / [Nederlands](../languages/NL/UI/ui_nl_secondary.yaml) |

3. Choose **Done** and switch tabs to verify each card. Dashboard-only changes need no restart. You can add Secondary's tab before onboarding its charger; adding a card does not enable hardware.

For another point, copy the Primary card **in the chosen language**, replace both entity IDs and script arguments using the key replacement above, and paste it into a new tab. Give the point a display name in the inventory and update the card title. In `easee_names.yaml` duplicate the entries for `easee_primary_…` with the new key and friendly names. Keep just one shared overview per circuit.

Existing Manual cards keep the YAML you pasted. To pick up dashboard changes, edit each card, replace its YAML and save; updating the packages alone does not update those cards.

On each point card, the checkmark shows that charger's selected mode, not whether the car is drawing power.

**Power** shows kW rounded to two decimal places (1363 W is 1.36 kW, or 1,36 kW with Belgian number formatting). Charging decisions still use unrounded power.

**Session Energy** shows the charger's last reported counter in kWh. It can stay at zero after power starts flowing, until the charger reports again. An old numeric reading remains visible; a missing or invalid source still shows `unknown`. Smart accounting keeps its separate freshness checks.

Power and charger session energy appear only for a connected vehicle. In Default mode, select a vehicle, set the starting and target SoC, and choose a departure. The proposal updates automatically; only **Arm Proposed Smart Session** starts the Smart session. Forecast costs, peak and Arm appear only for a ready or already-met proposal; colored alerts explain other outcomes. While armed, vehicle and starting SoC are read-only. Target and departure remain editable in Default until the target is reached. Stop remains available even if the connection is lost or another mode overrides Smart.

**Charger priority** is hidden unless at least two points are enabled. It then lists `Balanced` plus the enabled point keys, whether or not a car is plugged in. Pasting a Secondary card does not enable the point. **Controller status** is read-only: `cold` means not initialized or blocked by configuration, `confirming` means current increases are held pending valid inputs (and confirmed 0 A charger limits for a multi-point installation), and `running` means normal allocation is enabled. It is not a measurement of current or a guarantee a car is drawing power.

While Smart is armed in Default mode, look under **Active session** for Smart status and at the top of the card for controller warnings. A green allocation banner indicates a grid minimum or an allocation from solar surplus. To see what the car is actually drawing, check **Power**. A blue banner explains whether the session is waiting for a planned slot or enough solar surplus, or for circuit capacity. If the plan has a future window, the banner can show its local start time. That time is an estimate: the plan can change, and enough solar surplus may start charging earlier.

To check automatic target adjustment without starting a session, enter a future departure and a target beyond what the car can reach by then, leaving enough time for at least one whole percent. The target field should move to a verified reachable percentage and the red message should show both values. Departure must not move; Arm remains manual. If an armed target later becomes infeasible, the same correction keeps the session armed and sends a phone notification through the configured Companion App recipients.

## 5. Commission before unattended use

With one connected, unarmed point, change the target and verify its proposed cost and peak refresh without arming it. Move the departure slider forward and back to zero: the original departure should return. Run **Easee: test phone mode choices (no charging changes)** with a registered phone at home and check for the persistent reply result. If a configured Shelly indicator is unavailable for 30 seconds, check the named switch in the persistent warning and verify the warning clears after recovery. No Shelly is required for a dashboard-only point.

- Run **Developer Tools → YAML → Check configuration**, then restart. Check logs for duplicate IDs, missing includes, unavailable sensors or unrecognized actions. Verify the only active writer automation is `automation.easee_shared_circuit_writer` (check its automation ID/trace if HA generated a different entity ID). Neither the planner nor phone actions should call an Easee limit service.
- With both points supervised, verify `easee.set_charger_dynamic_limit` can hold each point at **0 A while the other can charge**, in both directions. Check the actual readback on the held charger, then confirm it resumes without reauthorization. Verify circuit limits on every phase. Check cold start, reboot, a delayed/missing reading and cloud recovery. The writer must confirm restrictions before increasing another cap; losing connectivity does not stop existing draw. These checks are live installation work, not covered by repository tests.
- Test Primary on Solar-only at night and Secondary on scheduled Default, then on Smart. Priority Primary must not reserve grid current. Test in reverse plug order, with daylight surplus, a household load step, a reached target, invalid forecast, and both deadlines competing. Unplug one point: the other's session must survive. With less headroom than two EV minimums, observe stable turns. Change priority, restart HA and verify restoration.
- Check per-point delivered energy and approximate cost against actual readings, confirm phone actions address the right plug-in, and compare the planned vs actual departure outcome. Missing meter intervals are **not free energy**. Site P1 includes other household loads, so an EV cost estimate is not a bill.
- If independent holds or recovery cannot be demonstrated, do not operate mixed modes. Take the unverified point out of service. For rollback, disable the new writer before restoring your HA backup; reconcile effective limits before resuming.

**Reading current values:** `input_number.easee_circuit_setpoint_a` is a local circuit request; `input_number.easee_circuit_limit_sent` is the last issued circuit command. `input_number.easee_<key>_cap_sent` is the last issued **point** command. None is a measurement or an acknowledgement. Only the mapped Easee readback confirms an effective point cap.
