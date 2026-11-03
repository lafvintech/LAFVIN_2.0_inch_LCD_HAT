from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020 import runtime
from fakes import FakeEvdev


class FakeLines:
    def __init__(self, owner, pins, output):
        self.owner, self.pins, self.output = owner, pins, output
        self.writes = []
        self.closed = False

    def read(self):
        return [self.owner.read(pin) for pin in self.pins]

    def write(self, levels):
        self.writes.append(list(levels))


class FakeGPIO:
    version = 2
    def __init__(self, read):
        self.read = read
        self.requests = []

    def discover(self, pins):
        return "/dev/fake", "pinctrl-rp1"

    @contextmanager
    def request(self, chip, pins, output=False):
        resource = FakeLines(self, list(pins), output)
        self.requests.append(resource)
        try:
            yield resource
        finally:
            if output:
                resource.write([1] * len(pins))
            resource.closed = True


class CombinedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.evdev = FakeEvdev()
        self.ready_count = 0

    def sleep(self, duration):
        self.now += duration

    def ready(self):
        self.ready_count += 1

    def run_runtime(self, gpio, settings=None, report=None, duration=0.5):
        return runtime.run(ROOT / "config/board.json", settings or runtime.Settings(),
            duration, report, gpio, self.evdev, clock=lambda: self.now, sleep=self.sleep, ready=self.ready)

    def test_one_input_owner_drives_mouse_and_rgb_without_touching_lcd(self):
        def read(pin):
            active = (pin in (21, 26) and 1.10 <= self.now < 1.25) or (pin == 22 and 1.3 <= self.now < 1.4)
            return int(not active)
        gpio = FakeGPIO(read)
        result = self.run_runtime(gpio)
        self.assertEqual(self.ready_count, 1)
        self.assertEqual(len(gpio.requests), 2)
        self.assertEqual(set(gpio.requests[0].pins), {5, 6, 19, 26, 13, 21, 20, 16, 17, 22})
        self.assertEqual(set(gpio.requests[1].pins), {23, 12, 18})
        self.assertFalse({8, 10, 11, 24, 25, 27} & set(sum((r.pins for r in gpio.requests), [])))
        self.assertIn(("key", "left", 1), self.evdev.ui.events)
        self.assertTrue(any(kind == "rel" for kind, _, _ in self.evdev.ui.events))
        self.assertIn([1, 0, 1], gpio.requests[1].writes)  # green: mouse button
        self.assertIn([0, 1, 1], gpio.requests[1].writes)  # red: SW5
        self.assertTrue(all(r.closed for r in gpio.requests))
        self.assertTrue(result["rgb_off_before_release"])
        self.assertIsNone(result["hardware_passed"])

    def test_D_closes_virtual_mouse_and_turns_rgb_off(self):
        gpio = FakeGPIO(lambda pin: int(not (pin == 17 and self.now >= 1.10)))
        result = self.run_runtime(gpio, runtime.Settings(exit_button="SW4/D"))
        self.assertEqual(result["stop_reason"], "D_exit_button")
        self.assertTrue(self.evdev.ui.closed)
        self.assertTrue(result["mouse"]["all_button_releases_requested"])
        self.assertEqual(gpio.requests[1].writes[-1], [1, 1, 1])

    def test_D_and_SW5_are_independent_red_inputs_without_mouse_or_exit(self):
        for pin, name in ((17, "SW4/D"), (22, "SW5/KEY")):
            with self.subTest(name=name):
                self.setUp()
                gpio = FakeGPIO(lambda current: int(not (current == pin and 1.10 <= self.now < 1.25)))
                result = self.run_runtime(gpio)
                self.assertEqual(result["stop_reason"], "duration_elapsed")
                self.assertEqual(result["input_counts"][name]["presses"], 1)
                self.assertEqual(result["input_counts"][name]["releases"], 1)
                self.assertEqual(result["mouse"]["frames_sent"], 0)
                self.assertIn([0, 1, 1], gpio.requests[1].writes)
                self.assertEqual(gpio.requests[1].writes[-1], [1, 1, 1])

    def test_held_D_and_SW5_do_not_block_mouse_startup(self):
        for pins in ({17}, {22}, {17, 22}):
            with self.subTest(pins=pins):
                self.setUp()
                gpio = FakeGPIO(lambda pin: int(pin not in pins))
                result = self.run_runtime(gpio)
                self.assertEqual(self.ready_count, 1)
                self.assertEqual(self.evdev.created, 1)
                self.assertEqual(result["stop_reason"], "duration_elapsed")
                self.assertEqual(result["mouse"]["frames_sent"], 0)
                self.assertIn([0, 1, 1], gpio.requests[1].writes)

    def test_D_and_SW5_do_not_release_drag_and_take_red_priority(self):
        for reserved in (17, 22):
            with self.subTest(reserved=reserved):
                self.setUp()
                def read(pin):
                    return int(not ((pin == 21 and 1.10 <= self.now < 1.35)
                                    or (pin == reserved and 1.15 <= self.now < 1.25)))
                gpio = FakeGPIO(read)
                result = self.run_runtime(gpio)
                self.assertEqual(result["stop_reason"], "duration_elapsed")
                self.assertEqual(result["mouse"]["button_events"]["BTN_LEFT"]["down"], 1)
                self.assertEqual(result["mouse"]["button_events"]["BTN_LEFT"]["up"], 1)
                self.assertIn([1, 0, 1], gpio.requests[1].writes)
                self.assertIn([0, 1, 1], gpio.requests[1].writes)

    def test_exception_during_motion_still_cleans_up_every_resource(self):
        gpio = FakeGPIO(lambda pin: int(not (pin == 26 and self.now >= 1.10)))
        original = self.evdev.ui.write
        def fail(kind, code, value):
            if kind == "rel":
                raise OSError("simulated uinput failure")
            original(kind, code, value)
        self.evdev.ui.write = fail
        report = {}
        with self.assertRaises(OSError):
            self.run_runtime(gpio, report=report)
        self.assertTrue(self.evdev.ui.closed)
        self.assertTrue(all(r.closed for r in gpio.requests))
        self.assertTrue(report["rgb_off_before_release"])

    def test_keyboard_interrupt_releases_drag_and_rgb(self):
        gpio = FakeGPIO(lambda pin: int(not (pin == 21 and self.now >= 1.10)))
        original = self.evdev.ui.syn
        def interrupt():
            original()
            if self.evdev.ui.events[-1:] == [("key", "left", 1)]:
                raise KeyboardInterrupt
        self.evdev.ui.syn = interrupt
        result = self.run_runtime(gpio)
        self.assertEqual(result["stop_reason"], "user_stop")
        self.assertTrue(result["rgb_off_before_release"])
        self.assertTrue(self.evdev.ui.closed)

    def test_rgb_only_never_creates_uinput_and_off_never_requests_rgb(self):
        gpio = FakeGPIO(lambda pin: 1)
        self.run_runtime(gpio, runtime.Settings(mouse_enabled=False, rgb_mode="cycle"), duration=2.1)
        self.assertEqual(self.evdev.created, 0)
        self.assertIn([0, 1, 1], gpio.requests[1].writes)
        gpio = FakeGPIO(lambda pin: 1)
        self.run_runtime(gpio, runtime.Settings(rgb_mode="off"))
        self.assertEqual(len(gpio.requests), 1)

    def test_held_mouse_input_times_out_before_uinput_or_ready(self):
        gpio = FakeGPIO(lambda pin: int(pin != 21))
        with self.assertRaises(ValueError):
            self.run_runtime(gpio)
        self.assertEqual(self.evdev.created, 0)
        self.assertEqual(self.ready_count, 0)
        self.assertTrue(all(r.closed for r in gpio.requests))

    def test_rgb_only_can_start_with_button_held(self):
        gpio = FakeGPIO(lambda pin: int(pin != 21))
        result = self.run_runtime(gpio, runtime.Settings(mouse_enabled=False))
        self.assertEqual(result["stop_reason"], "duration_elapsed")
        self.assertEqual(self.evdev.created, 0)
        self.assertIn([1, 0, 1], gpio.requests[1].writes)

    def test_bad_settings_fail_before_gpio_access(self):
        for changes in ({"speed": float("nan")}, {"poll_ms": 0}, {"rgb_mode": "unknown"},
                        {"mouse_enabled": 1}, {"debounce_ms": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(runtime.Settings(), **changes).validate()


if __name__ == "__main__":
    unittest.main()
