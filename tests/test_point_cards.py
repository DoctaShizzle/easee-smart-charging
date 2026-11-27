import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def visible(card, states):
    if card.get("type") == "conditional":
        for condition in card["conditions"]:
            value = states.get(condition["entity"], "unknown")
            wanted = condition.get("state", condition.get("state_not"))
            matches = value in wanted if isinstance(wanted, list) else value == wanted
            if matches != ("state" in condition):
                return
        yield from visible(card["card"], states)
    else:
        yield card
        for child in card.get("cards", []):
            yield from visible(child, states)


class PointCardTests(unittest.TestCase):
    def test_only_selected_mode_has_checkmark_and_each_button_targets_its_point(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((ROOT / f"ui_{key}.yaml").read_text(encoding="utf-8"))
            entity = f"input_select.easee_{key}_mode"
            for selected in ("Default", "Boost", "Solar only", "unavailable"):
                buttons = [c for c in visible(card, {entity: selected})
                           if c.get("tap_action", {}).get("perform_action") == "input_select.select_option"]
                self.assertEqual(len(buttons), 3)
                for b in buttons:
                    action = b["tap_action"]
                    mode = action["data"]["option"]
                    self.assertEqual(action["target"]["entity_id"], entity)
                    self.assertEqual(b["name"], ("✓ " if mode == selected else "") + mode)

    def test_station_and_shared_overview_use_native_card_headers(self):
        overview = yaml.safe_load((ROOT / "ui_overview.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("script.easee_test_mode_notification", str(overview))
        for key in ("primary", "secondary"):
            point = yaml.safe_load((ROOT / f"ui_{key}.yaml").read_text(encoding="utf-8"))
            station = point["cards"][0]
            self.assertEqual(station["type"], overview["type"])
            self.assertIn(key.title(), station["title"])
            self.assertIn(f"sensor.easee_{key}_status", [r.get("entity") for r in station["entities"]])

    def test_mode_arm_stop_and_edit_controls_follow_point_state(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((ROOT / f"ui_{key}.yaml").read_text(encoding="utf-8"))
            stem = "easee_" + key + "_"
            for connection, active, status, latch, arm, stop, editable in [
                ("disconnected", False, "ready", False, False, False, False),
                ("charging", False, "unavailable", False, False, False, True),
                ("charging", False, "infeasible", False, False, False, True),
                ("charging", False, "departure_passed", False, False, False, True),
                ("charging", False, "ready", False, True, False, True),
                ("charging", False, "target_met", False, True, False, True),
                ("unknown", True, "ready", False, False, True, True),
                ("charging", True, "target_met", True, False, True, False),
            ]:
                with self.subTest(key=key, status=status, active=active, latch=latch):
                    states = {f"sensor.{stem}status": connection, f"sensor.{stem}proposal": status,
                              f"select.{stem}vehicle": "VW ID.3", f"input_select.{stem}mode": "Default",
                              f"input_boolean.{stem}active": "on" if active else "off",
                              f"input_boolean.{stem}target_reached": "on" if latch else "off"}
                    cards = list(visible(card, states))
                    actions = [c["tap_action"] for c in cards if c["type"] == "button"]
                    self.assertEqual({a["data"]["option"] for a in actions
                                      if a.get("target", {}).get("entity_id") == f"input_select.{stem}mode"},
                                     {"Default", "Solar only", "Boost"})
                    ops = {a["data"]["operation"] for a in actions if a["data"].get("key") == key}
                    self.assertEqual("arm" in ops, arm)
                    self.assertEqual("stop" in ops, stop)
                    inputs = [e if isinstance(e, str) else e.get("entity")
                              for c in cards if c["type"] == "entities" for e in c["entities"]]
                    self.assertEqual(f"input_number.{stem}target_soc" in inputs, editable)
                    self.assertEqual(f"input_datetime.{stem}departure" in inputs, editable)
                    if active:
                        self.assertNotIn(f"input_number.{stem}start_soc", inputs)
                        self.assertNotIn(f"select.{stem}vehicle", inputs)
