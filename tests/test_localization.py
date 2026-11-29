import ast
import subprocess
import sys
import unittest
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined


ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ROOT / "languages"


class LocalizationTests(unittest.TestCase):
    def test_one_controller_uses_installed_language_without_translating_inventory_keys(self):
        source = ROOT / "packages" / "easee_charging_controller_automations.yaml"
        actions = yaml.safe_load(source.read_text(encoding="utf-8"))["automation"][0]["actions"]
        template = next(a["event_data"]["reasons"] for a in actions if a.get("event") == "easee_shared_allocation")
        for directory, expected in ((LANGUAGES / "EN", "Permitted"), (LANGUAGES / "NL", "Laden toegestaan")):
            env = Environment(undefined=StrictUndefined, loader=FileSystemLoader(directory / "custom_templates"))
            reasons = env.from_string(template).render(snapshot={"rows": [{"key": "primary", "floor": 16}]},
                        allocation={"caps": {"primary": 16}}, priority="primary", minimum=6)
            self.assertEqual(ast.literal_eval(reasons.strip()), {"primary": expected})

    def test_only_cards_and_text_resources_vary_by_language(self):
        self.assertFalse(list(LANGUAGES.glob("*/packages")))
        self.assertFalse((ROOT / "localization" / "templates" / "packages").exists())
        subprocess.run([sys.executable, str(ROOT / "localization" / "build.py"), "--check"], check=True)

    def test_editable_card_pairs_keep_the_same_controls_and_visibility(self):
        def controls(value):
            if isinstance(value, dict):
                return {k: controls(v) for k, v in value.items() if k not in {"title", "name", "label", "content"}}
            if isinstance(value, list):
                return [controls(v) for v in value]
            return value

        cards = ("overview", "primary", "secondary")
        for lang in ("en", "nl"):
            directory = LANGUAGES / lang.upper() / "UI"
            self.assertEqual({p.name for p in directory.glob("*.yaml")}, {f"ui_{lang}_{card}.yaml" for card in cards})
        for card in cards:
            with self.subTest(card=card):
                english, dutch = (yaml.safe_load((LANGUAGES / lang.upper() / "UI" / f"ui_{lang}_{card}.yaml").read_text(encoding="utf-8"))
                                  for lang in ("en", "nl"))
                self.assertEqual(controls(english), controls(dutch))

    def test_dutch_phone_action_round_trips_to_the_same_canonical_mode(self):
        source = ROOT / "packages" / "easee_charging_sessions.yaml"
        script = yaml.safe_load(source.read_text(encoding="utf-8"))["script"]["easee_test_mode_notification"]
        choices = next(a["data"]["choices"] for a in script["sequence"] if "choices" in a.get("data", {}))
        triggers = next(a["wait_for_trigger"] for a in script["sequence"] if "wait_for_trigger" in a)
        env = Environment(undefined=StrictUndefined, loader=FileSystemLoader(LANGUAGES / "NL" / "custom_templates"))

        def render(template):
            return env.from_string(template).render(prefix="test_")

        buttons = {render(c["title"]): render(c["action"]) for c in choices}
        replies = {render(t["event_data"]["action"]): t["id"] for t in triggers}
        self.assertEqual({label: replies[token] for label, token in buttons.items()},
                         {"Standaard": "Default", "Boost": "Boost", "Alleen zonne-energie": "Solar only"})
