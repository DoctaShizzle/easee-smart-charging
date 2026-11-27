"""Exercise production writer actions across ticks with independently reported charger limits."""
import ast
from datetime import datetime, timezone
import re
import unittest
from types import SimpleNamespace

from jinja2 import Environment, StrictUndefined

from test_shared_writer import load


class WriterFixture:
    def __init__(self, points):
        self.points = points
        self.t = 1100
        self.commands = []
        self.fail_device = None
        self.site = "sensor.easee_circuit_installation"
        self.attrs = {(self.site, "points"): points, (self.site, "primary_key"): "primary",
                      (self.site, "use_home_batteries"): True,
                      (self.site, "circuit_a"): 32, (self.site, "meter_max_age_s"): 60,
                      (self.site, "charger_max_age_s"): 300,
                      ("sensor.easee_installation_defaults", "vehicle_profiles"): {
                          "EV": {"phase_count_by_supply_and_charger_mode": {"site":{"Auto":1}},
                                 "max_ac_power_kw_by_supply_and_charger_mode": {"site":{"Auto":8}}}}}
        self.devices = {}
        self.values = {}
        self.reported = {}
        self.changed = {}
        for k,v in {
            "select.easee_charger_priority":"Balanced", "sensor.easee_site_minimum_charging_current":6,
            "sensor.easee_site_maximum_charger_current":32, "input_select.easee_circuit_reconciliation":"cold",
            "input_boolean.easee_charging_settings_initialized":"on", "input_number.easee_circuit_limit_sent":32,
            "sensor.easee_site_electrical_system":"site", "input_text.easee_site_p1_power_entity":"sensor.grid",
            "input_text.easee_site_home_batteries_power_entity":"sensor.storage", "sensor.grid":0,"sensor.storage":0,
            "schedule.easee_charging_schedule":"on", "input_number.easee_inside_schedule_min_a":6,
            "input_number.easee_solar_max_a":32, "input_number.easee_solar_only_max_a":32,
            "input_number.easee_boost_max_a":32}.items():
            self.set(k,v)
        for p in points:
            stem = "easee_" + p["key"] + "_"
            for name, value in [("input_select."+stem+"mode","Boost"),("input_boolean."+stem+"active","off"),
                                ("select."+stem+"vehicle","EV"),("input_select."+stem+"phase_mode","Auto"),
                                ("input_number."+stem+"cap_sent",32),("input_number."+stem+"grid_floor_sent",0)]:
                self.set(name,value)
            for field,value,unit in [("status_entity","charging",None),("power_entity",0,"W"),
                                     ("energy_entity",0,"kWh"),("limit_entity",32,"A")]:
                e = p[field]
                self.devices[e] = p["device_id"]
                self.attrs[e,"unit_of_measurement"] = unit
                self.set(e,value)
        for e in ["sensor.grid","sensor.storage"]:
            self.attrs[e,"unit_of_measurement"] = "W"
        self.env = Environment(undefined=StrictUndefined)
        self.env.filters["regex_match"] = lambda v, regex: bool(re.match(regex,v))
        self.env.globals.update(states=self, state_attr=lambda e,k:self.attrs.get((e,k)),
                                is_state=lambda e,v:self(e)==v, has_value=lambda e:self(e) not in ["unknown","unavailable"],
                                as_timestamp=lambda v,default=0:v.timestamp() if isinstance(v,datetime) else v,
                                is_number=lambda v:str(v).lstrip("-").replace(".","",1).isdigit(),
                                device_id=self.devices.get, now=lambda:datetime.fromtimestamp(self.t, timezone.utc))
        package = load("easee_charging_controller_automations.yaml")
        self.actions = package["automation"][0]["actions"]
        self.scripts = package["script"]
        self.t += 12

    def set(self, entity, value):
        value = str(value)
        if self.values.get(entity) != value:
            self.changed[entity] = self.t
        self.values[entity] = value
        self.reported[entity] = self.t

    def __call__(self, entity):
        return self.values.get(entity, "unknown")

    def __getitem__(self, entity):
        return SimpleNamespace(last_reported=self.reported[entity],last_changed=self.changed[entity],
                               last_updated=self.changed[entity])

    def render(self, value, ctx):
        if isinstance(value, dict):
            return {k:self.render(v,ctx) for k,v in value.items()}
        if not isinstance(value, str) or not any(tag in value for tag in ("{{","{%")):
            return value
        text = self.env.from_string(value).render(ctx).strip()
        try:
            return ast.literal_eval(text)
        except (ValueError,SyntaxError):
            return text

    def execute(self, steps, ctx):
        for s in steps:
            if "variables" in s:
                for k,v in s["variables"].items():
                    ctx[k] = self.render(v,ctx)
            elif "if" in s:
                stop = self.execute(s.get("then" if self.render(s["if"],ctx) else "else",[]),ctx)
                if stop:
                    return stop
            elif "repeat" in s:
                for item in self.render(s["repeat"]["for_each"],ctx):
                    stop = self.execute(s["repeat"]["sequence"],dict(ctx,repeat={"item":item}))
                    if stop:
                        return stop
            elif "stop" in s:
                return s
            elif "event" in s:
                self.render(s["event_data"],ctx)
            else:
                action = s["action"]
                data = self.render(s.get("data",{}),ctx)
                if action.startswith("script."):
                    try:
                        stop = self.execute(self.scripts[action[7:]]["sequence"],data)
                    except ConnectionError:
                        if s.get("continue_on_error"):
                            continue
                        raise
                    if "response_variable" in s:
                        ctx[s["response_variable"]] = data[stop["response_variable"]]
                elif action.startswith("easee."):
                    self.commands.append((action,data))
                    if data["device_id"]==self.fail_device:
                        raise ConnectionError
                elif action in ["input_number.set_value","input_select.select_option","input_datetime.set_datetime"]:
                    self.set(self.render(s["target"]["entity_id"],ctx),next(iter(data.values())))
                elif not action.startswith("persistent_notification."):
                    raise AssertionError(action)

    def tick(self, trigger=None):
        self.commands.clear()
        self.execute(self.actions,{"trigger":trigger or {"platform":"time_pattern"}})
        self.t += 1
        return [(d["device_id"],d.get("current",d.get("current_p1"))) for _,d in self.commands]


