"""Relative pointer state and uinput lifecycle; no GPIO ownership."""
from contextlib import contextmanager
import math
from . import PRODUCT_NAME

BUTTON_INPUTS = {"BTN_LEFT": {"SW1/A", "JOY_CENTER"},
                 "BTN_RIGHT": {"SW2/B"}, "BTN_MIDDLE": {"SW3/C"}}


def validate_motion_settings(speed, acceleration_enabled, acceleration_delay_seconds,
                             acceleration_ramp_seconds, acceleration_max_multiplier):
    if type(acceleration_enabled) is not bool:
        raise ValueError("acceleration_enabled must be a boolean")
    for name, value, minimum, maximum in (
            ("speed", speed, 10, 1000),
            ("acceleration_delay_seconds", acceleration_delay_seconds, 0, 5),
            ("acceleration_ramp_seconds", acceleration_ramp_seconds, 0.05, 5),
            ("acceleration_max_multiplier", acceleration_max_multiplier, 1, 5)):
        if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"Invalid {name}")


class PointerState:
    """Coalesce buttons and ramp motion only while the full direction is held."""
    def __init__(self, speed, *, acceleration_enabled=True, acceleration_delay_seconds=0.35,
                 acceleration_ramp_seconds=0.85, acceleration_max_multiplier=3):
        validate_motion_settings(speed, acceleration_enabled, acceleration_delay_seconds,
                                 acceleration_ramp_seconds, acceleration_max_multiplier)
        self.speed = speed
        self.acceleration_enabled = acceleration_enabled
        self.acceleration_delay_seconds = acceleration_delay_seconds
        self.acceleration_ramp_seconds = acceleration_ramp_seconds
        self.acceleration_max_multiplier = acceleration_max_multiplier
        self.buttons = set()
        self.direction = [0, 0]
        self.fraction = [0.0, 0.0]
        self.held_seconds = 0.0
        self.current_speed = speed

    def _distance(self, held):
        """Integral of the speed ramp, so polling frequency does not change it."""
        if not self.acceleration_enabled:
            return self.speed * held
        ramp = min(max(held - self.acceleration_delay_seconds, 0), self.acceleration_ramp_seconds)
        capped = max(held - self.acceleration_delay_seconds - self.acceleration_ramp_seconds, 0)
        extra = ramp * ramp / (2 * self.acceleration_ramp_seconds) + capped
        return self.speed * (held + (self.acceleration_max_multiplier - 1) * extra)

    def step(self, pressed, elapsed):
        if not math.isfinite(elapsed):
            raise ValueError("Motion elapsed time must be finite")
        events = []
        desired = {button for button, sources in BUTTON_INPUTS.items() if sources & pressed}
        for button in BUTTON_INPUTS:
            if (button in desired) != (button in self.buttons):
                events.append(("EV_KEY", button, int(button in desired)))
        self.buttons = desired
        direction = [int("JOY_RIGHT" in pressed) - int("JOY_LEFT" in pressed),
                     int("JOY_DOWN" in pressed) - int("JOY_UP" in pressed)]
        length = math.hypot(*direction)
        interval = min(max(elapsed, 0), 0.05)  # No catch-up jump after a stalled iteration.
        if direction != self.direction or not length:
            self.held_seconds = 0.0
            self.fraction = [0.0, 0.0]
        self.direction = direction
        self.current_speed = self.speed
        distance = 0.0
        if length:
            following = self.held_seconds + interval
            distance = self._distance(following) - self._distance(self.held_seconds)
            # Keep arithmetic bounded after reaching full speed on long runs.
            self.held_seconds = min(following, self.acceleration_delay_seconds + self.acceleration_ramp_seconds)
            if self.acceleration_enabled:
                progress = min(max((self.held_seconds - self.acceleration_delay_seconds)
                                   / self.acceleration_ramp_seconds, 0), 1)
                self.current_speed *= 1 + (self.acceleration_max_multiplier - 1) * progress
        for axis, code in enumerate(("REL_X", "REL_Y")):
            if length:
                self.fraction[axis] += direction[axis] / length * distance
            amount = math.trunc(self.fraction[axis])
            self.fraction[axis] -= amount
            if amount:
                events.append(("EV_REL", code, amount))
        return events

def emit_frame(ui, codes, events, result):
    if not events:
        return
    for kind, code, value in events:
        ui.write(getattr(codes, kind), getattr(codes, code), value)
        if kind == "EV_KEY":
            result["button_events"][code]["down" if value else "up"] += 1
            print(f"MOUSE {code} {'DOWN' if value else 'UP'}", flush=True)
        else:
            result["relative_delta_sent"][code] += value
            result["relative_events_sent"] += 1
    ui.syn()
    result["frames_sent"] += 1

@contextmanager
def virtual_mouse(evdev, result, sleep):
    codes = evdev.ecodes
    capabilities = {codes.EV_KEY: [getattr(codes, name) for name in BUTTON_INPUTS],
                    codes.EV_REL: [codes.REL_X, codes.REL_Y]}
    ui = evdev.UInput(capabilities, name=f"{PRODUCT_NAME} Mouse", phys="lafvin-lcd-hat/input0",
                      bustype=codes.BUS_VIRTUAL)
    result["virtual_device_created"] = True
    result["event_node"] = getattr(getattr(ui, "device", None), "path", None)
    try:
        sleep(1.0)  # Give udev/libinput time to discover this mouse.
        yield ui
    finally:
        errors = []
        try:
            for name in BUTTON_INPUTS:
                try:
                    ui.write(codes.EV_KEY, getattr(codes, name), 0)
                except Exception as exc:
                    errors.append(f"{name}: {exc}")
            try:
                ui.syn()
                sleep(0.05)
            except Exception as exc:
                errors.append(str(exc))
        finally:
            try:
                ui.close()
                result["virtual_device_context_closed"] = True
            except Exception as exc:
                errors.append(f"close: {exc}")
            result["all_button_releases_requested"] = not errors
            result["cleanup_errors"] = errors

def mouse_result(report):
    result = {"virtual_device_created": False, "virtual_device_context_closed": False,
              "frames_sent": 0, "relative_events_sent": 0,
              "relative_delta_sent": {"REL_X": 0, "REL_Y": 0},
              "button_events": {name: {"down": 0, "up": 0} for name in BUTTON_INPUTS},
              "all_button_releases_requested": False, "cleanup_errors": [], "stop_reason": None}
    report["mouse"] = result
    return result
