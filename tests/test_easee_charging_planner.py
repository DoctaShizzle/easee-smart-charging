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
from jinja2.nativetypes import NativeEnvironment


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

    def test_multi_day_plans_fit_home_assistant_template_output_limit(self) -> None:
        # Home Assistant checks the rendered size before stripping calculation whitespace.
        for duration_slots in (96, 132, 288):
            for with_solar in (False, True):
                with self.subTest(slots=duration_slots, solar=with_solar):
                    request = _make_request(
                        duration_slots=duration_slots,
                        usable_capacity_kwh=58,
                        start_soc_percent=20,
                        target_soc_percent=100,
                        maximum_ac_power_kw=7,
                        import_prices=[0.273456 + (i % 3) * 0.03 for i in range(duration_slots)],
                        export_prices=[0.053456 + (i % 3) * 0.01 for i in range(duration_slots)],
                        irradiance_values=[
                            max(0, math.sin((i % 96 - 24) * math.pi / 48)) * 731.235
                            if with_solar else 0
                            for i in range(duration_slots)
                        ],
                    )
                    rendered = self.template.render(planner_input=request)
                    self.assertLessEqual(len(rendered), 262144)
                    plan = ast.literal_eval(rendered)
                    self.assertEqual(plan["status"], "ready")
                    self.assertEqual(len(plan["energy_envelope"]), duration_slots)
                    self.assertAlmostEqual(
                        sum(slot["allowed_energy_kwh"] for slot in plan["energy_envelope"]),
                        plan["required_ac_energy_kwh"],
                        places=5,
                    )
                    observation = self.result_template.render(
                        planner_response=plan,
                        planner_now_utc=request["now_utc"],
                        selected_vehicle_profile={"usable_capacity_kwh": 58},
                        selected_charging_phase_count=1,
                        measured_ac_energy_delivered_kwh=0,
                        session_departure=request["departure_utc"],
                        tariff_response=request["tariff"],
                        solar_forecast=request["solar"],
                        states=lambda entity: "unknown",
                        state_attr=lambda entity, attribute: None,
                    )
                    self.assertLessEqual(len(observation), 262144)
                    self.assertEqual(
                        ast.literal_eval(observation.strip())["plan"]["energy_envelope"],
                        plan["energy_envelope"],
                    )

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

    def test_infeasible_target_returns_best_effort_envelope(self) -> None:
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
        self.assertEqual(len(result["energy_envelope"]), 4)
        self.assertAlmostEqual(
            sum(slot["allowed_energy_kwh"] for slot in result["energy_envelope"]), 7
        )
        self.assertTrue(all(slot["target_current_a"] == 31 for slot in result["energy_envelope"]))
        self.assertAlmostEqual(result["max_plannable_ac_energy_kwh"], 7)
        self.assertGreater(result["unmet_battery_energy_kwh"], 0)

    def test_delayed_counter_does_not_hide_delivered_energy_at_tariff_boundary(self) -> None:
        request = _make_request(
            now_utc="2026-11-23T21:00:00Z",
            duration_slots=30,
            usable_capacity_kwh=68,
            start_soc_percent=16,
            target_soc_percent=100,
            measured_ac_energy_delivered_kwh=10.8,
            maximum_ac_power_kw=7,
            charging_efficiency_percent=90,
            energy_reserve_kwh=1,
        )
        stale = self._plan(request)
        request["measured_ac_energy_delivered_kwh"] += 0.17
        integrated = self._plan(request)

        self.assertEqual(stale["status"], "infeasible")
        self.assertAlmostEqual(stale["unmet_battery_energy_kwh"], 0.15)
        self.assertEqual(integrated["status"], "ready")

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

    def test_equal_price_whole_amp_upgrades_favor_later_slots(self) -> None:
        request = _make_request(
            duration_slots=4,
            usable_capacity_kwh=10,
            target_soc_percent=20,
            maximum_ac_power_kw=4,
            charging_efficiency_percent=100,
        )

        slots = self._plan(request)["energy_envelope"]

        self.assertAlmostEqual(sum(slot["allowed_energy_kwh"] for slot in slots), 2)
        self.assertLess(slots[0]["allowed_energy_kwh"], slots[-1]["allowed_energy_kwh"])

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
            "sensor.easee_charger_integrated_energy": "2.7",
            "sensor.easee_session_estimated_battery_energy": "0.63",
            "input_boolean.easee_session_energy_tracking_valid": "on",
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

        state_values["sensor.easee_charger_integrated_energy"] = "2.866667"
        state_values["sensor.easee_session_estimated_battery_energy"] = "0.7800003"
        integrated_energy = float(
            self.measured_energy_template.render(
                states=states,
                is_state=lambda entity, state: states(entity) == state,
                allow_inactive=False,
            ).strip()
        )
        self.assertAlmostEqual(integrated_energy, 0.866667)
        self.assertEqual(state_values["sensor.easee_control_charger_session_energy"], "2.7")
        state_values["input_boolean.easee_session_energy_tracking_valid"] = "off"
        self.assertEqual(float(self.measured_energy_template.render(
            states=states,
            is_state=lambda entity, state: states(entity) == state,
            allow_inactive=False,
        ).strip()), -1)
        state_values["input_boolean.easee_session_energy_tracking_valid"] = "on"
        state_values["sensor.easee_charger_integrated_energy"] = "1.5"
        state_values["sensor.easee_session_estimated_battery_energy"] = "unavailable"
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
        checkpoint_index = next(
            index for index, step in enumerate(flattened_start)
            if step.get("action") == "input_text.set_value" and
            step.get("target", {}).get("entity_id") == "input_text.easee_session_energy_checkpoint"
        )
        self.assertLess(checkpoint_index, session_arm_index)
        environment = NativeEnvironment(undefined=StrictUndefined)
        environment.filters["to_json"] = json.dumps
        captured = environment.from_string(flattened_start[checkpoint_index]["data"]).render(
            states=lambda entity: "2.7", is_number=_is_number, start_soc=15,
            proposed_plan={"inputs": {"usable_capacity_kwh": 58}},
        )
        checkpoint = json.loads(captured["value"])
        self.assertEqual(checkpoint["battery_kwh"], 0)
        self.assertEqual(checkpoint["integrated_kwh"], 2.7)
        self.assertEqual(checkpoint["counter_kwh"], 2.7)

    def test_energy_tracking_latches_only_on_integral_reset(self) -> None:
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(encoding="utf-8")
        )
        automation = next(
            item for item in logic["automation"]
            if item["id"] == "easee_validate_session_energy_tracking"
        )
        condition = automation["conditions"][-1]["value_template"]
        template = Environment(undefined=StrictUndefined).from_string(condition)

        def invalidates(integral: str = "15.2", baseline: str = "5.0") -> str:
            values = {
                "sensor.easee_charger_integrated_energy": integral,
                "input_text.easee_session_energy_baseline_kwh": baseline,
            }
            return template.render(states=values.__getitem__, is_number=_is_number).strip()

        watched = [trigger["entity_id"] for trigger in automation["triggers"]]
        self.assertEqual(watched, ["sensor.easee_charger_integrated_energy"])
        self.assertEqual(invalidates(), "False")
        self.assertEqual(invalidates(integral="unavailable"), "False")
        self.assertEqual(invalidates(integral="4.9"), "True")
        self.assertEqual(invalidates(baseline="not captured"), "True")

    def test_observation_sensor_updates_periodically_without_a_controller_write(self) -> None:
        template_config = self.package["template"][0]
        sensor = template_config["sensor"][0]
        evaluation = next(a for a in self.package["automation"] if a["id"] == "easee_evaluate_smart_charging_plan")
        triggers = evaluation["triggers"]
        self.assertEqual(evaluation["mode"], "queued")
        self.assertIn(
            {"trigger": "state", "entity_id": "sensor.easee_session_estimated_battery_energy",
             "attribute": "checkpoint", "id": "energy_correction"},
            triggers,
        )

        self.assertIn(
            {"trigger": "time_pattern", "minutes": "/15", "id": "quarter_hour"},
            triggers,
        )
        self.assertEqual(
            sensor["default_entity_id"],
            "sensor.easee_smart_charging_plan",
        )
        self.assertIn("energy_envelope", sensor["attributes"])
        self.assertIn("session_started_at_utc", sensor["attributes"])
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

    def test_proposal_refreshes_when_derived_vehicle_inputs_become_ready(self) -> None:
        proposal_config = next(
            config
            for config in self.package["template"]
            if any(
                sensor["name"] == "Easee Smart Charging Proposal"
                for sensor in config.get("sensor", [])
            )
        )
        # Template-entity actions run in single mode and drop overlapping triggers, so the sensor must not evaluate itself.
        self.assertNotIn("actions", proposal_config)
        self.assertEqual(
            proposal_config["triggers"],
            [{"trigger": "event", "event_type": "easee_smart_charging_proposal_evaluated"}],
        )
        evaluator = next(
            item
            for item in self.package["automation"]
            if item["id"] == "easee_evaluate_smart_charging_proposal"
        )
        self.assertEqual(evaluator["mode"], "queued")
        self.assertEqual(
            evaluator["actions"][-1]["event"], "easee_smart_charging_proposal_evaluated"
        )
        for entity in (
            "sensor.easee_selected_vehicle_profile",
            "sensor.easee_selected_vehicle_maximum_ac_power",
        ):
            with self.subTest(entity=entity):
                triggers = [
                    trigger
                    for trigger in evaluator["triggers"]
                    if trigger["trigger"] == "state"
                    and entity in trigger["entity_id"]
                ]
                self.assertTrue(triggers, f"Proposal must refresh when {entity} is ready")
                for trigger in triggers:
                    self.assertNotIn("from", trigger)
                    self.assertNotIn("to", trigger)
                    self.assertNotIn("attribute", trigger)

    def test_shared_planner_scripts_queue_overlapping_calls(self) -> None:
        # Single mode drops the refresh that follows a vehicle selection while the first evaluation still runs.
        scripts = {**self.package["script"], **self.tariff_package["script"]}
        for script_id in (
            "easee_evaluate_smart_session_plan",
            "easee_plan_charging_energy",
            "easee_get_normalized_tariff_intervals",
        ):
            with self.subTest(script=script_id):
                self.assertEqual(scripts[script_id]["mode"], "queued")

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

    def test_proposal_peak_grid_power_uses_active_rate_minus_solar(self) -> None:
        proposal = next(
            sensor
            for config in self.package["template"]
            for sensor in config.get("sensor", [])
            if sensor["name"] == "Easee Smart Charging Proposal"
        )
        template = NativeEnvironment(undefined=StrictUndefined).from_string(
            proposal["attributes"]["estimated_peak_grid_power_kw"]
        )
        # A partial-slot charge still has the full active power, not its slot-average power.
        slots = [
            {"target_power_kw": 7.36, "estimated_pv_surplus_kw": 3,
             "allowed_energy_kwh": 0.1},
            {"target_power_kw": 4.14, "estimated_pv_surplus_kw": 0,
             "allowed_energy_kwh": 1.035},
            {"target_power_kw": 11, "estimated_pv_surplus_kw": 0,
             "allowed_energy_kwh": 0},
        ]

        def render(status: str, envelope: list[dict[str, Any]]) -> Any:
            value = template.render(
                planner_proposal={"plan": {"status": status, "energy_envelope": envelope}}
            )
            return ast.literal_eval(value.strip()) if isinstance(value, str) else value

        self.assertAlmostEqual(render("ready", slots), 4.36)
        self.assertEqual(render("ready", [
            {"target_power_kw": 1.38, "estimated_pv_surplus_kw": 2,
             "allowed_energy_kwh": 0.2}
        ]), 0)
        self.assertEqual(render("target_met", []), 0)
        for status in ("infeasible", "unavailable"):
            with self.subTest(status=status):
                self.assertIsNone(render(status, slots))

    def test_armed_session_survives_home_assistant_restart(self) -> None:
        entities = yaml.safe_load(
            (ROOT / "packages" / "easee_charging_entities.yaml").read_text(encoding="utf-8")
        )
        installation = yaml.safe_load(
            (ROOT / "packages" / "easee_installation_inputs.yaml").read_text(encoding="utf-8")
        )
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(encoding="utf-8")
        )
        # `initial:` overrides the restored state on every restart and would end the session.
        for domain, key in (
            ("input_boolean", "easee_smart_session_active"),
            ("input_boolean", "easee_smart_session_target_reached"),
            ("input_boolean", "easee_session_energy_tracking_valid"),
            ("input_boolean", "easee_session_cost_tracking_valid"),
            ("input_text", "easee_session_energy_baseline_kwh"),
            ("input_number", "easee_session_target_soc_percent"),
            ("input_datetime", "easee_session_started_at"),
        ):
            with self.subTest(helper=key):
                self.assertNotIn("initial", entities[domain][key])
        for key in ("easee_session_vehicle", "easee_site_charger_mode"):
            with self.subTest(helper=key):
                self.assertNotIn("initial", installation["input_select"][key])
        self.assertNotIn("initial", entities["input_select"]["easee_charging_mode"])

        controller = yaml.safe_load(
            (ROOT / "packages" / "easee_charging_controller_automations.yaml").read_text(encoding="utf-8")
        )
        reset = next(
            item for item in controller["automation"]
            if item["id"] == "easee_reset_charging_on_disconnect"
        )
        resets = Environment(undefined=StrictUndefined).from_string(
            reset["conditions"][0]["value_template"]
        )
        for charger_status, expected in (("disconnected", "True"), ("unavailable", "False"), ("unknown", "False")):
            with self.subTest(mode_reset_on=charger_status):
                self.assertEqual(resets.render(states=lambda entity: charger_status).strip(), expected)

        def sequences(node: Any) -> Any:
            if isinstance(node, list):
                yield node
                for item in node:
                    yield from sequences(item)
            elif isinstance(node, dict):
                for value in node.values():
                    yield from sequences(value)

        def target(step: Any) -> Any:
            return step.get("target", {}).get("entity_id") if isinstance(step, dict) else None

        arm = next(
            steps for steps in sequences(logic["script"]["easee_start_smart_session"])
            if "input_datetime.easee_session_started_at" in map(target, steps)
        )
        targets = list(map(target, arm))
        self.assertLess(
            targets.index("input_datetime.easee_session_started_at"),
            targets.index("input_boolean.easee_smart_session_active"),
        )

        automations = {item["id"]: item for item in logic["automation"]}
        disarm = Environment(undefined=StrictUndefined).from_string(
            automations["easee_disarm_session_on_input_change"]["conditions"][1]["value_template"]
        )
        state = lambda value: type("State", (), {"state": value})()
        for entity_id, before, after, expected in (
            ("input_select.easee_session_vehicle", "VW ID.3", "unavailable", "False"),
            ("sensor.easee_selected_vehicle_profile", "unknown", "VW ID.3", "False"),
            ("input_select.easee_session_vehicle", "VW ID.3", "Renault e-Expert", "True"),
            ("input_datetime.easee_session_departure", "2026-11-19 07:00:00", "2026-11-19 07:00:30", "False"),
            ("input_datetime.easee_session_departure", "2026-11-19 07:00:00", "2026-11-19 08:00:00", "True"),
        ):
            trigger = {"entity_id": entity_id, "from_state": state(before), "to_state": state(after)}
            with self.subTest(entity_id=entity_id, before=before, after=after):
                self.assertEqual(disarm.render(trigger=trigger).strip(), expected)

        departure = automations["easee_stop_smart_session_at_departure"]
        self.assertIn({"trigger": "homeassistant", "event": "start"}, departure["triggers"])
        passed = Environment(undefined=StrictUndefined).from_string(
            departure["conditions"][2]["value_template"]
        )
        now = datetime(2026, 11, 19, 8, 0, tzinfo=timezone.utc)
        for departure_at, expected in (
            ("2026-11-19T07:00:00+00:00", "True"),
            ("2026-11-19T09:00:00+00:00", "False"),
        ):
            with self.subTest(departure_at=departure_at):
                rendered = passed.render(
                    states=lambda entity: departure_at,
                    as_timestamp=_as_timestamp,
                    now=lambda: now.isoformat(),
                ).strip()
                self.assertEqual(rendered, expected)

    def test_disconnect_notifies_only_for_an_active_unplugged_session(self) -> None:
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(
                encoding="utf-8"
            )
        )
        automation = next(
            item for item in logic["automation"]
            if item["id"] == "easee_clear_smart_session_on_disconnect"
        )
        self.assertEqual(automation["triggers"][0]["for"], "00:00:10")
        self.assertEqual(automation["triggers"][1], {"trigger": "homeassistant", "event": "start"})
        clears = Environment(undefined=StrictUndefined).from_string(
            automation["conditions"][0]["value_template"]
        )
        for charger_status, expected in (
            ("disconnected", "True"),
            ("unavailable", "False"),
            ("unknown", "False"),
            ("charging", "False"),
        ):
            with self.subTest(clear_on=charger_status):
                rendered = clears.render(states=lambda entity: charger_status).strip()
                self.assertEqual(rendered, expected)
        branch, disarm = automation["actions"]
        for charger_status, active, expected in (
            ("disconnected", "on", True),
            ("disconnected", "off", False),
            ("unavailable", "on", False),
        ):
            states = {
                "sensor.easee_control_charger_status": charger_status,
                "input_boolean.easee_smart_session_active": active,
            }
            matches = all(
                states[condition["entity_id"]] == condition["state"]
                for condition in branch["if"]
            )
            with self.subTest(charger_status=charger_status, active=active):
                self.assertEqual(matches, expected)

        self.assertEqual(branch["then"][0]["action"], "script.easee_update_session_cost_estimate")
        self.assertEqual(branch["then"][1]["action"], "script.easee_notify_smart_session_stopped")
        self.assertEqual(branch["then"][1]["data"]["reason"], "disconnect")
        self.assertEqual(disarm["action"], "input_boolean.turn_off")
        self.assertEqual(disarm["target"]["entity_id"], "input_boolean.easee_smart_session_active")

        notification = logic["script"]["easee_notify_smart_session_stopped"]
        message = notification["sequence"][1]["repeat"]["sequence"][0]["data"]["message"]
        template = Environment(undefined=StrictUndefined).from_string(message)
        values = {
            "states": lambda entity: "VW ID.3",
            "session_target_soc": "80",
            "session_departure": "tomorrow",
            "session_cost_status": "tracking",
            "session_cost": "3.25",
        }
        for reason, expected in (
            ("disconnect", "ended when the car was unplugged"),
            ("departure", "ended at departure"),
            ("manual", "ended manually"),
        ):
            with self.subTest(reason=reason):
                self.assertIn(expected, template.render(reason=reason, **values))
        stop = logic["script"]["easee_stop_smart_session"]["sequence"]
        self.assertEqual(stop[0]["action"], "script.easee_update_session_cost_estimate")
        self.assertEqual(stop[1]["action"], "script.easee_notify_smart_session_stopped")

    def test_proposal_reports_past_departure_as_its_own_readable_status(self) -> None:
        proposal = next(
            sensor
            for config in self.package["template"]
            for sensor in config.get("sensor", [])
            if sensor["name"] == "Easee Smart Charging Proposal"
        )
        environment = Environment(undefined=StrictUndefined)
        environment.globals.update(
            as_timestamp=_as_timestamp,
            now=lambda: datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc),
        )
        environment.filters.update(
            timestamp_custom=lambda value, fmt, local=True: datetime.fromtimestamp(
                value, timezone.utc
            ).strftime(fmt)
        )
        state_template = environment.from_string(proposal["state"])
        message_template = environment.from_string(
            proposal["attributes"]["status_message"]
        )
        states = {
            "input_datetime.easee_session_departure": "2026-11-19T09:00:00+00:00",
            "input_number.easee_session_departure_delay_minutes": "0",
        }
        cascade = {
            "status": "unavailable",
            "plan": {"errors": ["departure_utc must be after now_utc"]},
        }
        context = {"states": states.get, "planner_proposal": cascade}
        self.assertEqual(state_template.render(**context).strip(), "departure_passed")
        message = message_template.render(**context).strip()
        self.assertIn("is in the past", message)
        self.assertNotIn("now_utc", message)

        states["input_number.easee_session_departure_delay_minutes"] = "120"
        # Delay is already reflected in the departure helper; it must not be added here.
        self.assertEqual(state_template.render(**context).strip(), "departure_passed")
        states["input_datetime.easee_session_departure"] = "2026-11-19T11:00:00+00:00"
        infeasible = {"status": "infeasible", "plan": {"unmet_battery_energy_kwh": 4.26}}
        context["planner_proposal"] = infeasible
        self.assertEqual(state_template.render(**context).strip(), "infeasible")
        self.assertEqual(
            message_template.render(**context).strip(),
            "About 4.3 kWh short of the target before departure.",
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
            60,
        )
        sliders = {
            number["unique_id"]: number
            for config in entity_package["template"]
            for number in config.get("number", [])
        }
        environment = Environment()
        environment.globals.update(as_timestamp=_as_timestamp)
        states = {
            "input_number.easee_session_start_soc_percent": "40",
            "input_datetime.easee_session_departure_reference": "2026-11-19T16:00:00+00:00",
        }
        attributes = {"forecast_end_utc": "2026-11-20T23:45:00+00:00"}
        context = {
            "states": states.get,
            "state_attr": lambda entity, name: attributes.get(name),
        }
        soc_min = environment.from_string(
            sliders["easee_proposed_target_soc_slider"]["min"]
        )
        delay_max = environment.from_string(
            sliders["easee_proposed_departure_delay_slider"]["max"]
        )
        self.assertEqual(soc_min.render(**context).strip(), "41")
        self.assertEqual(delay_max.render(**context).strip(), "24")
        attributes["forecast_end_utc"] = "2026-11-20T03:45:00+00:00"
        self.assertEqual(delay_max.render(**context).strip(), "11")
        attributes["forecast_end_utc"] = "2026-11-19T15:00:00+00:00"
        self.assertEqual(delay_max.render(**context).strip(), "0")
        attributes["forecast_end_utc"] = "2026-11-25T00:00:00+00:00"
        self.assertEqual(delay_max.render(**context).strip(), "24")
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

        automations = {item["id"]: item for item in logic_package["automation"]}
        apply_soc = automations["easee_apply_proposed_target_soc"]
        self.assertEqual(
            apply_soc["actions"][0]["target"]["entity_id"],
            "input_number.easee_session_target_soc_percent",
        )
        clamp = automations["easee_clamp_proposed_target_soc_to_start"]
        minimum = Environment().from_string(clamp["variables"]["minimum_target"])
        states = {"input_number.easee_session_start_soc_percent": "40"}
        self.assertEqual(minimum.render(states=states.get).strip(), "41")
        states["input_number.easee_session_start_soc_percent"] = "100"
        self.assertEqual(minimum.render(states=states.get).strip(), "100")

        dashboard = yaml.safe_load((ROOT / "ui.yaml").read_text(encoding="utf-8"))
        serialized_dashboard = str(dashboard)
        self.assertIn("binary_sensor.easee_charger_connected", serialized_dashboard)
        self.assertIn("sensor.easee_smart_charging_proposal", serialized_dashboard)
        self.assertIn("sensor.easee_session_estimated_cost", serialized_dashboard)
        self.assertNotIn("sensor.easee_proposed_departure", serialized_dashboard)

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

    def test_session_inputs_are_read_only_when_armed(self) -> None:
        dashboard = yaml.safe_load((ROOT / "ui.yaml").read_text(encoding="utf-8"))
        session_card = next(
            card
            for card in dashboard["cards"][1]["card"]["cards"]
            if card.get("title") == "Smart Charging Session"
        )
        vehicle = "input_select.easee_session_vehicle"
        active = "input_boolean.easee_smart_session_active"
        fields = (
            vehicle,
            "input_number.easee_session_start_soc_percent",
            "input_number.easee_session_target_soc_percent",
            "input_datetime.easee_session_departure",
        )

        def visible_rows(entity: str, session: str, selected_vehicle: str) -> list[dict[str, Any]]:
            states = {active: session, vehicle: selected_vehicle}
            return [
                entry["row"]
                for entry in session_card["entities"]
                if entry.get("type") == "conditional"
                and entry["row"].get("entity") == entity
                and all(
                    states[condition["entity"]] == condition["state"]
                    if "state" in condition
                    else states[condition["entity"]] != condition["state_not"]
                    for condition in entry["conditions"]
                )
            ]

        for field in fields:
            for session in ("off", "on", "unavailable"):
                with self.subTest(field=field, session=session):
                    rows = visible_rows(field, session, "VW ID.3")
                    self.assertEqual(len(rows), 1)
                    if session == "off":
                        self.assertNotEqual(rows[0].get("type"), "simple-entity")
                    else:
                        self.assertEqual(rows[0]["type"], "simple-entity")
                        for action in ("tap_action", "hold_action", "double_tap_action"):
                            self.assertEqual(rows[0][action], {"action": "none"})
            if field != vehicle:
                self.assertEqual(visible_rows(field, "off", "Select vehicle"), [])
                self.assertEqual(visible_rows(field, "on", "Select vehicle"), [])

    def test_departure_slider_updates_display_without_compounding_or_feedback(self) -> None:
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(encoding="utf-8")
        )
        automation = next(
            item for item in logic["automation"]
            if item["id"] == "easee_sync_session_departure_delay"
        )
        departure = "input_datetime.easee_session_departure"
        reference = "input_datetime.easee_session_departure_reference"
        delay = "input_number.easee_session_departure_delay_minutes"
        base = _as_timestamp("2026-11-19T16:00:00+00:00")
        states = {
            departure: "2026-11-19T16:00:00+00:00",
            reference: "unknown",
            delay: 0,
            "input_boolean.easee_smart_session_active": "off",
        }
        forecast_end = base + 48 * 3600
        environment = NativeEnvironment(undefined=StrictUndefined)
        environment.globals.update(
            states=states.get,
            as_timestamp=_as_timestamp,
            state_attr=lambda entity, attribute: forecast_end,
        )
        environment.filters["timestamp_custom"] = (
            lambda value, fmt, local=True: datetime.fromtimestamp(
                value, timezone.utc
            ).strftime(fmt)
        )
        evaluator = next(
            item for item in self.package["automation"]
            if item["id"] == "easee_evaluate_smart_charging_proposal"
        )
        preview_departure = environment.from_string(
            evaluator["actions"][0]["data"]["departure_utc"]
        )
        pending: list[str] = []

        def update(entity: str, value: Any) -> None:
            if states[entity] == value:
                return
            states[entity] = value
            if entity in (departure, delay):
                pending.append("departure" if entity == departure else "delay")

        def run(steps: list[dict[str, Any]], context: dict[str, Any]) -> None:
            def render(source: str) -> Any:
                return environment.from_string(source).render(**context)

            def matches(conditions: list[dict[str, Any]]) -> bool:
                return all(render(item["value_template"]) is True for item in conditions)

            for step in steps:
                if step.get("condition") == "state":
                    if states[step["entity_id"]] != step["state"]:
                        return
                elif "variables" in step:
                    for name, template in step["variables"].items():
                        context[name] = render(template)
                elif "choose" in step:
                    branch = next(
                        (item["sequence"] for item in step["choose"] if matches(item["conditions"])),
                        step.get("default", []),
                    )
                    run(branch, context)
                elif "if" in step:
                    if matches(step["if"]):
                        run(step["then"], context)
                else:
                    entity = step["target"]["entity_id"]
                    if step["action"] == "input_datetime.set_datetime":
                        value = datetime.fromtimestamp(
                            render(step["data"]["timestamp"]), timezone.utc
                        ).isoformat()
                    else:
                        self.assertEqual(step["action"], "input_number.set_value")
                        value = render(str(step["data"]["value"]))
                    update(entity, value)

        def drain() -> None:
            for _ in range(20):
                if not pending:
                    return
                run(automation["actions"], {"trigger": {"id": pending.pop(0)}})
            self.fail("Departure synchronization did not settle")

        pending.append("start")
        drain()
        for hours in (2, 5, 1, 0, 3):
            with self.subTest(hours=hours):
                update(delay, hours * 60)
                drain()
                self.assertEqual(_as_timestamp(states[departure]), base + hours * 3600)
                self.assertEqual(_as_timestamp(states[reference]), base)
                self.assertEqual(states[delay], hours * 60)
                self.assertEqual(
                    float(self.start_departure_template.render(states=states.get).strip()),
                    base + hours * 3600,
                )
                self.assertEqual(
                    _as_timestamp(preview_departure.render().strip()),
                    base + hours * 3600,
                )

        # A manual edit starts a new reference; subsequent slider edits use it, not the old departure.
        new_base = base + 3600
        update(departure, datetime.fromtimestamp(new_base, timezone.utc).isoformat())
        drain()
        self.assertEqual(states[delay], 0)
        self.assertEqual(_as_timestamp(states[reference]), new_base)
        update(delay, 180)
        drain()
        self.assertEqual(_as_timestamp(states[departure]), new_base + 3 * 3600)

        forecast_end = new_base + 90 * 60
        pending.append("forecast")
        drain()
        self.assertEqual(states[delay], 60)
        self.assertEqual(_as_timestamp(states[departure]), new_base + 3600)
        pending.append("start")
        drain()
        self.assertEqual(states[delay], 0)
        self.assertEqual(_as_timestamp(states[reference]), new_base + 3600)
        self.assertEqual(_as_timestamp(states[departure]), new_base + 3600)
        states["input_boolean.easee_smart_session_active"] = "on"
        update(delay, 120)
        drain()
        self.assertEqual(_as_timestamp(states[departure]), new_base + 3600)

    def test_smart_control_follows_plan_floor_target_and_fallbacks(self) -> None:
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(encoding="utf-8")
        )
        control_config = next(
            config for config in logic["template"]
            if any(s.get("unique_id") == "easee_smart_charging_control" for s in config.get("sensor", []))
        )
        template = Environment(undefined=StrictUndefined).from_string(
            control_config["variables"]["smart_control"]
        )
        session_entity = "input_boolean.easee_smart_session_active"

        class States(dict):
            def __call__(self, entity: str) -> Any:
                return self.get(entity, "unknown")

        def render(plan: dict[str, Any], **overrides: Any) -> dict[str, Any]:
            states = States({
                session_entity: "on",
                "input_boolean.easee_smart_session_target_reached": "off",
                "input_datetime.easee_session_departure": "2026-11-19T18:00:00+00:00",
                "input_text.easee_session_energy_baseline_kwh": "5.0",
                "sensor.easee_charger_integrated_energy": "7.5",
                "sensor.easee_session_estimated_battery_energy": "2.25",
                "input_boolean.easee_session_energy_tracking_valid": "on",
                "sensor.easee_site_maximum_charger_current": "16",
                "sensor.easee_selected_vehicle_maximum_ac_power": "11",
                "input_datetime.easee_session_started_at": "2026-11-19T11:50:00+00:00",
            })
            states.update(overrides)
            output = template.render(
                now=lambda: datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc),
                as_timestamp=lambda value, default=0: (
                    value.timestamp() if isinstance(value, datetime) else _as_timestamp(value, default)
                ),
                is_number=_is_number,
                states=states,
                is_state=lambda entity, value: states(entity) == value,
                state_attr=lambda entity, attribute: plan.get(attribute),
            )
            return ast.literal_eval(output.strip())

        ready = {
            "plan_status": "ready",
            "evaluated_at_utc": "2026-11-19T11:55:00Z",
            "inputs": {"measured_ac_energy_delivered_kwh": 2.0, "charging_efficiency_percent": 90,
                       "charging_phase_count": 3, "phase_voltage_v": 230},
            "energy_envelope": [
                {"start_utc": "2026-11-19T11:55:00Z", "end_utc": "2026-11-19T12:15:00Z",
                 "allowed_energy_kwh": 1.0, "target_current_a": 10},
                {"start_utc": "2026-11-19T12:15:00Z", "end_utc": "2026-11-19T12:30:00Z",
                 "allowed_energy_kwh": 0, "target_current_a": 0},
            ],
        }
        # The slot floor holds until the slot's allocated energy has been delivered since evaluation.
        self.assertEqual((render(ready)["state"], render(ready)["floor_a"]), ("planned", 10))
        delivered = render(ready, **{"sensor.easee_session_estimated_battery_energy": "2.7"})
        self.assertEqual((delivered["state"], delivered["floor_a"]), ("planned", 0))
        reset = render(ready, **{"sensor.easee_session_estimated_battery_energy": "unavailable"})
        self.assertEqual(reset["state"], "fallback")

        latched = render(ready, **{"input_boolean.easee_smart_session_target_reached": "on"})
        self.assertEqual((latched["state"], latched["floor_a"]), ("target_reached", 0))
        target_met = {**ready, "plan_status": "target_met", "energy_envelope": []}
        self.assertEqual(render(target_met)["state"], "target_reached")
        invalid_energy = render(target_met, **{"input_boolean.easee_session_energy_tracking_valid": "off"})
        self.assertEqual(invalid_energy["state"], "fallback")
        # A target_met plan from before this session started must not pause the new session.
        earlier = {**target_met, "evaluated_at_utc": "2026-11-19T11:49:00Z"}
        self.assertEqual(render(earlier)["state"], "fallback")
        # The planner timestamp is truncated to whole seconds, so the arm second still counts as current.
        same_second = {**target_met, "evaluated_at_utc": "2026-11-19T11:50:00Z"}
        self.assertEqual(render(same_second)["state"], "target_reached")

        # A correction reaching the battery goal pauses even before the plan has been reevaluated.
        corrected_goal = {**ready, "target_battery_energy_kwh": 2.25}
        self.assertEqual((render(corrected_goal)["state"], render(corrected_goal)["floor_a"]), ("target_reached", 0))
        self.assertEqual(render({**corrected_goal, "plan_status": "infeasible"})["state"], "target_reached")
        self.assertEqual(render({**corrected_goal, "evaluated_at_utc": "2026-11-19T11:49:00Z"})["state"], "fallback")

        infeasible = {**ready, "plan_status": "infeasible"}
        self.assertEqual(render(infeasible)["floor_a"], 16)
        single_phase = {**infeasible, "inputs": {**ready["inputs"], "charging_phase_count": 1}}
        self.assertEqual(render(single_phase)["floor_a"], 16)
        peugeot = render(single_phase, **{
            "sensor.easee_site_maximum_charger_current": "32",
            "sensor.easee_selected_vehicle_maximum_ac_power": "7",
        })
        self.assertEqual(peugeot["floor_a"], 31)

        stale = render({**ready, "evaluated_at_utc": "2026-11-19T11:30:00Z"})
        self.assertEqual((stale["state"], stale["floor_a"]), ("fallback", None))
        departed = render(ready, **{"input_datetime.easee_session_departure": "2026-11-19T11:59:00+00:00"})
        self.assertEqual(departed["reason"], "departure passed")
        self.assertEqual(render(ready, **{session_entity: "off"})["state"], "inactive")

    def test_counter_updates_reconcile_battery_energy(self) -> None:
        entities = yaml.safe_load(
            (ROOT / "packages" / "easee_charging_entities.yaml").read_text(encoding="utf-8")
        )
        logic = yaml.safe_load(
            (ROOT / "packages" / "easee_smart_charging_logic.yaml").read_text(encoding="utf-8")
        )
        correction = next(a for a in logic["automation"] if a["id"] == "easee_reconcile_session_energy")
        battery_sensor = next(
            s for block in entities["template"] for s in block.get("sensor", [])
            if s["unique_id"] == "easee_session_estimated_battery_energy"
        )
        checkpoint_id = "input_text.easee_session_energy_checkpoint"
        values = {
            "input_boolean.easee_smart_session_active": "on",
            "input_boolean.easee_session_energy_tracking_valid": "on",
            "input_datetime.easee_session_started_at": "2026-11-24T09:36:01+01:00",
            "input_text.easee_session_energy_baseline_kwh": "10",
            "sensor.easee_planner_charging_efficiency": "90",
            "sensor.easee_charger_integrated_energy": "10",
            "sensor.easee_control_charger_session_energy": "2.7",
            checkpoint_id: json.dumps({
                "battery_kwh": 0, "integrated_kwh": 10, "counter_kwh": 2.7,
                "start_soc_percent": 15, "usable_capacity_kwh": 58, "last_correction_kwh": 0,
            }),
        }
        environment = NativeEnvironment(undefined=StrictUndefined)

        def from_json(value: str, default: Any = None) -> Any:
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return default

        environment.filters.update(from_json=from_json, to_json=json.dumps, combine=_combine)
        environment.globals.update(
            states=lambda entity: values.get(entity, "unknown"),
            is_state=lambda entity, state: values.get(entity) == state,
            is_number=_is_number, as_timestamp=_as_timestamp,
        )

        def render(source: str, **variables: Any) -> Any:
            result = environment.from_string(source).render(**variables)
            if isinstance(result, str) and result.strip() in {"True", "False", "None"}:
                return ast.literal_eval(result.strip())
            return result

        def matches(conditions: list[dict[str, Any]], variables: dict[str, Any]) -> bool:
            return all(
                values.get(c["entity_id"]) == c["state"] if c["condition"] == "state"
                else bool(render(c["value_template"], **variables))
                for c in conditions
            )

        def update(counter: str, integral: str, trigger_id: str = "counter") -> dict[str, Any]:
            values["sensor.easee_control_charger_session_energy"] = counter
            values["sensor.easee_charger_integrated_energy"] = integral
            variables: dict[str, Any] = {"trigger": {
                "id": trigger_id,
                "to_state": {"state": counter, "last_updated": "2026-11-24T10:00:00+01:00"},
            }}
            for key, template in correction["variables"].items():
                variables[key] = render(template, **variables)
            if not matches(correction["conditions"], variables):
                return from_json(values[checkpoint_id])
            for action in correction["actions"]:
                if "condition" in action:
                    if not matches([action], variables):
                        break
                elif "variables" in action:
                    for key, template in action["variables"].items():
                        variables[key] = render(template, **variables)
                elif "if" in action:
                    if matches(action["if"], variables):
                        stop = action["then"][0]
                        if stop.get("error"):
                            raise ValueError(stop["stop"])
                        break
                else:
                    data = render(action["data"], **variables)
                    self.assertIsInstance(data["value"], str)
                    self.assertLessEqual(len(data["value"]), entities["input_text"]["easee_session_energy_checkpoint"]["max"])
                    values[checkpoint_id] = data["value"]
            return from_json(values[checkpoint_id])

        def energy() -> float:
            self.assertTrue(render(battery_sensor["availability"]))
            return float(render(battery_sensor["state"]))

        self.assertAlmostEqual(update("4.24", "12")["battery_kwh"], 1.54)
        self.assertAlmostEqual(energy(), 1.54)
        values["sensor.easee_charger_integrated_energy"] = "13"
        self.assertAlmostEqual(energy(), 2.44)
        self.assertAlmostEqual(update("5", "13")["battery_kwh"], 2.30)
        self.assertAlmostEqual(update("0", "13.5")["battery_kwh"], 2.75)
        self.assertAlmostEqual(update("0.6", "14")["battery_kwh"], 3.35)
        saved = values[checkpoint_id]
        update("0.6", "14.5", trigger_id="startup")
        self.assertEqual(values[checkpoint_id], saved)
        self.assertAlmostEqual(energy(), 3.80)
        update("unavailable", "15")
        self.assertEqual(values[checkpoint_id], saved)
        self.assertAlmostEqual(energy(), 4.25)
        self.assertAlmostEqual(update("0.7", "15", trigger_id="startup")["battery_kwh"], 3.45)
        values[checkpoint_id] = saved
        values["input_datetime.easee_session_started_at"] = "2026-11-24T11:00:00+01:00"
        update("0.8", "15")
        self.assertEqual(values[checkpoint_id], saved)
        values["input_datetime.easee_session_started_at"] = "2026-11-24T09:36:01+01:00"
        values["sensor.easee_charger_integrated_energy"] = "unavailable"
        self.assertFalse(render(battery_sensor["availability"]))
        values["sensor.easee_charger_integrated_energy"] = "15"
        self.assertAlmostEqual(energy(), 4.25)
        values["input_boolean.easee_smart_session_active"] = "off"
        self.assertIsNone(render(battery_sensor["attributes"]["estimated_soc_percent"]))
        values["input_boolean.easee_smart_session_active"] = "on"

        # A first report without a counter baseline preserves the power estimate instead of counting old energy.
        values[checkpoint_id] = json.dumps({
            "battery_kwh": 0, "integrated_kwh": 10, "counter_kwh": None,
            "start_soc_percent": 15, "usable_capacity_kwh": 58, "last_correction_kwh": 0,
        })
        self.assertAlmostEqual(update("88", "11")["battery_kwh"], 0.9)
        self.assertAlmostEqual(update("89", "12")["battery_kwh"], 1.9)
        values["sensor.easee_charger_integrated_energy"] = "9"
        self.assertFalse(render(battery_sensor["availability"]))
        values[checkpoint_id] = "not captured"
        self.assertFalse(render(battery_sensor["availability"]))
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            update("90", "12")

        # Normalizing a corrected battery reading for the AC planner must not apply efficiency a second time.
        values[checkpoint_id] = saved
        update("40.75", "58.333333")
        values["sensor.easee_session_estimated_battery_energy"] = str(energy())
        self.assertEqual(float(render(battery_sensor["attributes"]["estimated_soc_percent"])), 90)
        measured = float(self.measured_energy_template.render(
            states=lambda entity: values.get(entity, "unknown"),
            is_state=lambda entity, state: values.get(entity) == state,
        ).strip())
        request = _make_request(usable_capacity_kwh=58, start_soc_percent=15, target_soc_percent=90)
        request["measured_ac_energy_delivered_kwh"] = measured
        self.assertEqual(self._plan(request)["status"], "target_met")
        cost_source = logic["script"]["easee_update_session_cost_estimate"]["sequence"][0]["variables"]["current_charger_kwh"]
        self.assertEqual(float(render(cost_source)), 58.333333)

    def test_controller_uses_smart_floor_only_in_default_mode(self) -> None:
        controller = yaml.safe_load(
            (ROOT / "packages" / "easee_charging_controller_automations.yaml").read_text(encoding="utf-8")
        )["automation"][0]
        template = Environment(undefined=StrictUndefined).from_string(
            controller["actions"][1]["choose"][0]["sequence"][0]["variables"]["new_current"]
        )

        def render(mode: str, control: str, floor: Any, p1_power: float = 0) -> float:
            return float(template.render(
                **controller["variables"],
                current_mode=mode,
                smart_control=control,
                smart_floor_raw=floor,
                p1_power_raw=str(p1_power),
                home_batteries_power_raw="0",
                current_setpoint_raw="0",
                charger_max_current_raw="16",
                car_minimum_current_raw="6",
                schedule_state="off",
                inside_schedule_min_raw="0",
                outside_schedule_min_raw="6",
                solar_max_raw="16",
                boost_max_raw="16",
                solar_only_min_raw="0",
                solar_only_max_raw="16",
                is_number=_is_number,
            ).strip())

        self.assertEqual(render("Default", "planned", 10), 10)
        self.assertEqual(render("Default", "infeasible", 20), 16)
        # A zero plan floor replaces the schedule minimum and leaves only solar surplus.
        self.assertEqual(render("Default", "planned", 0), 0)
        self.assertEqual(render("Default", "target_reached", 0, p1_power=-5000), 0)
        self.assertEqual(render("Default", "fallback", None), 6)
        self.assertEqual(render("Boost", "target_reached", 0), 16)
        self.assertEqual(render("Solar only", "planned", 10), 0)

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
