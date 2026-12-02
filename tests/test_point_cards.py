import unittest
from pathlib import Path

import yaml
from jinja2 import Environment


UI = Path(__file__).resolve().parents[1] / "languages" / "EN" / "UI"


def visible(card, states):
    if card.get("type") == "conditional":
        for condition in card["conditions"]:
            value = states.get(condition["entity"], "unknown")
            if "attribute" in condition:
                value = states.get((condition["entity"], condition["attribute"]), "unknown")
            if condition.get("condition") == "numeric_state":
                try:
                    if float(value) > condition["above"]:
                        continue
                except (TypeError, ValueError):
                    pass
                return
            wanted = condition.get("state", condition.get("state_not"))
            matches = value in wanted if isinstance(wanted, list) else value == wanted
            if matches != ("state" in condition):
                return
        yield from visible(card.get("card", card.get("row")), states)
    else:
        yield card
        for child in card.get("cards", []):
            yield from visible(child, states)


class PointCardTests(unittest.TestCase):
    def test_capacity_cost_is_separate_and_only_shown_when_known(self):
        for language in ("en", "nl"):
            for key in ("primary", "secondary"):
                path = UI.parents[1] / language.upper() / "UI" / f"ui_{language}_{key}.yaml"
                card = yaml.safe_load(path.read_text(encoding="utf-8"))
                prefix = f"easee_{key}_"
                for active, source in [("off", "proposal"), ("on", "smart_status")]:
                    entity = f"sensor.{prefix}{source}"
                    for cost, shown in [(0, True), (2.34, True), ("unavailable", False)]:
                        states = {
                            f"sensor.{prefix}status": "charging",
                            f"input_select.{prefix}mode": "Default",
                            f"input_boolean.{prefix}active": active,
                            f"select.{prefix}vehicle": "EV",
                            entity: "ready",
                            (entity, "household_capacity_cost_eur"): cost,
                        }
                        attrs = {r.get("attribute") for c in visible(card, states) if c["type"] == "entities"
                                 for row in c["entities"] for r in visible(row, states) if r.get("entity") == entity}
                        with self.subTest(language=language, key=key, source=source, cost=cost):
                            self.assertIn("peak_grid_kw", attrs)
                            self.assertIn("cost_eur", attrs)
                            self.assertEqual("household_capacity_cost_eur" in attrs, shown)

    def test_remaining_capacity_cost_uses_the_current_shared_plan(self):
        for key in ("primary", "secondary"):
            package = yaml.safe_load((UI.parents[2] / "packages" / f"easee_installation_point_{key}.yaml").read_text("utf-8"))
            status = next(s for block in package["template"] for s in block.get("sensor", [])
                          if s["unique_id"] == f"easee_{key}_smart_status")
            template = Environment().from_string(status["attributes"].get("household_capacity_cost_eur", "unavailable"))
            for capacity, expected in [({"status": "ready", "cost_eur": 2.344}, "2.34"),
                                       ({"status": "ready", "cost_eur": 0.0}, "0.0"),
                                       ({"status": "meter_unavailable"}, "unavailable"),
                                       (None, "unavailable")]:
                with self.subTest(key=key, capacity=capacity):
                    self.assertEqual(template.render(
                        state_attr=lambda entity, attr: capacity if (entity, attr) == ("sensor.easee_shared_plan", "capacity_tariff") else None,
                        is_number=lambda value: isinstance(value, (int, float))).strip(), expected)

    def test_dynamic_current_shows_only_charger_readback_for_each_point_count(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
            for count in ("1", "2", "unavailable"):
                states = {"sensor.easee_point_readings": count}
                rows = [r for row in card["cards"][0]["entities"] for r in visible(row, states)]
                current = [r for r in rows if r.get("name") in ("Dynamic Current", "Reported charger limit")]
                self.assertEqual(current, [dict(type="attribute", entity=f"sensor.easee_{key}_commanded_limit",
                                                attribute="reported_limit", name="Dynamic Current", suffix=" A")])

    def test_estimated_current_soc_is_visible_only_in_active_default_sessions(self):
        for language in ("en", "nl"):
            for key in ("primary", "secondary"):
                card = yaml.safe_load((UI.parents[1] / language.upper() / "UI" /
                                       f"ui_{language}_{key}.yaml").read_text(encoding="utf-8"))
                entity = f"sensor.easee_{key}_estimated_current_soc"
                label = "Estimated current SoC" if language == "en" else "Geschatte huidige SoC"
                for active, mode, status, expected in [
                        ("on", "Default", "charging", True),
                        ("off", "Default", "charging", False),
                        ("on", "Boost", "charging", False),
                        ("on", "Default", "disconnected", False)]:
                    states = {f"input_boolean.easee_{key}_active": active,
                              f"input_select.easee_{key}_mode": mode,
                              f"sensor.easee_{key}_status": status}
                    rows = [row for item in visible(card, states) if item["type"] == "entities"
                            for entry in item.get("entities", []) for row in visible(entry, states)]
                    matches = [row for row in rows if row.get("entity") == entity]
                    with self.subTest(language=language, key=key, active=active, mode=mode, status=status):
                        self.assertEqual(len(matches), int(expected))
                        if matches:
                            self.assertEqual(matches[0]["name"], label)

    def test_priority_selector_requires_multiple_enabled_points(self):
        overview = yaml.safe_load((UI / "ui_en_overview.yaml").read_text(encoding="utf-8"))
        for count, expected in [("unavailable",False), ("0",False), ("1",False), ("2",True), ("3",True)]:
            states = {"sensor.easee_point_readings": count}
            rows = [r for row in overview["entities"] if isinstance(row,dict) for r in visible(row,states)]
            self.assertEqual(any(r.get("entity")=="select.easee_charger_priority_display" for r in rows),expected)

    def test_idle_alert_is_empty_and_active_metrics_follow_plan_and_mode(self):
        card = yaml.safe_load((UI / "ui_en_primary.yaml").read_text(encoding="utf-8"))
        alert = next(c for c in card["cards"] if c["type"]=="markdown")
        idle = {"sensor.easee_primary_status":"disconnected","input_text.easee_primary_feedback":"Disconnected."}
        self.assertFalse(alert["show_empty"])
        self.assertEqual(Environment().from_string(alert["content"]).render(
            states=lambda e:idle.get(e,"unknown"),state_attr=lambda *_:None), "")
        for mode,plan,total,peak in [("Default","ready",True,True),("Default","infeasible",True,False),
                                     ("Default","unavailable",False,False),("Solar only","ready",False,False)]:
            states = {"input_select.easee_primary_mode":mode,"sensor.easee_primary_status":"charging",
                      "sensor.easee_primary_smart_status":plan,"input_boolean.easee_primary_active":"on"}
            cards = list(visible(card,states))
            names = {r.get("name") for c in cards if c["type"]=="entities"
                     for row in c["entities"] for r in visible(row,states)}
            self.assertEqual("Remaining energy cost total" in names,total)
            self.assertEqual("Estimated peak EV grid power" in names,peak)
            self.assertEqual("Estimated session cost" in names,mode=="Default")
            self.assertTrue(any(c.get("name")=="Stop Smart Session" for c in cards))

    def test_point_visibility_and_proposal_alerts(self):
        for key in ("primary","secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
            stem = f"easee_{key}_"
            for status,mode,vehicle,proposal,color in [
                ("disconnected","Default","EV","ready",None), ("charging","Boost","EV","ready",None),
                ("charging","Default","Select vehicle","ready",None), ("charging","Default","unavailable","ready",None),
                ("charging","Default","EV","ready","success"), ("charging","Default","EV","target_met","success"),
                ("charging","Default","EV","departure_passed","error"), ("charging","Default","EV","infeasible","error"),
                ("charging","Default","EV","unavailable","warning")]:
                states = {f"sensor.{stem}status":status, f"input_select.{stem}mode":mode,
                          f"select.{stem}vehicle":vehicle, f"sensor.{stem}proposal":proposal,
                          f"input_boolean.{stem}active":"off"}
                cards = list(visible(card,states))
                rows = [r for c in cards if c["type"]=="entities" for row in c["entities"]
                        for r in visible(row,states)]
                names = {r.get("name") for r in rows}
                self.assertEqual("Power" in names,status=="charging")
                self.assertEqual("Vehicle" in names,status=="charging" and mode=="Default")
                self.assertEqual("Starting SoC" in names,color is not None)
                self.assertEqual("Forecast energy cost total" in names,color=="success")
                self.assertNotIn("Estimated session cost",names)
                alerts = [c for c in cards if c["type"]=="markdown"]
                for c in alerts:
                    self.assertTrue(c["text_only"])
                    self.assertIn("<ha-alert",c["content"])
                if color:
                    c = next(c for c in alerts if f"sensor.{stem}proposal" in c["content"])
                    text = Environment().from_string(c["content"]).render(
                        states=lambda e: states.get(e,"unknown"),state_attr=lambda *_:None)
                    self.assertIn(f'alert-type="{color}"', text)

    def test_armed_ready_alert_explains_each_points_grid_allocation(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
            stem = f"easee_{key}_"
            states = {f"input_select.{stem}mode":"Default", f"input_boolean.{stem}active":"on",
                      f"sensor.{stem}status":"charging", f"sensor.{stem}smart_status":"ready"}
            alert = next(c["content"] for c in visible(card, states) if c["type"]=="markdown"
                         and "Best effort:" in c["content"])
            states["input_select.easee_circuit_reconciliation"] = "running"
            top = next(c["content"] for c in card["cards"] if c["type"]=="markdown")
            env = Environment()
            env.filters["timestamp_custom"] = lambda *_: "02:15"
            for grid, cap, demand, next_ts, decision_ts, color, text in [
                (8, 8, 8, None, 100, "success", "Allocating a minimum of 8 A"),
                (0, 6, 0, None, 100, "success", "Following plan."),
                (0, 0, 8, None, 100, "info", "Waiting for available charging capacity"),
                (0, 0, 0, 200, 100, "info", "Next planned start: 02:15"),
                (0, 0, 0, 100, 100, "info", "Smart session armed."),
                (8, 8, 8, None, 60, "info", "current allocation unavailable"),
            ]:
                distribution = {"requested_caps": {key: cap}, "grid_allocations": {key: grid},
                                "smart_demands": {key: demand}, "evaluated_ts": decision_ts,
                                "plan_ts": 90, "reasons": {key: "Permitted"}}
                plan = dict(evaluated_ts=90, next_slot_start_ts=next_ts)
                attrs = {"sensor.easee_shared_distribution": distribution,
                         "sensor.easee_shared_plan": {"points": {key: plan}}}
                ctx = dict(states=lambda e: states.get(e,"unknown"), is_state=lambda e,s: states.get(e)==s,
                           state_attr=lambda e,a: attrs.get(e, {}).get(a), now=lambda: 100,
                           as_timestamp=lambda value: value)
                rendered = env.from_string(alert).render(**ctx)
                self.assertIn(text, rendered)
                self.assertIn(f'alert-type="{color}"', rendered)
                self.assertEqual(env.from_string(top).render(**ctx), "")
            states["input_select.easee_circuit_reconciliation"] = "blocked"
            self.assertIn("Waiting for the charging controller", env.from_string(top).render(**ctx))

    def test_smart_ready_banner_uses_concise_text_in_both_languages(self):
        examples = {
            "en": [
                (6, None, "success", "Following plan."),
                (0, 200, "info", "Smart session armed. Next planned start: 02:15."),
                (0, None, "info", "Smart session armed."),
            ],
            "nl": [
                (6, None, "success", "Het laadplan wordt gevolgd."),
                (0, 200, "info", "Slimme laadsessie actief. Volgende geplande start: 02:15."),
                (0, None, "info", "Slimme laadsessie actief."),
            ],
        }
        env = Environment()
        env.filters["timestamp_custom"] = lambda *_: "02:15"
        for language, cases in examples.items():
            for key in ("primary", "secondary"):
                card = yaml.safe_load((UI.parents[1] / language.upper() / "UI" /
                                       f"ui_{language}_{key}.yaml").read_text(encoding="utf-8"))
                stem = f"easee_{key}_"
                states = {f"input_select.{stem}mode": "Default", f"input_boolean.{stem}active": "on",
                          f"sensor.{stem}status": "charging", f"sensor.{stem}smart_status": "ready",
                          "input_select.easee_circuit_reconciliation": "running"}
                alert = next(c["content"] for c in visible(card, states) if c["type"] == "markdown"
                             and f"sensor.{stem}smart_status" in c["content"])
                for cap, next_ts, color, expected in cases:
                    distribution = {"requested_caps": {key: cap}, "grid_allocations": {key: 0},
                                    "smart_demands": {key: 0}, "evaluated_ts": 100, "plan_ts": 90}
                    plan = {"evaluated_ts": 90, "next_slot_start_ts": next_ts}
                    attrs = {"sensor.easee_shared_distribution": distribution,
                             "sensor.easee_shared_plan": {"points": {key: plan}}}
                    rendered = env.from_string(alert).render(
                        states=lambda e: states.get(e, "unknown"), is_state=lambda e, s: states.get(e) == s,
                        state_attr=lambda e, a: attrs.get(e, {}).get(a), now=lambda: 100,
                        as_timestamp=lambda value: value)
                    with self.subTest(language=language, key=key, cap=cap, next_ts=next_ts):
                        self.assertEqual(rendered.strip(), f'<ha-alert alert-type="{color}">{expected}</ha-alert>')

    def test_corrected_ready_proposal_keeps_an_explanation_and_arm_button(self):
        for key in ("primary","secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
            stem = f"easee_{key}_"
            note = "90% is not reachable by 07:00. Target lowered to 82%. Arm to accept."
            states = {f"input_select.{stem}mode":"Default", f"input_boolean.{stem}active":"off",
                      f"sensor.{stem}status":"charging", f"select.{stem}vehicle":"Car",
                      f"sensor.{stem}proposal":"ready", f"sensor.{stem}target_adjustment":note}
            cards = list(visible(card,states))
            self.assertTrue(any(c.get("tap_action",{}).get("data",{}).get("operation")=="arm" for c in cards))
            template = next(c["content"] for c in cards if c["type"]=="markdown"
                            and f"sensor.{stem}proposal" in c["content"])
            render = Environment().from_string(template).render
            self.assertIn(f'<ha-alert alert-type="error">{note}</ha-alert>',render(states=states.get,state_attr=lambda *_:None))
            states[f"sensor.{stem}target_adjustment"] = ""
            self.assertIn('alert-type="success">Plan ready',render(states=states.get,state_attr=lambda *_:None))

    def test_only_selected_mode_has_checkmark_and_each_button_targets_its_point(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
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
        overview = yaml.safe_load((UI / "ui_en_overview.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("script.easee_test_mode_notification", str(overview))
        for key in ("primary", "secondary"):
            point = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
            station = point["cards"][0]
            self.assertEqual(station["type"], overview["type"])
            self.assertIn(key.title(), station["title"])
            self.assertIn(f"sensor.easee_{key}_status_display", [r.get("entity") for r in station["entities"]])
            graph, settings = point["cards"][-2:]
            self.assertEqual(graph["type"], "history-graph")
            self.assertEqual([row["entity"] for row in graph["entities"]],
                             [f"sensor.easee_{key}_power", f"sensor.easee_{key}_mode_display"])
            self.assertEqual((settings["type"], settings["title"]), ("entities", "Settings"))
            self.assertIn(f"select.easee_{key}_phase_mode_display", [r.get("entity") for r in settings["entities"]])

    def test_mode_arm_stop_and_edit_controls_follow_point_state(self):
        for key in ("primary", "secondary"):
            card = yaml.safe_load((UI / f"ui_en_{key}.yaml").read_text(encoding="utf-8"))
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
                    self.assertNotIn("preview", ops)
                    self.assertEqual("arm" in ops, arm)
                    self.assertEqual("stop" in ops, stop)
                    inputs = [e if isinstance(e, str) else e.get("entity")
                              for c in cards if c["type"] == "entities" for e in c["entities"]]
                    self.assertEqual(f"input_number.{stem}target_soc" in inputs, editable)
                    self.assertEqual(f"input_datetime.{stem}departure" in inputs, editable)
                    if active:
                        self.assertNotIn(f"input_number.{stem}start_soc", inputs)
                        self.assertNotIn(f"select.{stem}vehicle", inputs)
