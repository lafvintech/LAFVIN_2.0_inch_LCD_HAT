from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020 import mouse


class PointerTests(unittest.TestCase):
    def test_physical_directions_follow_desktop_axes_without_second_rotation(self):
        for name, expected in (("JOY_UP", ("REL_Y", -5)), ("JOY_DOWN", ("REL_Y", 5)),
                               ("JOY_LEFT", ("REL_X", -5)), ("JOY_RIGHT", ("REL_X", 5))):
            self.assertEqual(mouse.PointerState(100).step({name}, 0.05), [("EV_REL", *expected)])

    def test_opposite_directions_cancel(self):
        self.assertEqual(mouse.PointerState(100).step({"JOY_UP", "JOY_DOWN", "JOY_LEFT", "JOY_RIGHT"}, 0.05), [])

    def test_diagonal_speed_is_normalized(self):
        events = mouse.PointerState(100).step({"JOY_UP", "JOY_RIGHT"}, 0.05)
        self.assertEqual(events, [("EV_REL", "REL_X", 3), ("EV_REL", "REL_Y", -3)])

    def test_fractional_motion_accumulates_but_stops_and_reverses_cleanly(self):
        pointer = mouse.PointerState(100)
        self.assertEqual(pointer.step({"JOY_RIGHT"}, 0.005), [])
        self.assertEqual(pointer.step(set(), 0.005), [])
        self.assertEqual(pointer.step({"JOY_LEFT"}, 0.005), [])
        self.assertEqual(pointer.step({"JOY_LEFT"}, 0.005), [("EV_REL", "REL_X", -1)])

    def test_long_stall_does_not_cause_a_large_jump(self):
        self.assertEqual(mouse.PointerState(100).step({"JOY_RIGHT"}, 10), [("EV_REL", "REL_X", 5)])

    def test_left_button_aliases_share_one_press_until_both_are_released(self):
        pointer = mouse.PointerState(100)
        self.assertEqual(pointer.step({"SW1/A"}, 0), [("EV_KEY", "BTN_LEFT", 1)])
        self.assertEqual(pointer.step({"SW1/A", "JOY_CENTER"}, 0), [])
        self.assertEqual(pointer.step({"JOY_CENTER"}, 0), [])
        self.assertEqual(pointer.step(set(), 0), [("EV_KEY", "BTN_LEFT", 0)])

    def test_drag_has_button_down_before_motion_and_release_afterward(self):
        pointer = mouse.PointerState(100)
        self.assertEqual(pointer.step({"SW1/A", "JOY_RIGHT"}, 0.05),
                         [("EV_KEY", "BTN_LEFT", 1), ("EV_REL", "REL_X", 5)])
        self.assertEqual(pointer.step({"SW1/A"}, 0.05), [])
        self.assertEqual(pointer.step(set(), 0.05), [("EV_KEY", "BTN_LEFT", 0)])
