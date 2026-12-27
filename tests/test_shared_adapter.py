"""Render the production adapter with local HA state and service-response fixtures."""
import ast
import json
import math
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml
from template_loader import ENGLISH_TEMPLATES
from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment

def _as_timestamp(value, default=0):
    if isinstance(value, (int, float)):
        return value
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return default


def _timestamp_custom(ts, fmt, local=False):
    zone = timezone(timedelta(hours=1)) if local else timezone.utc
    return datetime.fromtimestamp(ts, zone).strftime(fmt)


def _iso_utc(ts):
    return _timestamp_custom(ts, "%Y-%m-%dT%H:%M:%SZ")


def _is_number(value):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _combine(first, second):
    return {**first, **second}


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = yaml.safe_load((ROOT / "packages" / "easee_charging_planner.yaml").read_text("utf-8"))
SEQUENCE = PACKAGE["script"]["easee_evaluate_shared_plan"]["sequence"]
ALLOCATOR = PACKAGE["script"]["easee_plan_shared_sessions"]["sequence"][0]["variables"]["planner_result"]
TARIFF = yaml.safe_load((ROOT / "packages" / "easee_tariff_adapter_engie_flex_time" /
                         "easee_tariff_adapter.yaml").read_text("utf-8"))
# Five minutes into the quarter before the November weekday peak at 17:00 local.
NOW = int(_as_timestamp("2026-11-16T15:50:00Z"))
QUARTER = NOW // 900 * 900
REG = "sensor.easee_circuit_installation"
SUN = "sensor.easee_normalized_solar_forecast"


class States(dict):
    def __call__(self, key):
        return self.get(key, "unknown")

    def __getitem__(self, key):
        return SimpleNamespace(last_reported=self.timestamps.get(key, NOW), last_changed=NOW - 30)


