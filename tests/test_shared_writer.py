import ast
from itertools import product
import unittest
from pathlib import Path
from types import SimpleNamespace

import yaml
from template_loader import ENGLISH_TEMPLATES
from jinja2 import StrictUndefined
from jinja2.nativetypes import NativeEnvironment


ROOT = Path(__file__).resolve().parents[1]
ENV = NativeEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)


def load(name):
    return yaml.safe_load((ROOT / "packages" / name).read_text(encoding="utf-8"))


def demand(key, floor=0, ceiling=32, watts=0, paid=0, protected=False):
    return dict(key=key, floor=floor, ceiling=ceiling, watts=watts, wpa=230,
                prior_floor_w=paid, surplus_metered=True, protected=protected)


class SharedWriterTests(unittest.TestCase):
    def test_circuit_command_supplies_only_p1_for_all_phases(self):
        script = load("easee_charging_controller_automations.yaml")["script"]["easee_record_circuit_command"]
        write = next(s for s in script["sequence"] if s["action"] == "easee.set_circuit_dynamic_limit")
        for amps in (0, 16, 32):
            payload = {k: ENV.from_string(str(v)).render(amps=amps, primary_device_id="primary")
                       for k, v in write["data"].items()}
            self.assertEqual(payload, dict(device_id="primary", current_p1=amps, time_to_live=0))

    @classmethod
    def setUpClass(cls):
        source = load("easee_charging_controller_automations.yaml")["script"]["easee_allocate_shared_current"]
        cls.allocate = ENV.from_string(source["sequence"][0]["variables"]["allocation"])
        cls.actions = load("easee_charging_controller_automations.yaml")["automation"][0]["actions"]

    def result(self, rows, circuit=32, priority="Balanced", export=0, turn=0):
        value = self.allocate.render(rows=rows, circuit_a=circuit, priority=priority,
                                     net_export_w=export, turn=turn, minimum_a=6)
        return ast.literal_eval(value.strip()) if isinstance(value, str) else value

    def test_priority_solar_at_night_reserves_nothing(self):
        r = self.result([demand("primary"), demand("secondary", 32)], priority="primary")
        self.assertEqual(r["caps"], {"primary": 0, "secondary": 32})

    def test_running_single_solar_point_holds_minimum_but_never_starts_on_deficit(self):
        row = dict(demand("primary", watts=1380), previous_a=6)
        for export, expected in [(0, 6), (-1280, 0), (-1400, 0)]:
            r = self.result([row], export=export)
            self.assertEqual((r["circuit"], r["grid"]["primary"]), (expected, 0))
        self.assertEqual(self.result([dict(row, previous_a=0)])["circuit"], 0)
        self.assertEqual(self.result([row, demand("secondary", ceiling=0)])["circuit"], 0)

    def test_priority_solar_gets_contested_measured_surplus_before_boost(self):
        r = self.result([demand("primary"), demand("secondary", 32)],
                        priority="primary", export=100 + 6*230)
        self.assertEqual(r["caps"], {"primary": 6, "secondary": 26})

    def test_reclaims_surplus_not_grid_floor_and_shares_with_new_point(self):
        r = self.result([demand("primary", 6, watts=18*230, paid=6*230),
                         demand("secondary")], export=100)
        self.assertEqual(sum(r["caps"].values()), 18)
        self.assertGreaterEqual(r["caps"]["secondary"], 6)
        self.assertEqual(r["grid"]["primary"], 6)

    def test_unmeasured_floor_increase_does_not_grant_same_watts_twice(self):
        r = self.result([demand("primary", 12, watts=12*230, paid=6*230),
                         demand("secondary")], export=100)
        self.assertEqual(r["caps"], {"primary": 12, "secondary": 0})

    def test_shortage_protects_a_feasible_deadline(self):
        r = self.result([demand("primary", 32), demand("secondary", 12, protected=True)],
                        circuit=12)
        self.assertEqual(r["caps"], {"primary": 0, "secondary": 12})

    def test_subminimum_contention_rotates_between_stable_turns(self):
        points = [demand("primary", 32), demand("secondary", 32)]
        for turn, key in enumerate(("primary", "secondary", "primary")):
            r = self.result(points, circuit=9, turn=turn)
            self.assertEqual(r["caps"][key], 9)
            self.assertEqual(r["circuit"], 9)

    def test_two_point_allocations_obey_current_and_solar_budgets_in_either_order(self):
        for cap,export,priority in product((6,11,12,17,32),(0,1480,2860,5000),
                                          ("Balanced","primary","secondary")):
            for floor_a,floor_b in ((0,0),(6,0),(0,12),(12,12)):
                a = demand("primary",floor_a,ceiling=16)
                b = dict(demand("secondary",floor_b,ceiling=12),wpa=460)
                result = self.result([a,b],circuit=cap,priority=priority,export=export)
                self.assertEqual(result,self.result([b,a],circuit=cap,priority=priority,export=export))
                grants,paid = result["caps"],result["grid"]
                self.assertLessEqual(sum(grants.values()),cap)
                self.assertEqual(sum(grants.values()),result["circuit"])
                for p in (a,b):
                    key=p["key"]
                    self.assertTrue(grants[key]==0 or 6<=grants[key]<=p["ceiling"])
                    self.assertTrue(0<=paid[key]<=min(p["floor"],grants[key]))
                solar=sum((grants[p["key"]]-paid[p["key"]])*p["wpa"] for p in (a,b))
                self.assertLessEqual(solar,max(0,export-100))

    def test_startup_requires_post_command_effective_zero_for_every_point(self):
        boot = next(a for a in self.actions if "phase != 'running'" in a.get("if", ""))
        test = ENV.from_string(next(step["if"] for step in boot["then"]
                                    if "phase in ['confirming','blocked']" in step.get("if", "")))
        for confirmed, amps, expected in ((False, 0, False), (True, 16, False), (True, 0, True)):
            rows = [dict(confirmed=True, effective=0), dict(confirmed=confirmed, effective=amps)]
            self.assertEqual(test.render(snapshot=dict(errors=[], rows=rows), phase="confirming",
                                         point_limits=True, circuit_feedback=dict(zero=True)), expected)

    def test_unconfirmed_restriction_blocks_all_dependent_increases(self):
        gate = next(a for a in self.actions if "point_limits and (reductions" in a.get("if", ""))
        test = ENV.from_string(gate["if"])
        self.assertIs(test.render(point_limits=True, reductions=[], snapshot=dict(rows=[dict(confirmed=False)])), True)
        self.assertEqual(gate["then"][-1]["stop"], "Wait for newly reported restrictions")

    def snapshot_fixture(self, departure=980):
        source = next(a["variables"]["snapshot"] for a in self.actions if "snapshot" in a.get("variables", {}))
        env = NativeEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
        p = dict(key="primary", status_entity="sensor.status", power_entity="sensor.power",
                 limit_entity="sensor.cap", device_id="device", max_a=32)
        class States(dict):
            def __call__(self, entity):
                return self.get(entity, "unknown")

            def __getitem__(self, entity):
                return SimpleNamespace(last_reported=990, last_changed=900)

        states = States({"input_boolean.easee_charging_settings_initialized":"on",
                         "sensor.status":"charging","sensor.power":0,"sensor.p1":0,
                         "sensor.battery":0,"sensor.cap":6, "input_select.easee_primary_mode":"Default",
                         "input_number.easee_circuit_limit_sent":6,"sensor.easee_site_maximum_charger_current":32,
                         "input_select.easee_primary_phase_mode":"1-phase","select.easee_primary_vehicle":"EV",
                         "input_boolean.easee_primary_active":"on","sensor.easee_primary_delivered_kwh":1,
                         "input_number.easee_primary_start_soc":40,"input_number.easee_primary_target_soc":80,
                         "input_number.easee_primary_cap_sent":6,"input_number.easee_primary_grid_floor_sent":6})
        units = {"sensor.power":"kW","sensor.p1":"W","sensor.battery":"W","sensor.cap":"A"}
        env.globals.update(states=states, as_timestamp=lambda value, default: value,
                           has_value=lambda e: e in states, is_state=lambda e,v: states(e)==v,
                           is_number=lambda v:isinstance(v, (int,float)), device_id=lambda e:"device",
                           state_attr=lambda e,k: units.get(e) if k=="unit_of_measurement" else departure)
        plan = dict(session_id=900, vehicle="EV", phase_mode="1-phase", device_id="device",
                    mode="Default", start_soc=40, target_soc=80, departure_ts=departure//60*60,
                    status="ready", baseline_delivered_kwh=1, slot_kwh=0.25,
                    first_slot_windows=[dict(start_ts=995,end_ts=1010,amps=12)])
        ctx = dict(points=[p], point_limits=True, p1="sensor.p1", battery="sensor.battery", use_battery=True, meter_age=60,
                   charger_age=300, priority="Balanced", schedule="on", scheduled=6, solar_cap=32, boost=32,
                   solar_only=32, minimum=6, supply="site", plan_ts=990, plan={"primary":plan},
                   profiles={"EV":dict(phase_count_by_supply_and_charger_mode={"site":{"1-phase":1}},
                                       max_ac_power_kw_by_supply_and_charger_mode={"site":{"1-phase":7}})})
        template = env.from_string(source)
        return states, plan, ctx, template

    def test_edit_invalidates_smart_window_until_replanned(self):
        states, plan, ctx, template = self.snapshot_fixture()
        ctx.update(point_limits=False, schedule="off", scheduled=0)
        states["input_number.easee_primary_target_soc"] = 40
        # HA's helper carries :20 seconds (timestamp 980); the planned minute is 960.
        for target, departure, expected in [(80,960,0),(40,1020,0),(40,960,12)]:
            plan.update(target_soc=target, departure_ts=departure)
            raw = template.render(ts=1000, **ctx)
            snap = ast.literal_eval(raw.strip()) if isinstance(raw, str) else raw
            self.assertEqual(snap["rows"][0]["floor"], expected)

    def test_vehicle_draw_percent_sets_surplus_watts_but_keeps_nameplate_cap(self):
        states, _, ctx, template = self.snapshot_fixture()
        states["input_select.easee_primary_mode"] = "Boost"
        profile = ctx["profiles"]["EV"]
        for draw, expected in [(92, (211.6, 30)), (None, (230, 30)), (150, (0, 0)), (True, (0, 0))]:
            with self.subTest(draw=draw):
                ctx["profiles"] = {"EV": profile | {"ac_power_per_amp_percent": draw}}
                row = ast.literal_eval(str(template.render(ts=1000, **ctx)).strip())["rows"][0]
                self.assertEqual((row["wpa"], row["ceiling"]), expected)

    def test_site_current_caps_both_points_even_when_boost_is_higher(self):
        states, _, ctx, template = self.snapshot_fixture()
        second = dict(ctx["points"][0], key="secondary")
        ctx["points"].append(second)
        states.update({k.replace("primary","secondary"): v for k,v in states.items() if "primary" in k})
        states.update({"sensor.easee_site_maximum_charger_current":10,
                       "input_select.easee_primary_mode":"Boost", "input_select.easee_secondary_mode":"Boost"})
        snap = ast.literal_eval(str(template.render(ts=1000, **ctx)).strip())
        self.assertEqual(snap["errors"], [])
        self.assertEqual(self.result(snap["rows"])["caps"], {"primary":10, "secondary":10})
        states["sensor.easee_site_maximum_charger_current"] = "unavailable"
        self.assertTrue(ast.literal_eval(str(template.render(ts=1000, **ctx)).strip())["errors"])

    def test_single_manual_modes_do_not_require_a_smart_vehicle_profile(self):
        states, _, ctx, template = self.snapshot_fixture()
        states["select.easee_primary_vehicle"] = "unavailable"
        states["input_boolean.easee_primary_active"] = "off"
        ctx.update(point_limits=False, schedule="on", scheduled=12)
        for mode, expected in [("Default",12),("Boost",32),("Solar only",7)]:
            states["input_select.easee_primary_mode"] = mode
            snap = ast.literal_eval(str(template.render(ts=1000, **ctx)).strip())
            self.assertEqual(self.result(snap["rows"], export=1800)["circuit"], expected)

    def test_single_point_live_feedback_and_boost(self):
        states, _, ctx, template = self.snapshot_fixture()
        ctx.update(point_limits=False, schedule="off", scheduled=0)
        states["input_boolean.easee_primary_active"] = "off"
        for mode, previous, power_kw, import_w, expected in [
                ("Default", 6, 1.38, 0, 6), ("Solar only", 6, 1.38, 0, 6),
                ("Solar only", 16, 3.68, 2500, 15), ("Default", 16, 3.68, 2500, 15),
                ("Solar only", 6, 1.38, 1280, 0), ("Default", 0, 0, -1479, 0),
                ("Default", 0, 0, -1480, 6), ("Boost", 0, 0, 0, 32)]:
            with self.subTest(mode=mode, previous=previous, import_w=import_w):
                states.update({"input_select.easee_primary_mode":mode,"sensor.power":power_kw,
                               "sensor.p1":import_w,"input_number.easee_circuit_limit_sent":previous})
                raw = template.render(ts=1000, **ctx)
                snap = ast.literal_eval(raw.strip()) if isinstance(raw, str) else raw
                self.assertEqual(snap["errors"], [])
                for circuit in (32, 20):
                    self.assertEqual(self.result(snap["rows"], circuit=circuit, export=-import_w)["circuit"],
                                     min(circuit, expected))

    def test_writer_uses_current_session_window_not_an_old_or_future_grant(self):
        states, plan, ctx, template = self.snapshot_fixture()
        for ts, session, expected in ((1000,900,12),(1010,900,0),(1000,899,6)):
            plan["session_id"] = session
            raw = template.render(ts=ts, **ctx)
            value = ast.literal_eval(raw.strip()) if isinstance(raw, str) else raw
            self.assertEqual(value["errors"], [])
            self.assertEqual(value["rows"][0]["floor"], expected)

        # A 7 kW car can accept its full vehicle power at a 31 A circuit command.
        # Never round up the installation's electrical limit along with the vehicle.
        ctx["point_limits"] = False
        plan["session_id"] = 900
        plan["first_slot_windows"][0]["amps"] = 31
        for site_limit in (32, 30):
            states["sensor.easee_site_maximum_charger_current"] = site_limit
            raw = template.render(ts=1000, **ctx)
            value = ast.literal_eval(raw.strip()) if isinstance(raw, str) else raw
            self.assertEqual(value["rows"][0]["floor"], min(31, site_limit))

    def test_rollover_respects_next_window_budget_and_target_latch(self):
        states, plan, ctx, template = self.snapshot_fixture(departure=1080)
        plan.update(end_ts=1010, next_slot=dict(
            windows=[dict(start_ts=1015, end_ts=1030, amps=8)], slot_kwh=0.125))
        for ts, delivered, latched, expected in [
                (1010, 1.25, "off", 0), (1015, 1.25, "off", 8),
                (1016, 1.375, "off", 0), (1017, 1.25, "on", 0), (1030, 1.25, "off", 0)]:
            with self.subTest(ts=ts):
                states["sensor.easee_primary_delivered_kwh"] = delivered
                states["input_boolean.easee_primary_target_reached"] = latched
                snap = ast.literal_eval(str(template.render(ts=ts, **ctx)).strip())
                self.assertEqual(snap["errors"], [])
                self.assertEqual(snap["rows"][0]["floor"], expected)
