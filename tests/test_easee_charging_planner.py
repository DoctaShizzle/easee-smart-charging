from __future__ import annotations

import ast
import json
import math
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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
    charging_phase_count: int = 1,
    phase_voltage_v: float = 230,
    minimum_charging_current_a: float = 6,
    maximum_charging_current_a: float = 32,
    charging_efficiency_percent: float = 90,
    energy_reserve_kwh: float = 0,
    pv_capacity_kwp: float = 9,
    pv_inverter_limit_kw: float = 8,
    household_base_load_kw: float = 0,
    import_prices: list[float] | None = None,
    export_prices: list[float] | None = None,
    irradiance_values: list[float] | None = None,
) -> dict[str, Any]:
    now_ts = _as_timestamp(now_utc)
    departure_ts = now_ts + duration_slots * 900
    first_solar_ts = math.floor(now_ts / 900) * 900
    slot_count = math.ceil((departure_ts - first_solar_ts) / 900)
    import_prices = import_prices or [0.2] * slot_count
    export_prices = export_prices or [0.05] * slot_count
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
        "charging_phase_count": charging_phase_count,
        "phase_voltage_v": phase_voltage_v,
        "minimum_charging_current_a": minimum_charging_current_a,
        "maximum_charging_current_a": maximum_charging_current_a,
        "charging_efficiency_percent": charging_efficiency_percent,
        "energy_reserve_kwh": energy_reserve_kwh,
        "pv_capacity_kwp": pv_capacity_kwp,
        "pv_inverter_limit_kw": pv_inverter_limit_kw,
        "household_base_load_kw": household_base_load_kw,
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
            to_json=json.dumps,
            from_json=json.loads,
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
        cls.selected_vehicle_profile_template = environment.from_string(
            observation_sequence[0]["variables"]["selected_vehicle_profile"]
        )
        cls.session_departure_template = environment.from_string(
            observation_sequence[0]["variables"]["session_departure"]
        )
        cls.phase_count_template = environment.from_string(
            observation_variables["selected_charging_phase_count"]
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
        sensor_attributes = package["template"][0]["sensor"][0]["attributes"]
        cls.sensor_target_current_attribute_template = environment.from_string(
            sensor_attributes["target_current_a"]
        )
        cls.sensor_active_duration_attribute_template = environment.from_string(
            sensor_attributes["planned_active_duration_seconds"]
        )
        cls.sensor_charge_start_attribute_template = environment.from_string(
            sensor_attributes["planned_charge_start_utc"]
        )
        cls.sensor_charge_end_attribute_template = environment.from_string(
            sensor_attributes["planned_charge_end_utc"]
        )
        cls.sensor_energy_envelope_attribute_template = environment.from_string(
            sensor_attributes["energy_envelope"]
        )
        installation_package = yaml.safe_load(
            (ROOT / "packages" / "easee_installation_inputs.yaml").read_text(
                encoding="utf-8"
            )
        )
        installation_sensor = next(
            sensor
            for sensor in installation_package["template"][0]["sensor"]
            if sensor["name"] == "Easee Installation Defaults"
        )
        cls.vehicle_profiles_template = environment.from_string(
            installation_sensor["attributes"]["vehicle_profiles"]
        )
        logic_package = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(
                encoding="utf-8"
            )
        )
        logic_sensors = logic_package["template"][0]["sensor"]
        selected_profile_sensor = next(
            sensor
            for sensor in logic_sensors
            if sensor["name"] == "Easee Selected Vehicle Profile"
        )
        selected_max_power_sensor = next(
            sensor
            for sensor in logic_sensors
            if sensor["name"] == "Easee Selected Vehicle Maximum AC Power"
        )
        cls.selected_profile_state_template = environment.from_string(
            selected_profile_sensor["state"]
        )
        cls.selected_profile_attribute_template = environment.from_string(
            selected_profile_sensor["attributes"]["profile"]
        )
        cls.selected_profile_availability_template = environment.from_string(
            selected_profile_sensor["availability"]
        )
        cls.selected_max_power_state_template = environment.from_string(
            selected_max_power_sensor["state"]
        )
        cls.selected_max_power_availability_template = environment.from_string(
            selected_max_power_sensor["availability"]
        )
        normalize_departure = next(
            automation
            for automation in logic_package["automation"]
            if automation["id"] == "easee_normalize_session_departure"
        )
        disarm_session = next(
            automation
            for automation in logic_package["automation"]
            if automation["id"] == "easee_disarm_session_on_input_change"
        )
        cls.normalize_departure_condition_template = environment.from_string(
            normalize_departure["conditions"][0]["value_template"]
        )
        cls.normalize_departure_action_template = environment.from_string(
            normalize_departure["actions"][0]["data"]["datetime"]
        )
        cls.normalize_departure_triggers = normalize_departure["triggers"]
        cls.disarm_condition_template = environment.from_string(
            disarm_session["conditions"][1]["value_template"]
        )
        cls.start_departure_template = environment.from_string(
            logic_package["script"]["easee_start_smart_session"]["sequence"][0][
                "variables"
            ]["departure_ts"]
        )
        stop_sequence = logic_package["script"]["easee_stop_smart_session"]["sequence"]
        stop_departure = next(
            step for step in stop_sequence if step.get("action") == "input_datetime.set_datetime"
        )
        cls.stop_departure_template = environment.from_string(
            stop_departure["data"]["datetime"]
        )
        tariff_package = yaml.safe_load(
            (ROOT / "packages" / "easee_tariff_adapter.yaml").read_text(
                encoding="utf-8"
            )
        )
        cls.tariff_package = tariff_package
        cls.tariff_end_template = environment.from_string(
            tariff_package["script"]["easee_get_normalized_tariff_intervals"]["sequence"][0][
                "variables"
            ]["requested_end_ts"]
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
        self.assertEqual(result["current_unit"], "A")
        self.assertEqual(result["energy_envelope"], [])

    def test_vehicle_profiles_define_supported_automatic_phase_counts(self) -> None:
        profiles = json.loads(self.vehicle_profiles_template.render())

        self.assertEqual(
            profiles["VW ID.3"]["phase_count_by_supply_and_charger_mode"]["3x220 V"][
                "Automatic"
            ],
            2,
        )
        self.assertEqual(
            profiles["VW ID.3"]["phase_count_by_supply_and_charger_mode"][
                "3x400 V + N"
            ]["Automatic"],
            3,
        )
        self.assertIsNone(
            profiles["Peugeot e-Expert"]["phase_count_by_supply_and_charger_mode"][
                "3x220 V"
            ]["Automatic"]
        )
        self.assertEqual(
            profiles["Peugeot e-Expert"]["phase_count_by_supply_and_charger_mode"][
                "3x400 V + N"
            ]["Automatic"],
            3,
        )

    def test_session_departure_is_normalized_to_the_selected_minute(self) -> None:
        departure = "2026-11-17 17:00:47"

        def states(entity: str) -> str:
            return departure if entity == "input_datetime.easee_session_departure" else "unknown"

        def local_timestamp(value: Any, default: float = 0) -> float:
            if isinstance(value, str) and value.startswith("2026-11-17 "):
                value += "+01:00"
            return _as_timestamp(value, default)

        self.assertIn(
            {"trigger": "homeassistant", "event": "start"},
            self.normalize_departure_triggers,
        )
        self.assertIn(
            {"trigger": "state", "entity_id": "input_datetime.easee_session_departure"},
            self.normalize_departure_triggers,
        )
        expected_timestamp = _as_timestamp("2026-11-17T16:00:00Z")
        self.assertEqual(
            self.normalize_departure_condition_template.render(
                states=states, as_timestamp=local_timestamp
            ).strip(),
            "True",
        )
        self.assertEqual(
            self.normalize_departure_action_template.render(states=states).strip(),
            "2026-11-17 17:00:00",
        )
        self.assertEqual(
            float(
                self.start_departure_template.render(
                    states=states, as_timestamp=local_timestamp
                ).strip()
            ),
            expected_timestamp,
        )
        self.assertEqual(
            self.session_departure_template.render(
                states=states, as_timestamp=local_timestamp
            ).strip(),
            "2026-11-17T16:00:00Z",
        )
        self.assertEqual(
            float(
                self.tariff_end_template.render(
                    states=states, as_timestamp=local_timestamp
                ).strip()
            ),
            expected_timestamp,
        )
        self.assertEqual(
            float(
                self.tariff_end_template.render(
                    states=states,
                    as_timestamp=local_timestamp,
                    end_at="2026-11-17T16:00:47Z",
                ).strip()
            ),
            expected_timestamp + 47,
        )
        self.assertEqual(
            self.stop_departure_template.render(
                now=lambda: datetime(2026, 11, 17, 17, 0, 47)
            ).strip(),
            "2026-11-17 17:00:00",
        )
        departure = "2026-11-17 17:00:00"
        self.assertEqual(
            self.normalize_departure_condition_template.render(
                states=states, as_timestamp=local_timestamp
            ).strip(),
            "False",
        )
        departure = "unknown"
        self.assertEqual(
            self.normalize_departure_condition_template.render(
                states=states, as_timestamp=local_timestamp
            ).strip(),
            "False",
        )

    def test_departure_seconds_normalization_does_not_disarm_session(self) -> None:
        def disarms(entity: str, previous: str, current: str) -> bool:
            trigger = {
                "entity_id": entity,
                "from_state": {"state": previous},
                "to_state": {"state": current},
            }
            return self.disarm_condition_template.render(trigger=trigger).strip() == "True"

        self.assertFalse(
            disarms(
                "input_datetime.easee_session_departure",
                "2026-11-17 17:00:47",
                "2026-11-17 17:00:00",
            )
        )
        self.assertTrue(
            disarms(
                "input_datetime.easee_session_departure",
                "2026-11-17 17:00:00",
                "2026-11-17 17:01:00",
            )
        )
        self.assertTrue(
            disarms("input_select.easee_session_vehicle", "VW ID.3", "Peugeot e-Expert")
        )

    def test_minute_departure_stops_at_the_correct_tariff_boundary(self) -> None:
        now = datetime.fromisoformat("2026-11-17T15:52:30+00:00")
        now_utc = "2026-11-17T15:52:30Z"
        schedule_data = {
            f"schedule.easee_tariff_{band}": self.tariff_package["schedule"][
                f"easee_tariff_{band}"
            ]
            for band in ("peak", "off_peak", "super_off_peak")
        }
        source_data = {
            "prices": {
                band: {
                    side: {
                        "price_eur_per_kwh": 0.1 if side == "export" else 0.2,
                        "source_updated_at_utc": now_utc,
                        "source_age_seconds": 0,
                    }
                    for side in ("import", "export")
                }
                for band in ("peak", "off_peak", "super_off_peak")
            },
            "errors": [],
        }

        def local_timestamp(value: Any, default: float = 0) -> float:
            if isinstance(value, datetime):
                return value.timestamp()
            if isinstance(value, str) and value.startswith("2026-11-17 "):
                value += "+01:00"
            return _as_timestamp(value, default)

        def timestamp_custom(value: float, date_format: str, local: bool = True) -> str:
            zone = timezone(timedelta(hours=1)) if local else timezone.utc
            return datetime.fromtimestamp(float(value), zone).strftime(date_format)

        environment = Environment(undefined=StrictUndefined)
        environment.globals.update(as_timestamp=local_timestamp, now=lambda: now)
        environment.filters["timestamp_custom"] = timestamp_custom
        tariff_template = environment.from_string(
            self.tariff_package["script"]["easee_get_normalized_tariff_intervals"][
                "sequence"
            ][3]["variables"]["normalized_tariff_result"]
        )

        for departure, expected_end, bands in (
            ("2026-11-17 17:00:47", "2026-11-17T16:00:00Z", ["off_peak"]),
            ("2026-11-17 17:07:47", "2026-11-17T16:07:00Z", ["off_peak", "peak"]),
        ):
            with self.subTest(departure=departure):
                def states(entity: str) -> str:
                    return departure if entity == "input_datetime.easee_session_departure" else "unknown"

                end_ts = int(
                    self.tariff_end_template.render(
                        states=states, as_timestamp=local_timestamp
                    ).strip()
                )
                tariff = ast.literal_eval(
                    tariff_template.render(
                        requested_start_ts=now.timestamp(),
                        requested_end_ts=end_ts,
                        tariff_schedule_data=schedule_data,
                        tariff_source_data=source_data,
                    ).strip()
                )
                request = _make_request(
                    now_utc=now_utc,
                    duration_slots=1,
                    usable_capacity_kwh=10,
                    target_soc_percent=1,
                    charging_efficiency_percent=100,
                )
                request["departure_utc"] = expected_end
                request["tariff"] = tariff
                result = self._plan(request)

                self.assertEqual(tariff["status"], "ready")
                self.assertEqual(
                    [slot["rate_band"] for slot in tariff["intervals"]], bands
                )
                self.assertEqual(tariff["intervals"][-1]["end_utc"], expected_end)
                self.assertEqual(result["status"], "ready")
                self.assertEqual(result["energy_envelope"][-1]["end_utc"], expected_end)

    def test_selected_vehicle_profile_keeps_state_short_and_ceiling_available(self) -> None:
        profiles_json = self.vehicle_profiles_template.render()

        for vehicle, supply, charger_mode, expected_power, expected_phases in (
            ("VW ID.3", "3x220 V", "Automatic", 7.9, 2),
            ("Peugeot e-Expert", "3x220 V", "Automatic", None, None),
        ):
            with self.subTest(vehicle=vehicle, charger_mode=charger_mode):
                state_values = {
                    "input_select.easee_session_vehicle": vehicle,
                    "sensor.easee_site_electrical_system": supply,
                    "input_select.easee_site_charger_mode": charger_mode,
                }

                def states(entity: str) -> str:
                    return state_values.get(entity, "unknown")

                def state_attr(entity: str, attribute: str) -> Any:
                    if entity == "sensor.easee_installation_defaults" and attribute == "vehicle_profiles":
                        return profiles_json
                    if entity == "sensor.easee_selected_vehicle_profile" and attribute == "profile":
                        profile_json = self.selected_profile_attribute_template.render(
                            states=states,
                            state_attr=lambda source, name: profiles_json
                            if source == "sensor.easee_installation_defaults"
                            and name == "vehicle_profiles"
                            else None,
                        ).strip()
                        return profile_json
                    return None

                profile_state = self.selected_profile_state_template.render(
                    states=states
                ).strip()
                profile_json = state_attr(
                    "sensor.easee_selected_vehicle_profile",
                    "profile",
                )
                profile = json.loads(profile_json)
                profile_available = self.selected_profile_availability_template.render(
                    states=states,
                    state_attr=state_attr,
                ).strip().lower()
                max_power_available = self.selected_max_power_availability_template.render(
                    states=states,
                    state_attr=state_attr,
                ).strip().lower()
                max_power_state = self.selected_max_power_state_template.render(
                    states=states,
                    state_attr=state_attr,
                ).strip()

                self.assertEqual(profile_state, vehicle)
                self.assertLess(len(profile_state), 255)
                self.assertTrue(len(profile_json) > 255)
                self.assertEqual(profile["usable_capacity_kwh"], 58 if vehicle == "VW ID.3" else 68)
                self.assertEqual(
                    profile["max_ac_power_kw_by_supply_and_charger_mode"][supply][
                        charger_mode
                    ],
                    expected_power,
                )
                self.assertEqual(
                    profile["phase_count_by_supply_and_charger_mode"][supply].get(
                        charger_mode
                    ),
                    expected_phases,
                )
                self.assertEqual(profile_available, "true")
                if expected_power is None:
                    self.assertEqual(max_power_available, "false")
                else:
                    self.assertEqual(max_power_available, "true")
                    self.assertAlmostEqual(float(max_power_state), expected_power)
                    self.assertTrue(_is_number(max_power_state))

    def test_target_current_uses_phase_count_and_rounds_up(self) -> None:
        for phase_count, expected_current in ((1, 18), (2, 9), (3, 6)):
            with self.subTest(phase_count=phase_count):
                request = _make_request(
                    duration_slots=1,
                    charging_phase_count=phase_count,
                    usable_capacity_kwh=10,
                    target_soc_percent=10,
                    charging_efficiency_percent=100,
                )

                result = self._plan(request)
                slot = result["energy_envelope"][0]

                self.assertEqual(result["status"], "ready")
                self.assertAlmostEqual(slot["allowed_energy_kwh"], 1)
                self.assertAlmostEqual(
                    slot["required_current_a"],
                    3600000 / (900 * phase_count * 230),
                    places=3,
                )
                self.assertEqual(slot["target_current_a"], expected_current)
                self.assertAlmostEqual(slot["target_power_kw"], 4)
                self.assertAlmostEqual(slot["planned_active_duration_seconds"], 900)

    def test_vehicle_power_ceiling_can_be_reached_below_site_current_limit(self) -> None:
        request = _make_request(
            duration_slots=1,
            usable_capacity_kwh=10,
            target_soc_percent=17.5,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=100,
        )

        slot = self._plan(request)["energy_envelope"][0]

        self.assertAlmostEqual(slot["required_current_a"], 30.435)
        self.assertEqual(slot["target_current_a"], 31)
        self.assertEqual(slot["target_power_kw"], 7)

    def test_minimum_current_uses_shorter_duration_for_partial_allocation(self) -> None:
        request = _make_request(
            duration_slots=2,
            usable_capacity_kwh=10,
            target_soc_percent=1,
            charging_efficiency_percent=100,
            import_prices=[0.1, 0.2],
        )

        result = self._plan(request)
        planned_slot, unallocated_slot = result["energy_envelope"]

        self.assertAlmostEqual(planned_slot["allowed_energy_kwh"], 0.1)
        self.assertAlmostEqual(
            planned_slot["required_current_a"],
            0.1 * 3600000 / (900 * 230),
            places=3,
        )
        self.assertEqual(planned_slot["target_current_a"], 6)
        self.assertAlmostEqual(planned_slot["target_power_kw"], 1.38)
        self.assertAlmostEqual(
            planned_slot["planned_active_duration_seconds"],
            0.1 * 3600 / 1.38,
            places=3,
        )
        self.assertLess(planned_slot["planned_active_duration_seconds"], 900)
        self.assertEqual(planned_slot["planned_charge_start_utc"], "2026-11-16T12:00:00Z")
        self.assertEqual(planned_slot["planned_charge_end_utc"], "2026-11-16T12:04:20Z")
        self.assertEqual(unallocated_slot["allowed_energy_kwh"], 0)
        self.assertEqual(unallocated_slot["required_current_a"], 0)
        self.assertEqual(unallocated_slot["target_current_a"], 0)
        self.assertEqual(unallocated_slot["planned_active_duration_seconds"], 0)
        self.assertIsNone(unallocated_slot["planned_charge_start_utc"])
        self.assertIsNone(unallocated_slot["planned_charge_end_utc"])

    def test_planned_duration_uses_only_remaining_time_in_partial_slot(self) -> None:
        request = _make_request(
            now_utc="2026-11-16T12:07:30Z",
            duration_slots=1,
            usable_capacity_kwh=10,
            target_soc_percent=5,
            charging_efficiency_percent=100,
            import_prices=[0.1, 0.2],
        )

        result = self._plan(request)
        current_slot, later_slot = result["energy_envelope"]

        self.assertEqual(result["status"], "ready")
        self.assertEqual(current_slot["start_utc"], "2026-11-16T12:07:30Z")
        self.assertEqual(current_slot["end_utc"], "2026-11-16T12:15:00Z")
        self.assertEqual(current_slot["slot_duration_seconds"], 450)
        self.assertAlmostEqual(current_slot["allowed_energy_kwh"], 0.5)
        self.assertEqual(current_slot["target_current_a"], 18)
        self.assertAlmostEqual(current_slot["target_power_kw"], 4)
        self.assertAlmostEqual(current_slot["planned_active_duration_seconds"], 450)
        self.assertEqual(current_slot["planned_charge_end_utc"], "2026-11-16T12:15:00Z")
        self.assertEqual(later_slot["allowed_energy_kwh"], 0)
        self.assertEqual(later_slot["target_current_a"], 0)

    def test_full_partial_slot_ends_at_its_boundary_despite_energy_rounding(self) -> None:
        request = _make_request(
            now_utc="2026-11-16T12:55:09Z",
            duration_slots=1,
            usable_capacity_kwh=10,
            target_soc_percent=7,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=100,
            import_prices=[0.1, 0.2],
        )

        slot = self._plan(request)["energy_envelope"][0]

        self.assertEqual(slot["planned_active_duration_seconds"], 291)
        self.assertEqual(slot["planned_charge_end_utc"], "2026-11-16T13:00:00Z")

    def test_site_current_limit_reduces_plannable_energy(self) -> None:
        request = _make_request(
            duration_slots=1,
            usable_capacity_kwh=10,
            target_soc_percent=10,
            charging_efficiency_percent=100,
            maximum_charging_current_a=10,
        )

        result = self._plan(request)

        self.assertEqual(result["status"], "infeasible")
        self.assertAlmostEqual(result["max_plannable_ac_energy_kwh"], 0.575)
        self.assertEqual(result["required_ac_energy_kwh"], 1)

    def test_target_current_and_power_respect_site_limit(self) -> None:
        request = _make_request(
            duration_slots=1,
            usable_capacity_kwh=10,
            target_soc_percent=5.75,
            charging_efficiency_percent=100,
            maximum_charging_current_a=10,
        )

        result = self._plan(request)
        slot = result["energy_envelope"][0]

        self.assertEqual(result["status"], "ready")
        self.assertAlmostEqual(slot["allowed_energy_kwh"], 0.575)
        self.assertEqual(slot["target_current_a"], 10)
        self.assertAlmostEqual(slot["target_power_kw"], 2.3)
        self.assertAlmostEqual(slot["planned_active_duration_seconds"], 900)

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

    def test_equal_price_slots_share_energy_at_a_lower_current(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=10,
            target_soc_percent=20,
            maximum_ac_power_kw=4,
            charging_efficiency_percent=100,
        )

        result = self._plan(request)
        slots = result["energy_envelope"]

        self.assertEqual(result["status"], "ready")
        self.assertAlmostEqual(sum(slot["allowed_energy_kwh"] for slot in slots), 2)
        self.assertTrue(all(8 <= slot["target_current_a"] <= 9 for slot in slots))

    def test_equal_price_partial_slots_use_their_available_duration(self) -> None:
        request = _make_request(
            now_utc="2026-11-16T12:07:30Z",
            duration_slots=2,
            usable_capacity_kwh=10,
            target_soc_percent=13.8,
            charging_efficiency_percent=100,
        )

        slots = self._plan(request)["energy_envelope"]

        self.assertEqual([slot["slot_duration_seconds"] for slot in slots], [450, 900, 450])
        for slot, expected in zip(slots, (0.345, 0.69, 0.345)):
            self.assertAlmostEqual(slot["allowed_energy_kwh"], expected, places=5)
            self.assertEqual(slot["target_current_a"], 12)

    def test_equal_price_small_allocations_keep_the_ev_minimum_current(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=10,
            target_soc_percent=0.04,
            charging_efficiency_percent=100,
        )

        slots = self._plan(request)["energy_envelope"]

        self.assertAlmostEqual(sum(slot["allowed_energy_kwh"] for slot in slots), 0.004)
        for slot in slots:
            self.assertEqual(slot["target_current_a"], 6)
            self.assertGreater(slot["planned_active_duration_seconds"], 0)
            self.assertLess(slot["planned_active_duration_seconds"], 900)

    def test_equal_grid_prices_preserve_cheaper_solar_before_spreading_grid(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=10,
            target_soc_percent=30,
            maximum_ac_power_kw=4,
            charging_efficiency_percent=100,
            irradiance_values=[0, 500, 0, 500],
        )

        slots = self._plan(request)["energy_envelope"]

        self.assertAlmostEqual(slots[1]["allowed_energy_kwh"], 1)
        self.assertAlmostEqual(slots[3]["allowed_energy_kwh"], 1)
        self.assertAlmostEqual(
            slots[0]["allowed_energy_kwh"] + slots[2]["allowed_energy_kwh"], 1
        )
        self.assertEqual([slot["target_current_a"] for slot in slots], [9, 18, 9, 18])

    def test_forecast_solar_with_equal_tariffs_spreads_the_observed_session(self) -> None:
        pv_kw = [2.827, 2.556, 2.235, 1.947, 1.726, 1.594, 1.448,
                 1.211, 0.823, 0.401, 0.124, 0.019, 0, 0]
        request = _make_request(
            now_utc="2026-11-17T12:55:09Z",
            duration_slots=13,
            usable_capacity_kwh=58,
            start_soc_percent=69,
            target_soc_percent=100,
            measured_ac_energy_delivered_kwh=6.5,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=90,
            energy_reserve_kwh=1,
            import_prices=[0.269646] * len(pv_kw),
            export_prices=[0.106617] * len(pv_kw),
            irradiance_values=[power / 9 * 1000 for power in pv_kw],
        )
        request["departure_utc"] = "2026-11-17T16:00:00Z"
        request["tariff"]["intervals"] = request["tariff"]["intervals"][:-1]

        result = self._plan(request)
        slots = result["energy_envelope"]

        self.assertEqual(result["status"], "ready")
        self.assertEqual(slots[-1]["end_utc"], request["departure_utc"])
        self.assertEqual(slots[0]["planned_active_duration_seconds"], 291)
        self.assertEqual(slots[0]["planned_charge_end_utc"], slots[0]["end_utc"])
        self.assertAlmostEqual(
            sum(slot["allowed_energy_kwh"] for slot in slots),
            13.477778,
            places=5,
        )
        self.assertTrue(all(19 <= slot["target_current_a"] <= 20 for slot in slots))
        self.assertIn(19, [slot["target_current_a"] for slot in slots])
        estimated_solar_kwh = sum(
            min(slot["estimated_pv_power_kw"], slot["target_power_kw"])
            * slot["planned_active_duration_seconds"]
            / 3600
            for slot in slots
        )
        self.assertGreater(estimated_solar_kwh, 3.7)

    def test_export_above_import_does_not_make_solar_free_grid_energy(self) -> None:
        request = _make_request(
            duration_slots=2,
            usable_capacity_kwh=10,
            target_soc_percent=5,
            maximum_ac_power_kw=4,
            charging_efficiency_percent=100,
            import_prices=[0.1, 0.15],
            export_prices=[0.3, 0.05],
            irradiance_values=[2 / 9 * 1000, 0],
        )

        slots = self._plan(request)["energy_envelope"]

        self.assertEqual(slots[0]["allowed_energy_kwh"], 0)
        self.assertAlmostEqual(slots[1]["allowed_energy_kwh"], 0.5)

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
            "input_select.easee_site_charger_mode": "Automatic",
            "input_number.easee_session_start_soc_percent": "0",
            "input_number.easee_session_target_soc_percent": "10",
            "sensor.easee_selected_vehicle_maximum_ac_power": "4",
            "sensor.easee_site_minimum_charging_current": "6",
            "sensor.easee_site_maximum_charger_current": "32",
            "sensor.easee_planner_charging_efficiency": "90",
            "sensor.easee_planner_energy_reserve": "0",
            "sensor.easee_site_pv_capacity": "9",
            "sensor.easee_site_pv_inverter_limit": "8",
            "sensor.easee_site_household_base_load": "400",
        }
        selected_vehicle_profile = {
            "usable_capacity_kwh": 10,
            "phase_count_by_supply_and_charger_mode": {
                "3x220 V": {"Automatic": 2},
            },
        }

        def states(entity: str) -> str:
            return state_values.get(entity, "unknown")

        selected_profile_json = json.dumps(selected_vehicle_profile)

        def state_attr(entity: str, attribute: str) -> Any:
            if entity == "sensor.easee_selected_vehicle_profile" and attribute == "profile":
                return selected_profile_json
            if entity == "sensor.easee_normalized_solar_forecast":
                return solar_attributes.get(attribute)
            return None

        selected_vehicle_profile = ast.literal_eval(
            self.selected_vehicle_profile_template.render(
                state_attr=state_attr,
            ).strip()
        )
        solar = ast.literal_eval(
            self.solar_template.render(
                has_value=lambda entity: entity == "sensor.easee_normalized_solar_forecast",
                state_attr=state_attr,
            ).strip()
        )
        measured_energy = float(
            self.measured_energy_template.render(
                states=states,
                is_state=lambda entity, state: states(entity) == state,
                allow_inactive=False,
            ).strip()
        )
        selected_charging_phase_count = self.phase_count_template.render(
            states=states,
            selected_vehicle_profile=selected_vehicle_profile,
        ).strip()
        selected_charging_phase_count_value = int(selected_charging_phase_count)

        def assemble_input(measured_ac_energy_kwh: float) -> dict[str, Any]:
            return ast.literal_eval(
                self.input_template.render(
                    planner_now_utc=request["now_utc"],
                    session_departure=request["departure_utc"],
                    selected_vehicle_profile=selected_vehicle_profile,
                    selected_charging_phase_count=selected_charging_phase_count,
                    measured_ac_energy_delivered_kwh=measured_ac_energy_kwh,
                    tariff_response=request["tariff"],
                    solar_forecast=solar,
                    states=states,
                    state_attr=state_attr,
                ).strip()
            )

        assembled = assemble_input(measured_energy)
        planner_result = self._plan(assembled)

        observation = ast.literal_eval(
            self.result_template.render(
                planner_response=planner_result,
                planner_now_utc=request["now_utc"],
                selected_vehicle_profile=selected_vehicle_profile,
                selected_charging_phase_count=selected_charging_phase_count_value,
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
        self.assertEqual(assembled["charging_phase_count"], 2)
        self.assertEqual(assembled["minimum_charging_current_a"], 6)
        self.assertEqual(assembled["maximum_charging_current_a"], 32)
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
        history_current_attribute = float(
            self.sensor_target_current_attribute_template.render(
                planner_observation=observation
            ).strip()
        )
        history_duration_attribute = float(
            self.sensor_active_duration_attribute_template.render(
                planner_observation=observation
            ).strip()
        )
        history_charge_start_attribute = self.sensor_charge_start_attribute_template.render(
            planner_observation=observation
        ).strip()
        history_charge_end_attribute = self.sensor_charge_end_attribute_template.render(
            planner_observation=observation
        ).strip()
        history_envelope_attribute = ast.literal_eval(
            self.sensor_energy_envelope_attribute_template.render(
                planner_observation=observation
            ).strip()
        )
        self.assertEqual(history_value, planner_result["energy_envelope"][0]["target_current_a"])
        self.assertEqual(history_current_attribute, history_value)
        self.assertEqual(
            history_duration_attribute,
            planner_result["energy_envelope"][0]["planned_active_duration_seconds"],
        )
        self.assertEqual(
            history_charge_start_attribute,
            planner_result["energy_envelope"][0]["planned_charge_start_utc"],
        )
        self.assertEqual(
            history_charge_end_attribute,
            planner_result["energy_envelope"][0]["planned_charge_end_utc"],
        )
        self.assertEqual(
            history_envelope_attribute[0]["allowed_energy_kwh"],
            planner_result["energy_envelope"][0]["allowed_energy_kwh"],
        )
        self.assertEqual(
            history_envelope_attribute[0]["target_current_a"],
            history_value,
        )
        self.assertEqual(observation["inputs"]["charging_phase_count"], 2)
        sensor = self.package["template"][0]["sensor"][0]
        self.assertEqual(sensor["unit_of_measurement"], "A")
        self.assertEqual(sensor["device_class"], "current")
        self.assertEqual(sensor["state_class"], "measurement")
        self.assertEqual(
            sensor["attributes"]["current_role"],
            "planned_slot_setpoint",
        )

        state_values["sensor.easee_control_charger_session_energy"] = "1.5"
        reset_counter_energy = float(
            self.measured_energy_template.render(
                states=states,
                is_state=lambda entity, state: states(entity) == state,
                allow_inactive=False,
            ).strip()
        )
        self.assertEqual(reset_counter_energy, -1)
        reset_result = self._plan(assemble_input(reset_counter_energy))
        self.assertEqual(reset_result["status"], "unavailable")

    def test_session_start_captures_energy_before_arming_and_stop_clears_baseline(self) -> None:
        logic_package_path = ROOT / "packages" / "easee_smart_charging_logic.yaml"
        logic_package = yaml.safe_load(logic_package_path.read_text(encoding="utf-8"))
        start_sequence = logic_package["script"]["easee_start_smart_session"]["sequence"]
        stop_sequence = logic_package["script"]["easee_stop_smart_session"]["sequence"]

        def all_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
            flattened: list[dict[str, Any]] = []
            for step in steps:
                flattened.append(step)
                for branch in step.get("choose", []):
                    flattened.extend(all_steps(branch.get("sequence", [])))
                flattened.extend(all_steps(step.get("default", [])))
            return flattened

        flattened_start = all_steps(start_sequence)
        baseline_capture_index = next(
            index
            for index, step in enumerate(flattened_start)
            if step.get("action") == "input_text.set_value"
            and step.get("target", {}).get("entity_id")
            == "input_text.easee_session_energy_baseline_kwh"
        )
        session_arm_index = next(
            index
            for index, step in enumerate(flattened_start)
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
            flattened_start[baseline_capture_index]["data"]["value"]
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
            if package_path not in {
                PLANNER_PATH,
                ROOT / "packages" / "easee_smart_charging_logic.yaml",
            }:
                self.assertNotIn(
                    "script.easee_evaluate_smart_session_plan",
                    package_path.read_text(encoding="utf-8"),
                )

    def test_household_base_load_is_subtracted_from_forecast_solar(self) -> None:
        # 1 kW gross PV with a 0.4 kW base load leaves 0.6 kW for the EV in each 15-minute slot.
        result = self._plan(
            _make_request(
                duration_slots=2,
                usable_capacity_kwh=20,
                target_soc_percent=10,
                charging_efficiency_percent=100,
                household_base_load_kw=0.4,
                import_prices=[0.3] * 2,
                export_prices=[0.1] * 2,
                irradiance_values=[1000 / 9] * 2,
            )
        )

        self.assertEqual(result["status"], "ready")
        for slot in result["energy_envelope"]:
            self.assertAlmostEqual(slot["estimated_pv_power_kw"], 1, places=3)
            self.assertAlmostEqual(slot["estimated_pv_surplus_kw"], 0.6, places=3)
            self.assertAlmostEqual(slot["estimated_solar_energy_kwh"], 0.15, places=6)

        result = self._plan(_make_request(household_base_load_kw=-0.1))
        self.assertIn("household_base_load_kw cannot be negative", result["errors"])

    def test_planner_exposes_forecast_cost_components_for_each_allocated_slot(self) -> None:
        result = self._plan(
            _make_request(
                duration_slots=4,
                usable_capacity_kwh=20,
                target_soc_percent=10,
                import_prices=[0.3] * 4,
                export_prices=[0.1] * 4,
                irradiance_values=[0, 0, 500, 1000],
            )
        )

        self.assertEqual(result["status"], "ready")
        for slot in result["energy_envelope"]:
            self.assertAlmostEqual(
                slot["estimated_solar_energy_kwh"] + slot["estimated_grid_energy_kwh"],
                slot["allowed_energy_kwh"],
                places=6,
            )
            self.assertAlmostEqual(
                slot["estimated_grid_cost_eur"],
                slot["estimated_grid_energy_kwh"] * slot["import_price_eur_per_kwh"],
                places=6,
            )
            self.assertAlmostEqual(
                slot["estimated_forgone_export_eur"],
                slot["estimated_solar_energy_kwh"] * slot["export_price_eur_per_kwh"],
                places=6,
            )
            self.assertAlmostEqual(
                slot["estimated_net_cost_eur"],
                slot["estimated_grid_cost_eur"] + slot["estimated_forgone_export_eur"],
                places=6,
            )

    def test_proposal_controls_and_meter_estimate_fail_closed_contract_exist(self) -> None:
        entity_package = yaml.safe_load(
            (ROOT / "packages" / "easee_charging_entities.yaml").read_text(
                encoding="utf-8"
            )
        )
        logic_package = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(
                encoding="utf-8"
            )
        )
        proposal = next(
            sensor
            for config in self.package["template"]
            for sensor in config.get("sensor", [])
            if sensor["name"] == "Easee Smart Charging Proposal"
        )
        proposal_fields = entity_package["input_number"]
        self.assertEqual(
            proposal_fields["easee_session_proposed_target_soc_percent"]["mode"],
            "slider",
        )
        self.assertEqual(
            proposal_fields["easee_session_departure_delay_minutes"]["step"],
            15,
        )
        self.assertIn("estimated_grid_cost_eur", proposal["attributes"])
        self.assertIn("estimated_forgone_export_eur", proposal["attributes"])
        self.assertIn("easee_update_session_cost_estimate", logic_package["script"])
        cost_script = logic_package["script"]["easee_update_session_cost_estimate"]
        cost_source = str(cost_script)
        self.assertIn("<= 1800", cost_source)
        self.assertIn("easee_invalidate_session_cost_estimate", cost_source)
        self.assertIn("sensor.p1_meter_power_import_energy_import", cost_source)
        self.assertIn("sensor.p1_meter_power_import_energy_export", cost_source)

        def find_template(value: Any, key: str) -> str | None:
            if isinstance(value, dict):
                if key in value and isinstance(value[key], str):
                    return value[key]
                for child in value.values():
                    found = find_template(child, key)
                    if found is not None:
                        return found
            elif isinstance(value, list):
                for child in value:
                    found = find_template(child, key)
                    if found is not None:
                        return found
            return None

        grid_energy_template = find_template(cost_script, "estimated_grid_delta_kwh")
        self.assertIsNotNone(grid_energy_template)
        grid_energy = Environment().from_string(grid_energy_template)
        self.assertEqual(
            float(
                grid_energy.render(
                    import_delta_kwh=2,
                    export_delta_kwh=0.5,
                    delivered_delta_kwh=1,
                    household_base_load_kwh=0,
                )
            ),
            1,
        )
        self.assertEqual(
            float(
                grid_energy.render(
                    import_delta_kwh=0.2,
                    export_delta_kwh=1,
                    delivered_delta_kwh=1,
                    household_base_load_kwh=0,
                )
            ),
            0,
        )
        self.assertAlmostEqual(
            float(
                grid_energy.render(
                    import_delta_kwh=1,
                    export_delta_kwh=0,
                    delivered_delta_kwh=1,
                    household_base_load_kwh=0.1,
                )
            ),
            0.9,
        )

        start_script = logic_package["script"]["easee_start_smart_session"]
        start_actions = self._flatten_steps(start_script["sequence"])
        evaluate_index = next(
            index
            for index, step in enumerate(start_actions)
            if step.get("action") == "script.easee_evaluate_smart_session_plan"
        )
        arm_index = next(
            index
            for index, step in enumerate(start_actions)
            if step.get("action") == "input_boolean.turn_on"
            and step.get("target", {}).get("entity_id")
            == "input_boolean.easee_smart_session_active"
        )
        self.assertLess(evaluate_index, arm_index)
        self.assertIn("ready", str(start_script))
        self.assertIn("target_met", str(start_script))

        dashboard = yaml.safe_load((ROOT / "ui.yaml").read_text(encoding="utf-8"))
        serialized_dashboard = str(dashboard)
        self.assertIn("binary_sensor.easee_charger_connected", serialized_dashboard)
        self.assertIn("sensor.easee_smart_charging_proposal", serialized_dashboard)
        self.assertIn("sensor.easee_session_estimated_cost", serialized_dashboard)

        def find_conditional_cards(value: Any) -> list[dict[str, Any]]:
            found: list[dict[str, Any]] = []
            if isinstance(value, dict):
                if value.get("type") == "conditional":
                    found.append(value)
                for child in value.values():
                    found.extend(find_conditional_cards(child))
            elif isinstance(value, list):
                for child in value:
                    found.extend(find_conditional_cards(child))
            return found

        conditional_cards = find_conditional_cards(dashboard)
        arm_card = next(
            card
            for card in conditional_cards
            if card.get("card", {}).get("name") == "Arm Proposed Smart Session"
        )
        stop_card = next(
            card
            for card in conditional_cards
            if card.get("card", {}).get("name") == "Stop Smart Session"
        )
        self.assertIn(
            {
                "condition": "state",
                "entity": "binary_sensor.easee_charger_connected",
                "state": "on",
            },
            arm_card["conditions"],
        )
        self.assertIn(
            {
                "condition": "state",
                "entity": "input_boolean.easee_smart_session_active",
                "state": "on",
            },
            stop_card["conditions"],
        )
        self.assertIn(
            {
                "condition": "state",
                "entity": "sensor.easee_control_charger_status",
                "state_not": "disconnected",
            },
            stop_card["conditions"],
        )

    @staticmethod
    def _flatten_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        flattened: list[dict[str, Any]] = []
        for step in steps:
            flattened.append(step)
            for branch in step.get("choose", []):
                flattened.extend(
                    EaseeChargingPlannerTests._flatten_steps(
                        branch.get("sequence", [])
                    )
                )
            flattened.extend(
                EaseeChargingPlannerTests._flatten_steps(step.get("default", []))
            )
        return flattened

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
