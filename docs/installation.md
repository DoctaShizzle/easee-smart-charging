# Install the Easee circuit controller

This is one YAML/Jinja controller for **one Easee circuit**, with one card and one set of session helpers per charging point. The examples call the two points `primary` and `secondary`. These are **locations**, not cars. `primary` identifies the device used for circuit commands in the example; it does not give that car priority. No generator, custom Lovelace card, HACS dashboard plugin or Python service is required.

## 1. Deploy one package directory

Stop active Smart sessions, back up the Home Assistant configuration, and disable competing charger automations and schedules. This controller must be the only writer on the circuit.

Copy **every YAML file in [packages](../packages)** into Home Assistant's `config/packages/`. Load that directory with `packages: !include_dir_named packages` under the existing `homeassistant:` key, as in [configuration.yaml](../configuration.yaml). That's the entire runtime. Don't deploy the root `ui_*.yaml` cards into packages.

Keep exactly one copy of each Easee package in the loaded directory. Remove Easee package files not present in the deployed set, preserve unrelated packages, and keep backups **outside** that directory.

**Installer rule:** Put site, circuit and charger settings in [easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml). The only provider-specific exception is [easee_tariff_adapter.yaml](../packages/easee_tariff_adapter.yaml): it translates the power company's tariff schedules and price entities (`tariff_sources`) into the intervals used by the charging planner and cost calculations.

For **one or two chargers**, deploy the [primary](../packages/easee_installation_point_primary.yaml) and [secondary](../packages/easee_installation_point_secondary.yaml) point packages unchanged. They declare runtime entities (mode, vehicle, SoC, departure, session state and sensors), not installer settings. The [session package](../packages/easee_charging_sessions.yaml) calculates the delivery and cost values those sensors display. Only copy a point package when adding a new point key.

## 2. Configure the installation

Edit [easee_installation_inputs.yaml](../packages/easee_installation_inputs.yaml). It is the installer's source of truth. No point IDs belong in the allocator or planner.

| Scope | Configure |
|---|---|
| **Site** | P1 instantaneous import power (W; import positive), aggregate home-battery power (W; charging positive), P1 cumulative import/export (`Wh` or `kWh`), electrical supply, vehicle profiles, PV DC capacity, inverter AC limit, household base load and estimated EV charging efficiency. Do not map a single battery if the reading should cover several. |
| **Circuit** | In `sensor.easee_circuit_installation`, set `primary_key` to the actual circuit primary's inventory key. Its device ID is read from that point's record, not entered twice. Set `circuit_a` to a verified whole-amp limit safe on **every** line, not the sum of phase ratings. The allocator bounds the sum of point amps; the writer sends that circuit limit as `current_p1` without separate phase overrides. |
| **Point** | One `dict(...)` record in `points`: `key`, `name`, HA Easee `device_id`, status, power (`W`/`kW`), session energy (`Wh`/`kWh`), dynamic **charger** limit (`A`) and maximum current `max_a`. Do not use the circuit-limit or offered-current sensor for the charger limit. |
| **Controls** | The priority selector derives its options from enabled point keys and restores the user's preference. A disabled point cannot reserve capacity. Configure optional buttons and indicators in each point's `shelly` record. |

In the same inputs file, set `max` on both `easee_circuit_setpoint_a` and `easee_circuit_limit_sent` to match `circuit_a` (for example, all three are `16` for a 16 A circuit). These helpers store the requested and last-sent circuit currents; their ranges do not replace the circuit limit or each charger's `max_a`.

For a site without home batteries, set `use_home_batteries` to `false` to use P1 alone. With the default `true`, battery power must be numeric and in watts. An unchanged value does not expire, but an unavailable reading is not treated as zero. P1 still needs to report within `meter_max_age_s` (default 60 seconds); verify its normal cadence. Charger status and power may report only on change. `charger_max_age_s` still protects Smart energy accounting against extrapolating delivery across a measurement gap.

