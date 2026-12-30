"""Exercise production writer actions across ticks with independently reported charger limits."""
import ast
from datetime import datetime, timezone
import re
import unittest
from types import SimpleNamespace

from template_loader import ENGLISH_TEMPLATES
from jinja2 import Environment, StrictUndefined

from test_shared_writer import load


class WriterFixture:
    def __init__(self, points):
        self.points = points
        self.t = 1100
        self.commands = []
        self.fail_device = None
        self.fail_current = None
        self.auto_ack = False
        self.wait_hook = None
        self.notifications = {}
        self.circuit = "sensor.circuit_limit"
        self.site = "sensor.easee_circuit_installation"
        self.attrs = {(self.site, "points"): points, (self.site, "primary_key"): "primary",
                      (self.site, "use_home_batteries"): True,
                      (self.site, "circuit_a"): 32, (self.site, "meter_max_age_s"): 60,
                      (self.site, "charger_max_age_s"): 300,
                      ("sensor.easee_installation_defaults", "vehicle_profiles"): {
                          "EV": {"phase_count_by_supply_and_charger_mode": {"site":{"Auto":1}},
                                 "max_ac_power_kw_by_supply_and_charger_mode": {"site":{"Auto":8}}}}}
        self.devices = {}
        self.attrs[self.site, "circuit_limit_entity"] = self.circuit
        self.attrs[self.circuit, "unit_of_measurement"] = "A"
        self.attrs[self.circuit, "circuit_id"] = 1
        for phase in ("P1", "P2", "P3"):
            self.attrs[self.circuit, "state_dynamicCircuitCurrent" + phase] = 0
        self.devices[self.circuit] = points[0]["device_id"]
        self.values = {}
        self.reported = {}
        self.changed = {}
        self.set(self.circuit, 0)
        self.set("input_datetime.easee_circuit_reconciliation_started_at", self.t)
        self.attrs["input_datetime.easee_circuit_reconciliation_started_at", "timestamp"] = self.t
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
                                     ("current_entity",0,"A"),
                                     ("energy_entity",0,"kWh"),("limit_entity",32,"A")]:
                e = p[field]
                self.devices[e] = p["device_id"]
                self.attrs[e,"unit_of_measurement"] = unit
                self.set(e,value)
        for e in ["sensor.grid","sensor.storage"]:
            self.attrs[e,"unit_of_measurement"] = "W"
        self.env = Environment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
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
                matched = str(self.render(s["if"],ctx)).lower() == "true"
                stop = self.execute(s.get("then" if matched else "else",[]),ctx)
                if stop:
                    return stop
            elif "repeat" in s:
                for item in self.render(s["repeat"]["for_each"],ctx):
                    stop = self.execute(s["repeat"]["sequence"],dict(ctx,repeat={"item":item}))
                    if stop:
                        return stop
            elif "stop" in s:
                return s
            elif "wait_template" in s:
                self.t += 1
                if self.wait_hook:
                    self.wait_hook(self, ctx)
                completed = str(self.render(s["wait_template"], ctx)).lower() == "true"
                if not completed:
                    self.t += 30
                self.set("sensor.grid", self("sensor.grid"))
                ctx["wait"] = dict(completed=completed)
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
                    if data["device_id"]==self.fail_device or (self.fail_current is not None and data.get("current")==self.fail_current):
                        raise ConnectionError
                    if "current_p1" in data and (self(self.circuit) != str(data["current_p1"]) or
                            any(self.attrs[self.circuit, "state_dynamicCircuitCurrent" + phase] != data["current_p1"]
                                for phase in ("P1", "P2", "P3"))):
                        self.set(self.circuit, data["current_p1"])
                        for phase in ("P1", "P2", "P3"):
                            self.attrs[self.circuit, "state_dynamicCircuitCurrent" + phase] = data["current_p1"]
                    elif "current" in data and self.auto_ack:
                        p = next(p for p in self.points if p["device_id"] == data["device_id"])
                        if self(p["limit_entity"]) != str(data["current"]):
                            self.set(p["limit_entity"], data["current"])
                elif action in ["input_number.set_value","input_select.select_option","input_datetime.set_datetime"]:
                    entity = self.render(s["target"]["entity_id"], ctx)
                    self.set(entity, next(iter(data.values())))
                    if action == "input_datetime.set_datetime":
                        self.attrs[entity, "timestamp"] = data["timestamp"]
                elif action == "persistent_notification.create":
                    self.notifications[data["notification_id"]] = data["message"]
                elif not action.startswith("persistent_notification."):
                    raise AssertionError(action)

    def tick(self, trigger=None):
        self.commands.clear()
        self.execute(self.actions,{"trigger":trigger or {"platform":"time_pattern"}})
        self.t += 1
        return [(d["device_id"],d.get("current",d.get("current_p1"))) for _,d in self.commands]


