"""Exercise the shared point package's actual Jinja and action branches (no HA services)."""

import ast
import json
import math
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import yaml
from template_loader import ENGLISH_TEMPLATES
from jinja2 import FileSystemLoader, StrictUndefined
from jinja2.nativetypes import NativeEnvironment


ROOT = Path(__file__).resolve().parents[1] / "packages"
PACKAGE = yaml.safe_load((ROOT / "easee_charging_sessions.yaml").read_text(encoding="utf-8"))
SESSION = PACKAGE["script"]["easee_point_session"]["sequence"]
COST = PACKAGE["script"]["easee_point_sample_cost"]["sequence"]
TEMPLATES = {
    sensor["unique_id"]: sensor
    for group in PACKAGE["template"]
    for sensor in group["sensor"]
}


def numeric(value):
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def parse(text, default=None):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


class States(dict):
    def __call__(self, entity):
        return self[entity].state if entity in self else "unknown"


class SessionTests(unittest.TestCase):
    def test_station_power_displays_rounded_kw_without_rounding_control_readings(self):
        for key in ("primary", "secondary"):
            point = yaml.safe_load((ROOT / f"easee_installation_point_{key}.yaml").read_text(encoding="utf-8"))
            sensor = next(s for group in point["template"] for s in group.get("sensor", [])
                          if s.get("unique_id") == f"easee_{key}_power")
            self.assertEqual(sensor["unit_of_measurement"], "kW")
            for watts, expected in ((1363, 1.36), (1488, 1.49), (0, 0.0), ("unavailable", None)):
                self.set(f"sensor.{key}_w", watts, unit_of_measurement="W")
                row = self.readings()[key]
                self.assertEqual(row["power_w"], watts if expected is not None else None)
                self.assertEqual(self.render(sensor["state"], {}), expected)

    def test_stale_session_counter_is_displayed_but_not_used_for_accounting(self):
        self.set("sensor.primary_e", 0, unit_of_measurement="kWh")
        self.t += 47.8 * 60
        rows = self.readings()
        for key, expected in (("primary", 0), ("secondary", 8)):
            self.assertIsNone(rows[key]["meter"])
            point = yaml.safe_load((ROOT / f"easee_installation_point_{key}.yaml").read_text(encoding="utf-8"))
            sensor = next(s for group in point["template"] for s in group.get("sensor", [])
                          if s.get("unique_id") == f"easee_{key}_charger_session_energy")
            self.assertEqual(self.render(sensor["state"], {}), expected)

    def test_estimated_soc_uses_corrected_delivery_and_is_unavailable_without_valid_inputs(self):
        self.set("sensor.easee_installation_defaults", "ok", vehicle_profiles={
            "VW ID.3": {"usable_capacity_kwh": 58},
        })
        self.set("sensor.easee_planner_charging_efficiency", 92)
        traces = {}
        for key in ("primary", "secondary"):
            self.set(f"input_boolean.easee_{key}_active", "on")
            self.set(f"input_number.easee_{key}_start_soc", 40)
            self.set(f"input_text.easee_{key}_meter_checkpoint",
                     json.dumps({"b": 1, "h": 0, "epoch": 123, "offset": 0, "anchored": False}))
            traces[key] = dict(estimate=3, ts=self.t, reported=self.t, w=0,
                               progress_epoch=123, power=0, epoch=123,
                               source=f"sensor.{key}_w")
        self.set("sensor.easee_point_power_integrals", "ok", traces=traces)
        point = yaml.safe_load((ROOT / "easee_installation_point_primary.yaml").read_text(encoding="utf-8"))
        sensor = next(s for group in point["template"] for s in group.get("sensor", [])
                      if s.get("unique_id") == "easee_primary_estimated_current_soc")
        self.assertEqual(sensor["device_class"], "battery")
        self.assertEqual(sensor["state_class"], "measurement")
        readings = self.readings()
        self.assertAlmostEqual(readings["primary"]["estimated_soc"], 43.2)
        self.assertAlmostEqual(readings["secondary"]["estimated_soc"], 43.2)
        self.assertTrue(self.render(sensor["availability"], {}))
        self.assertEqual(self.render(sensor["state"], {}), 43.2)
        traces["primary"]["estimate"] = 100
        self.set("sensor.easee_point_power_integrals", "ok", traces=traces)
        self.assertEqual(self.readings()["primary"]["estimated_soc"], 100)

        self.set("sensor.easee_primary_delivered_kwh", "unavailable")
        self.set("input_boolean.easee_primary_active", "off")
        self.assertIsNone(self.readings()["primary"]["estimated_soc"])
        self.assertFalse(self.render(sensor["availability"], {}))
        self.set("input_boolean.easee_primary_active", "on")
        self.set("input_number.easee_primary_start_soc", "unavailable")
        self.assertIsNone(self.readings()["primary"]["estimated_soc"])

    def test_idle_status_and_display_power_survive_report_silence(self):
        self.set("sensor.primary_s","disconnected")
        self.set("sensor.primary_w",0,unit_of_measurement="kW")
        self.t += 804
        self.tick()
        reading = self.readings()["primary"]
        self.assertEqual((reading["status"],reading["power_w"]), ("disconnected",0))
        self.assertIsNone(reading["delivered"])

    def setUp(self):
        self.t = 10000.25
        self.states = States()
        self.points = [
            dict(key=k, name=k.title(), status_entity=f"sensor.{k}_s", device_id=k,
                 power_entity=f"sensor.{k}_w", energy_entity=f"sensor.{k}_e")
            for k in ("primary", "secondary")
        ]
        self.env = NativeEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
        self.env.filters.update(from_json=parse, to_json=json.dumps)
        self.env.globals.update(
            states=self.states, has_value=lambda k: self.states(k) not in ("unknown", "unavailable"),
            state_attr=lambda k, a: self.states[k].attributes.get(a) if k in self.states else None,
            is_state=lambda k, v: self.states(k) == v,
            device_id=lambda e: next((p["device_id"] for p in self.points
                                      if e in (p.get("online_entity"), p.get("session_id_entity"))), None),
            is_number=numeric, now=lambda: datetime.fromtimestamp(self.t, timezone.utc),
            as_timestamp=lambda v, default=0: v.timestamp() if isinstance(v, datetime) else float(v or default),
        )
        self.set("sensor.easee_circuit_installation", "ok", points=self.points)
        self.set("sensor.easee_planner_charging_efficiency", 90)
        for p in self.points:
            k = p["key"]
            self.set(p["power_entity"], 4, unit_of_measurement="kW")
            self.set(p["energy_entity"], 8000, unit_of_measurement="Wh")
            self.set(p["status_entity"], "charging")
            for domain, suffix, value in [
                ("input_text", "plug", "unplugged"), ("input_select", "mode", "Default"),
                ("select", "vehicle", "VW ID.3"), ("input_select", "phase_mode", "Automatic"),
                ("input_number", "start_soc", 40), ("input_number", "target_soc", 80),
                ("input_boolean", "active", "off"), ("input_boolean", "target_reached", "off"),
            ]:
                self.set(f"{domain}.easee_{k}_{suffix}", value)
            self.set(f"input_datetime.easee_{k}_departure", "tomorrow", timestamp=30000)
        self.notifications = []
        self.notices = {}
        self.cost_changes = []
        self.preview = "ready"
        self.events = []
        self.tick()

    def set(self, entity, state, **attrs):
        self.states[entity] = SimpleNamespace(
            state=str(state), attributes=attrs, last_reported=self.t, last_changed=self.t,
        )

    def render(self, value, ctx):
        if isinstance(value, dict):
            return {k: self.render(v, ctx) for k, v in value.items()}
        if isinstance(value, list):
            return [self.render(v, ctx) for v in value]
        if not isinstance(value, str) or not ("{{" in value or "{%" in value):
            return value
        result = self.env.from_string(value).render(**ctx)
        if isinstance(result, str):
            result = result.strip()
            try:
                return ast.literal_eval(result)
            except (ValueError, SyntaxError):
                pass
        return result

    def tick(self, trigger="tick", event=None):
        entity = "sensor.easee_point_power_integrals"
        prior = self.states.get(entity, SimpleNamespace(attributes={}))
        trigger_data = {"id": trigger}
        if event is not None:
            trigger_data["event"] = {"data": event}
        rows = self.render(TEMPLATES["easee_point_power_integrals"]["attributes"]["traces"],
                           dict(this=prior, trigger=trigger_data))
        self.set(entity, "ok", traces=rows)
        self.readings()

    def readings(self):
        rows = self.render(TEMPLATES["easee_point_readings"]["attributes"]["points"], {})
        self.set("sensor.easee_point_readings", "ok", points=rows)
        return rows

    def dispatch(self, operation, key="primary", **fields):
        self.run_steps(SESSION, dict(operation=operation, key=key, **fields))

    def run_steps(self, steps, ctx):
        for step in steps:
            if "variables" in step:
                for name, expr in step["variables"].items():
                    ctx[name] = self.render(expr, ctx)
            elif "condition" in step:
                if not self.render(step["value_template"], ctx):
                    return
            elif "event" in step:
                self.events.append((step["event"], self.render(step["event_data"], ctx)))
            elif "choose" in step:
                for branch in step["choose"]:
                    if self.render(branch["conditions"], ctx):
                        self.run_steps(branch["sequence"], ctx)
                        break
            elif "if" in step:
                if self.render(step["if"], ctx):
                    self.run_steps(step["then"], ctx)
            else:
                action = self.render(step["action"], ctx)
                entity = self.render(step.get("target", {}).get("entity_id"), ctx)
                data = self.render(step.get("data", {}), ctx)
                if action == "script.easee_evaluate_shared_plan":
                    key = data["preview_key"]
                    ctx["evaluation"] = {"points": {key: dict(status=self.preview, device_id=key,
                        vehicle="VW ID.3", phase_mode="Automatic", departure_ts=30000,
                        start_soc=40, target_soc=80, cost_eur=3.45)},
                        "capacity_tariff": dict(status="ready", cost_eur=2.34)}
                elif action == "script.easee_point_notify":
                    self.notifications.append(data)
                    if "response_variable" in step:
                        ctx[step["response_variable"]] = {"services": ["notify.mobile_app_original"]}
                elif action == "script.turn_on":
                    self.watcher = data["variables"]
                elif action == "script.easee_adjust_point_departure":
                    self.run_steps(PACKAGE["script"]["easee_adjust_point_departure"]["sequence"], data)
                elif action == "persistent_notification.create":
                    self.notices[data["notification_id"]] = data["message"]
                elif action == "persistent_notification.dismiss":
                    self.notices.pop(data["notification_id"], None)
                elif action == "script.easee_point_sample_cost":
                    self.cost_changes.append(data)
                    ctx["sample"] = {"cost_eur": .50}
                elif action == "input_text.set_value":
                    self.set(entity, data["value"])
                elif action == "input_number.set_value":
                    self.set(entity, data["value"])
                elif action == "input_datetime.set_datetime":
                    self.set(entity, "updated", timestamp=data["timestamp"])
                elif action == "input_select.select_option":
                    self.set(entity, data["option"])
                elif action.startswith("input_boolean.turn_"):
                    for target in entity if isinstance(entity, list) else [entity]:
                        self.set(target, action.removeprefix("input_boolean.turn_"))
                else:
                    self.fail(action)

    def test_phone_reply_scoped_to_point_and_plug_and_consumed_once(self):
        self.dispatch("sync")
        first = self.states("input_text.easee_primary_plug")
        self.assertIn(f"EASEE_MODE:primary:{first}:Boost", [
            a["action"] for a in self.notifications[-1]["choices"]
        ])
        self.t += 1
        self.dispatch("sync", "secondary")
        second = self.states("input_text.easee_secondary_plug")
        self.assertNotEqual(first, second)
        self.dispatch("reply", "secondary", token=first, choice="Boost")
        self.assertEqual(self.states("input_select.easee_secondary_mode"), "Default")
        self.dispatch("sync", observed_status="disconnected")
        self.t += 1
        self.dispatch("sync")
        self.dispatch("reply", token=first, choice="Boost")
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Default")
        current = self.states("input_text.easee_primary_plug")
        self.dispatch("reply", token=current, choice="Boost")
        self.dispatch("reply", token=current, choice="Solar only")
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Boost")
        self.assertEqual(self.states("input_text.easee_secondary_plug"), second)

    def test_consumed_expired_and_unplugged_prompts_clear_original_recipients_only(self):
        watcher = PACKAGE["script"]["easee_clear_point_prompt"]["sequence"]
        wait = next(i for i, step in enumerate(watcher) if "wait_template" in step)
        self.assertEqual(watcher[wait]["timeout"], "24:00:00")
        for outcome in ("reply", "unplug", "expire", "replaced"):
            with self.subTest(outcome=outcome):
                self.setUp()
                self.dispatch("sync")
                captured = self.watcher
                token = self.states("input_text.easee_primary_plug")
                self.assertFalse(self.render(watcher[wait]["wait_template"], captured))
                if outcome == "reply":
                    self.dispatch("reply", token=token, choice="Boost")
                elif outcome in ("unplug", "replaced"):
                    self.dispatch("sync", observed_status="disconnected")
                    if outcome == "replaced":
                        self.t += 1
                        self.dispatch("sync")
                else:
                    self.t += 86400
                self.notifications.clear()
                self.run_steps(watcher[wait+1:], captured)
                self.assertEqual(len(self.notifications), int(outcome != "replaced"))
                if self.notifications:
                    self.assertEqual(self.notifications[0]["notification_tag"], "easee_primary_mode")
                    self.assertEqual(self.notifications[0]["recipient_services"], ["notify.mobile_app_original"])

    def test_arm_revalidates_inputs_and_newly_infeasible_target_remains_inactive(self):
        self.dispatch("sync")
        self.dispatch("preview")
        self.assertEqual(self.events[-1][0], "easee_point_preview")
        self.assertEqual(self.events[-1][1]["key"], "primary")
        self.assertEqual(self.events[-1][1]["point"]["status"], "ready")
        self.assertEqual(self.events[-1][1]["capacity_tariff"], dict(status="ready", cost_eur=2.34))
        self.preview = "infeasible"
        self.dispatch("arm")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "off")
        self.assertIn("Try a lower target", self.notifications[-1]["message"])
        self.assertEqual(self.cost_changes, [])
        self.assertIn("easee_primary_smart_session_input_error", self.notices)
        self.preview = "ready"
        self.set("input_datetime.easee_primary_departure", "tomorrow plus seconds", timestamp=30059)
        self.dispatch("arm")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.assertNotIn("easee_primary_smart_session_input_error", self.notices)

    def test_startup_with_connected_car_does_not_send_new_mode_prompt(self):
        helper = yaml.safe_load((ROOT / "easee_installation_point_primary.yaml").read_text(encoding="utf-8"))
        self.set("input_text.easee_primary_plug", helper["input_text"]["easee_primary_plug"]["initial"])
        self.set("input_select.easee_primary_mode", "Boost")
        self.dispatch("sync", observed_status="unknown")
        self.dispatch("sync")
        self.assertEqual(self.notifications, [])
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Boost")
        self.dispatch("arm")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")

    def test_status_refresh_requires_same_connected_transition_after_ten_seconds(self):
        source = next(a for a in PACKAGE["automation"] if a["id"] == "easee_shared_point_source_changed")
        branches = source["actions"][0]["repeat"]["sequence"][0]["choose"]
        status = next(b["sequence"] for b in branches if b["conditions"] == "{{ entity == repeat.item.status_entity }}")
        guarded = next(step for step in status if "if" in step)
        delay, same = guarded["then"]
        connected = same["then"][0]
        self.assertEqual(delay["delay"], "00:00:10")
        self.assertEqual(connected["then"][0]["event"], "easee_shared_point_changed")
        def refresh(old, new, final, same_transition):
            entity = "sensor.secondary_s"
            self.set(entity, final)
            ctx = dict(entity=entity, repeat={"item": self.points[1]}, trigger={"event":{"data":{
                "old_state": {"state": old}, "new_state":{"state":new,"last_changed":self.t if same_transition else self.t-1}}}})
            if all(self.render(step["if"], ctx) for step in [guarded, same, connected]):
                return self.render(connected["then"][0]["event_data"], ctx)
        self.assertEqual(refresh("awaiting_start","charging","charging",True), {"key":"secondary","status_refresh":True})
        for case in [("charging","charging","charging",True), ("charging","completed","charging",False),
                     ("completed","charging","charging",False), ("charging","unknown","unknown",True),
                     ("charging","disconnected","disconnected",True)]:
            self.assertIsNone(refresh(*case))

    def test_phone_reply_expires_at_24_hours(self):
        for elapsed, expected in [(86399,"Boost"),(86400,"Default"),(90000,"Default")]:
            with self.subTest(elapsed=elapsed):
                self.setUp()
                self.dispatch("sync")
                token = self.states("input_text.easee_primary_plug")
                self.t += elapsed
                self.set("sensor.primary_s", "charging")
                self.readings()
                self.dispatch("reply", token=token, choice="Boost")
                self.assertEqual(self.states("input_select.easee_primary_mode"), expected)

    def test_startup_cleanup_preserves_live_prompt_but_clears_expired_restored_token(self):
        self.dispatch("sync")
        plug = "input_text.easee_primary_plug"
        token = self.states(plug)
        self.notifications.clear()
        self.dispatch("clear_stale_prompts")
        self.assertNotIn("easee_primary_mode", [n.get("notification_tag") for n in self.notifications])
        self.t += 86401
        self.set(plug, token)
        self.dispatch("clear_stale_prompts")
        self.assertIn("easee_primary_mode", [n.get("notification_tag") for n in self.notifications])
        self.dispatch("reply", token=token, choice="Boost")
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Default")

    def test_departure_slider_is_reversible_and_respects_forecast_and_manual_edits(self):
        steps = PACKAGE["script"]["easee_adjust_point_departure"]["sequence"]
        slider = "input_number.easee_primary_departure_delay"
        departure = "input_datetime.easee_primary_departure"
        self.set(slider, 0)
        self.set("sensor.easee_normalized_solar_forecast", "ok", forecast_end_utc=38000)
        def apply(cause):
            self.run_steps(steps, dict(key="primary", cause=cause))
            return self.states[departure].attributes["timestamp"]
        self.assertEqual(apply("reset"), 30000)
        self.set(slider, 5)
        self.assertEqual(apply("slider"), 37200)
        self.assertEqual(self.states(slider), "2")
        self.assertEqual(apply("departure"), 37200)
        self.set(slider, 1)
        self.assertEqual(apply("slider"), 33600)
        self.set(slider, 0)
        self.assertEqual(apply("slider"), 30000)
        self.set(departure, "edited", timestamp=31000)
        self.assertEqual(apply("departure"), 30960)
        self.set(slider, 1)
        self.assertEqual(apply("slider"), 34560)
        self.set("input_boolean.easee_primary_active", "on")
        self.set(slider, 0)
        self.assertEqual(apply("slider"), 34560)
        self.set(departure, "edited while armed", timestamp=34913)
        self.assertEqual(apply("departure"), 34860)
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.assertEqual(self.states["input_datetime.easee_secondary_departure"].attributes["timestamp"], 30000)

    def test_manual_phone_test_has_no_live_reply_ids(self):
        steps = PACKAGE["script"]["easee_test_mode_notification"]["sequence"]
        choices = self.render(steps[1]["data"]["choices"], {"prefix":"EASEE_TEST_123"})
        wait = next(s for s in steps if "wait_for_trigger" in s)
        accepted = [self.render(t["event_data"]["action"], {"prefix":"EASEE_TEST_123"})
                    for t in wait["wait_for_trigger"]]
        self.assertEqual(accepted, [c["action"] for c in choices])
        self.assertTrue(all(not action.startswith("EASEE_MODE:") for action in accepted))
        self.assertEqual(wait["timeout"], "00:10:00")

    def test_shelly_button_toggle_and_incomplete_indicator_pair_are_point_local(self):
        controls = yaml.safe_load((ROOT / "easee_mode_controls_automations.yaml").read_text(encoding="utf-8"))
        for p in self.points:
            k = p["key"]
            p["shelly"] = dict(enabled=True, device=k, solar_led=f"switch.{k}_s", boost_led=f"switch.{k}_b")
            self.set(f"switch.{k}_s", "off")
            self.set(f"switch.{k}_b", "off")
        route = controls["automation"][0]
        def click(kind, channel):
            ctx = {"trigger": {"event":{"data":{"device":"SECONDARY","click_type":kind,"channel":channel}}}}
            self.run_steps([{"variables":route["variables"]}, *route["conditions"], *route["actions"]], ctx)
            return self.states("input_select.easee_secondary_mode")
        self.assertEqual(click("BTN_DOWN","1"), "Solar only")
        self.assertEqual(click("btn_up",2), "Solar only")
        self.assertEqual(click("btn_down",1), "Default")
        self.assertEqual(click("btn_down",2), "Boost")
        self.assertEqual(click("btn_down",2), "Default")
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Default")
        self.set("input_select.easee_primary_mode", "Boost")
        self.set("input_select.easee_secondary_mode", "Solar only")
        self.set("switch.primary_s", "unavailable")
        pending = controls["template"][0]["sensor"][0]["attributes"]["pending"]
        self.assertEqual(self.render(pending, {}), [{"entity":"switch.secondary_s", "state":"on"}])

    def test_power_between_slow_counter_updates_excludes_prearm_and_other_point(self):
        self.t += 90
        self.tick()
        self.dispatch("sync")
        self.dispatch("arm")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.t += 90
        self.tick()
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .1)
        self.assertIsNone(self.readings()["secondary"]["delivered"])
        self.set("sensor.primary_w", 1000, unit_of_measurement="W")
        self.tick("power")
        self.t += 36
        self.tick()
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .11)
        # The Arm counter predated Arm. The first advance may include pre-Arm energy.
        self.set("sensor.primary_e", 9000, unit_of_measurement="Wh")
        self.dispatch("meter", observed_ts=self.t, observed_kwh=9)
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .11)
        self.t += 60
        self.tick()
        self.set("sensor.primary_e", 9090, unit_of_measurement="Wh")
        self.dispatch("meter", observed_ts=self.t, observed_kwh=9.09)
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .20)

    def test_quiet_power_then_ac_counter_corrects_estimate_not_cost_integral(self):
        self.dispatch("sync")
        self.dispatch("arm")
        for _ in range(32):
            self.t += 30
            self.tick()
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], 4*960/3600, places=6)
        self.assertIsNone(self.states["sensor.easee_point_power_integrals"].attributes["traces"]["primary"]["w"])
        self.set("sensor.primary_e", 8.72, unit_of_measurement="kWh")
        self.dispatch("meter", observed_ts=self.t, observed_kwh=8.72)
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .72)
        self.t += 90
        self.tick()
        self.dispatch("meter", observed_ts=self.t, observed_kwh=8.72)
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .82)
        self.set("sensor.primary_e", .01, unit_of_measurement="kWh")
        self.dispatch("meter", observed_ts=self.t, observed_kwh=.01)
        self.assertAlmostEqual(self.readings()["primary"]["delivered"], .82)
        self.assertIsNone(self.readings()["secondary"]["delivered"])

    def test_loss_of_power_continuity_is_not_silently_counted_as_zero(self):
        self.dispatch("sync")
        self.dispatch("arm")
        self.t += 310
        self.tick()
        self.assertIsNone(self.readings()["primary"]["delivered"])
        self.set("sensor.primary_w", 0, unit_of_measurement="W")
        self.tick()
        self.assertIsNone(self.readings()["primary"]["delivered"])

    def test_unknown_does_not_unplug_and_stop_works_without_connection(self):
        for key in ["primary", "secondary"]:
            self.dispatch("sync", key)
            self.dispatch("arm", key)
        old_token = self.states("input_text.easee_primary_plug")
        self.dispatch("sync", observed_status="unknown")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.t += 1
        self.dispatch("sync")
        self.dispatch("reply", token=old_token, choice="Boost")
        self.assertEqual(self.states("input_select.easee_primary_mode"), "Default")
        self.dispatch("sync", observed_status="unavailable")
        self.dispatch("stop")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "off")
        self.assertEqual(self.states("input_boolean.easee_secondary_active"), "on")
        self.assertEqual(self.cost_changes[-1], dict(key="primary", change="close"))
        self.assertEqual(self.notifications[-1]["message"], "Stopped. Estimated cost: €0.50.")
        # No vehicle profile means no estimate: Stop keeps the request rather than inventing a SoC.
        self.assertNotIn("Starting SoC set", self.notifications[-1]["message"])
        self.assertEqual(self.states("input_number.easee_primary_start_soc"), "40")
        self.assertEqual(self.states("input_number.easee_primary_target_soc"), "80")
        self.assertEqual(self.states("input_number.easee_secondary_start_soc"), "40")

    def test_end_notifications_are_short_and_localized(self):
        expected = {
            "en": {
                "stop": "Stopped. Starting charge set to ~44%; check before restarting. Estimated: 2.5 kWh · €0.50.",
                "departure": "Departure time reached. Estimated: 2.5 kWh · €0.50.",
                "unplug": "Unplugged. Estimated: 2.51 kWh · €0.50.",
            },
            "nl": {
                "stop": "Gestopt. Beginlaadniveau ingesteld op ~44%; controleer vóór herstart. Geschat: 2,5 kWh · €0,50.",
                "departure": "Vertrektijd bereikt. Geschat: 2,5 kWh · €0,50.",
                "unplug": "Laadkabel losgekoppeld. Geschat: 2,51 kWh · €0,50.",
            },
        }
        for language, messages in expected.items():
            for ending, message in messages.items():
                with self.subTest(language=language, ending=ending):
                    self.setUp()
                    if language == "nl":
                        self.env.loader = FileSystemLoader(
                            Path(__file__).resolve().parents[1] / "languages" / "NL" / "custom_templates")
                    self.set("sensor.easee_installation_defaults", "ok", vehicle_profiles={
                        "VW ID.3": {"usable_capacity_kwh": 58},
                    })
                    self.dispatch("sync")
                    self.dispatch("arm")
                    for _ in range(75):
                        self.t += 30
                        self.tick()
                    # 2.5 kWh AC at 90% into 58 kWh adds 3.88% to the entered 40%.
                    self.assertAlmostEqual(self.readings()["primary"]["estimated_soc"], 43.9)
                    if ending == "stop":
                        self.dispatch("stop")
                    elif ending == "departure":
                        self.set("input_datetime.easee_primary_departure", "passed", timestamp=int(self.t) // 60 * 60)
                        self.dispatch("sync")
                    else:
                        self.set("sensor.primary_s", "disconnected")
                        self.t += 10
                        self.tick()
                        self.dispatch("sync", observed_status="disconnected")
                    stopped = ending == "stop"
                    self.assertEqual(self.states("input_boolean.easee_primary_active"), "off")
                    self.assertEqual(self.states("input_number.easee_primary_start_soc"), "44" if stopped else "0")
                    self.assertEqual(self.states("input_number.easee_primary_target_soc"), "80" if stopped else "100")
                    self.assertEqual(self.states["input_datetime.easee_primary_departure"].attributes["timestamp"],
                                     30000 if stopped else int(self.t) // 60 * 60)
                    self.assertEqual(self.notifications[-1]["message"], message)
                    self.assertNotIn("Target SoC", self.notifications[-1]["message"])
                    self.assertNotIn("AC equivalent", self.notifications[-1]["message"])
                    self.assertEqual(self.states("input_number.easee_secondary_start_soc"), "40")

    def test_disconnect_requires_ten_uninterrupted_seconds(self):
        self.dispatch("sync")
        self.dispatch("arm")
        self.set("sensor.primary_s", "disconnected")
        self.t += 9
        self.dispatch("sync", observed_status="disconnected")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.set("sensor.primary_s", "charging")
        self.t += 2
        self.dispatch("sync", observed_status="disconnected")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "on")
        self.set("sensor.primary_s", "disconnected")
        self.t += 10
        self.dispatch("sync", observed_status="disconnected")
        self.assertEqual(self.states("input_boolean.easee_primary_active"), "off")

    def test_only_confirmed_unplug_of_armed_point_sends_end_summary(self):
        for status, armed, ends, reports in [
                ("disconnected", True, True, True), ("disconnected", False, False, False),
                ("error", True, True, False), ("unknown", True, False, False),
                ("unavailable", True, False, False)]:
            with self.subTest(status=status, armed=armed):
                self.setUp()
                for key in ("primary", "secondary"):
                    self.dispatch("sync", key)
                    if armed or key == "secondary":
                        self.dispatch("arm", key)
                self.notifications.clear()
                self.set("sensor.primary_s", status)
                self.t += 10
                self.readings()
                self.dispatch("sync")
                self.dispatch("sync")
                self.assertEqual(self.states("input_boolean.easee_primary_active"), "on" if armed and not ends else "off")
                self.assertEqual(self.states("input_boolean.easee_secondary_active"), "on")
                summaries = [n for n in self.notifications if "Estimated:" in n["message"]]
                self.assertEqual([n["key"] for n in summaries], ["primary"] if reports else [])
                if reports:
                    self.assertEqual(summaries[0]["message"], "Unplugged. Estimated: 0.01 kWh · €0.50.")

    def test_recovered_or_overridden_warning_cannot_leak_to_other_point(self):
        helper = yaml.safe_load((ROOT / "easee_installation_point_primary.yaml").read_text(encoding="utf-8"))
        triggers = next(a["triggers"] for a in helper["automation"] if a["id"] == "easee_primary_smart_warning")
        self.assertEqual({t["to"]:t["for"] for t in triggers}, {"infeasible":"00:01:00", "unavailable":"00:02:00"})
        self.dispatch("sync")
        self.dispatch("arm")
        armed = self.states["input_boolean.easee_primary_active"].last_changed
        plan = dict(device_id="primary", mode="Default", vehicle="VW ID.3", phase_mode="Automatic",
                    departure_ts=30000, start_soc=40, target_soc=80, status="unavailable", session_id=armed)
        self.set("sensor.easee_shared_plan", "ready", points={"primary": plan})
        self.set("sensor.easee_primary_smart_status", "unavailable")
        self.t += 119
        self.dispatch("warn", warning_status="unavailable", warning_session=armed)
        self.assertNotIn("easee_primary_smart_plan_fallback", self.notices)
        self.t += 1
        self.dispatch("warn", warning_status="unavailable", warning_session=armed)
        self.assertIn("easee_primary_smart_plan_fallback", self.notices)
        self.notices["easee_secondary_smart_plan_fallback"] = "secondary"
        plan["status"] = "ready"
        self.dispatch("sync")
        count = len(self.notifications)
        self.dispatch("warn", warning_status="unavailable", warning_session=armed)
        self.assertEqual(len(self.notifications), count)
        self.assertEqual(self.notices, {"easee_secondary_smart_plan_fallback": "secondary"})

    def test_same_easee_plug_session_restores_progress_after_restart(self):
        def meter(value):
            self.set("sensor.primary_e", value, unit_of_measurement="kWh")

        def session(sid="374", start=5000):
            self.set("sensor.primary_session", sid,
                     state_currentSessionStart=datetime.fromtimestamp(start, timezone.utc))

        def restart(quiet=False, **after):
            self.setUp()
            if not after.get("unmapped"):
                self.points[0]["session_id_entity"] = "sensor.primary_session"
            session()
            meter(8)
            if quiet:
                self.t += 1801
            self.tick()
            self.dispatch("sync")
            self.dispatch("arm")
            if not quiet:
                self.t += 90
                meter(8.1)
                self.tick()
                self.dispatch("meter", observed_ts=self.t, observed_kwh=8.1)
                self.assertAlmostEqual(self.readings()["primary"]["delivered"], .1)
            self.t += 10
            self.tick("restart")
            self.assertIsNone(self.readings()["primary"]["delivered"])
            self.t += 30
            session(after.get("sid", "374"), after.get("start", 5000))
            self.set("sensor.primary_s", after.get("status", "charging"))
            meter(after.get("counter", 8 if quiet else 8.3))
            self.tick()
            self.dispatch("sync")
            return self.readings()["primary"]["delivered"]

        with self.subTest("anchored"):
            self.assertAlmostEqual(restart(), .3)
            self.t += 30
            meter(8.4)
            self.tick()
            self.dispatch("meter", observed_ts=self.t, observed_kwh=8.4)
            self.assertAlmostEqual(self.readings()["primary"]["delivered"], .4)
            self.assertEqual(json.loads(self.states("input_text.easee_primary_meter_checkpoint"))["session"],
                             ["374", 5000])
        with self.subTest("quiet counter at arm"):
            self.assertEqual(restart(quiet=True), 0)
            self.t += 30
            meter(8.2)
            self.tick()
            self.dispatch("meter", observed_ts=self.t, observed_kwh=8.2)
            self.assertAlmostEqual(self.readings()["primary"]["delivered"], .2)
        for case in (dict(unmapped=True), dict(sid="375"), dict(start=5001), dict(counter=8.05),
                     dict(status="disconnected"), dict(quiet=True, counter=8.1)):
            with self.subTest(**case):
                self.assertIsNone(restart(**case))

    def test_only_a_current_sessions_result_can_latch_or_announce(self):
        self.dispatch("sync")
        self.dispatch("arm")
        armed = self.states["input_boolean.easee_primary_active"].last_changed
        point = dict(device_id="primary", mode="Default", vehicle="VW ID.3", phase_mode="Automatic",
                     departure_ts=30000, start_soc=40, target_soc=80, status="target_met", session_id=armed-1)
        self.set("sensor.easee_shared_plan", "ready", points={"primary": point})
        self.dispatch("sync")
        self.assertEqual(self.states("input_boolean.easee_primary_target_reached"), "off")
        point.update(session_id=armed, status="infeasible")
        self.set("sensor.easee_primary_smart_status", "infeasible")
        count = len(self.notifications)
        self.dispatch("sync")
        self.assertEqual(len(self.notifications), count)
        self.dispatch("warn", warning_status="infeasible", warning_session=armed-1)
        self.dispatch("warn", warning_status="unavailable", warning_session=armed)
        self.t += 59
        self.dispatch("warn", warning_status="infeasible", warning_session=armed)
        self.assertEqual(len(self.notifications), count)
        self.t += 1
        self.dispatch("warn", warning_status="infeasible", warning_session=armed)
        self.assertIn("infeasible", self.notifications[-1]["message"])
        count = len(self.notifications)
        self.dispatch("sync")
        self.assertEqual(len(self.notifications), count)
        point.update(status="target_met")
        self.dispatch("sync")
        self.assertEqual(self.states("input_boolean.easee_primary_target_reached"), "on")
        self.set("sensor.primary_s", "disconnected")
        self.t += 10
        self.dispatch("sync", observed_status="disconnected")
        self.assertEqual(self.states("input_boolean.easee_primary_target_reached"), "off")

    def test_home_phone_discovery_excludes_away_and_deduplicates_devices(self):
        self.set("device_tracker.phone", "home")
        self.set("device_tracker.watch", "home")
        self.set("device_tracker.away", "not_home")
        self.env.globals.update(integration_entities=lambda _: [
            "device_tracker.phone", "device_tracker.watch", "device_tracker.away", "sensor.phone_battery"],
            device_attr=lambda entity, _: "Phone" if entity.endswith(("watch", "phone")) else "Away",
            slugify=str.lower)
        script = PACKAGE["script"]["easee_point_notify"]
        self.assertEqual(self.render(script["sequence"][0]["variables"]["services"], {}), ["notify.mobile_app_phone"])

    def split(self, **overrides):
        previous = dict(p=[100, 4], m=dict(primary=[1, 10, 9.5], secondary=[1, 9, 8.5]),
                        c=dict(primary=1, secondary=0))
        ctx = dict(previous=previous, running=["primary", "secondary"], dt=900,
                   meters=dict(primary=[1, 11, 10], secondary=[1, 12, 9]),
                   p1=[103, 4.5], base_w=2000, prices=[.30, .10])
        ctx.update(overrides)
        ctx["continuous"] = self.render(next(s["variables"]["continuous"] for s in COST
                                            if "continuous" in s.get("variables", {})), ctx)
        expr = next(s["variables"]["costs"] for s in COST if "costs" in s.get("variables", {}))
        return self.render(expr, ctx)

    def sample_cost(self, change=None, key="primary"):
        ctx = {"key": key}
        if change:
            ctx["change"] = change
        for step in COST:
            for name, expr in step.get("variables", {}).items():
                ctx[name] = self.render(expr, ctx)
            if "if" in step and self.render(step["if"], ctx):
                ctx["rates"] = dict(status="ready", intervals=[dict(
                    start_utc=ctx["previous"]["t"], end_utc=ctx["t"],
                    import_price_eur_per_kwh=.30, export_price_eur_per_kwh=.10)])
            if step.get("event") == "easee_shared_cost_sample":
                data = self.render(step["event_data"], ctx)
                self.set("sensor.easee_point_cost_ledger", data["revision"], sample=data["sample"])
                return data["sample"]

    def set_online(self, point, state="on", pulse=None, signal=True):
        self.set(point["online_entity"], state,
                 state_latestPulse=datetime.fromtimestamp(self.t if pulse is None else pulse, timezone.utc),
                 state_signalRConnected=signal)

    def prepare_cost_session(self, primary_power=0, secondary_power=None):
        self.set("sensor.easee_circuit_installation", "ok", points=self.points,
                 import_energy_entity="sensor.grid_import", export_energy_entity="sensor.grid_export")
        self.set("sensor.easee_site_household_base_load", 0)
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        for point in self.points:
            point["online_entity"] = f"binary_sensor.{point['key']}_online"
            self.set_online(point)
            self.set(point["power_entity"], 0, unit_of_measurement="kW")
        self.set("sensor.primary_w", primary_power, unit_of_measurement="kW")
        if secondary_power is not None:
            self.set("sensor.secondary_w", secondary_power, unit_of_measurement="kW")
        else:
            self.states["sensor.secondary_w"].last_reported = self.t - 600
            self.states["sensor.secondary_e"].last_reported = self.t - 1801
        self.set("sensor.primary_s", "awaiting_start")
        self.set("sensor.secondary_s", "charging" if secondary_power is not None else "disconnected")
        self.tick()
        return self.sample_cost("open")

    def test_cost_survives_long_online_idle_and_tracks_quiet_charging(self):
        sample = self.prepare_cost_session()
        self.assertEqual(sample["c"]["primary"], 0)
        secondary_sample = sample["m"]["secondary"]
        for _ in range(8):
            for _ in range(15):
                self.t += 60
                for point in self.points:
                    self.set_online(point)
                self.tick()
            self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
            self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
            sample = self.sample_cost()
            self.assertEqual(sample["c"]["primary"], 0)
            self.assertEqual(sample["m"]["secondary"], secondary_sample)
        self.assertIsNone(self.readings()["primary"]["meter"])
        self.t += 60
        for point in self.points:
            self.set_online(point)
        self.set("sensor.primary_w", 7, unit_of_measurement="kW")
        self.tick()
        for _ in range(15):
            self.t += 60
            for point in self.points:
                self.set_online(point)
            self.tick()
        self.set("sensor.grid_import", 101.75, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertAlmostEqual(self.sample_cost()["c"]["primary"], .525)

        self.t += 60
        for point in self.points:
            self.set_online(point)
        self.set("sensor.primary_e", 7, unit_of_measurement="kWh")
        self.tick()
        self.assertIsNone(self.sample_cost()["c"]["primary"])

    def test_cost_accepts_quiet_stream_until_easee_online_timeout(self):
        self.prepare_cost_session()
        for _ in range(20):
            self.t += 30
            self.tick()
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertEqual(self.sample_cost()["c"]["primary"], 0)
        for _ in range(14):
            self.t += 30
            self.tick()
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertEqual(self.sample_cost()["c"]["primary"], 0)
        self.t += 1
        self.tick()
        self.assertIsNone(self.sample_cost()["c"]["primary"])

    def test_online_streams_keep_multi_point_cost_attribution_shared(self):
        self.prepare_cost_session(primary_power=2, secondary_power=6)
        self.sample_cost("open", key="secondary")
        for _ in range(15):
            self.t += 60
            for point in self.points:
                self.set_online(point)
            self.tick()
        self.set("sensor.grid_import", 102, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        costs = self.sample_cost()["c"]
        self.assertAlmostEqual(costs["primary"], .15)
        self.assertAlmostEqual(costs["secondary"], .45)

        for _ in range(18):
            self.t += 60
            self.set_online(self.points[0])
            self.tick()
        self.set("sensor.grid_import", 102, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        costs = self.sample_cost()["c"]
        self.assertIsNone(costs["primary"])
        self.assertIsNone(costs["secondary"])

    def test_plugging_in_an_unbilled_point_keeps_running_cost(self):
        self.set("sensor.secondary_e", 5.2, unit_of_measurement="kWh")
        self.assertEqual(self.prepare_cost_session()["m"]["secondary"][2], 5.2)
        self.t += 60
        for point in self.points:
            self.set_online(point)
        self.set("sensor.secondary_s", "awaiting_start")
        self.set("sensor.secondary_e", 0, unit_of_measurement="kWh")
        self.tick()
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertEqual(self.sample_cost()["c"]["primary"], 0)
        self.assertEqual(self.sample_cost("open", key="secondary")["c"], {"primary": 0, "secondary": 0})
        self.assertEqual(self.split(running=["primary"], meters=dict(primary=[1, 11, 10], secondary=[1, 12, 0])),
                         {"primary": 1.2, "secondary": 0})
        self.assertEqual(self.split(meters=dict(primary=[1, 11, 10], secondary=[1, 12, 0])),
                         {"primary": None, "secondary": None})

    def test_same_easee_plug_session_keeps_running_cost_after_restart(self):
        def run(sid="374", counter=9.75, mapped=True):
            self.setUp()
            started = datetime.fromtimestamp(5000, timezone.utc)
            for point in self.points:
                if mapped or point["key"] == "secondary":
                    point["session_id_entity"] = f"sensor.{point['key']}_session"
                self.set(f"sensor.{point['key']}_session", "374", state_currentSessionStart=started)
            self.assertEqual(self.prepare_cost_session(primary_power=7)["c"]["primary"], 0)
            for minute in range(15):
                self.t += 60
                for point in self.points:
                    self.set_online(point)
                self.tick("restart" if minute == 10 else "tick")
            self.set("sensor.primary_session", sid, state_currentSessionStart=started)
            self.set("sensor.primary_e", counter, unit_of_measurement="kWh")
            self.readings()
            self.set("sensor.grid_import", 101.75, unit_of_measurement="kWh")
            self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
            return self.sample_cost()["c"]["primary"]

        self.assertAlmostEqual(run(), .525)
        for case in (dict(mapped=False), dict(sid="375"), dict(counter=7.5)):
            with self.subTest(**case):
                self.assertIsNone(run(**case))

    def test_cost_requires_fresh_matching_online_stream_and_detects_interruptions(self):
        self.prepare_cost_session()
        primary = self.points[0]
        routing = next(a for a in PACKAGE["automation"] if a["id"] == "easee_shared_point_source_changed")
        new_state = dict(state="off", attributes={"state_signalRConnected": False})
        ctx = dict(entity=primary["online_entity"], registry=self.points,
                   repeat={"item": primary}, trigger={"event": {"data": {"new_state": new_state}}})
        self.assertTrue(self.render(routing["conditions"][0]["value_template"], ctx))
        branch = next(b for b in routing["actions"][0]["repeat"]["sequence"][0]["choose"]
                      if "online_entity" in b["conditions"])
        self.assertTrue(self.render(branch["conditions"], ctx))
        event = self.render(branch["sequence"][0]["event_data"], ctx)
        new_state.update(state="on", attributes={"state_signalRConnected": True})
        self.assertFalse(self.render(routing["conditions"][0]["value_template"], ctx))
        new_state["attributes"]["state_signalRConnected"] = False
        self.assertTrue(self.render(routing["conditions"][0]["value_template"], ctx))
        ctx["trigger"]["event"]["data"]["new_state"] = None
        self.assertTrue(self.render(routing["conditions"][0]["value_template"], ctx))
        self.t += 1
        self.set_online(primary)
        self.tick("power", event)
        self.assertIsNone(self.states["sensor.easee_point_power_integrals"].attributes["traces"]["primary"]["w"])
        self.t += 30
        for point in self.points:
            self.set_online(point)
        self.tick()
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertIsNone(self.sample_cost()["c"]["primary"])
        self.t += 30
        for point in self.points:
            self.set_online(point)
        self.tick()
        self.set("sensor.grid_import", 100, unit_of_measurement="kWh")
        self.set("sensor.grid_export", 5, unit_of_measurement="kWh")
        self.assertIsNone(self.sample_cost()["c"]["primary"])

        for fault in ("offline", "disconnected_stream", "stale", "future", "wrong_device", "missing"):
            with self.subTest(fault=fault):
                self.setUp()
                self.prepare_cost_session()
                primary = self.points[0]
                self.t += 301
                if fault != "missing":
                    self.set_online(primary, state="off" if fault == "offline" else "on",
                                    pulse=self.t - 1021 if fault == "stale" else
                                          self.t + 2 if fault == "future" else self.t,
                                    signal=fault != "disconnected_stream")
                else:
                    self.states.pop(primary["online_entity"])
                if fault == "wrong_device":
                    self.env.globals["device_id"] = lambda _: "other"
                self.tick()
                row = self.states["sensor.easee_point_power_integrals"].attributes["traces"]["primary"]
                self.assertIsNone(row["w"])
                self.assertIsNone(self.sample_cost()["c"]["primary"])

    def test_one_p1_interval_split_by_all_ev_energy_not_only_armed_demand(self):
        # 4 EV kWh; 3 import - .5 export - .5 household = 2 grid kWh.
        # Total incremental cost .80, apportioned 1:3. Opening costs are retained.
        self.assertEqual(self.split(), {"primary": 1.2, "secondary": .6})
        self.assertEqual(self.split(running=["primary"]), {"primary": 1.2, "secondary": 0})

    def test_unresolved_split_missing_counter_reset_or_tariff_gap_is_unavailable(self):
        for bad in [dict(meters={"primary": [1, 11, 10], "secondary": None}),
                    dict(meters={"primary": [1, 11, 10], "secondary": [2, .5, 9]}),
                    dict(meters={"primary": [1, 11, 10], "secondary": [1, 12, 1]}),
                    dict(p1=[1, 4.5]), dict(prices=[]), dict(dt=2701)]:
            with self.subTest(bad=bad):
                self.assertEqual(self.split(**bad), {"primary": None, "secondary": None})

    def test_cost_tick_recovers_across_missing_sample_without_masking_resets(self):
        def sample(previous, t, p1, prices, change=None):
            ctx = dict(previous=previous, running=["primary"], t=t, dt=t-previous["t"],
                       meters={"primary":[1,11,10]}, p1=p1, prices=prices, base_w=0, key="primary")
            if change:
                ctx["change"] = change
            for step in COST:
                for k, expr in step.get("variables", {}).items():
                    if k not in ctx and k not in ("registry","sampled_meters","sampled_p1"):
                        ctx[k] = self.render(expr, ctx)
                if step.get("event") == "easee_shared_cost_sample":
                    return self.render(step["event_data"]["sample"],ctx)
        start = dict(t=0,p=[10,5],m={"primary":[1,10,9]},a=["primary"],c={"primary":2})
        for missing, rates in [([None,5],[.3,.1]),([11,5],[])]:
            pending = sample(start,900,missing,rates)
            self.assertIsNone(pending["c"]["primary"])
            self.assertEqual(sample(pending,2700,[11,5],[.3,.1])["c"]["primary"],2.3)
            self.assertIsNone(sample(pending,2701,[11,5],[.3,.1])["c"]["primary"])
        reset = sample(start,900,[9,None],[])
        self.assertIsNone(sample(reset,1800,[11,5],[.3,.1])["c"]["primary"])

    def test_time_weighted_tariffs_require_exact_interval_coverage(self):
        expr = next(s["variables"]["prices"] for s in COST if "prices" in s.get("variables", {}))
        intervals = [dict(start_utc=0, end_utc=300, import_price_eur_per_kwh=.1, export_price_eur_per_kwh=0),
                     dict(start_utc=300, end_utc=900, import_price_eur_per_kwh=.4, export_price_eur_per_kwh=.15)]
        ctx = dict(dt=900, t=900, previous={"t": 0}, rates=dict(status="ready", intervals=intervals))
        price = self.render(expr, ctx)
        self.assertAlmostEqual(price[0], .3)
        self.assertAlmostEqual(price[1], .1)
        intervals[1]["start_utc"] = 400
        self.assertEqual(self.render(expr, ctx), [])


if __name__ == "__main__":
    unittest.main()