**The secondary device ID is deliberately invalid.** Before enabling Secondary, get its device ID from **Settings → Devices & services → Easee → device**, and copy its HA ID from the URL. Confirm the mapped source entities belong to that device. **Both chargers have exactly the same mapping fields in `points`.** There are no separate charger `input_text` mappings to rename or duplicate. Keep the primary's source entity names as they actually appear in Easee; they need not contain the word `primary`.

With **two or more points**, enable the **dynamic charger current limit** sensor on each Easee device and map its exact entity ID in `limit_entity`. Verify it reports a numeric value in `A`, including 0 A. After a new limit command, a matching report from that charger, no older than the command, confirms the limit. Once confirmed it need not report again merely because time has passed. Test this at startup as well: a cached zero from before the startup hold is not confirmation. A missing, wrongly mapped or mismatched readback blocks dependent increases. Neither a successful command nor zero instantaneous draw proves that the limit took effect.

### Change the number of chargers

No per-charger wiring map is needed. The controller assumes the points may share lines: on a 32 A circuit, a 20 A grant to Primary leaves at most 12 A for Secondary. Keep the supply type and vehicle phase mode configured so the planner can convert amps to expected energy.

**Optional automatic energy recovery:** If the point's mapped `energy_entity` measures cumulative charger-side AC energy for the current plug session, and its readings carry a stable, unique session ID, add `recovery_session_id_attribute='session_id'` to that point's `dict(...)` (substitute the actual attribute name). Confirm in Developer Tools that counter changes represent current, not backfilled, measurements and the ID changes for every new session. A device ID or charger serial number is **not** a session ID. Leave this option absent if the integration cannot supply that evidence. It is not required for normal Smart charging.

| Number | Inventory and priority | Packages and UI |
|---|---|---|
| **One (current configuration)** | Leave `enabled=false` in the `secondary` point record. Configure Primary's real mappings. | Leave both point files in packages; unused helpers don't grant anything. Paste only the primary card. The writer uses the circuit limit alone; no local cap readback is required. If downsizing an existing circuit, take the removed point out of service and reconcile previous local limits first. |
| **Two** | Fill both supplied records, then set `enabled=true` on the `secondary` point. | Both point packages and ready-to-paste cards are supplied. No copy/replace needed. |
| **Add another** | Copy a point record, give it a unique lower-case key (letters, digits, underscores), and replace **all** device/entity mappings. Set `shelly=dict(enabled=false)` unless this point has its own Shelly. Priority updates automatically. | Copy [easee_installation_point_primary.yaml](../packages/easee_installation_point_primary.yaml) to e.g. `easee_installation_point_garage.yaml`. Replace **all** `primary` with `garage` and `Primary` with `Garage` in that copy, including entity IDs, `unique_id` and template lookups. Copy `ui_primary.yaml` with the same replacements. No loader, planner or controller edits. |

For removal, stop the point's session, select `Balanced`, take the device out of service, disable its record and remove its dashboard card. An omitted device still physically operating on the same circuit is not an unmanaged spare: its draw is outside the planner's accounting. Change inventories with charging stopped, run HA configuration validation, then restart.

## 3. Set up schedules, profiles and sources

1. In **Settings → Devices & services → Helpers**, create a Schedule helper with ID `schedule.easee_charging_schedule`. Set the weekly charging windows. The separate YAML tariff schedules are not user charging windows.
2. Set HA's timezone to `Europe/Brussels`. In the [ENGIE tariff adapter](../packages/easee_tariff_adapter.yaml), check `tariff_sources`: each band maps `import_entity` to its offtake price and `export_entity` to its injection price. Values must be numeric, use a supported EUR/kWh or cent/kWh unit and be no older than 48 hours. The same adapter defines when each band applies.
3. Configure `zone.home`. The [solar adapter](../packages/easee_solar_adapter.yaml) requests 288 quarter-hour Open-Meteo irradiance samples. Check `sensor.easee_normalized_solar_forecast` for actual coverage; forecasts describe opportunities, not measured surplus.
4. Select the correct vehicle and Easee phase mode **on each point card**, including for non-Smart use. The selector describes the physical charger setting; it does not change it. An unsupported profile is not permission to charge at a guessed limit. To add a vehicle, add its usable battery capacity, explicit per-supply/mode AC ceilings and confirmed phase counts in the installation file. Each point's vehicle choices are derived from that table.
5. Check site current limits, weekly inside/outside settings, Boost maximum and solar ceilings. Solar-only has **no grid-funded floor**.
6. For phone notifications, enable the Companion App notification permission and mobile device trackers that report `home`.

