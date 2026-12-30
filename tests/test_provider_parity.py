"""Exercise provider templates with local HA state and schedule-service fixtures."""
import ast
import json
import unittest
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from template_loader import ENGLISH_TEMPLATES
from jinja2 import Environment, StrictUndefined
import yaml

from test_installation import load
from test_shared_adapter import _as_timestamp, _combine, _is_number, _iso_utc


ROOT = Path(__file__).resolve().parents[1]
TARIFF = load("easee_tariff_adapter_engie_flex_time/easee_tariff_adapter.yaml")
DAY_NIGHT_TARIFF = yaml.safe_load(
    (ROOT / "packages" / "easee_tariff_adapter_engie_day_night" / "easee_tariff_adapter.yaml").read_text("utf-8")
)
SOLAR = load("easee_solar_adapter.yaml")
SITE = load("easee_installation_inputs.yaml")
RAW = "sensor.easee_open_meteo_raw_solar_forecast"
IRR = "global_tilted_irradiance_instant"
NOW = int(_as_timestamp("2026-10-25T01:00:00Z"))
BANDS = ("peak", "off_peak", "super_off_peak")


def timestamp_custom(ts, fmt, local=False):
    # Brussels offsets for these 2026 fixtures; Windows may not ship IANA tzdata.
    summer = _as_timestamp("2026-03-29T01:00:00Z") <= ts < NOW
    offset = timedelta(hours=1 + int(summer)) if local else timedelta(0)
    return datetime.fromtimestamp(ts, timezone(offset)).strftime(fmt)


def sensor(package, uid):
    return next(s for g in package["template"] for s in g.get("sensor", []) if s["unique_id"] == uid)


class States(dict):
    def __call__(self, entity):
        state = self.get(entity)
        return state.value if state else "unknown"