class WriterSequenceTests(unittest.TestCase):
    def test_idle_sources_and_confirmed_caps_do_not_expire_but_p1_still_does(self):
        for count in (1, 2):
            w = self.fixture(count)
            for p in w.points:
                w.set(p["status_entity"], "disconnected")
            w.tick()
            for p in w.points:
                w.set(p["limit_entity"], 0)
            w.tick()
            w.t = 2400  # Five-minute refresh after a long quiet period.
            w.set("sensor.grid", 0)
            primary = w.points[0]["device_id"]
            self.assertEqual(w.tick(), [(primary, 0)])
            self.assertEqual(w("input_select.easee_circuit_reconciliation"), "running")
            w.t += 10
            self.assertEqual(w.tick(), [])
            w.t += 61
            w.tick()
            self.assertEqual(w("input_select.easee_circuit_reconciliation"), "confirming")

    def fixture(self, count):
        return WriterFixture([dict(key=k, device_id="ab"[i]*32,max_a=32,
                                   **{field:"sensor."+k+"_"+field for field in
                                      ["status_entity","power_entity","energy_entity","limit_entity"]})
                              for i,k in enumerate(["primary","secondary"][:count])])

    def test_solo_restart_runs_without_any_charger_limit_reports(self):
        w = self.fixture(1)
        p = w.points[0]
        w.set(p["limit_entity"], "unavailable")
        self.assertEqual(w.tick(), [(p["device_id"],0)])
        self.assertEqual(w.tick(), [])
        self.assertEqual(w.tick(), [(p["device_id"],32)])
        self.assertEqual(w.tick(), [])

    def test_configured_inventory_commissions_and_addresses_only_its_enabled_points(self):
        source = next(s["attributes"]["points"] for block in load("easee_installation_inputs.yaml")["template"]
                      for s in block.get("sensor",[]) if s["unique_id"]=="easee_circuit_installation")
        points = ast.literal_eval(Environment().from_string(source).render().strip())
        # Substitute a commissioned HA device ID only for the uninstalled charger.
        for p in points:
            if p["key"]=="secondary":
                p["device_id"]="b"*32
        w = WriterFixture(points)
        primary = next(p["device_id"] for p in points if p["key"]=="primary")
        paired = len(points)>1
        self.assertEqual(w.tick(), ([(p["device_id"],0) for p in points] if paired else [])+[(primary,0)])
        for p in points:
            w.set(p["limit_entity"],0)
        self.assertEqual(w.tick(), [])
        grants = w.tick()
        self.assertEqual(grants[-1],(primary,32))
        if paired:
            self.assertEqual(dict(grants[:-1]), {p["device_id"]:16 for p in points})
        else:
            self.assertEqual(len(grants),1)

    def test_two_point_restart_failure_recovery_and_transfer(self):
        w = self.fixture(2)
        a,b = w.points
        x,y = a["device_id"],b["device_id"]
        w.fail_device = y
        self.assertEqual(w.tick(), [(x,0),(y,0),(x,0)])
        self.assertEqual(w("input_number.easee_secondary_cap_sent"), "32")
        w.fail_device = None
        w.set(a["limit_entity"],0)
        self.assertEqual(w.tick(), [(y,0)])
        self.assertEqual(w.tick(), [])
        w.set(b["limit_entity"],0)
        self.assertEqual(w.tick(), [])
        self.assertEqual(w.tick(), [(x,16),(y,16),(x,32)])
        for p in (a,b):
            w.set(p["limit_entity"],16)
        self.assertEqual(w.tick(), [])
        w.set(a["status_entity"],"disconnected")
        self.assertEqual(w.tick(), [(x,0)])
        self.assertEqual(w.tick(), [])
        w.set(a["limit_entity"],0)
        self.assertEqual(w.tick(), [(y,32)])
        w.set(b["limit_entity"],32)
        w.set(b["status_entity"],"disconnected")
        self.assertEqual(w.tick(), [(x,0),(y,0)])

    def test_solo_status_settling_and_resend_without_duplicate_refresh(self):
        w = self.fixture(1)
        p = w.points[0]
        w.set("input_select.easee_circuit_reconciliation","running")
        w.set("input_number.easee_circuit_limit_sent",6)
        w.set(p["status_entity"],"awaiting_start")
        self.assertEqual(w.tick(), [])
        w.t += 10
        refresh = {"platform":"event","event":{"data":{"status_refresh":True}}}
        self.assertEqual(w.tick(refresh), [(p["device_id"],32)])
        self.assertEqual(w.tick(refresh), [(p["device_id"],32)])
        self.assertEqual(w.tick(), [])

    def test_reduction_at_five_minute_refresh_issues_one_circuit_write(self):
        w = self.fixture(1)
        w.t = 1200
        p = w.points[0]
        for e in ["sensor.grid","sensor.storage",p["power_entity"],p["status_entity"]]:
            w.set(e,w(e))
        w.set("input_select.easee_circuit_reconciliation","running")
        w.set("input_number.easee_boost_max_a",20)
        self.assertEqual(w.tick(), [(p["device_id"],20)])

    def test_priority_change_does_not_transfer_capacity_before_restriction_ack(self):
        w = self.fixture(2)
        a,b = w.points
        x,y = a["device_id"],b["device_id"]
        w.set("input_select.easee_circuit_reconciliation","running")
        for p in (a,b):
            w.set("input_number.easee_"+p["key"]+"_cap_sent",16)
            w.set(p["limit_entity"],16)
        w.set("select.easee_charger_priority","secondary")
        w.fail_device = x
        self.assertEqual(w.tick(), [(x,0)])
        self.assertEqual(w("input_number.easee_primary_cap_sent"),"16")
        w.fail_device = None
        self.assertEqual(w.tick(), [(x,0)])
        self.assertEqual(w.tick(), [])
        w.set(a["limit_entity"],0)
        self.assertEqual(w.tick(), [(y,32)])
        w.set(b["limit_entity"],32)
        w.set("input_select.easee_secondary_mode","Solar only")
        self.assertEqual(w.tick(), [(y,0)])
        w.set(b["limit_entity"],0)
        self.assertEqual(w.tick(), [(x,32)])

    def test_idle_points_last_power_report_is_not_new_surplus_for_the_other_ev(self):
        w = self.fixture(2)
        a,b = w.points
        w.set("input_select.easee_circuit_reconciliation","running")
        w.set("input_number.easee_circuit_limit_sent",0)
        for p in (a,b):
            w.set("input_select.easee_"+p["key"]+"_mode","Solar only")
            w.set("input_number.easee_"+p["key"]+"_cap_sent",0)
            w.set(p["limit_entity"],0)
        w.set(a["power_entity"],3000)
        w.t += 1
        for idle in ("completed","disconnected"):
            w.set(a["status_entity"],idle)
            w.set("sensor.grid",0)
            self.assertEqual(w.tick(), [])
            self.assertEqual(w("input_number.easee_circuit_setpoint_a"),"0")
        w.set("sensor.grid",-1480)
        self.assertEqual(w.tick(), [(b["device_id"],6),(a["device_id"],6)])

    def test_explicit_p1_only_mode_does_not_mask_missing_enabled_battery(self):
        w = self.fixture(1)
        w.set("input_select.easee_circuit_reconciliation","running")
        w.set("sensor.storage","unavailable")
        p = w.points[0]
        self.assertEqual(w.tick(), [(p["device_id"],0)])
        w.attrs[w.site,"use_home_batteries"] = False
        self.assertEqual(w.tick(), [])
        self.assertEqual(w.tick(), [(p["device_id"],32)])

    def test_single_boost_does_not_depend_on_unused_schedule_or_solar_settings(self):
        w = self.fixture(1)
        w.set("input_select.easee_circuit_reconciliation","running")
        w.set("input_number.easee_circuit_limit_sent",0)
        w.set("input_number.easee_solar_only_max_a","unavailable")
        w.set("schedule.easee_charging_schedule","unavailable")
        self.assertEqual(w.tick(), [(w.points[0]["device_id"],32)])
