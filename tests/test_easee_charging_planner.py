from __future__ import annotations

import ast
import math
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined


ROOT = Path(__file__).resolve().parents[1]
PLANNER_PATH = ROOT / "packages" / "easee_charging_planner.yaml"


def _as_timestamp(value: Any, default: float = 0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return default
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return default
    if parsed.tzinfo is None:
        return default
    return parsed.timestamp()


def _is_number(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _timestamp_custom(value: float, date_format: str, local: bool = True) -> str:
    target_zone = ZoneInfo("Europe/Brussels") if local else timezone.utc
    return datetime.fromtimestamp(float(value), target_zone).strftime(date_format)


def _combine(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    return {**first, **second}


def _iso_utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_request(
    *,
    now_utc: str = "2026-11-16T12:00:00Z",
    duration_slots: int = 4,
    usable_capacity_kwh: float = 10,
    start_soc_percent: float = 0,
    target_soc_percent: float = 10,
    measured_ac_energy_delivered_kwh: float = 0,
    maximum_ac_power_kw: float = 4,
    charging_efficiency_percent: float = 90,
    energy_reserve_kwh: float = 0,
    pv_capacity_kwp: float = 9,
    pv_inverter_limit_kw: float = 8,
    import_prices: list[float] | None = None,
    export_prices: list[float] | None = None,
    irradiance_values: list[float] | None = None,
) -> dict[str, Any]:
    now_ts = _as_timestamp(now_utc)
    departure_ts = now_ts + duration_slots * 900
    first_solar_ts = math.floor(now_ts / 900) * 900
    slot_count = math.ceil((departure_ts - first_solar_ts) / 900)
    import_prices = import_prices or [0.2] * duration_slots
    export_prices = export_prices or [0.05] * duration_slots
    irradiance_values = irradiance_values or [0] * slot_count

    tariff_intervals = []
    solar_intervals = []
    for index in range(slot_count):
        slot_start = first_solar_ts + index * 900
        slot_end = slot_start + 900
        solar_intervals.append(
            {
                "start_utc": _iso_utc(slot_start),
                "end_utc": _iso_utc(slot_end),
                "global_tilted_irradiance_instant_w_m2": irradiance_values[index],
            }
        )
        interval_start = max(now_ts, slot_start)
        interval_end = min(departure_ts, slot_end)
        if interval_end <= interval_start:
            continue
        tariff_index = len(tariff_intervals)
        tariff_intervals.append(
            {
                "start_utc": _iso_utc(interval_start),
                "end_utc": _iso_utc(interval_end),
                "rate_band": "peak",
                "import_price_eur_per_kwh": import_prices[tariff_index],
                "export_price_eur_per_kwh": export_prices[tariff_index],
            }
        )

    source_metadata = {
        band: {
            side: {
                "source_updated_at_utc": now_utc,
                "source_age_seconds": 0,
            }
            for side in ("import", "export")
        }
        for band in ("peak", "off_peak", "super_off_peak")
    }

    return {
        "now_utc": now_utc,
        "departure_utc": _iso_utc(departure_ts),
        "usable_capacity_kwh": usable_capacity_kwh,
        "start_soc_percent": start_soc_percent,
        "target_soc_percent": target_soc_percent,
        "measured_ac_energy_delivered_kwh": measured_ac_energy_delivered_kwh,
        "maximum_ac_power_kw": maximum_ac_power_kw,
        "charging_efficiency_percent": charging_efficiency_percent,
        "energy_reserve_kwh": energy_reserve_kwh,
        "pv_capacity_kwp": pv_capacity_kwp,
        "pv_inverter_limit_kw": pv_inverter_limit_kw,
        "tariff": {
            "status": "ready",
            "available": True,
            "unit": "EUR/kWh",
            "interval_minutes": 15,
            "generated_at_utc": now_utc,
            "source_max_age_seconds": 172800,
            "source_metadata": source_metadata,
            "intervals": tariff_intervals,
            "errors": [],
        },
        "solar": {
            "available": True,
            "interval_minutes": 15,
            "irradiance_unit": "W/m²",
            "source_max_age_seconds": 1800,
            "source_updated_at_utc": now_utc,
            "intervals": solar_intervals,
        },
    }


class EaseeChargingPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        package = yaml.safe_load(PLANNER_PATH.read_text(encoding="utf-8"))
        cls.package = package
        template_source = package["script"]["easee_plan_charging_energy"]["sequence"][0][
            "variables"
        ]["planner_result"]
        environment = Environment(undefined=StrictUndefined)
        environment.globals.update(as_timestamp=_as_timestamp, is_number=_is_number)
        environment.filters.update(
            combine=_combine,
            timestamp_custom=_timestamp_custom,
        )
        cls.template = environment.from_string(template_source)
        observation_sequence = package["script"]["easee_evaluate_smart_session_plan"][
            "sequence"
        ][1]["choose"][0]["sequence"]
        cls.observation_sequence = observation_sequence
        observation_variables = observation_sequence[2]["variables"]
        cls.measured_energy_template = environment.from_string(
            observation_variables["measured_ac_energy_delivered_kwh"]
        )
        cls.solar_template = environment.from_string(observation_variables["solar_forecast"])
        planner_action = next(
            step
            for step in observation_sequence
            if step.get("action") == "script.easee_plan_charging_energy"
        )
        cls.input_template = environment.from_string(
            planner_action["data"]["planner_input"]
        )
        cls.result_template = environment.from_string(
            observation_sequence[4]["variables"]["session_plan_result"]
        )
        cls.sensor_state_template = environment.from_string(
            package["template"][0]["sensor"][0]["state"]
        )

    def _plan(self, request: dict[str, Any]) -> dict[str, Any]:
        rendered = self.template.render(planner_input=request)
        result = ast.literal_eval(rendered.strip())
        self.assertIsInstance(result, dict)
        return result

    def test_target_already_met_returns_no_energy_envelope(self) -> None:
        request = _make_request(start_soc_percent=80, target_soc_percent=70)

        result = self._plan(request)

        self.assertEqual(result["status"], "target_met")
        self.assertTrue(result["available"])
        self.assertEqual(result["energy_envelope"], [])
        self.assertEqual(result["required_ac_energy_kwh"], 0)

    def test_replan_uses_measured_delivered_energy(self) -> None:
        request = _make_request(
            duration_slots=8,
            target_soc_percent=50,
            energy_reserve_kwh=1,
        )
        initial = self._plan(request)
        request["measured_ac_energy_delivered_kwh"] = 2
        replanned = self._plan(request)

        self.assertEqual(initial["status"], "ready")
        self.assertEqual(replanned["status"], "ready")
        self.assertAlmostEqual(
            initial["required_ac_energy_kwh"] - replanned["required_ac_energy_kwh"],
            2,
            places=5,
        )
        self.assertAlmostEqual(
            sum(slot["allowed_energy_kwh"] for slot in replanned["energy_envelope"]),
            replanned["required_ac_energy_kwh"],
            places=5,
        )

    def test_infeasible_target_returns_no_partial_envelope(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=58,
            target_soc_percent=100,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=90,
            energy_reserve_kwh=1,
        )

        result = self._plan(request)

        self.assertEqual(result["status"], "infeasible")
        self.assertFalse(result["available"])
        self.assertEqual(result["energy_envelope"], [])
        self.assertAlmostEqual(result["max_plannable_ac_energy_kwh"], 7)
        self.assertGreater(result["unmet_battery_energy_kwh"], 0)

    def test_energy_reserve_must_fit_before_departure(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=10,
            target_soc_percent=50,
            maximum_ac_power_kw=5.8,
            charging_efficiency_percent=90,
            energy_reserve_kwh=1,
        )
        without_reserve = dict(request)
        without_reserve["energy_reserve_kwh"] = 0

        result_with_reserve = self._plan(request)
        result_without_reserve = self._plan(without_reserve)

        self.assertEqual(result_with_reserve["status"], "infeasible")
        self.assertEqual(result_without_reserve["status"], "ready")
        self.assertGreater(
            result_with_reserve["required_ac_energy_kwh"],
            result_with_reserve["max_plannable_ac_energy_kwh"],
        )

    def test_dst_fallback_hour_remains_contiguous_in_utc(self) -> None:
        request = _make_request(
            now_utc="2026-10-25T00:45:00Z",
            duration_slots=2,
            usable_capacity_kwh=10,
            target_soc_percent=10,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=100,
        )

        result = self._plan(request)
        intervals = result["energy_envelope"]

        self.assertEqual(result["status"], "ready")
        self.assertEqual(
            [slot["start_utc"] for slot in intervals],
            ["2026-10-25T00:45:00Z", "2026-10-25T01:00:00Z"],
        )
        local_before_fallback = datetime.fromisoformat("2026-10-25T02:45:00+02:00")
        local_after_fallback = datetime.fromisoformat("2026-10-25T02:00:00+01:00")
        self.assertEqual(local_before_fallback.timestamp(), _as_timestamp(intervals[0]["start_utc"]))
        self.assertEqual(local_after_fallback.timestamp(), _as_timestamp(intervals[1]["start_utc"]))

    def test_import_prices_rank_intervals(self) -> None:
        request = _make_request(
            duration_slots=3,
            usable_capacity_kwh=10,
            target_soc_percent=20,
            maximum_ac_power_kw=4,
            charging_efficiency_percent=100,
            import_prices=[0.4, 0.1, 0.2],
            export_prices=[0.05, 0.05, 0.05],
        )

        result = self._plan(request)
        intervals = result["energy_envelope"]

        self.assertEqual(result["status"], "ready")
        self.assertEqual([slot["priority_rank"] for slot in intervals], [3, 1, 2])
        self.assertEqual(
            [index for index, slot in enumerate(intervals) if slot["allowed_energy_kwh"] > 0],
            [1, 2],
        )

    def test_injection_price_sets_solar_opportunity_cost(self) -> None:
        common = {
            "duration_slots": 2,
            "usable_capacity_kwh": 10,
            "target_soc_percent": 10,
            "maximum_ac_power_kw": 4,
            "charging_efficiency_percent": 100,
            "import_prices": [0.25, 0.4],
            "irradiance_values": [0, 500],
        }
        low_injection_value = _make_request(
            **common,
            export_prices=[0.05, 0.05],
        )
        high_injection_value = _make_request(
            **common,
            export_prices=[0.05, 0.35],
        )

        solar_preferred = self._plan(low_injection_value)["energy_envelope"]
        export_preferred = self._plan(high_injection_value)["energy_envelope"]

        self.assertEqual(
            [index for index, slot in enumerate(solar_preferred) if slot["allowed_energy_kwh"] > 0],
            [1],
        )
        self.assertEqual(solar_preferred[1]["estimated_solar_fraction"], 1)
        self.assertEqual(solar_preferred[1]["effective_price_eur_per_kwh"], 0.05)
        self.assertEqual(
            [index for index, slot in enumerate(export_preferred) if slot["allowed_energy_kwh"] > 0],
            [0],
        )

    def test_stale_tariff_and_solar_inputs_fail_closed(self) -> None:
        stale_tariff = _make_request()
        stale_tariff["tariff"]["source_metadata"]["peak"]["import"].update(
            source_updated_at_utc="2026-11-14T11:59:59Z",
            source_age_seconds=172801,
        )
        stale_solar = _make_request()
        stale_solar["solar"]["source_updated_at_utc"] = "2026-11-16T11:29:59Z"

        tariff_result = self._plan(stale_tariff)
        solar_result = self._plan(stale_solar)

        self.assertEqual(tariff_result["status"], "unavailable")
        self.assertTrue(any("tariff peak import source is stale" in error for error in tariff_result["errors"]))
        self.assertEqual(solar_result["status"], "unavailable")
        self.assertTrue(any("solar forecast is stale" in error for error in solar_result["errors"]))

    def test_invalid_interval_values_fail_closed(self) -> None:
        request = _make_request()
        request["solar"]["intervals"][0]["global_tilted_irradiance_instant_w_m2"] = -1
        missing_tariff_errors = _make_request()
        missing_tariff_errors["tariff"]["errors"] = None

        result = self._plan(request)
        tariff_result = self._plan(missing_tariff_errors)

        self.assertEqual(result["status"], "unavailable")
        self.assertFalse(result["available"])
        self.assertTrue(any("non-negative" in error for error in result["errors"]))
        self.assertEqual(result["energy_envelope"], [])
        self.assertEqual(tariff_result["status"], "unavailable")
        self.assertTrue(any("tariff errors must be a list" in error for error in tariff_result["errors"]))

    def test_observer_assembles_normalized_inputs_and_session_energy_delta(self) -> None:
        request = _make_request()
        solar_attributes = {
            "interval_minutes": str(request["solar"]["interval_minutes"]),
            "irradiance_unit": request["solar"]["irradiance_unit"],
            "source_max_age_seconds": str(request["solar"]["source_max_age_seconds"]),
            "source_updated_at_utc": request["solar"]["source_updated_at_utc"],
            "forecast_start_utc": request["solar"]["intervals"][0]["start_utc"],
            "forecast_end_utc": request["solar"]["intervals"][-1]["end_utc"],
            "intervals": request["solar"]["intervals"],
        }
        state_values = {
            "sensor.easee_control_charger_session_energy": "2.7",
            "input_text.easee_session_energy_baseline_kwh": "2.0",
            "input_select.easee_session_vehicle": "VW ID.3",
            "sensor.easee_site_electrical_system": "3x220 V",
            "input_select.easee_site_charger_mode": "1-phase",
            "input_number.easee_session_start_soc_percent": "0",
            "input_number.easee_session_target_soc_percent": "10",
            "sensor.easee_selected_vehicle_maximum_ac_power": "4",
            "sensor.easee_planner_charging_efficiency": "90",
            "sensor.easee_planner_energy_reserve": "0",
            "sensor.easee_site_pv_capacity": "9",
            "sensor.easee_site_pv_inverter_limit": "8",
        }

        def states(entity: str) -> str:
            return state_values.get(entity, "unknown")

        solar = ast.literal_eval(
            self.solar_template.render(
                has_value=lambda entity: entity == "sensor.easee_normalized_solar_forecast",
                state_attr=lambda entity, attribute: solar_attributes.get(attribute),
            ).strip()
        )
        measured_energy = float(
            self.measured_energy_template.render(states=states).strip()
        )

        def assemble_input(measured_ac_energy_kwh: float) -> dict[str, Any]:
            return ast.literal_eval(
                self.input_template.render(
                    planner_now_utc=request["now_utc"],
                    session_departure=request["departure_utc"],
                    selected_vehicle_profile={"usable_capacity_kwh": 10},
                    measured_ac_energy_delivered_kwh=measured_ac_energy_kwh,
                    tariff_response=request["tariff"],
                    solar_forecast=solar,
                    states=states,
                ).strip()
            )

        assembled = assemble_input(measured_energy)
        planner_result = self._plan(assembled)

        def state_attr(entity: str, attribute: str) -> Any:
            return solar_attributes.get(attribute) if entity == "sensor.easee_normalized_solar_forecast" else None

        observation = ast.literal_eval(
            self.result_template.render(
                planner_response=planner_result,
                planner_now_utc=request["now_utc"],
                selected_vehicle_profile={"usable_capacity_kwh": 10},
                measured_ac_energy_delivered_kwh=measured_energy,
                session_departure=request["departure_utc"],
                tariff_response=request["tariff"],
                solar_forecast=solar,
                states=states,
                state_attr=state_attr,
            ).strip()
        )

        self.assertEqual(assembled["tariff"], request["tariff"])
        self.assertEqual(assembled["solar"]["intervals"], request["solar"]["intervals"])
        self.assertEqual(assembled["solar"]["interval_minutes"], 15)
        self.assertEqual(assembled["solar"]["source_max_age_seconds"], 1800)
        self.assertAlmostEqual(assembled["measured_ac_energy_delivered_kwh"], 0.7)
        self.assertEqual(planner_result["status"], "ready")
        self.assertEqual(observation["status"], "ready")
        self.assertEqual(observation["tariff"]["interval_count"], 4)
        self.assertEqual(observation["solar"]["interval_count"], 4)
        self.assertEqual(
            observation["solar"]["source_updated_at_utc"],
            request["now_utc"],
        )
        history_value = float(
            self.sensor_state_template.render(planner_observation=observation).strip()
        )
        self.assertEqual(
            history_value,
            planner_result["energy_envelope"][0]["allowed_energy_kwh"],
        )

        state_values["sensor.easee_control_charger_session_energy"] = "1.5"
        reset_counter_energy = float(
            self.measured_energy_template.render(states=states).strip()
        )
        self.assertEqual(reset_counter_energy, -1)
        reset_result = self._plan(assemble_input(reset_counter_energy))
        self.assertEqual(reset_result["status"], "unavailable")

    def test_session_start_captures_energy_before_arming_and_stop_clears_baseline(self) -> None:
        logic_package_path = ROOT / "packages" / "easee_smart_charging_logic.yaml"
        logic_package = yaml.safe_load(logic_package_path.read_text(encoding="utf-8"))
        start_sequence = logic_package["script"]["easee_start_smart_session"][
            "sequence"
        ][1]["choose"][0]["sequence"]
        stop_sequence = logic_package["script"]["easee_stop_smart_session"]["sequence"]

        baseline_capture_index = next(
            index
            for index, step in enumerate(start_sequence)
            if step.get("action") == "input_text.set_value"
            and step.get("target", {}).get("entity_id")
            == "input_text.easee_session_energy_baseline_kwh"
        )
        session_arm_index = next(
            index
            for index, step in enumerate(start_sequence)
            if step.get("action") == "input_boolean.turn_on"
            and step.get("target", {}).get("entity_id")
            == "input_boolean.easee_smart_session_active"
        )
        baseline_reset = next(
            step
            for step in stop_sequence
            if step.get("action") == "input_text.set_value"
            and step.get("target", {}).get("entity_id")
            == "input_text.easee_session_energy_baseline_kwh"
        )
        baseline_capture_template = Environment(undefined=StrictUndefined).from_string(
            start_sequence[baseline_capture_index]["data"]["value"]
        )
        numeric_baseline = baseline_capture_template.render(
            states=lambda entity: "2.7",
            is_number=_is_number,
        )
        missing_baseline = baseline_capture_template.render(
            states=lambda entity: "unavailable",
            is_number=_is_number,
        )

        self.assertLess(baseline_capture_index, session_arm_index)
        self.assertEqual(numeric_baseline.strip(), "2.7")
        self.assertEqual(missing_baseline.strip(), "not captured")
        self.assertEqual(baseline_reset["data"]["value"], "not captured")

    def test_observation_sensor_updates_periodically_without_a_controller_write(self) -> None:
        template_config = self.package["template"][0]
        sensor = template_config["sensor"][0]
        triggers = template_config["triggers"]

        self.assertIn(
            {"trigger": "time_pattern", "minutes": "/15", "id": "quarter_hour"},
            triggers,
        )
        self.assertEqual(
            sensor["default_entity_id"],
            "sensor.easee_smart_charging_plan",
        )
        self.assertIn("energy_envelope", sensor["attributes"])
        observer_actions = [
            step.get("action") for step in self.observation_sequence if "action" in step
        ]
        self.assertIn("script.easee_get_normalized_tariff_intervals", observer_actions)
        self.assertIn(
            "script.easee_plan_charging_energy",
            observer_actions,
        )
        self.assertNotIn(
            "easee.set_circuit_dynamic_limit",
            PLANNER_PATH.read_text(encoding="utf-8"),
        )
        for package_path in (ROOT / "packages").glob("*.yaml"):
            if package_path != PLANNER_PATH:
                self.assertNotIn(
                    "script.easee_evaluate_smart_session_plan",
                    package_path.read_text(encoding="utf-8"),
                )

    def test_planner_package_has_no_easee_write_or_call_path(self) -> None:
        planner_package = yaml.safe_load(PLANNER_PATH.read_text(encoding="utf-8"))
        script = planner_package["script"]["easee_plan_charging_energy"]
        self.assertTrue(all("action" not in step and "service" not in step for step in script["sequence"]))
        self.assertNotIn("easee.set_circuit_dynamic_limit", PLANNER_PATH.read_text(encoding="utf-8"))

        for package_path in (ROOT / "packages").glob("*.yaml"):
            if package_path != PLANNER_PATH:
                self.assertNotIn(
                    "script.easee_plan_charging_energy",
                    package_path.read_text(encoding="utf-8"),
                )


if __name__ == "__main__":
    unittest.main()