class ProviderParityTests(unittest.TestCase):
    def setUp(self):
        self.states = States()
        self.attrs = {}
        self.env = Environment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
        self.env.globals.update(states=self.states, state_attr=lambda e, k: self.attrs.get((e, k)),
                                is_number=_is_number, now=lambda: NOW, as_timestamp=_as_timestamp,
                                is_state=lambda e, v: self.states(e) == v,
                                has_value=lambda e: self.states(e) not in ("unknown", "unavailable"))
        self.env.filters.update(timestamp_custom=timestamp_custom, combine=_combine, to_json=json.dumps,
                                from_json=lambda s, fallback: json.loads(s))
        definitions = next(step["variables"]["tariff_sources"] for step in
                           TARIFF["script"]["easee_get_normalized_tariff_intervals"]["sequence"]
                           if "tariff_sources" in step.get("variables", {}))
        self.price_entities = {}
        for i, band in enumerate(BANDS, 1):
            for side, value, unit in (("offtake", str(i * 10), "ct/kWh"), ("injection", str(-i / 100), "€/kWh")):
                suffix = f"_electricity_{band}_{side}_price"
                e, = [source for definition in definitions for source in definition.values() if source.endswith(suffix)]
                self.price_entities[band, side] = e
                self.states[e] = SimpleNamespace(value=value, last_reported=NOW-172800, last_updated=NOW-200000)
                self.attrs[e, "unit_of_measurement"] = unit

    def render(self, template, **ctx):
        if not isinstance(template, str):
            return template
        out = self.env.from_string(template).render(ctx).strip()
        try:
            return ast.literal_eval(out)
        except (ValueError, SyntaxError):
            return out

    def tariff(self, *, package=TARIFF, change_schedule=None, **ctx):
        for step in package["script"]["easee_get_normalized_tariff_intervals"]["sequence"]:
            if "variables" in step:
                for key, value in step["variables"].items():
                    ctx[key] = self.render(value, **ctx)
            elif "action" in step:
                self.assertEqual(step["action"], "schedule.get_schedule")
                schedules = {}
                for entity in step["target"]["entity_id"]:
                    schedule = package["schedule"][entity.split(".")[1]]
                    schedules[entity] = {
                        day: [{key: time.max if t == "24:00" else time.fromisoformat(t)
                               for key, t in block.items()} for block in blocks]
                        for day, blocks in schedule.items() if isinstance(blocks, list)
                    }
                if change_schedule:
                    change_schedule(schedules)
                ctx[step["response_variable"]] = schedules
            elif "stop" in step:
                return ctx[step["response_variable"]]
        self.fail("No tariff response")

    def test_partial_meter_interval_crossing_weekday_peak_uses_each_signed_price(self):
        result = self.tariff(start_at="2026-10-26T05:54:00Z", end_at="2026-10-26T06:08:00Z")
        self.assertEqual(result["errors"], [])
        self.assertEqual([(i["start_utc"], i["end_utc"], i["rate_band"], i["import_price_eur_per_kwh"],
                           i["export_price_eur_per_kwh"]) for i in result["intervals"]], [
            ("2026-10-26T05:54:00Z", "2026-10-26T06:00:00Z", "super_off_peak", 0.30, -0.03),
            ("2026-10-26T06:00:00Z", "2026-10-26T06:08:00Z", "peak", 0.10, -0.01)])
        self.assertEqual(result["intervals"][0]["import_source_updated_at_utc"], _iso_utc(NOW-172800))

    def test_brussels_transition_sundays_use_local_weekend_bands_without_utc_gaps(self):
        for start, hours, offsets in [
                ("2026-03-28T23:00:00Z", 23, ("+0100", "+0200")),
                ("2026-10-24T22:00:00Z", 25, ("+0200", "+0100"))]:
            with self.subTest(start=start):
                epoch = int(_as_timestamp(start))
                rows = self.tariff(start_at=start, end_at=epoch+hours*3600)["intervals"]
                self.assertEqual(len(rows), hours*4)
                self.assertEqual((rows[0]["start_local"][-5:], rows[-1]["end_local"][-5:]), offsets)
                for i, row in enumerate(rows):
                    self.assertEqual((row["start_utc"], row["end_utc"]),
                                     (_iso_utc(epoch+900*i), _iso_utc(epoch+900*(i+1))))
                    hour = int(row["start_local"][11:13])
                    self.assertEqual(row["rate_band"], "super_off_peak" if 1 <= hour < 7 or 11 <= hour < 17
                                     else "off_peak")

    def test_invalid_tariff_source_or_request_never_returns_partial_prices(self):
        e = self.price_entities["off_peak", "injection"]
        for age, unit, value, message in [(172801, "EUR/kWh", "1", "stale"), (-1, "EUR/kWh", "1", "stale"),
                                         (0, "USD/kWh", "1", "unsupported"), (0, "ct/kWh", "x", "non-numeric"),
                                         (0, "ct/kWh", "unavailable", "unavailable")]:
            with self.subTest(age=age, unit=unit, value=value):
                self.states[e].last_reported, self.states[e].value = NOW-age, value
                self.attrs[e, "unit_of_measurement"] = unit
                result = self.tariff(end_at=NOW+900)
                self.assertIn(message, " ".join(result["errors"]))
                self.assertEqual((result["available"], result["intervals"]), (False, []))
        self.states[e].value = "0"
        for end, msg in [(None, "required"), (NOW, "after"), (NOW+604801, "seven-day")]:
            result = self.tariff(**({"end_at": end} if end else {}))
            self.assertIn(msg, " ".join(result["errors"]))
            self.assertFalse(result["intervals"])

    def test_schedule_gap_or_overlap_invalidates_whole_response(self):
        for band, blocks in [("super_off_peak", []), ("peak", [{"from": time(2), "to": time(3)}])]:
            with self.subTest(band=band):
                def change(schedule):
                    schedule["schedule.easee_tariff_"+band]["sunday"] = blocks
                result = self.tariff(start_at=NOW-3*3600, end_at=NOW+3600, change_schedule=change)
                self.assertIn("exactly one tariff band", " ".join(result["errors"]))
                self.assertEqual((result["available"], result["intervals"]), (False, []))

    def test_current_tariff_requires_exactly_one_active_known_schedule(self):
        definition = sensor(TARIFF, "easee_current_tariff")
        for values, expected in [(("on", "off", "off"), "Peak"), (("off", "on", "off"), "Off-peak"),
                                 (("off", "off", "on"), "Super off-peak"), (("on", "on", "off"), None),
                                 (("off", "off", "off"), None), (("on", "off", "unavailable"), None)]:
            with self.subTest(values=values):
                for band, value in zip(BANDS, values):
                    self.states["schedule.easee_tariff_"+band] = SimpleNamespace(value=value)
                self.assertEqual(self.render(definition["availability"]), expected is not None)
                if expected:
                    self.assertEqual(self.render(definition["state"]), expected)

    def test_engie_day_night_adapter_uses_fixed_prices_and_meter_schedule(self):
        weekday = self.tariff(
            package=DAY_NIGHT_TARIFF,
            start_at="2026-10-26T04:50:00Z",
            end_at="2026-10-26T05:10:00Z",
        )
        self.assertEqual(weekday["errors"], [])
        self.assertEqual(
            [(row["rate_band"], row["import_price_eur_per_kwh"], row["export_price_eur_per_kwh"])
             for row in weekday["intervals"]],
            [("night", 0.15, 0.04), ("day", 0.30, 0.04)],
        )

        weekend = self.tariff(
            package=DAY_NIGHT_TARIFF,
            start_at="2026-10-31T04:50:00Z",
            end_at="2026-10-31T05:10:00Z",
        )
        self.assertEqual(weekend["errors"], [])
        self.assertTrue(all(row["rate_band"] == "night" for row in weekend["intervals"]))

    def test_open_meteo_samples_and_availability(self):
        definition = sensor(SOLAR, "easee_normalized_solar_forecast")
        self.states[RAW] = SimpleNamespace(value="2", last_updated=NOW-1800)
        forecast = {"time": [NOW, NOW+900], IRR: [0, 620]}
        self.attrs[RAW, "minutely_15"] = forecast
        self.attrs[RAW, "minutely_15_units"] = {IRR: "W/m²"}
        self.assertTrue(self.render(definition["availability"]))
        self.assertEqual(self.render(definition["state"]), 0.5)
        attrs = {k: self.render(v) for k, v in definition["attributes"].items()}
        self.assertEqual((attrs["forecast_start_utc"], attrs["forecast_end_utc"], attrs["source_updated_at_utc"]),
                         (_iso_utc(NOW), _iso_utc(NOW+1800), _iso_utc(NOW-1800)))
        self.assertEqual(attrs["intervals"], [{"start_utc": _iso_utc(NOW+i*900), "end_utc": _iso_utc(NOW+(i+1)*900),
                                               IRR+"_w_m2": float(value)} for i, value in enumerate([0, 620])])
        for times, values, unit, age in [([NOW, NOW+900], [0, 2], "W/m²", 1801),
                                         ([NOW, NOW+900], [0, 2], "W/m²", -1),
                                         ([NOW, NOW+900], [0, 2], "kW/m²", 0),
                                         ([NOW, NOW+800], [0, 2], "W/m²", 0),
                                         ([NOW, NOW+900], [0], "W/m²", 0),
                                         ([NOW, NOW+900], [0, None], "W/m²", 0)]:
            with self.subTest(times=times, values=values, unit=unit, age=age):
                self.states[RAW].last_updated = NOW-age
                self.attrs[RAW, "minutely_15"], self.attrs[RAW, "minutely_15_units"] = (
                    {"time": times, IRR: values}, {IRR: unit})
                self.assertFalse(self.render(definition["availability"]))

    def test_site_defaults_feed_meter_and_solar_adapters(self):
        circuit = sensor(SITE, "easee_circuit_installation")["attributes"]
        defaults = sensor(SITE, "easee_installation_defaults")["attributes"]
        for uid in ("easee_site_minimum_charging_current", "easee_site_maximum_charger_current"):
            self.states["sensor."+uid] = SimpleNamespace(value=str(self.render(sensor(SITE, uid)["state"])))
        self.assertEqual([self.render(defaults[k]) for k in ("inside_schedule_min_a", "outside_schedule_min_a",
                         "solar_max_a", "boost_max_a", "solar_only_max_a", "planner_ev_ac_to_battery_efficiency_percent",
                         "planner_ev_target_energy_margin_kwh")], [6, 0, 32, 32, 32, 92, 0])
        self.assertEqual(self.render(sensor(SITE, "easee_site_electrical_system")["state"]), "3x220 V")
        self.assertEqual((SITE["input_text"]["easee_site_p1_power_entity"]["initial"],
                          SITE["input_text"]["easee_site_home_batteries_power_entity"]["initial"],
                          circuit["import_energy_entity"], circuit["export_energy_entity"]),
                         ("sensor.p1_meter_power_import_power", "sensor.home_batteries_power_import",
                          "sensor.p1_meter_power_import_energy_import", "sensor.p1_meter_power_import_energy_export"))
        primary = next(p for p in self.render(circuit["points"]) if p["key"] == circuit["primary_key"])
        self.assertEqual((primary["status_entity"], primary["power_entity"], primary["current_entity"],
                          primary["energy_entity"], primary["max_a"]),
                         ("sensor.garage_easee_primary_charger_status", "sensor.garage_easee_primary_charger_power",
                          "sensor.garage_easee_primary_charger_current",
                          "sensor.garage_easee_primary_charger_session_energy", 32))
        for uid, attr, expected in [("easee_site_pv_capacity", "site_pv_capacity_kwp", 9),
                                    ("easee_site_pv_inverter_limit", "site_pv_inverter_limit_kw", 8),
                                    ("easee_site_household_base_load", "site_household_base_load_w", 400)]:
            self.attrs["sensor.easee_installation_defaults", attr] = self.render(defaults[attr])
            definition = sensor(SOLAR, uid)
            self.assertTrue(self.render(definition["availability"]))
            self.assertEqual(self.render(definition["state"]), expected)
            self.attrs["sensor.easee_installation_defaults", attr] = -1
            self.assertFalse(self.render(definition["availability"]))

    def test_open_meteo_request_before_circuit_sensor_exists(self):
        self.attrs["zone.home", "latitude"], self.attrs["zone.home", "longitude"] = 50, 4
        request, = SITE["rest"]
        self.assertEqual(request["resource"], "https://api.open-meteo.com/v1/forecast")
        self.assertEqual({k: str(self.render(v)) for k, v in request["params"].items()},
                         dict(latitude="50", longitude="4", tilt="20", azimuth="45", timezone="Europe/Brussels",
                              timeformat="unixtime", minutely_15=IRR, forecast_minutely_15="288"))

    def test_point_vehicle_selection_uses_installation_profile_capacities_and_phase_facts(self):
        encoded = self.render(sensor(SITE, "easee_installation_defaults")["attributes"]["vehicle_profiles"])
        self.attrs["sensor.easee_installation_defaults", "vehicle_profiles"] = encoded
        profiles = json.loads(encoded)
        modes = ("1-phase", "Automatic", "3-phase")
        for key in ("primary", "secondary"):
            point = load(f"easee_installation_point_{key}.yaml")
            selector, = [s for group in point["template"] for s in group.get("select", [])
                         if s["unique_id"] == f"easee_{key}_vehicle"]
            self.assertEqual(self.render(selector["options"]), ["Select vehicle", "VW ID.3", "Peugeot e-Expert"])
            for saved, expected in [("missing", "Select vehicle"), ("VW ID.3", "VW ID.3"), ("Peugeot e-Expert", "Peugeot e-Expert")]:
                self.states[f"input_text.easee_{key}_saved_vehicle"] = SimpleNamespace(value=saved)
                self.assertEqual(self.render(selector["state"]), expected)
        for vehicle, capacity, one_phase, automatic in [
                ("VW ID.3", 58, (7.4, 1), (7.9, 2)),
                ("Peugeot e-Expert", 68, (7, 1), (None, None))]:
            profile = profiles[vehicle]
            self.assertEqual(profile["usable_capacity_kwh"], capacity)
            for supply, expected in [("3x220 V", [one_phase, automatic, (None, None)]),
                                     ("3x400 V + N", [(7.4, 1), (11, 3), (11, 3)])]:
                self.assertEqual([(profile["max_ac_power_kw_by_supply_and_charger_mode"][supply][mode],
                                   profile["phase_count_by_supply_and_charger_mode"][supply][mode])
                                  for mode in modes], expected)
