import ast
import math
import unittest
from pathlib import Path

import yaml
from template_loader import ENGLISH_TEMPLATES
from jinja2 import StrictUndefined
from jinja2.sandbox import ImmutableSandboxedEnvironment


ROOT = Path(__file__).resolve().parents[1]


def point(key, kwh, departure, amps=10, watts=1000):
    return dict(key=key, required_kwh=kwh, departure_ts=departure, max_a=amps, watts_per_amp=watts)


def slot(start=0, end=900, price=0.1, pv=0, export=0.05):
    return dict(start_ts=start, end_ts=end, import_price=price, solar_w=pv, export_price=export)


class SharedPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = yaml.safe_load((ROOT / "packages" / "easee_charging_planner.yaml").read_text())
        sequence = package["script"]["easee_plan_shared_sessions"]["sequence"]
        response = sequence[1]["response_variable"]
        env = ImmutableSandboxedEnvironment(loader=ENGLISH_TEMPLATES, undefined=StrictUndefined)
        env.filters["combine"] = lambda a, b: {**a, **b}
        env.globals["is_number"] = lambda x: math.isfinite(float(x))
        cls.template = env.from_string(sequence[0]["variables"][response])

    def plan(self, points, slots=None, cap=10, priority="Balanced", minimum=6):
        text = self.template.render(
            points=points, slots=[slot()] if slots is None else slots,
            circuit_a=cap, priority=priority, minimum_a=minimum,
        )
        self.assertLess(len(text.encode()), 256 * 1024)
        return ast.literal_eval(text)

    def solo(self, kwh, prices, watts=4000, pv=None, export=None, start=0, cap=32):
        end = len(prices)*900
        p = point("primary", kwh, end, min(cap, math.ceil(watts/230)), 230)
        p["max_power_w"] = watts
        slots = [slot(max(start,i*900), (i+1)*900, price,
                      pv[i] if pv else 0, export[i] if export else 0.05)
                 for i, price in enumerate(prices)]
        return self.plan([p], slots, cap=cap)["points"]["primary"]

    def test_single_point_equal_prices_spread_energy_and_upgrade_later_slots(self):
        p = self.solo(2, [0.2]*4)
        self.assertEqual(p["floor_a"], 8)
        energy = p["slot_energy_kwh"]
        self.assertEqual(len(energy), 4)
        self.assertTrue(all(8*0.0575-1e-8 <= e <= 9*0.0575+1e-8 for e in energy.values()))
        self.assertLess(energy[0], energy[3])
        self.assertAlmostEqual(sum(energy.values()), 2)

    def test_single_point_small_charge_uses_minimum_in_cheapest_window(self):
        p = self.solo(0.1, [0.1, 0.2], start=300)
        w, = p["first_slot_windows"]
        self.assertEqual((w["amps"], w["start_ts"]), (6, 300))
        self.assertAlmostEqual(w["end_ts"], 300 + 0.1*3600000/1380, places=3)

    def test_full_partial_slot_ends_at_exact_boundary_despite_energy_rounding(self):
        p = self.solo(0.7, [0.1, 0.2], watts=7000, start=609)
        self.assertEqual(p["first_slot_windows"], [dict(start_ts=609, end_ts=900, amps=31)])
        p = self.solo(2300*901/3600000, [0.1, 0.1], start=899)
        self.assertEqual(p["first_slot_windows"], [dict(start_ts=899, end_ts=900, amps=10)])

    def test_single_point_vehicle_power_and_integer_current_are_distinct(self):
        for watts, target, amps in [(7000, 1.75, 31), (4000, 1, 18)]:
            p = self.solo(target, [0.2], watts)
            self.assertEqual((p["status"], p["floor_a"]), ("ready", amps))
            self.assertAlmostEqual(p["planned_kwh"], target)
            self.assertAlmostEqual(p["first_slot_windows"][0]["end_ts"], 900)
        p = self.solo(1, [0.2], cap=16)
        self.assertEqual((p["status"], p["floor_a"]), ("infeasible", 16))
        self.assertAlmostEqual(p["planned_kwh"], 0.92)

    def test_single_point_uses_only_two_cheapest_quarters(self):
        p = self.solo(2, [0.4, 0.1, 0.2])
        self.assertEqual(set(p["slot_energy_kwh"]), {1, 2})
        self.assertEqual(p["first_slot_windows"], [])
        self.assertEqual(p["next_slot_start_ts"], 900)
        self.assertAlmostEqual(p["cost_eur"], 0.3)

    def test_single_point_equal_price_partial_quarters_use_available_time(self):
        p = dict(point("primary", 1.38, 2250, 18, 230), max_power_w=4000)
        slots = [slot(450,900), slot(900,1800), slot(1800,2700)]
        r = self.plan([p], slots, cap=32)["points"]["primary"]
        self.assertEqual(r["floor_a"], 12)
        self.assertEqual(r["slot_energy_kwh"], {0:0.345, 1:0.69, 2:0.345})
        self.assertAlmostEqual(r["first_slot_windows"][0]["end_ts"], 900)

    def test_single_point_prices_solar_before_balancing_equal_cost_slots(self):
        r = self.solo(3, [0.2]*4, pv=[0,4500,0,4500])
        self.assertEqual((r["solar_kwh"], r["grid_kwh"]), (2,1))
        self.assertEqual((r["slot_energy_kwh"][1], r["slot_energy_kwh"][3]), (1,1))
        r = self.solo(0.5, [0.1,0.15], pv=[2000,0], export=[0.3,0.05])
        self.assertEqual(r["slot_energy_kwh"], {1:0.5})

    def test_single_point_three_days_fit_and_meet_target(self):
        r = self.solo(48, [0.2]*288, pv=[1200]*288)
        self.assertEqual(r["status"], "ready")
        self.assertAlmostEqual(r["planned_kwh"], 48, places=5)

    def test_solar_and_equal_grid_prices_spread_observed_partial_quarter_session(self):
        pv = [2827, 2556, 2235, 1947, 1726, 1594, 1448, 1211, 823, 401, 124, 19, 0]
        required = 58*.31/.9 - 6.5
        p = self.solo(required, [.269646]*13, watts=7000, pv=pv, export=[.106617]*13, start=609)
        self.assertEqual(p["first_slot_windows"], [dict(start_ts=609, end_ts=900, amps=19)])
        self.assertAlmostEqual(p["planned_kwh"], required)
        for i in range(1, 13):
            self.assertTrue(19*.0575-1e-8 <= p["slot_energy_kwh"][i] <= 20*.0575+1e-8)
        self.assertGreater(p["solar_kwh"], 3.7)

    def test_peak_grid_uses_active_rate_even_in_a_short_window(self):
        r = self.solo(.1, [.2], pv=[300])
        self.assertAlmostEqual(r["peak_grid_kw"], 1.08)
        p = self.plan([point("a",1.5,900,6),point("b",1.5,900,6)],
                      [slot(pv=6000)], cap=12)["points"]
        self.assertEqual(sorted(x["peak_grid_kw"] for x in p.values()), [0,6])

    def test_two_slot_trap_in_both_plug_orders(self):
        slots = [slot(), slot(900, 1800, price=0.4)]
        early, late = point("primary", 2.5, 900), point("secondary", 2.5, 1800)
        for points in ([early, late], [late, early]):
            plans = self.plan(points, slots)["points"]
            self.assertEqual((plans["primary"]["status"], plans["secondary"]["status"]), ("ready", "ready"))
            self.assertEqual((plans["primary"]["slot_kwh"], plans["secondary"]["slot_kwh"]), (2.5, 0))
            self.assertIsNone(plans["primary"]["next_slot_start_ts"])
            self.assertEqual(plans["secondary"]["next_slot_start_ts"], 900)
            self.assertAlmostEqual(plans["secondary"]["cost_eur"], 1)

    def test_repair_uses_simultaneous_minima_instead_of_fixed_cheap_plan(self):
        # Exclusive full-rate A in half a slot would leave only 1.25 kWh for B.
        # A at 6 A and B at 6 A together throughout the slot meets both deadlines.
        plans = self.plan([point("a", 1.5, 900, 12), point("b", 1.5, 900, 12)], cap=12)["points"]
        for p in plans.values():
            self.assertEqual((p["status"], p["floor_a"], p["planned_kwh"]), ("ready", 6, 1.5))

    def test_repair_prefers_later_conflict_free_slot_to_cheap_slot(self):
        slots = [slot(), slot(900, 1800, price=0.4)]
        # A can only be served before 1350. B's low point maximum requires both
        # slots. To meet both, A must leave B simultaneous capacity in slot 0.
        plans = self.plan([point("a", 2.25, 1350, 12), point("b", 3, 1800, 6)], slots, cap=12)["points"]
        self.assertEqual([p["status"] for p in plans.values()], ["ready", "ready"])
        self.assertEqual(plans["b"]["slot_kwh"], 1.5)

    def test_balance_protects_achievable_target_before_best_effort(self):
        small = point("later", 1.5, 900)
        plans = self.plan([point("early", 10, 450), small])["points"]
        self.assertEqual(plans["later"]["status"], "ready")
        self.assertEqual(plans["early"]["status"], "infeasible")
        self.assertAlmostEqual(plans["early"]["planned_kwh"], 1)

    def test_priority_gets_contested_cheap_slot_but_idle_priority_reserves_nothing(self):
        slots = [slot(), slot(900, 1800, price=0.4)]
        plans = self.plan([point("short", 2.5, 900), point("long", 2.5, 1800)], slots, priority="long")["points"]
        self.assertEqual((plans["short"]["status"], plans["long"]["floor_a"]), ("infeasible", 10))
        for n in ([], [point("long", 0, 1800)]):
            plans = self.plan([point("short", 2.5, 900), *n], slots, priority="long")["points"]
            self.assertEqual(plans["short"]["floor_a"], 10)
            if n:
                self.assertEqual(plans["long"]["status"], "target_met")

    def test_shared_solar_and_amp_cap_accounted_once_across_different_profiles(self):
        plans = self.plan([point("a", 1.5, 900, 6), point("b", 3, 900, 6, 2000)],
                          [slot(pv=9000, price=0.3)], cap=12)["points"]
        self.assertEqual(sum(p["floor_a"] for p in plans.values()), 12)
        self.assertAlmostEqual(sum(p["solar_kwh"] for p in plans.values()), 2.25)
        self.assertAlmostEqual(sum(p["grid_kwh"] for p in plans.values()), 2.25)
        self.assertAlmostEqual(sum(p["cost_eur"] for p in plans.values()), 2.25 * 0.35)
        for p in plans.values():
            self.assertAlmostEqual(p["grid_cost_eur"], p["grid_kwh"] * 0.3)
            self.assertAlmostEqual(p["solar_cost_eur"], p["solar_kwh"] * 0.05)

    def test_solo_cost_components_use_each_quarters_signed_prices(self):
        p = self.solo(2.1, [0.2, -0.1], pv=[1000, 2000], export=[0.1, -0.2])
        self.assertEqual(p["status"], "infeasible")
        self.assertAlmostEqual(p["grid_cost_eur"], .75*.2 - .5*.1)
        self.assertAlmostEqual(p["solar_cost_eur"], .25*.1 - .5*.2)
        self.assertAlmostEqual(p["cost_eur"], p["grid_cost_eur"] + p["solar_cost_eur"])

    def test_priority_cannot_buy_cheap_grid_tranche_without_using_expensive_solar(self):
        slots = [slot(price=.1, pv=6000, export=.5), slot(900, 1800, price=.15)]
        plans = self.plan([point("a", 1.5, 1800, 12), point("b", 1, 1800, 12)],
                          slots, cap=12, priority="a")["points"]
        self.assertEqual(plans["a"]["slot_energy_kwh"], {1: 1.5})
        self.assertAlmostEqual(plans["a"]["grid_cost_eur"], 1.5*.15)
        self.assertEqual(plans["b"]["status"], "ready")

    def test_expensive_export_full_rate_turns_can_be_repaired_to_meet_both_targets(self):
        requests = [point("a", .345, 900, 10, 230), point("b", .805, 900, 10, 460)]
        for order in [requests, requests[::-1]]:
            plans = self.plan(order, [slot(pv=4500, export=.5)], cap=13)["points"]
            for key, amps in [("a", 6), ("b", 7)]:
                self.assertEqual(plans[key]["status"], "ready")
                self.assertEqual(plans[key]["first_slot_windows"], [dict(start_ts=0, end_ts=900, amps=amps)])
            self.assertAlmostEqual(sum(p["solar_kwh"] for p in plans.values()), 1.125)
            self.assertAlmostEqual(sum(p["grid_kwh"] for p in plans.values()), .025)

    def test_partial_interval_time_sharing_and_departure(self):
        plans = self.plan([point("a", 0.12, 340, 6), point("b", 0.24, 420, 6)],
                          [slot(180, 420)], cap=6)["points"]
        self.assertEqual(plans["a"]["first_slot_windows"], [dict(start_ts=180, end_ts=252, amps=6)])
        self.assertEqual(plans["b"]["floor_a"], 0)
        windows = plans["b"]["first_slot_windows"]
        self.assertGreaterEqual(windows[0]["start_ts"], 252)
        self.assertLessEqual(windows[-1]["end_ts"], 420)
        self.assertAlmostEqual(plans["b"]["planned_kwh"], 0.24)

    def test_next_quarter_preserves_timed_turns_and_partial_departures(self):
        requests = [point("a", .12, 1060, 6), point("b", .24, 1140, 6)]
        plans = self.plan(requests, [slot(870, 900, price=.4), slot(900, 1140)], cap=6)["points"]
        next_only = self.plan(requests, [slot(900, 1140)], cap=6)["points"]
        for key in ("a", "b"):
            self.assertEqual(plans[key]["first_slot_windows"], [])
            self.assertEqual(plans[key]["next_slot"], dict(
                windows=next_only[key]["first_slot_windows"], slot_kwh=next_only[key]["slot_kwh"]))

    def test_partial_slot_grants_respect_circuit_at_every_change_of_current(self):
        # A feasible witness: A alone for 200 s, then B alone for 500 s.
        for cap in [10, 12, 16]:
            with self.subTest(cap=cap):
                requests = [point("a", 9*460*200/3600000, 620, 9, 460),
                            point("b", 10*230*500/3600000, 900, 10, 230)]
                plans = self.plan(requests, [slot(200, 900, pv=2700)], cap=cap)["points"]
                windows = []
                for r in requests:
                    p = plans[r["key"]]
                    self.assertEqual(p["status"], "ready")
                    delivered = 0
                    last_end = 200
                    for w in p["first_slot_windows"]:
                        self.assertLessEqual(last_end, w["start_ts"])
                        self.assertLess(w["start_ts"], w["end_ts"])
                        self.assertLessEqual(w["end_ts"], r["departure_ts"])
                        self.assertTrue(6 <= w["amps"] <= r["max_a"])
                        delivered += (w["end_ts"]-w["start_ts"]) * w["amps"] * r["watts_per_amp"] / 3600000
                        windows.append(w)
                        last_end = w["end_ts"]
                    self.assertAlmostEqual(delivered, r["required_kwh"])
                for ts in {w["start_ts"] for w in windows}:
                    self.assertLessEqual(sum(w["amps"] for w in windows if w["start_ts"] <= ts < w["end_ts"]), cap)

    def test_priority_catch_up_uses_adjacent_whole_amps_not_full_swaps(self):
        # Live 2026-12-02: a priority car drawing slightly under its 6 A plan was
        # repaid with short 26/6 <-> 6/26 swaps on every replan.
        slots = [slot(1200, 1800), slot(1800, 2700), slot(2700, 3600)] + \
                [slot(3600+i*900, 4500+i*900, price=0.3) for i in range(8)]
        need = 6*230*2400/3600000 + 0.005
        plans = self.plan([point("primary", 15, 10800, 30, 230), point("secondary", need, 3600, 30, 230)],
                          slots, cap=32, priority="secondary")["points"]
        self.assertEqual([w["amps"] for w in plans["secondary"]["first_slot_windows"]], [7, 6])
        self.assertEqual([w["amps"] for w in plans["primary"]["first_slot_windows"]], [25, 26])
        self.assertAlmostEqual(plans["secondary"]["planned_kwh"], need)

    def test_both_impossible_share_circuit(self):
        plans = self.plan([point("a", 4, 900), point("b", 6, 900)])["points"]
        for p in plans.values():
            self.assertEqual(p["status"], "infeasible")
            self.assertAlmostEqual(p["planned_kwh"], 1.25)

    def test_forecast_solar_changes_preferred_slot(self):
        slots = [slot(), slot(900, 1800, price=0.4, pv=10000)]
        plan = self.plan([point("a", 2.5, 1800)], slots)["points"]["a"]
        self.assertEqual(plan["slot_kwh"], 0)
        self.assertAlmostEqual(plan["cost_eur"], 2.5 * 0.05)

    def test_solar_tranche_used_without_buying_expensive_grid(self):
        slots = [slot(pv=6000, price=0.6), slot(900, 1800, price=0.2)]
        for points in ([point("primary", 2.5, 1800)],
                       [point("primary", 2.5, 1800), point("secondary", 0, 900)]):
            plan = self.plan(points, slots)["points"]["primary"]
            self.assertEqual((plan["floor_a"], plan["slot_kwh"]), (6, 1.5))
            self.assertAlmostEqual(plan["cost_eur"], 1.5 * 0.05 + 0.2)

    def test_many_points_share_only_the_remaining_capacity_and_solar(self):
        points = [point(key, 1.5, 900, 6) for key in ("primary", "secondary", "annex", "guest")]
        plans = self.plan(points, [slot(pv=12000)], cap=18, priority="guest")["points"]
        self.assertEqual(plans["guest"]["status"], "ready")
        self.assertAlmostEqual(sum(p["planned_kwh"] for p in plans.values()), 4.5)
        self.assertAlmostEqual(sum(p["solar_kwh"] for p in plans.values()), 3)
        self.assertAlmostEqual(sum(p["grid_kwh"] for p in plans.values()), 1.5)
        self.assertEqual(sum(p["floor_a"] for p in plans.values()), 18)

    def test_idle_priority_does_not_disable_balanced_repair_for_active_pair(self):
        slots = [slot(), slot(900, 1800, price=0.4)]
        plans = self.plan([point("visitor", 0, 900), point("primary", 2.25, 1350, 12),
                           point("secondary", 3, 1800, 6)], slots, cap=12, priority="visitor")["points"]
        self.assertEqual((plans["primary"]["status"], plans["secondary"]["status"]), ("ready", "ready"))
        self.assertEqual(plans["visitor"]["first_slot_windows"], [])

    def test_below_minimum_headroom_is_not_promised(self):
        plan = self.plan([point("primary", 0.1, 900)], cap=5)["points"]["primary"]
        self.assertEqual((plan["status"], plan["first_slot_windows"], plan["slot_kwh"]), ("infeasible", [], 0))

    def test_invalid_or_incomplete_inputs_return_no_plan(self):
        a = point("a", 1, 900)
        for kwargs in (dict(points=[a, a]), dict(points=[a], cap=-1), dict(points=[a], minimum=0),
                       dict(points=[a], slots=[]), dict(points=[a], slots=[slot(end=800)]),
                       dict(points=[a], slots=[slot(), slot(899, 1800)]), dict(points=[{}]),
                       dict(points=[a | {"watts_per_amp": float("nan")}]),
                       dict(points=[a | {"required_kwh": True}])):
            with self.subTest(kwargs=kwargs):
                result = self.plan(**kwargs)
                self.assertEqual((result["status"], result["points"]), ("unavailable", {}))
                self.assertTrue(result["errors"])

    def test_three_day_output_stays_bounded(self):
        slots = [slot(i*900, (i+1)*900) for i in range(288)]
        plans = self.plan([point("a", 1000, slots[-1]["end_ts"]), point("b", 1000, slots[-1]["end_ts"])],
                          slots)["points"]
        self.assertAlmostEqual(sum(p["planned_kwh"] for p in plans.values()), 720)


if __name__ == "__main__":
    unittest.main()