class SharedAdapterTest(unittest.TestCase):
    def setUp(self):
        self.states = States({
            REG: "configured", SUN: "12", "sensor.easee_site_electrical_system": "supply",
            "sensor.easee_planner_charging_efficiency": "80", "sensor.easee_planner_energy_reserve": "1",
            "sensor.easee_site_maximum_charger_current": "28", "sensor.easee_site_minimum_charging_current": "6",
            "sensor.easee_site_pv_capacity": "8", "sensor.easee_site_pv_inverter_limit": "4",
            "sensor.easee_site_household_base_load": "300", "select.easee_charger_priority": "primary",
        })
        self.states.timestamps = {}
        self.attrs = {(REG, "circuit_a"): 24, (REG, "points"): [], (SUN, "interval_minutes"): 15,
                      (SUN, "irradiance_unit"): "W/m²", (SUN, "source_max_age_seconds"): 1800,
                      (SUN, "source_updated_at_utc"): _iso_utc(NOW - 100),
                      (SUN, "forecast_end_utc"): _iso_utc(QUARTER + 1800),
                      (SUN, "intervals"): [
                          dict(start_utc=_iso_utc(QUARTER + i * 900), end_utc=_iso_utc(QUARTER + (i + 1) * 900),
                               global_tilted_irradiance_instant_w_m2=v) for i, v in enumerate([800, 5])],
                      ("sensor.easee_installation_defaults", "vehicle_profiles"): json.dumps({
                          "Car": {"usable_capacity_kwh": 50,
                                  "phase_count_by_supply_and_charger_mode": {"supply": {"Auto": 2}},
                                  "max_ac_power_kw_by_supply_and_charger_mode": {"supply": {"Auto": 7.9}}}})}
        for key in ["primary", "secondary"]:
            self.attrs[REG, "points"].append(dict(key=key, name=key.title(), device_id=f"id-{key}", max_a=20,
                                                  status_entity=f"sensor.{key}_status", energy_entity=f"sensor.{key}_meter"))
            self.states.update({
                f"sensor.{key}_status": "ready_to_charge", f"sensor.{key}_meter": "12.5",
                f"input_select.easee_{key}_mode": "Default", f"select.easee_{key}_vehicle": "Car",
                f"input_select.easee_{key}_phase_mode": "Auto", f"input_boolean.easee_{key}_active": "on",
                f"input_number.easee_{key}_start_soc": "25", f"input_number.easee_{key}_target_soc": "45",
                f"sensor.easee_{key}_delivered_kwh": "2",
            })
            self.attrs[f"input_datetime.easee_{key}_departure", "timestamp"] = QUARTER + 1800
            self.attrs[f"sensor.{key}_meter", "unit_of_measurement"] = "kWh"
        self.tariff = dict(status="ready", available=True, errors=[], unit="EUR/kWh", interval_minutes=15,
                           source_max_age_seconds=172800, intervals=[
                               dict(start_utc=_iso_utc(a), end_utc=_iso_utc(b),
                                    import_price_eur_per_kwh=-0.05, export_price_eur_per_kwh=0.07,
                                    import_source_updated_at_utc=_iso_utc(NOW), export_source_updated_at_utc=_iso_utc(NOW))
                               for a, b in [(NOW, QUARTER + 900), (QUARTER + 900, QUARTER + 1800)]])
        self.calls = []
        self.env = ImmutableSandboxedEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
        self.env.globals.update(states=self.states, state_attr=lambda e, k: self.attrs.get((e, k)),
                                now=lambda: NOW, as_timestamp=_as_timestamp, is_number=_is_number,
                                is_state=lambda e, s: self.states(e) == s,
                                has_value=lambda e: self.states(e) not in ["unknown", "unavailable"])
        self.env.filters.update(combine=_combine, from_json=lambda s, fallback: json.loads(s),
                                timestamp_custom=_timestamp_custom)

    def render(self, source, ctx):
        raw = self.env.from_string(source).render(ctx)
        self.assertLessEqual(len(raw.encode()), 262144)
        value = raw.strip()
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return value

    def normalized_tariff(self, start_at, end_at):
        source = TARIFF["script"]["easee_get_normalized_tariff_intervals"]["sequence"][3][
            "variables"]["normalized_tariff_result"]
        prices = {
            band: {side: dict(source_updated_at_utc=_iso_utc(NOW), price_eur_per_kwh=v)
                   for side, v in [("import", buy), ("export", .05)]}
            for band, buy in [("off_peak", .1), ("peak", .3), ("super_off_peak", -.05)]}
        return self.render(source, dict(
            requested_start_ts=_as_timestamp(start_at), requested_end_ts=_as_timestamp(end_at),
            tariff_schedule_data={f"schedule.{k}": v for k, v in TARIFF["schedule"].items()},
            tariff_source_data=dict(prices=prices)))

    def configure_capacity(self, peak="2500", average="0"):
        self.attrs.update({
            (REG, "capacity_monthly_peak_entity"): "sensor.peak",
            (REG, "capacity_quarter_demand_entity"): "sensor.demand",
            (REG, "capacity_rate_eur_per_kw_year"): {"2026": 60, "2027": 72},
            (REG, "meter_max_age_s"): 60,
            ("sensor.peak", "unit_of_measurement"): "W",
            ("sensor.demand", "unit_of_measurement"): "W",
        })
        self.states.update({"sensor.peak": peak, "sensor.demand": average})
        for key in ("primary", "secondary"):
            self.states[f"input_number.easee_{key}_target_soc"] = "29"
        for row in self.attrs[SUN, "intervals"]:
            row["global_tilted_irradiance_instant_w_m2"] = 0

    def evaluate(self, real_services=False, **ctx):
        for step in SEQUENCE:
            if "variables" in step:
                for name, template in step["variables"].items():
                    ctx[name] = self.render(template, ctx)
            elif "if" in step and self.render(step["if"], ctx):
                return self.render(step["then"][0]["variables"]["result"], ctx)
            elif "action" in step:
                data = {k: self.render(v, ctx) for k, v in step["data"].items()}
                self.calls.append((step["action"], data))
                if step["action"] == "script.easee_get_normalized_tariff_intervals":
                    response = self.normalized_tariff(**data) if real_services else self.tariff
                else:
                    self.assertEqual(step["action"], "script.easee_plan_shared_sessions")
                    response = self.render(ALLOCATOR, data) if real_services else dict(status="ready", errors=[], points={
                        p["key"]: dict(status="ready", floor_a=6, slot_kwh=0.2, cost_eur=0.01)
                        for p in data["points"]})
                ctx[step["response_variable"]] = response
            elif "stop" in step:
                return ctx[step["response_variable"]]
        self.fail("No response")

    def test_capacity_prefers_later_grid_energy_when_first_quarter_already_near_peak(self):
        self.configure_capacity(peak="3500", average="3250")
        self.states["input_boolean.easee_secondary_active"] = "off"
        self.states["input_number.easee_primary_target_soc"] = "27"
        result = self.evaluate(real_services=True)
        point = result["points"]["primary"]
        self.assertEqual(point["status"], "ready")
        self.assertEqual(point["floor_a"], 0)
        self.assertEqual(point["next_slot_start_ts"], QUARTER + 900)
        self.assertEqual(result["capacity_tariff"]["selected"], "peak_aware")
        self.assertAlmostEqual(result["capacity_tariff"]["cost_eur"], 0)

        self.attrs[REG, "capacity_rate_eur_per_kw_year"] = {"2026": 0.01}
        result = self.evaluate(real_services=True)
        self.assertGreater(result["points"]["primary"]["floor_a"], 0)
        self.assertEqual(result["capacity_tariff"]["selected"], "energy_price")

    def test_capacity_scores_shared_peak_once_and_preserves_feasible_targets(self):
        self.configure_capacity()
        result = self.evaluate(real_services=True)
        self.assertEqual([p["status"] for p in result["points"].values()], ["ready", "ready"])
        capacity = result["capacity_tariff"]
        peak = capacity["months"]["2026-11"]["projected_peak_kw"]
        expected_peak = max(
            4 * sum(p["slot_energy_kwh"].get(i, 0) for p in result["points"].values()) + base_kw
            for i, base_kw in enumerate((0.2, 0.3))
        )
        self.assertGreater(peak, 2.5)
        self.assertAlmostEqual(peak, expected_peak)
        self.assertAlmostEqual(capacity["cost_eur"], (peak - 2.5) * 5)
        self.assertNotIn("capacity_tariff", result["points"]["primary"])

    def test_capacity_missing_quarter_sample_preserves_energy_price_plan(self):
        self.configure_capacity()
        self.states.timestamps["sensor.demand"] = QUARTER - 1
        result = self.evaluate(real_services=True)
        self.assertEqual(result["capacity_tariff"]["status"], "meter_unavailable")
        self.assertIsNone(result["capacity_tariff"].get("cost_eur"))
        self.attrs.pop((REG, "capacity_rate_eur_per_kw_year"))
        self.assertEqual(result["points"], self.evaluate(real_services=True)["points"])

    def test_blank_or_omitted_demand_mapping_disables_capacity_planning(self):
        self.configure_capacity()
        for field in ("capacity_monthly_peak_entity", "capacity_quarter_demand_entity"):
            key = REG, field
            original = self.attrs.pop(key)
            for value in (None, ""):
                with self.subTest(field=field, value=value):
                    if value is not None:
                        self.attrs[key] = value
                    result = self.evaluate(real_services=True)
                    self.assertEqual(result["capacity_tariff"], {"status": "disabled"})
                    self.assertEqual(result["status"], "ready")
            self.attrs[key] = original

    def test_capacity_uses_local_month_and_rate_at_year_rollover(self):
        self.configure_capacity(peak="9.399")
        self.attrs["sensor.peak", "unit_of_measurement"] = "kW"
        self.states["input_boolean.easee_secondary_active"] = "off"
        self.states["input_number.easee_primary_target_soc"] = "27"
        before_midnight = _as_timestamp("2026-12-31T22:50:00Z")
        after_midnight = _as_timestamp("2026-12-31T23:01:00Z")
        shift = before_midnight - NOW
        self.attrs[f"input_datetime.easee_primary_departure", "timestamp"] += shift
        for k in ("source_updated_at_utc", "forecast_end_utc"):
            self.attrs[SUN, k] = _iso_utc(_as_timestamp(self.attrs[SUN, k]) + shift)
        for row in self.attrs[SUN, "intervals"] + self.tariff["intervals"]:
            for k, v in row.copy().items():
                if k.endswith("_utc"):
                    row[k] = _iso_utc(_as_timestamp(v) + shift)
        with patch.object(self, "normalized_tariff", return_value=self.tariff):
            with patch(f"{__name__}.NOW", before_midnight):
                result = self.evaluate(real_services=True)["capacity_tariff"]
            months = result["months"]
            self.assertEqual(result["selected"], "energy_price")
            self.assertEqual(result["cost_eur"], 0)
            self.assertAlmostEqual(months["2026-12"]["baseline_kw"], 9.399)
            self.assertEqual(months["2026-12"]["rate_eur_per_kw_year"], 60)
            self.assertEqual(months["2027-01"]["baseline_kw"], 2.5)
            self.assertEqual(months["2027-01"]["rate_eur_per_kw_year"], 72)

            self.tariff["intervals"].pop(0)
            self.tariff["intervals"][0]["start_utc"] = _iso_utc(after_midnight)
            with patch(f"{__name__}.NOW", after_midnight):
                result = self.evaluate(real_services=True)["capacity_tariff"]
                self.assertEqual(list(result["months"]), ["2027-01"])
                self.assertEqual(result["months"]["2027-01"]["baseline_kw"], 2.5)
                del self.attrs[REG, "capacity_rate_eur_per_kw_year"]["2027"]
                self.assertEqual(self.evaluate(real_services=True)["capacity_tariff"]["status"], "rate_unavailable")

    def test_partial_quarter_net_solar_and_phase_limited_ac_request(self):
        result = self.evaluate()
        self.assertEqual(self.calls[0][1], dict(start_at=_iso_utc(NOW), end_at=_iso_utc(QUARTER + 1800)))
        data = self.calls[1][1]
        self.assertEqual((data["circuit_a"], data["priority"], data["minimum_a"]), (24, "primary", 6))
        self.assertEqual(data["points"][0], dict(key="primary", required_kwh=11.75,
                                                 max_a=17, watts_per_amp=460, departure_ts=QUARTER + 1800))
        self.assertEqual(data["slots"][0], dict(start_ts=NOW, end_ts=QUARTER + 900,
                                               solar_w=3700, household_net_w=-3700, month="2026-11",
                                               import_price=-0.05, export_price=0.07))
        self.assertEqual(data["slots"][1]["solar_w"], 0)
        point = result["points"]["primary"]
        self.assertEqual((point["name"], point["device_id"], point["session_id"], point["evaluated_ts"],
                          point["baseline_delivered_kwh"], point["floor_a"]), ("Primary", "id-primary", NOW - 30, NOW, 2, 6))
        self.assertEqual((point["start_ts"], point["end_ts"]), (NOW, QUARTER + 900))

    def test_infeasible_target_uses_whole_percent_margin_and_delivered_energy(self):
        self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
        for active in (False, True):
            self.states["input_boolean.easee_primary_active"] = "on" if active else "off"
            args = {} if active else {"preview_key":"primary"}
            initial = self.evaluate(real_services=True, **args)["points"]["primary"]
            self.assertEqual(initial["status"], "infeasible")
            # 25 minutes at 7.9 kW, 80% efficiency, 1 kWh margin, 50 kWh battery.
            expected = 31 if active else 28
            self.assertEqual(initial["reachable_target_soc"], expected)
            for target, status in [(expected, "ready"), (expected+1, "infeasible")]:
                r = self.evaluate(real_services=True, trial_key="primary", trial_target=target, **args)
                self.assertEqual(r["points"]["primary"]["status"], status)
                self.assertEqual(r["points"]["primary"]["departure_ts"], initial["departure_ts"])

    def test_apply_reachable_target_changes_only_target_and_notifies_only_armed_point(self):
        steps = PACKAGE["script"]["easee_adjust_unreachable_target"]["sequence"]
        self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
        target = "input_number.easee_primary_target_soc"
        active = "input_boolean.easee_primary_active"
        self.states.update({"sensor.easee_primary_status":"charging", "input_boolean.easee_primary_target_reached":"off"})

        def apply(phase):
            for step in phase:
                if "variables" in step:
                    for k,v in step["variables"].items():
                        ctx[k] = self.render(v, ctx) if isinstance(v,str) else v
                elif step.get("condition") == "template":
                    if not self.render(step["value_template"],ctx):
                        return
                elif "repeat" in step:
                    i = 0
                    while self.render(step["repeat"]["while"],ctx):
                        i += 1
                        self.assertLess(i, 10)
                        ctx["repeat"] = {"index":i}
                        apply(step["repeat"]["sequence"])
                elif "if" in step:
                    if self.render(step["if"],ctx):
                        apply(step["then"])
                elif step.get("action") == "script.easee_evaluate_shared_plan":
                    data = {k:self.render(v,ctx) for k,v in step["data"].items()}
                    ctx[step["response_variable"]] = self.evaluate(real_services=True, **data)
                elif step.get("action") == "input_number.set_value":
                    entity = self.render(step["target"]["entity_id"],ctx)
                    self.assertEqual(entity,target)
                    self.states[entity] = str(self.render(step["data"]["value"],ctx))
                elif "event" in step or step.get("action") == "script.easee_point_notify":
                    effects.append(step.get("event",step.get("action")))
                else:
                    self.fail(step)

        for armed,expected in [(False,28),(True,31)]:
            self.states.update({target:"45",active:"on" if armed else "off"})
            original = self.evaluate(real_services=True, preview_key="" if armed else "primary")
            ctx = dict(point=original["points"]["primary"], peers=original["points"])
            effects = []
            apply(steps)
            apply(steps)  # queued duplicate evaluation must not send a second notification
            self.assertEqual(self.states(target),str(expected))
            self.assertEqual(self.states(active),"on" if armed else "off")
            self.assertEqual(effects,["easee_target_adjusted"] + (["script.easee_point_notify"] if armed else []))
            self.assertIn(f"Target lowered to {expected}%.",ctx["message"])

        # A queued result may be obsolete by the time the adjustment runs.
        self.states[target] = "45"
        self.attrs[SUN,"source_updated_at_utc"] = _iso_utc(NOW-1801)
        effects.clear()
        apply(steps)
        self.assertEqual((self.states(target),effects),("45",[]))

    def test_infeasible_without_another_whole_percent_has_no_replacement(self):
        self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
        self.attrs["input_datetime.easee_primary_departure","timestamp"] = NOW+60
        point = self.evaluate(real_services=True)["points"]["primary"]
        self.assertEqual(point["status"],"infeasible")
        self.assertIsNone(point["reachable_target_soc"])

    def test_nighttime_proposal_accepts_ha_text_interval_minutes(self):
        self.attrs[SUN, "interval_minutes"] = "15"
        for row in self.attrs[SUN, "intervals"]:
            row["global_tilted_irradiance_instant_w_m2"] = 0
        self.states["input_boolean.easee_primary_active"] = "off"
        self.assertEqual(self.evaluate(preview_key="primary")["points"]["primary"]["status"], "ready")
        self.assertTrue(all(slot["solar_w"] == 0 for slot in self.calls[-1][1]["slots"]))
        self.attrs[SUN, "interval_minutes"] = "15.5"
        self.assertIn("Normalized solar forecast unavailable or stale", self.evaluate(preview_key="primary")["errors"])

    def test_single_installed_point_preserves_exact_vehicle_watts(self):
        self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
        self.evaluate()
        p, = self.calls[-1][1]["points"]
        self.assertEqual((p["max_a"], p["max_power_w"]), (18, 7900))

    def test_one_overnight_session_spreads_equal_price_energy_with_two_installed_points(self):
        boundaries = [NOW] + [QUARTER + i * 900 for i in range(1, 25)]
        self.attrs[REG, "circuit_a"] = 32
        self.attrs[REG, "points"][0]["max_a"] = 32
        profiles_attr = ("sensor.easee_installation_defaults", "vehicle_profiles")
        profiles = json.loads(self.attrs[profiles_attr])
        profiles["Car"]["phase_count_by_supply_and_charger_mode"]["supply"]["Auto"] = 1
        self.attrs[profiles_attr] = json.dumps(profiles)
        self.attrs[SUN, "forecast_end_utc"] = _iso_utc(boundaries[-1])
        self.attrs[SUN, "intervals"] = [
            dict(start_utc=_iso_utc(QUARTER + i * 900), end_utc=_iso_utc(end),
                 global_tilted_irradiance_instant_w_m2=0)
            for i, end in enumerate(boundaries[1:])
        ]
        price_row = self.tariff["intervals"][0]
        self.tariff["intervals"] = [
            dict(price_row, start_utc=_iso_utc(start), end_utc=_iso_utc(end),
                 import_price_eur_per_kwh=0.2)
            for start, end in zip(boundaries, boundaries[1:])
        ]
        self.normalized_tariff = lambda **_: self.tariff
        self.states.update({
            "input_boolean.easee_secondary_active": "off",
            "input_number.easee_primary_start_soc": "87",
            "input_number.easee_primary_target_soc": "100",
            "sensor.easee_primary_delivered_kwh": "0",
            "sensor.easee_planner_charging_efficiency": "92",
            "sensor.easee_site_maximum_charger_current": "32",
        })
        self.attrs["input_datetime.easee_primary_departure", "timestamp"] = boundaries[-1]

        point = self.evaluate(real_services=True)["points"]["primary"]
        self.assertEqual(point["status"], "ready")
        self.assertEqual(point["max_a"], 32)
        self.assertAlmostEqual(point["planned_kwh"], 6.5 / 0.92)
        self.assertEqual(set(point["slot_energy_kwh"]), set(range(24)))
        self.assertLessEqual(max(w["amps"] for w in point["first_slot_windows"]), 6)
        self.assertAlmostEqual(point["cost_eur"], 0.2 * point["planned_kwh"])

    def test_past_proposed_departure_has_local_actionable_status(self):
        self.states["input_boolean.easee_primary_active"] = "off"
        self.attrs["input_datetime.easee_primary_departure", "timestamp"] = NOW - 1
        p = self.evaluate(preview_key="primary")["points"]["primary"]
        self.assertEqual((p["status"], p["floor_a"], p["cost_eur"]), ("departure_passed", 0, None))
        self.assertIn("choose a later departure", p["errors"][0].lower())
        self.assertEqual([r["key"] for r in self.calls[-1][1]["points"]], ["secondary"])

    def test_single_point_tariff_request_stops_at_selected_minute(self):
        self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
        for minutes, prices in [(0, [.1]), (7, [.1, .3])]:
            with self.subTest(minutes_after_peak=minutes):
                self.calls.clear()
                end = QUARTER + 900 + minutes*60
                self.attrs["input_datetime.easee_primary_departure", "timestamp"] = end + 47
                p = self.evaluate(real_services=True)["points"]["primary"]
                self.assertEqual(self.calls[0][1]["end_at"], _iso_utc(end))
                slots = self.calls[1][1]["slots"]
                self.assertEqual([r["import_price"] for r in slots], prices)
                self.assertEqual(slots[-1]["end_ts"], end)
                self.assertEqual(p["first_slot_windows"][0]["end_ts"], QUARTER + 900)

    def test_autumn_clock_change_keeps_utc_quarters_contiguous(self):
        before = int(_as_timestamp("2026-10-25T02:45:00+02:00"))
        after = int(_as_timestamp("2026-10-25T02:00:00+01:00"))

        def local_time(ts, fmt, local=False):
            hours = (2 if ts < after else 1) if local else 0
            return datetime.fromtimestamp(ts, timezone(timedelta(hours=hours))).strftime(fmt)

        with patch.dict(globals(), NOW=before, QUARTER=before):
            self.setUp()
            self.env.filters["timestamp_custom"] = local_time
            self.attrs[REG, "points"] = self.attrs[REG, "points"][:1]
            p = self.evaluate(real_services=True)["points"]["primary"]
            self.assertEqual([(s["start_ts"], s["end_ts"]) for s in self.calls[-1][1]["slots"]],
                             [(before, after), (after, after + 900)])
            self.assertAlmostEqual(p["planned_kwh"], 7.9/2)

    def test_two_point_three_day_real_tariff_and_planner_renders_fit_ha_limit(self):
        end = QUARTER + 288*900
        self.attrs[SUN, "forecast_end_utc"] = _iso_utc(end)
        self.attrs[SUN, "intervals"] = [
            dict(start_utc=_iso_utc(t), end_utc=_iso_utc(t+900),
                 global_tilted_irradiance_instant_w_m2=500.123 if i % 96 < 48 else 0)
            for i,t in enumerate(range(QUARTER, end, 900))]
        for key, offset in [("primary", 0), ("secondary", 420)]:
            self.attrs[f"input_datetime.easee_{key}_departure", "timestamp"] = end - offset
        result = self.evaluate(real_services=True)
        self.assertEqual(len(self.calls[-1][1]["slots"]), 288)
        for p in result["points"].values():
            self.assertEqual(p["status"], "ready")
            self.assertAlmostEqual(sum(p["slot_energy_kwh"].values()), p["required_kwh"])

    def test_preview_includes_only_requested_inactive_point_and_starts_at_zero(self):
        for key in ["primary", "secondary"]:
            self.states[f"input_boolean.easee_{key}_active"] = "off"
            self.states[f"input_select.easee_{key}_mode"] = "Boost"
            self.states[f"sensor.easee_{key}_delivered_kwh"] = "unavailable"
        self.assertEqual(self.evaluate()["status"], "idle")
        self.assertFalse(self.calls)
        result = self.evaluate(preview_key="secondary")
        self.assertEqual([p["key"] for p in self.calls[-1][1]["points"]], ["secondary"])
        self.assertEqual(result["points"]["secondary"]["required_kwh"], 13.75)
        self.assertEqual(result["points"]["secondary"]["session_id"], 0)

    def test_bad_profile_connection_measurement_or_long_departure_is_local(self):
        for reason in ["profile", "disconnected", "unavailable status", "untrusted energy", "departure"]:
            with self.subTest(reason=reason):
                self.setUp()
                if reason == "profile":
                    self.states["input_select.easee_primary_phase_mode"] = "unconfirmed"
                elif reason == "disconnected":
                    self.states["sensor.primary_status"] = "disconnected"
                elif reason == "unavailable status":
                    self.states["sensor.primary_status"] = "unavailable"
                elif reason == "untrusted energy":
                    self.states["sensor.easee_primary_delivered_kwh"] = "unavailable"
                else:
                    self.attrs["input_datetime.easee_primary_departure", "timestamp"] = QUARTER + 2700
                result = self.evaluate()
                primary = result["points"]["primary"]
                self.assertEqual((primary["status"], primary["floor_a"], primary["cost_eur"]), ("unavailable", 0, None))
                self.assertIn("Primary", result["errors"][0])
                self.assertEqual(result["points"]["secondary"]["floor_a"], 6)
                self.assertEqual(len(self.calls[-1][1]["points"]), 1)

    def test_validated_session_measurement_survives_slow_counter_updates(self):
        self.states.timestamps["sensor.primary_status"] = NOW - 804
        self.states.timestamps["sensor.primary_meter"] = NOW - 1600
        point = self.evaluate()["points"]["primary"]
        self.assertEqual(point["status"], "ready")
        self.assertEqual(point["baseline_delivered_kwh"], 2)

    def test_completed_hardware_never_reserves_or_confirms_soc_even_during_preview(self):
        self.states["sensor.primary_status"] = "completed"
        for active in ["on", "off"]:
            with self.subTest(active=active):
                self.states["input_boolean.easee_primary_active"] = active
                result = self.evaluate(preview_key="primary")
                point = result["points"]["primary"]
                self.assertIn(point["status"], ["completed", "unavailable"])
                self.assertIn("completed", point["errors"][0].lower())
                self.assertEqual((point["floor_a"], point["cost_eur"]), (0, None))
                self.assertEqual([p["key"] for p in self.calls[-1][1]["points"]], ["secondary"])

    def test_two_points_use_vehicle_phase_counts_without_a_wiring_map(self):
        self.evaluate()
        request = self.calls[-1][1]
        self.assertEqual([(p["key"], p["watts_per_amp"]) for p in request["points"]],
                         [("primary", 460), ("secondary", 460)])
        self.assertEqual(request["circuit_a"], 24)

    def test_vehicle_draw_percent_scales_energy_but_not_the_nameplate_amp_cap(self):
        profiles_attr = ("sensor.easee_installation_defaults", "vehicle_profiles")
        base = json.loads(self.attrs[profiles_attr])
        for draw, expected in [(92, (423.2, 17)), (None, (460, 17))]:
            with self.subTest(draw=draw):
                self.attrs[profiles_attr] = json.dumps({"Car": base["Car"] | {"ac_power_per_amp_percent": draw}})
                self.evaluate()
                p = self.calls[-1][1]["points"][0]
                self.assertEqual((p["watts_per_amp"], p["max_a"]), expected)
        for draw in [49, 121, "92", True]:
            with self.subTest(draw=draw):
                self.attrs[profiles_attr] = json.dumps({"Car": base["Car"] | {"ac_power_per_amp_percent": draw}})
                point = self.evaluate()["points"]["primary"]
                self.assertEqual(point["status"], "unavailable")
                self.assertTrue(point["errors"])

    def test_it_two_branch_plan_uses_shared_return_line_current(self):
        self.states["sensor.easee_site_electrical_system"] = "3x220 V"
        self.states["sensor.easee_site_maximum_charger_current"] = "32"
        self.attrs[REG, "circuit_a"] = 32
        for p in self.attrs[REG, "points"]:
            p["max_a"] = 32
        self.attrs["sensor.easee_installation_defaults", "vehicle_profiles"] = json.dumps({
            "Car": {
                "usable_capacity_kwh": 50,
                "phase_count_by_supply_and_charger_mode": {"3x220 V": {"Auto": 2}},
                "max_ac_power_kw_by_supply_and_charger_mode": {"3x220 V": {"Auto": 7.9}},
            }
        })
        self.evaluate()
        for p in self.calls[-1][1]["points"]:
            self.assertEqual(p["max_a"], 29)
            self.assertAlmostEqual(p["watts_per_amp"], 2 * 230 / math.sqrt(3))

    def test_stale_or_incomplete_shared_inputs_never_reach_joint_planner(self):
        for reason in ["forecast age", "tariff age", "future export", "negative irradiance",
                       "forecast gap", "tariff gap", "tariff failure"]:
            with self.subTest(reason=reason):
                self.setUp()
                if reason == "forecast age":
                    self.attrs[SUN, "source_updated_at_utc"] = _iso_utc(NOW - 1801)
                elif reason == "tariff age":
                    self.tariff["intervals"][0]["import_source_updated_at_utc"] = _iso_utc(NOW - 172801)
                elif reason == "future export":
                    self.tariff["intervals"][0]["export_source_updated_at_utc"] = _iso_utc(NOW + 1)
                elif reason == "negative irradiance":
                    self.attrs[SUN, "intervals"][0]["global_tilted_irradiance_instant_w_m2"] = -1
                elif reason == "forecast gap":
                    self.attrs[SUN, "intervals"].pop(0)
                elif reason == "tariff gap":
                    self.tariff["intervals"][0]["end_utc"] = _iso_utc(QUARTER + 899)
                else:
                    self.tariff = None
                result = self.evaluate()
                self.assertEqual(len(self.calls), 1)
                self.assertEqual(result["status"], "unavailable")
                self.assertTrue(result["errors"])
                self.assertTrue(all(p["floor_a"] == 0 and p["cost_eur"] is None for p in result["points"].values()))

    def test_latch_suppresses_replanning_even_if_meter_unavailable(self):
        self.states["input_boolean.easee_primary_target_reached"] = "on"
        self.states["sensor.primary_meter"] = "unavailable"
        self.states["input_select.easee_secondary_mode"] = "Solar only"
        result = self.evaluate()
        self.assertEqual(result["points"]["primary"]["status"], "target_met")
        self.assertEqual(result["points"]["secondary"]["status"], "overridden")
        self.assertFalse(self.calls)

    def test_missing_registry_no_grants(self):
        self.attrs.pop((REG, "points"))
        result = self.evaluate()
        self.assertEqual(result["points"], {})
        self.assertEqual(result["status"], "unavailable")
        self.assertFalse(self.calls)

    def test_installed_inactive_third_point_does_not_invalidate_active_pair(self):
        self.attrs[REG, "points"].append(dict(key="visitor", name="Visitor bay"))
        result = self.evaluate()
        self.assertEqual(result["points"]["visitor"]["status"], "inactive")
        self.assertEqual(result["points"]["primary"]["status"], "ready")

    def test_refresh_matches_mapped_inputs_and_prices_but_not_own_sensor(self):
        refresh = next(a for a in PACKAGE["automation"] if a["id"] == "easee_refresh_shared_plan")
        template = refresh["conditions"][0]["value_template"]
        def changed(entity, unit=None):
            event = dict(entity_id=entity, old_state=None, new_state=dict(attributes={"unit_of_measurement": unit}))
            return self.render(template, dict(trigger=dict(id="mapped_input", event=dict(data=event))))

        self.assertTrue(changed("sensor.primary_status"))
        self.assertTrue(changed("sensor.easee_secondary_delivered_kwh"))
        self.assertTrue(changed("sensor.provider_inject_price", "ct/kWh"))
        self.assertFalse(changed("sensor.easee_shared_plan"))
        self.assertFalse(changed("sensor.easee_primary_proposal"))
        self.assertTrue(changed("input_datetime.easee_primary_departure"))

    def test_auto_preview_filters_connected_inactive_candidates(self):
        repeat = next(a for a in PACKAGE["automation"] if a["id"]=="easee_refresh_point_proposals")["actions"][0]["repeat"]
        branch = repeat["sequence"][0]
        ctx = dict(repeat=dict(item=self.attrs[REG, "points"][0]))
        self.assertFalse(self.render(branch["if"], ctx))
        self.states["input_boolean.easee_primary_active"] = "off"
        self.assertTrue(self.render(branch["if"], ctx))
        self.assertEqual(self.render(branch["then"][0]["data"]["preview_key"], ctx), "primary")
        self.assertEqual(branch["then"][1]["event"], "easee_point_preview")
        ctx["proposal"] = dict(capacity_tariff=dict(status="ready", cost_eur=0))
        template = branch["then"][1]["event_data"].get("capacity_tariff", "{{ {} }}")
        self.assertEqual(self.render(template, ctx), ctx["proposal"]["capacity_tariff"])
        self.states["sensor.primary_status"] = "disconnected"
        self.assertFalse(self.render(branch["if"], ctx))