### Optional Shelly per charger

Primary uses the configured Shelly Pro 2. Secondary has `shelly=dict(enabled=false)` and needs no Shelly entity IDs. This setting disables only the physical buttons and indicators, not charging or dashboard controls.

To equip a point, copy Primary's `shelly` block into **that point**, set `enabled=true`, and replace `device` with the `device` value from its `shelly.click` event (not the Easee device ID). Set `solar_led` and `boost_led` to that Shelly's output switch entity IDs. Use a distinct device and two distinct outputs per enabled point. After restarting HA, press channel 1 for Solar only or channel 2 for Boost; verify only that point's mode changes. Change its mode back to Default on the dashboard and verify both indicators turn off.

## 4. Install the dashboard (manual, stock Lovelace)

### Option A: One visible EV Charging tab, with a separate page for each charger

Use your **existing dashboard**. On desktop and Android, the **EV Charging** tab shows two buttons above the shared controls. Tap **Primary** or **Secondary** to open that charger's page; use the back arrow to return. These pages are *subviews*: they do not appear in the tab bar or alongside the overview. If you want all three cards on screen together, use Option B instead.

Each row below is **one page**. Install the middle column first, then the right column. Do not paste any of these files into the dashboard's raw configuration editor.

| Page | View YAML (defines the page) | Card YAML (replaces the text box on that page) |
|---|---|---|
| EV Charging | [ui_ev_charging.yaml](../ui_ev_charging.yaml) | [ui_overview.yaml](../ui_overview.yaml) |
| Primary | [ui_ev_primary_view.yaml](../ui_ev_primary_view.yaml) | [ui_primary.yaml](../ui_primary.yaml) |
| Secondary | [ui_ev_secondary_view.yaml](../ui_ev_secondary_view.yaml) | [ui_secondary.yaml](../ui_secondary.yaml) |

1. **Create the pages.** Choose **Edit dashboard**. For an existing EV Charging tab, use the pencil next to its **tab title**. If it contains a layout you want to keep, copy its view YAML before replacing it. For a new page, use **Add view (+)** in the tab bar. Open the **view's YAML editor**, paste the entire middle-column file for that page, and save. Repeat for the other two pages; edit existing subviews instead of creating duplicates.
2. **Match the links to your dashboard.** The templates assume your overview URL ends in `/lovelace/ev-charging`. If it ends in `/dashboard-home/ev-charging`, for example, use `/dashboard-home/` instead of `/lovelace/` in the overview's two `navigation_path` values and each subview's `back_path`. Leave `ev-charging`, `ev-primary` and `ev-secondary` unchanged. Exit edit mode.
3. **Fill the overview card.** On **EV Charging**, choose **Edit dashboard** and click the pencil on the **text box below the buttons**, not the tab or section pencil. Choose **Show code editor**. Select everything, including `type: markdown` and `content:`, and replace it with the entire right-column file for EV Charging. Choose **Save → Done**. The box should now show **Shared charging circuit**.
4. **Fill the charger cards.** Tap **Primary**, then repeat step 3 on that page's text box using the Primary card file. Go back, tap **Secondary**, and do the same with the Secondary card file. Both buttons remain visible even before the second charger is onboarded; installing its card does not enable its hardware.
5. **Verify.** With edit mode off, open each button and check the station title and back arrow. If a button opens the wrong page, compare its `navigation_path` with the actual dashboard URL and the destination view's `path`. Dashboard-only edits do not require a Home Assistant restart.

For another charger, copy a navigation button and a subview, give them a matching unique destination, and paste the new point's card into that subview.

### Option B: All cards together on one page, without subviews

