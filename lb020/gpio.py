import glob
from contextlib import contextmanager
import importlib
import os

def log(message):
    print(message, flush=True)

def find_header_chip(gpiod, control_pins):
    allowed = {"pinctrl-rp1", "pinctrl-bcm2711", "pinctrl-bcm2835"}
    candidates = []
    seen = set()
    for path in sorted(glob.glob("/dev/gpiochip*")):
        resolved = os.path.realpath(path)
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            with gpiod.Chip(path) as chip:
                info = chip.get_info()
                if info.label not in allowed:
                    continue
                if any(pin < 0 or pin >= info.num_lines for pin in control_pins):
                    raise RuntimeError(f"Control pin out of range on {path}.")
                for pin in control_pins:
                    line_info = chip.get_line_info(pin)
                    if line_info.used:
                        raise RuntimeError(f"GPIO{pin} is already used by {line_info.consumer!r}; stop its owner first.")
                    if line_info.name and line_info.name != f"GPIO{pin}":
                        raise RuntimeError(f"Unexpected line name at offset {pin}: {line_info.name!r}.")
                candidates.append((path, info.label))
        except OSError as exc:
            log(f"NOTE: cannot inspect {path}: {exc}")
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one accessible header GPIO controller, found {candidates!r}.")
    return candidates[0]


class GPIOBackend:
    """Physical-level GPIO interface for distro libgpiod v1 and v2 bindings."""
    def __init__(self, module=None, line=None):
        self.module = module if module is not None else importlib.import_module("gpiod")
        self.version = 2 if hasattr(self.module, "request_lines") else 1
        self.line = (line if line is not None else importlib.import_module("gpiod.line")) if self.version == 2 else None
        if self.version == 1 and not hasattr(self.module, "LINE_REQ_FLAG_BIAS_PULL_UP"):
            raise RuntimeError("libgpiod bindings must support input pull-ups (v1.6 or v2)")

    def discover(self, pins, require_free=True, paths=None):
        candidates = []
        seen = set()
        for path in sorted(paths if paths is not None else glob.glob("/dev/gpiochip*")):
            resolved = os.path.realpath(path)
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                chip = self.module.Chip(path)
            except OSError:
                continue
            try:
                info = chip.get_info() if self.version == 2 else None
                label = info.label if info else chip.label()
                if label not in {"pinctrl-rp1", "pinctrl-bcm2711", "pinctrl-bcm2835"}:
                    continue
                count = info.num_lines if info else chip.num_lines()
                for pin in pins:
                    if not 0 <= pin < count:
                        raise RuntimeError(f"GPIO{pin} is outside {path}")
                    details = chip.get_line_info(pin) if info else chip.get_line(pin)
                    name = details.name if info else details.name()
                    used = details.used if info else details.is_used()
                    consumer = details.consumer if info else details.consumer()
                    if name and name != f"GPIO{pin}":
                        raise RuntimeError(f"Unexpected header line GPIO{pin}: {name}")
                    if used and require_free:
                        raise RuntimeError(f"GPIO{pin} is busy: {consumer}; stop its owner first")
                candidates.append((path, label))
            finally:
                chip.close()
        if len(candidates) != 1:
            raise RuntimeError(f"Expected one header GPIO controller, found {candidates}")
        return candidates[0]

    @contextmanager
    def request(self, chip_path, pins, output=False):
        pins = list(pins)
        request = None
        chip = None
        acquired = False
        try:
            if self.version == 2:
                line = self.line
                setting = (self.module.LineSettings(direction=line.Direction.OUTPUT,
                           output_value=line.Value.ACTIVE) if output else
                           self.module.LineSettings(direction=line.Direction.INPUT, bias=line.Bias.PULL_UP))
                request = self.module.request_lines(chip_path, consumer="lb020-rgb" if output else "lb020-inputs",
                                                    config={pin: setting for pin in pins})
                acquired = True
            else:
                chip = self.module.Chip(chip_path)
                request = chip.get_lines(pins)
                options = {"consumer": "lb020-rgb" if output else "lb020-inputs",
                           "type": self.module.LINE_REQ_DIR_OUT if output else self.module.LINE_REQ_DIR_IN}
                if output:
                    options["default_vals"] = [1] * len(pins)  # common-anode OFF
                else:
                    options["flags"] = self.module.LINE_REQ_FLAG_BIAS_PULL_UP
                request.request(**options)
                acquired = True
            yield PhysicalLines(request, pins, self.line)
        finally:
            try:
                if acquired:
                    try:
                        if output:
                            PhysicalLines(request, pins, self.line).write([1] * len(pins))
                    finally:
                        request.release()
            finally:
                if chip is not None:
                    chip.close()


class PhysicalLines:
    def __init__(self, request, pins, line):
        self.request, self.pins, self.line = request, pins, line

    def read(self):
        values = self.request.get_values(self.pins) if self.line else self.request.get_values()
        if len(values) != len(self.pins):
            raise RuntimeError("Unexpected GPIO sample count")
        return [int(value == self.line.Value.ACTIVE) for value in values] if self.line else list(values)

    def write(self, levels):
        if len(levels) != len(self.pins) or any(value not in (0, 1) for value in levels):
            raise ValueError("GPIO write requires one physical 0/1 value per line")
        if self.line:
            self.request.set_values({pin: self.line.Value.ACTIVE if level else self.line.Value.INACTIVE
                                     for pin, level in zip(self.pins, levels)})
        else:
            self.request.set_values(levels)
