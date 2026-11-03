from enum import Enum
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020.gpio import GPIOBackend


class Value(Enum):
    INACTIVE = 0
    ACTIVE = 1


LINE = SimpleNamespace(Value=Value, Direction=SimpleNamespace(INPUT="in", OUTPUT="out"),
                       Bias=SimpleNamespace(PULL_UP="pull-up"))


class Bulk:
    def __init__(self):
        self.released = False
        self.writes = []
        self.options = None

    def request(self, **kwargs):
        self.options = kwargs

    def get_values(self, *args):
        return [0, 1]

    def set_values(self, values):
        self.writes.append(values)

    def release(self):
        self.released = True


class Chip:
    def __init__(self, path):
        self.path, self.closed = path, False
        self.bulk = Bulk()

    def label(self):
        return "pinctrl-bcm2835"

    def num_lines(self):
        return 54

    def get_line(self, pin):
        return SimpleNamespace(name=lambda: f"GPIO{pin}", is_used=lambda: False, consumer=lambda: None)

    def get_lines(self, pins):
        return self.bulk

    def close(self):
        self.closed = True


class GPIOCompatibilityTests(unittest.TestCase):
    def test_v1_discovers_header_and_uses_bulk_pullups_and_off_levels(self):
        chips = []
        def make_chip(path):
            chip = Chip(path)
            chips.append(chip)
            return chip
        module = SimpleNamespace(Chip=make_chip, LINE_REQ_FLAG_BIAS_PULL_UP=32,
                                  LINE_REQ_DIR_IN=2, LINE_REQ_DIR_OUT=3)
        backend = GPIOBackend(module)
        self.assertEqual(backend.discover([5, 6], paths=["/dev/gpiochip0"]),
                         ("/dev/gpiochip0", "pinctrl-bcm2835"))
        with backend.request("/dev/gpiochip0", [5, 6]) as lines:
            self.assertEqual(lines.read(), [0, 1])
        self.assertEqual(chips[-1].bulk.options["flags"], 32)
        with backend.request("/dev/gpiochip0", [12, 18], output=True) as lines:
            lines.write([0, 1])
        self.assertEqual(chips[-1].bulk.options["default_vals"], [1, 1])
        self.assertEqual(chips[-1].bulk.writes[-1], [1, 1])
        self.assertTrue(all(c.closed for c in chips))

    def test_v2_physical_values_and_output_cleanup(self):
        request = Bulk()
        request.get_values = lambda pins: [Value.INACTIVE, Value.ACTIVE]
        module = SimpleNamespace(request_lines=lambda *args, **kwargs: request, LineSettings=SimpleNamespace)
        backend = GPIOBackend(module, LINE)
        with backend.request("/dev/gpiochip0", [12, 18], output=True) as lines:
            self.assertEqual(lines.read(), [0, 1])
            lines.write([0, 1])
        self.assertEqual(request.writes[-1], {12: Value.ACTIVE, 18: Value.ACTIVE})
        self.assertTrue(request.released)

    def test_failed_v1_request_does_not_write_unowned_outputs(self):
        chip = Chip("/dev/fake")
        def fail(**kwargs):
            raise OSError("busy")
        chip.bulk.request = fail
        module = SimpleNamespace(Chip=lambda _: chip, LINE_REQ_FLAG_BIAS_PULL_UP=32,
                                  LINE_REQ_DIR_IN=2, LINE_REQ_DIR_OUT=3)
        with self.assertRaises(OSError):
            with GPIOBackend(module).request("/dev/fake", [12, 18], output=True):
                pass
        self.assertEqual(chip.bulk.writes, [])
        self.assertFalse(chip.bulk.released)
        self.assertTrue(chip.closed)

    def test_unknown_controller_is_not_selected(self):
        chip = Chip("/dev/fake")
        chip.label = lambda: "unrelated-expander"
        module = SimpleNamespace(Chip=lambda _: chip, LINE_REQ_FLAG_BIAS_PULL_UP=32)
        with self.assertRaises(RuntimeError):
            GPIOBackend(module).discover([5], paths=["/dev/fake"])
        self.assertTrue(chip.closed)


if __name__ == "__main__":
    unittest.main()