1. **Edit dashboard → Add card → Manual**. Paste [ui_overview.yaml](../ui_overview.yaml) **once**. It owns the persistent priority selection and circuit settings.
2. Add another **Manual** card and paste [ui_primary.yaml](../ui_primary.yaml).
3. If Secondary is installed, add another Manual card and paste [ui_secondary.yaml](../ui_secondary.yaml). For a new point, start from Primary and replace **both entity IDs and script arguments** using the key replacement above. Do not paste the overview inside each point card.
4. After restarting, verify each card's status and mode correspond to its physical connector. Changing Secondary's mode must not change Primary's card. There is no installer-time or runtime card generator.

Existing Manual cards keep the YAML you pasted. To pick up dashboard changes, edit each card, replace its YAML and save; updating the packages alone does not update those cards.

On each point card, the checkmark shows that charger's selected mode, not whether the car is drawing power.

Power and charger session energy appear only for a connected vehicle. In Default mode, select a vehicle to see the proposal form. Forecast costs, peak and Arm appear only for a ready or already-met proposal; colored alerts explain other outcomes. While armed, vehicle and starting SoC are read-only. Target and departure remain editable in Default until the target is reached. Stop remains available even if the connection is lost or another mode overrides Smart. After updating the point packages, check configuration and restart HA before pasting the new cards so the display entities and attributes exist.

**Charger priority** is hidden unless at least two points are enabled. It then lists `Balanced` plus the enabled point keys, whether or not a car is plugged in. Pasting a Secondary card does not enable the point. **Controller status** is read-only: `cold` means not initialized or blocked by configuration, `confirming` means current increases are held pending valid inputs (and confirmed 0 A charger limits for a multi-point installation), and `running` means normal allocation is enabled. It is not a measurement of current or a guarantee a car is drawing power.

## 5. Commission before unattended use

With one connected, unarmed point, change the target and verify its proposed cost and peak refresh without arming it. Move the departure slider forward and back to zero: the original departure should return. Run **Easee: test phone mode choices (no charging changes)** with a registered phone at home and check for the persistent reply result. If a configured Shelly indicator is unavailable for 30 seconds, check the named switch in the persistent warning and verify the warning clears after recovery. No Shelly is required for a dashboard-only point.

- Run **Developer Tools → YAML → Check configuration**, then restart. Check logs for duplicate IDs, missing includes, unavailable sensors or unrecognized actions. Verify the only active writer automation is `automation.easee_shared_circuit_writer` (check its automation ID/trace if HA generated a different entity ID). Neither the planner nor phone actions should call an Easee limit service.
- With both points supervised, verify `easee.set_charger_dynamic_limit` can hold each point at **0 A while the other can charge**, in both directions. Check the actual readback on the held charger, then confirm it resumes without reauthorization. Verify circuit limits on every phase. Check cold start, reboot, a delayed/missing reading and cloud recovery. The writer must confirm restrictions before increasing another cap; losing connectivity does not stop existing draw. These checks are live installation work, not covered by repository tests.
- Test Primary on Solar-only at night and Secondary on scheduled Default, then on Smart. Priority Primary must not reserve grid current. Test in reverse plug order, with daylight surplus, a household load step, a reached target, invalid forecast, and both deadlines competing. Unplug one point: the other's session must survive. With less headroom than two EV minimums, observe stable turns. Change priority, restart HA and verify restoration.
- Check per-point delivered energy and approximate cost against actual readings, confirm phone actions address the right plug-in, and compare the planned vs actual departure outcome. Missing meter intervals are **not free energy**. Site P1 includes other household loads, so an EV cost estimate is not a bill.
- If independent holds or recovery cannot be demonstrated, do not operate mixed modes. Take the unverified point out of service. For rollback, disable the new writer before restoring your HA backup; reconcile effective limits before resuming.

**Reading current values:** `input_number.easee_circuit_setpoint_a` is a local circuit request; `input_number.easee_circuit_limit_sent` is the last issued circuit command. `input_number.easee_<key>_cap_sent` is the last issued **point** command. None is a measurement or an acknowledgement. Only the mapped Easee readback confirms an effective point cap.
