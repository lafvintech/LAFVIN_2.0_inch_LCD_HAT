from dataclasses import replace
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020.mouse import PointerState
from lb020 import runtime
from fakes import FakeEvdev
from test_runtime_modules import FakeGPIO


def move_for(pointer, direction, duration, interval=0.05):
    totals = {"REL_X": 0, "REL_Y": 0}
    for _ in range(round(duration / interval)):
        for kind, code, amount in pointer.step(direction, interval):
            if kind == "EV_REL":
                totals[code] += amount
    return totals


class AccelerationTests(unittest.TestCase):
    def test_short_hold_keeps_precise_base_speed(self):
        pointer = PointerState(100)
        self.assertEqual(move_for(pointer, {"JOY_RIGHT"}, 0.3), {"REL_X": 30, "REL_Y": 0})
        self.assertEqual(pointer.current_speed, 100)

    def test_continuous_hold_ramps_smoothly_and_stays_capped(self):
        pointer = PointerState(100)
        speeds = []
        for _ in range(80):
            pointer.step({"JOY_RIGHT"}, 0.05)
            speeds.append(pointer.current_speed)
        self.assertEqual(speeds[:6], [100] * 6)
        self.assertTrue(all(a <= b for a, b in zip(speeds, speeds[1:])))
        self.assertTrue(all(100 <= speed <= 300 for speed in speeds))
        self.assertEqual(speeds[-1], 300)
        self.assertLessEqual(pointer.held_seconds, 1.2)

    def test_release_stops_immediately_and_repress_starts_slow(self):
        pointer = PointerState(100)
        move_for(pointer, {"JOY_RIGHT"}, 2)
        self.assertEqual(pointer.step(set(), 0.005), [])
        self.assertEqual(pointer.held_seconds, 0)
        self.assertEqual(pointer.current_speed, 100)
        self.assertEqual(pointer.step({"JOY_RIGHT"}, 0.05), [("EV_REL", "REL_X", 5)])

    def test_reversal_turn_and_diagonal_change_reset_acceleration(self):
        for direction in ({"JOY_LEFT"}, {"JOY_UP"}, {"JOY_RIGHT", "JOY_UP"}):
            with self.subTest(direction=direction):
                pointer = PointerState(100)
                move_for(pointer, {"JOY_RIGHT"}, 2)
                events = pointer.step(direction, 0.05)
                self.assertEqual(pointer.current_speed, 100)
                self.assertAlmostEqual(pointer.held_seconds, 0.05)
                self.assertLessEqual(math.hypot(*(amount for _, _, amount in events)), 5)

    def test_accelerated_diagonal_keeps_same_total_speed(self):
        straight = move_for(PointerState(100), {"JOY_RIGHT"}, 2)
        diagonal = move_for(PointerState(100), {"JOY_RIGHT", "JOY_DOWN"}, 2)
        self.assertEqual(diagonal["REL_X"], diagonal["REL_Y"])
        self.assertAlmostEqual(math.hypot(*diagonal.values()), straight["REL_X"], delta=2)

    def test_click_and_drag_do_not_reset_direction_or_release_buttons(self):
        pointer = PointerState(100)
        move_for(pointer, {"JOY_RIGHT"}, 2)
        events = pointer.step({"JOY_RIGHT", "SW1/A"}, 0.05)
        self.assertEqual(events[0], ("EV_KEY", "BTN_LEFT", 1))
        self.assertEqual(pointer.current_speed, 300)
        events = pointer.step({"JOY_RIGHT", "SW1/A", "SW4/D", "SW5/KEY"}, 0.05)
        self.assertFalse(any(kind == "EV_KEY" for kind, _, _ in events))
        self.assertEqual(pointer.current_speed, 300)
        self.assertEqual(pointer.step(set(), 0.005), [("EV_KEY", "BTN_LEFT", 0)])

    def test_scheduling_stall_never_causes_catchup_jump_or_instant_acceleration(self):
        pointer = PointerState(100)
        self.assertEqual(pointer.step({"JOY_RIGHT"}, 10), [("EV_REL", "REL_X", 5)])
        self.assertEqual(pointer.current_speed, 100)
        move_for(pointer, {"JOY_RIGHT"}, 2)
        events = pointer.step({"JOY_RIGHT"}, 10)
        self.assertLessEqual(sum(abs(amount) for _, _, amount in events), 16)
        self.assertEqual(pointer.step({"JOY_LEFT"}, 10), [("EV_REL", "REL_X", -5)])
        for elapsed in (float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                pointer.step({"JOY_RIGHT"}, elapsed)

    def test_polling_interval_does_not_change_integrated_ramp_distance(self):
        coarse = move_for(PointerState(100), {"JOY_RIGHT"}, 2, 0.05)
        fine = move_for(PointerState(100), {"JOY_RIGHT"}, 2, 0.005)
        self.assertAlmostEqual(coarse["REL_X"], 445, delta=1)
        self.assertAlmostEqual(coarse["REL_X"], fine["REL_X"], delta=1)

    def test_acceleration_can_be_disabled(self):
        pointer = PointerState(100, acceleration_enabled=False)
        self.assertAlmostEqual(move_for(pointer, {"JOY_RIGHT"}, 2)["REL_X"], 200, delta=1)
        self.assertEqual(pointer.current_speed, 100)

    def test_motion_parameters_reject_invalid_values_before_gpio_access(self):
        for changes in ({"acceleration_enabled": 1}, {"acceleration_delay_seconds": -1},
                        {"acceleration_ramp_seconds": 0}, {"acceleration_ramp_seconds": float("nan")},
                        {"acceleration_max_multiplier": 10}, {"acceleration_max_multiplier": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(runtime.Settings(), **changes).validate()

    def test_legacy_configuration_keeps_custom_speed_and_uses_new_defaults(self):
        settings = {"schema_version": 1, "speed": 75, "exit_button": None}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.json"
            path.write_text(json.dumps(settings))
            loaded = runtime.Settings.load(path)
            self.assertEqual(loaded.speed, 75)
            self.assertTrue(loaded.acceleration_enabled)
            self.assertEqual(loaded.acceleration_max_multiplier, 3)
            settings["acceleration_enabled"] = False
            path.write_text(json.dumps(settings))
            self.assertFalse(runtime.Settings.load(path).acceleration_enabled)

    def test_unified_runtime_uses_configured_acceleration_and_still_cleans_up(self):
        distances = []
        for enabled in (False, True):
            now = [0.0]
            def sleep(interval):
                now[0] += interval
            gpio = FakeGPIO(lambda pin: int(not (pin == 26 and now[0] >= 1.1)))
            evdev = FakeEvdev()
            settings = runtime.Settings(acceleration_enabled=enabled, acceleration_delay_seconds=0,
                                        acceleration_ramp_seconds=0.1, acceleration_max_multiplier=2)
            result = runtime.run(ROOT / "config/board.json", settings, duration=1.8, backend=gpio,
                                 evdev=evdev, clock=lambda: now[0], sleep=sleep, ready=lambda: None)
            distances.append(result["mouse"]["relative_delta_sent"]["REL_X"])
            self.assertEqual(result["mouse"]["motion_settings"]["acceleration_enabled"], enabled)
            self.assertTrue(evdev.ui.closed)
            self.assertTrue(result["rgb_off_before_release"])
        self.assertGreater(distances[1], 1.5 * distances[0])


if __name__ == "__main__":
    unittest.main()
