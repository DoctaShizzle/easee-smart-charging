import re
import unittest
from pathlib import Path

import yaml
from template_loader import ENGLISH_TEMPLATES
from jinja2 import StrictUndefined
from jinja2.nativetypes import NativeEnvironment


ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


def load(name):
    return yaml.safe_load((PACKAGES / name).read_text(encoding="utf-8"))


class InstallationTests(unittest.TestCase):
    def setUp(self):
        config = load("easee_installation_inputs.yaml")
        self.registry = next(s["attributes"] for group in config["template"] for s in group.get("sensor", [])
                             if s["unique_id"] == "easee_circuit_installation")
        self.priority = next(s for group in config["template"] for s in group.get("select", [])
                             if s["unique_id"] == "easee_charger_priority")
        controller = load("easee_charging_controller_automations.yaml")
        automation = next(a for a in controller["automation"] if a["id"] == "easee_shared_circuit_writer")
        self.inputs = automation["actions"][0]["variables"]
        self.env = NativeEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
        self.env.filters["regex_match"] = lambda value, expression: bool(re.match(expression, value))

    def render(self, template, **ctx):
        return self.env.from_string(template).render(**ctx)

    def inventory(self, enabled):
        source, count = re.subn(r"(key='secondary', name=[^,\n]+, enabled=)(true|false)",
                                lambda m: m[1]+str(enabled).lower(), self.registry["points"])
        self.assertEqual(count, 1)
        return source

    def test_single_setting_removes_secondary_from_routing_priority_and_commissioning(self):
        for enabled in (True, False):
            source = self.inventory(enabled)
            points = self.render(source)
            ctx = dict(points=points, site="sensor.easee_circuit_installation", minimum=6, budget=32,
                       meter_age=60, charger_age=300, states=lambda e: "secondary",
                       state_attr=lambda e,k: points if k == "points" else "primary",
                       device_id=lambda e: points[0]["device_id"] if e in points[0].values() else None)
            primary = self.render(self.inputs["primary"], **ctx)
            self.assertEqual(primary, points[0]["device_id"])
            self.assertEqual(self.render(self.inputs["point_limits"], **ctx), enabled)
            self.assertEqual(self.render(self.priority["options"], **ctx),
                             ["Balanced", "primary", "secondary"] if enabled else ["Balanced", "primary"])
            self.assertEqual(self.render(self.priority["state"], **ctx), "secondary" if enabled else "Balanced")
            error = self.render(self.inputs["config_error"], primary=primary, **ctx)
            if enabled:
                self.assertIn("secondary", error)
            else:
                self.assertFalse(str(error or "").strip())

    def test_copy_recipe_reproduces_supplied_second_point_and_card(self):
        for path in (PACKAGES / "easee_installation_point_primary.yaml", ROOT / "languages" / "EN" / "UI" / "ui_en_primary.yaml"):
            first = path.read_text(encoding="utf-8").replace("primary", "secondary").replace("Primary", "Secondary")
            second = path.with_name(path.name.replace("primary", "secondary")).read_text(encoding="utf-8")
            self.assertEqual(yaml.safe_load(first), yaml.safe_load(second))

    def test_shelly_clicks_and_indicators_are_scoped_to_enabled_bindings(self):
        controls = load("easee_mode_controls_automations.yaml")
        route = controls["automation"][0]["variables"]
        points = self.render(self.inventory(True))
        state = {"input_select.easee_primary_mode": "Boost", "input_select.easee_secondary_mode": "Solar only"}
        def render_for(source, **ctx):
            return self.render(source, state_attr=lambda *_: points, states=lambda e: state.get(e, "off"), **ctx)
        def target(device):
            event = {"event": {"data": {"device": device}}}
            variables = {}
            for name, template in route.items():
                variables[name] = render_for(template, trigger=event, **variables)
            return variables["selector"]
        device = "shellypro2-ec62609eaa2c"
        self.assertEqual(target(device.upper()), "input_select.easee_primary_mode")
        self.assertFalse(target("other"))
        points[1]["shelly"] = dict(enabled=True, device="other", solar_led="switch.s2", boost_led="switch.b2")
        self.assertEqual(target("other"), "input_select.easee_secondary_mode")
        pending = controls["template"][0]["sensor"][0]["attributes"]["pending"]
        self.assertEqual(render_for(pending), [dict(entity="switch.shellypro2_ec62609eaa2c_output_1", state="on"),
                                                dict(entity="switch.s2", state="on")])
        points[0]["shelly"]["enabled"] = False
        self.assertFalse(target(device))
        self.assertEqual(render_for(pending), [dict(entity="switch.s2", state="on")])
        missing = controls["template"][0]["sensor"][0]["attributes"]["unavailable_outputs"]
        state["switch.s2"] = "unavailable"
        self.assertEqual(render_for(missing), ["secondary: switch.s2"])
        state["switch.s2"] = "on"
        self.assertEqual(render_for(missing), [])

    def test_package_loader_includes_one_writer_and_resolves_card_script_actions(self):
        scripts = set()
        writers = set()
        for path in PACKAGES.glob("*.yaml"):
            package = load(path.name)
            new = set(package.get("script", {}))
            self.assertFalse(scripts & new, new)
            scripts.update(new)
            if "easee.set_" in path.read_text(encoding="utf-8"):
                writers.add(path.name)
        self.assertEqual(writers, {"easee_charging_controller_automations.yaml"})
        for path in (ROOT / "languages").glob("*/UI/ui_*.yaml"):
            text = path.read_text(encoding="utf-8")
            for name in re.findall(r"perform_action: script\.(\w+)", text):
                self.assertIn(name, scripts, path.name)