class WriterSequenceTests(unittest.TestCase):
    def pending_zero(self):
        w = self.fixture(2)
        for p in w.points:
            w.set(p["limit_entity"], 0)
            w.set("input_number.easee_" + p["key"] + "_cap_sent", 0)
        w.t += 1
        w.tick()
        w.t += 31
        w.set("sensor.grid", 0)
        w.auto_ack = True
        return w

    def test_unchanged_zero_commands_get_serial_checks_under_circuit_hold(self):
        w = self.pending_zero()
        original = w.changed["input_datetime.easee_primary_cap_requested_at"]
        a, b = w.points
        commands = w.tick()
        self.assertEqual(commands, [(a["device_id"], 0), (b["device_id"], 0),
                                    (a["device_id"], 6), (a["device_id"], 0),
                                    (b["device_id"], 6), (b["device_id"], 0)])
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "confirming")
        self.assertEqual(w(w.circuit), "0")
        self.assertGreater(w.changed["input_datetime.easee_primary_cap_requested_at"], original)
        w.tick()
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "running")

    def test_identical_retries_preserve_request_and_refresh_attempt_clock(self):
        w = self.pending_zero()
        p = w.points[0]
        original = w.changed["input_datetime.easee_primary_cap_requested_at"]
        w.execute(w.scripts["easee_record_point_command"]["sequence"], dict(point=p, amps=0))
        self.assertEqual(w.changed["input_datetime.easee_primary_cap_requested_at"], original)
        self.assertEqual(w.changed["input_datetime.easee_primary_cap_attempted_at"], w.t)

    def test_missing_stale_wrong_device_or_nonzero_phase_blocks_checks(self):
        for invalid in ("missing", "stale", "device", "phase", "units"):
            with self.subTest(invalid=invalid):
                w = self.pending_zero()
                if invalid == "missing":
                    w.set(w.circuit, "unavailable")
                elif invalid == "stale":
                    w.reported[w.circuit] = 1
                elif invalid == "device":
                    w.devices[w.circuit] = "c" * 32
                elif invalid == "phase":
                    w.attrs[w.circuit, "state_dynamicCircuitCurrentP3"] = 6
                else:
                    w.attrs[w.circuit, "unit_of_measurement"] = "W"
                commands = w.tick()
                self.assertFalse(any(amps >= 6 for _, amps in commands))
                refreshed = (w.points[0]["device_id"], 1) in commands
                self.assertEqual(refreshed, invalid == "stale")
                self.assertEqual(w("input_select.easee_circuit_reconciliation"), "confirming")

    def test_failed_raise_or_return_is_restored_and_not_probed_again(self):
        for failed in (6, 0):
            with self.subTest(failed=failed):
                w = self.pending_zero()
                w.fail_current = failed
                a, b = w.points
                commands = w.tick()
                self.assertIn((a["device_id"], 6), commands)
                self.assertIn((a["device_id"], 0), commands)
                self.assertNotIn((b["device_id"], 6), commands)
                self.assertEqual(w("input_select.easee_circuit_reconciliation"), "blocked")
                self.assertIn("not freshly confirmed", w.notifications["easee_shared_control"])
                w.t += 31
                w.set("sensor.grid", 0)
                self.assertFalse(any(amps > 0 for _, amps in w.tick()))

    def test_lost_circuit_hold_returns_point_to_zero_and_blocks(self):
        w = self.pending_zero()
        w.wait_hook = lambda fixture, _: fixture.attrs.update({
            (fixture.circuit, "state_dynamicCircuitCurrentP2"): 6})
        a, b = w.points
        commands = w.tick()
        self.assertIn((a["device_id"], 6), commands)
        self.assertIn((a["device_id"], 0), commands)
        self.assertNotIn((b["device_id"], 6), commands)
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "blocked")

    def test_restart_with_interrupted_check_restricts_before_allocation(self):
        w = self.pending_zero()
        p = w.points[0]
        w.set("input_number.easee_primary_cap_sent", 6)
        w.set(p["limit_entity"], 6)
        w.set("input_select.easee_circuit_reconciliation", "cold")
        commands = w.tick()
        self.assertFalse(any(amps > 0 for _, amps in commands))
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "confirming")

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

    def test_idle_zero_hold_reconfirms_after_a_transient_input_error(self):
        w = self.fixture(2)
        for p in w.points:
            w.set(p["status_entity"], "disconnected")
        w.tick()
        for p in w.points:
            w.set(p["limit_entity"], 0)
        w.tick()
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "running")
        w.t = 5000  # Easee stays quiet because every limit is already zero.
        w.set("sensor.grid", 0)
        w.set("sensor.storage", "unavailable")
        w.tick()
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "confirming")
        w.set("sensor.storage", 0)
        commands = []
        for _ in range(8):
            w.t += 31
            w.set("sensor.grid", 0)
            w.auto_ack = True
            commands += w.tick()
            if w("input_select.easee_circuit_reconciliation") == "running":
                break
        self.assertEqual(w("input_select.easee_circuit_reconciliation"), "running")
        primary = w.points[0]["device_id"]
        self.assertIn((primary, 1), commands)
        self.assertLess(commands.index((primary, 1)), commands.index((primary, 6)))
        self.assertEqual(w(w.circuit), "0")

    def fixture(self, count):
        return WriterFixture([dict(key=k, device_id="ab"[i]*32,max_a=32,
                                   **{field:"sensor."+k+"_"+field for field in
                                      ["status_entity","power_entity","current_entity","energy_entity","limit_entity"]})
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
        points = ast.literal_eval(Environment(loader=ENGLISH_TEMPLATES).from_string(source).render().strip())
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

    def test_quarter_rollover_before_new_plan_is_published(self):
        source = load("easee_charging_planner.yaml")["script"]["easee_plan_shared_sessions"][
            "sequence"][0]["variables"]["planner_result"]
        for next_amps in (25, 0):
            with self.subTest(next_amps=next_amps):
                w = self.fixture(2)
                a, b = w.points
                w.t = 1770
                w.auto_ack = True
                w.env.filters["combine"] = lambda a, b: {**a, **b}
                w.set("input_select.easee_circuit_reconciliation", "running")
                w.set("input_select.easee_primary_mode", "Default")
                w.set("input_boolean.easee_primary_active", "on")
                w.set("input_number.easee_primary_start_soc", 40)
                w.set("input_number.easee_primary_target_soc", 60)
                w.set(b["status_entity"], "disconnected")
                w.set(b["limit_entity"], 0)
                w.set("input_number.easee_secondary_cap_sent", 0)
                w.set("input_number.easee_primary_cap_sent", 25)
                w.set(a["limit_entity"], 25)
                w.set("input_number.easee_circuit_limit_sent", 25)
                departure = 3600
                w.attrs["input_datetime.easee_primary_departure", "timestamp"] = departure
                plan = "sensor.easee_shared_plan"
                def publish(start, baseline):
                    slots = [dict(start_ts=max(start, lo), end_ts=end, import_price=price,
                                  export_price=0, solar_w=0)
                             for lo, end, price in [(1770, 1800, .1), (1800, 2700, .1 if next_amps else .3),
                                                    (2700, departure, .3 if next_amps else .1)] if start < end]
                    required = (930 * 25 * 230 / 3600000) - (baseline - 2)
                    result = w.render(source, dict(points=[dict(key="primary", required_kwh=required,
                        departure_ts=departure, max_a=25, watts_per_amp=230)], slots=slots,
                        minimum_a=6, priority="Balanced", circuit_a=32))
                    row = result["points"]["primary"]
                    self.assertEqual(row["status"], "ready")
                    w.attrs[plan, "points"] = {"primary": dict(row, start_ts=start, end_ts=slots[0]["end_ts"],
                        vehicle="EV", phase_mode="Auto", device_id=a["device_id"], mode="Default",
                        session_id=1770, start_soc=40, target_soc=60, departure_ts=departure,
                        baseline_delivered_kwh=baseline)}
                    w.attrs[plan, "evaluated_ts"] = start

                publish(1770, 2)
                observed = []
                writes = []
                for ts in (1790, 1800, 1810):
                    w.t = ts
                    delivered = 2 + (min(ts, 1800) - 1770)*25*230/3600000 + max(0, ts-1800)*next_amps*230/3600000
                    w.set("sensor.easee_primary_delivered_kwh", delivered)
                    w.set("sensor.grid", 6000)
                    if ts == 1810:
                        publish(ts, delivered)
                    writes.extend(w.tick())
                    observed.append(int(w("input_number.easee_circuit_setpoint_a")))
                self.assertEqual(observed, [25, next_amps, next_amps])
                self.assertEqual(any(amps == 0 for _, amps in writes), next_amps == 0)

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

    def test_it_two_branch_boost_uses_line_current_not_sum_of_branch_currents(self):
        for site_cap, point_cap, circuit_cap, expected in (
            (32, 32, 32, 29), (16, 32, 32, 16), (32, 20, 32, 20), (32, 32, 12, 12)
        ):
            with self.subTest(site=site_cap, point=point_cap, circuit=circuit_cap):
                w = self.fixture(2)
                a, b = w.points
                a["max_a"] = point_cap
                w.attrs[w.site, "circuit_a"] = circuit_cap
                w.set("sensor.easee_site_maximum_charger_current", site_cap)
                w.set("input_select.easee_circuit_reconciliation", "running")
                w.set("sensor.easee_site_electrical_system", "3x220 V")
                w.attrs["sensor.easee_installation_defaults", "vehicle_profiles"] = {
                    "EV": {
                        "phase_count_by_supply_and_charger_mode": {"3x220 V": {"Auto": 2}},
                        "max_ac_power_kw_by_supply_and_charger_mode": {"3x220 V": {"Auto": 7.9}},
                    }
                }
                w.set("input_number.easee_primary_cap_sent", 17)
                w.set(a["limit_entity"], 17)
                w.set(b["status_entity"], "disconnected")
                w.set("input_number.easee_secondary_cap_sent", 0)
                w.set(b["limit_entity"], 0)
                w.set("input_number.easee_circuit_limit_sent", 17)
                commands = w.tick()
                self.assertEqual(commands, [(a["device_id"], expected), (a["device_id"], expected)])
                self.assertEqual(w("input_number.easee_circuit_setpoint_a"), str(expected))

    def test_id3_single_phase_profile_allows_32a_boost_without_rounding_up(self):
        w = self.fixture(2)
        a, b = w.points
        w.set("input_select.easee_circuit_reconciliation", "running")
        w.set("sensor.easee_site_electrical_system", "3x220 V")
        w.attrs["sensor.easee_installation_defaults", "vehicle_profiles"] = {
            "VW ID.3": {
                "phase_count_by_supply_and_charger_mode": {"3x220 V": {"1-phase": 1}},
                "max_ac_power_kw_by_supply_and_charger_mode": {"3x220 V": {"1-phase": 7.4}},
            }
        }
        w.set("select.easee_primary_vehicle", "VW ID.3")
        w.set("input_select.easee_primary_phase_mode", "1-phase")
        w.set("input_select.easee_primary_mode", "Boost")
        w.set("input_number.easee_primary_cap_sent", 30)
        w.set(a["limit_entity"], 30)
        w.set("input_number.easee_circuit_limit_sent", 30)
        w.set(w.circuit, 30)
        w.set(b["status_entity"], "disconnected")
        w.set("input_number.easee_secondary_cap_sent", 0)
        w.set(b["limit_entity"], 0)

        self.assertEqual(w.tick(), [(a["device_id"], 32), (a["device_id"], 32)])
        self.assertEqual(w("input_number.easee_circuit_setpoint_a"), "32")

    def test_completed_priority_point_releases_circuit_to_primary(self):
        w = self.fixture(2)
        a, b = w.points
        w.set("input_select.easee_circuit_reconciliation", "running")
        for p in (a, b):
            w.set("input_select.easee_" + p["key"] + "_mode", "Default")
            w.set("input_number.easee_" + p["key"] + "_cap_sent", 16)
            w.set(p["limit_entity"], 16)
        w.set("select.easee_charger_priority", "secondary")
        w.set(b["status_entity"], "completed")
        commands = w.tick()
        self.assertIn((b["device_id"], 0), commands)
        self.assertIn((a["device_id"], 6), commands)

    def test_priority_point_drawing_below_its_offer_yields_the_rest(self):
        for draw_a, kept in ((0, 6), (19, 21)):
            with self.subTest(draw_a=draw_a):
                w = self.fixture(2)
                a, b = w.points
                w.auto_ack = True
                w.set("input_select.easee_circuit_reconciliation", "running")
                w.set("input_number.easee_inside_schedule_min_a", 32)
                w.set("select.easee_charger_priority", "secondary")
                for p, amps, status in ((a, 0, "awaiting_start"), (b, 32, "charging")):
                    w.set("input_select.easee_" + p["key"] + "_mode", "Default")
                    w.set("input_number.easee_" + p["key"] + "_cap_sent", amps)
                    w.set("input_datetime.easee_" + p["key"] + "_cap_requested_at", w.t)
                    w.set(p["limit_entity"], amps)
                    w.set(p["status_entity"], status)
                w.set(b["power_entity"], 32*230)

                def run(seconds, ticks=3):
                    w.t += seconds
                    for _ in range(ticks):
                        w.set("sensor.grid", 0)
                        w.tick()
                        w.t += 10
                    return [int(float(w("input_number.easee_" + k + "_cap_sent"))) for k in ("primary", "secondary")]

                self.assertEqual(run(1), [0, 32])
                w.set(b["power_entity"], draw_a*230)
                self.assertEqual(run(60), [0, 32])  # Not settled yet: a car may still be ramping.
                self.assertEqual(run(300), [32-kept, kept])
                self.assertEqual(run(400), [32-kept, kept])  # Stable at the reduced offer.
                w.set(b["power_entity"], kept*230)
                self.assertEqual(run(1), [0, 32])  # Drawing near the offer restores priority.

    def test_priority_idle_current_releases_floor_when_power_report_is_unchanged(self):
        w = self.fixture(2)
        a, b = w.points
        w.auto_ack = True
        w.set("input_select.easee_circuit_reconciliation", "running")
        w.set("input_number.easee_inside_schedule_min_a", 32)
        w.set("select.easee_charger_priority", "secondary")
        for p, amps, status in ((a, 0, "awaiting_start"), (b, 30, "charging")):
            w.set("input_select.easee_" + p["key"] + "_mode", "Default")
            w.set("input_number.easee_" + p["key"] + "_cap_sent", amps)
            w.set(p["limit_entity"], amps)
            w.set(p["status_entity"], status)
        w.set("input_datetime.easee_secondary_cap_requested_at", w.t - 400)
        w.set(b["current_entity"], 0.009)
        w.reported[b["power_entity"]] = w.t - 600
        w.t += 301

        for _ in range(3):
            w.set("sensor.grid", 0)
            w.tick()
            w.t += 10
        self.assertGreater(float(w("input_number.easee_primary_cap_sent")), 0)
        self.assertLess(float(w("input_number.easee_secondary_cap_sent")), 30)

    def test_priority_idle_current_does_not_use_a_report_older_than_the_offer(self):
        w = self.fixture(2)
        a, b = w.points
        w.auto_ack = True
        w.set("input_select.easee_circuit_reconciliation", "running")
        w.set("input_number.easee_inside_schedule_min_a", 32)
        w.set("select.easee_charger_priority", "secondary")
        for p, amps, status in ((a, 0, "awaiting_start"), (b, 30, "charging")):
            w.set("input_select.easee_" + p["key"] + "_mode", "Default")
            w.set("input_number.easee_" + p["key"] + "_cap_sent", amps)
            w.set(p["limit_entity"], amps)
            w.set(p["status_entity"], status)
        w.set(b["current_entity"], 0.009)
        w.t += 1
        w.set("input_datetime.easee_secondary_cap_requested_at", w.t)
        w.reported[b["power_entity"]] = w.t - 600
        w.t += 301

        for _ in range(3):
            w.set("sensor.grid", 0)
            w.tick()
            w.t += 10
        self.assertEqual(float(w("input_number.easee_primary_cap_sent")), 0)
        self.assertEqual(float(w("input_number.easee_secondary_cap_sent")), 30)

    def test_priority_reclaim_converts_two_branch_current_to_line_equivalent(self):
        w = self.fixture(2)
        a, b = w.points
        w.auto_ack = True
        w.set("input_select.easee_circuit_reconciliation", "running")
        w.set("input_number.easee_inside_schedule_min_a", 32)
        w.set("select.easee_charger_priority", "secondary")
        w.set("sensor.easee_site_electrical_system", "3x220 V")
        profiles = w.attrs["sensor.easee_installation_defaults", "vehicle_profiles"]
        profiles["EV"]["phase_count_by_supply_and_charger_mode"] = {"3x220 V": {"Auto": 2}}
        profiles["EV"]["max_ac_power_kw_by_supply_and_charger_mode"] = {"3x220 V": {"Auto": 7.9}}
        for p, amps, status in ((a, 0, "awaiting_start"), (b, 30, "charging")):
            w.set("input_select.easee_" + p["key"] + "_mode", "Default")
            w.set("input_number.easee_" + p["key"] + "_cap_sent", amps)
            w.set(p["limit_entity"], amps)
            w.set(p["status_entity"], status)
        w.set("input_datetime.easee_secondary_cap_requested_at", w.t - 400)
        w.set(b["current_entity"], 5)
        w.reported[b["power_entity"]] = w.t - 600
        w.t += 301

        for _ in range(3):
            w.set("sensor.grid", 0)
            w.tick()
            w.t += 10
        self.assertEqual(float(w("input_number.easee_secondary_cap_sent")), 11)
        self.assertEqual(float(w("input_number.easee_primary_cap_sent")), 21)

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
