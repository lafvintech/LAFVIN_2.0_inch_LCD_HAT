"""Single-owner inputs with independent mouse and RGB consumers."""
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
import importlib
import json
import math
import os
from pathlib import Path
import socket
import time

from .board import load_specs
from .gpio import GPIOBackend
from .inputs import InputState
from .mouse import PointerState, emit_frame, mouse_result, validate_motion_settings, virtual_mouse
from .rgb import RGBController, RGB_SEQUENCE, activity_color


def notify_ready():
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as connection:
        connection.connect(address)
        connection.sendall(b"READY=1\nSTATUS=GPIO input, mouse and RGB ready")


@dataclass(frozen=True)
class Settings:
    schema_version: int = 1
    mouse_enabled: bool = True
    rgb_mode: str = "activity"
    speed: float = 100
    poll_ms: float = 5
    debounce_ms: float = 20
    exit_button: str | None = None
    acceleration_enabled: bool = True
    acceleration_delay_seconds: float = 0.35
    acceleration_ramp_seconds: float = 0.85
    acceleration_max_multiplier: float = 3

    def motion_options(self):
        return {name: getattr(self, name) for name in (
            "speed", "acceleration_enabled", "acceleration_delay_seconds",
            "acceleration_ramp_seconds", "acceleration_max_multiplier")}

    def validate(self):
        if type(self.schema_version) is not int or self.schema_version != 1 or type(self.mouse_enabled) is not bool:
            raise ValueError("Invalid runtime schema or mouse_enabled")
        validate_motion_settings(**self.motion_options())
        for name, minimum, maximum in (("poll_ms", 1, 50), ("debounce_ms", 0, 200)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
                raise ValueError(f"Invalid {name}")
        if self.rgb_mode not in {"off", "activity", "cycle"} or self.exit_button not in {"SW4/D", None}:
            raise ValueError("Invalid rgb_mode or exit_button")
        return self

    @classmethod
    def load(cls, path):
        try:
            return cls(**json.loads(Path(path).read_text(encoding="utf-8"))).validate()
        except TypeError as exc:
            raise ValueError("Unknown runtime configuration fields") from exc


def run(board_path, settings, duration=0, report=None, backend=None, evdev=None,
        clock=time.monotonic, sleep=time.sleep, ready=notify_ready):
    settings.validate()
    if type(duration) not in (int, float) or not math.isfinite(duration) or not 0 <= duration <= 86400:
        raise ValueError("duration must be 0..86400 seconds")
    inputs, rgb, config_hash = load_specs(board_path)
    if any(spec["active_low"] is None for spec in inputs):
        raise ValueError("Runtime requires verified input polarity")
    backend = backend if backend is not None else GPIOBackend()
    pins = [spec["bcm"] for spec in inputs]
    active_pins = pins + list(rgb.values()) if settings.rgb_mode != "off" else pins
    chip, label = backend.discover(active_pins)
    result = report if report is not None else {}
    result.update({"schema_version": 1, "started_at_utc": datetime.now(timezone.utc).isoformat(),
                   "config_sha256": config_hash, "gpio_controller": {"path": chip, "label": label},
                   "gpio_api": backend.version, "input_samples": 0, "input_events": 0,
                   "input_counts": {}, "rgb_updates": 0, "stop_reason": None,
                   "hardware_passed": None, "rgb_off_before_release": False})
    started = clock()
    try:
        with ExitStack() as stack:
            physical = stack.enter_context(backend.request(chip, pins))
            led = None
            if settings.rgb_mode != "off":
                outputs = stack.enter_context(backend.request(chip, list(rgb.values()), output=True))
                led = RGBController(outputs, rgb)
                def turn_off():
                    led.set(())
                    result["rgb_off_before_release"] = True
                stack.callback(turn_off)
            # Only mouse controls and an explicitly configured exit key block startup.
            guarded_inputs = {spec["name"] for spec in inputs} - {"SW5/KEY"}
            if settings.exit_button is None:
                guarded_inputs.discard("SW4/D")
            deadline = clock() + 10
            while True:
                initial = physical.read()
                if not settings.mouse_enabled or all(level == 1 for spec, level in zip(inputs, initial) if spec["name"] in guarded_inputs):
                    break
                if clock() >= deadline:
                    raise ValueError("Release joystick and buttons before starting the runtime")
                sleep(0.02)
            ui = None
            if settings.mouse_enabled:
                evdev = evdev if evdev is not None else importlib.import_module("evdev")
                ui = stack.enter_context(virtual_mouse(evdev, mouse_result(result), sleep))
                initial = physical.read()
                if any(level == 0 for spec, level in zip(inputs, initial) if spec["name"] in guarded_inputs):
                    raise ValueError("Release controls during mouse discovery and retry")
            state = InputState(inputs, initial, settings.debounce_ms / 1000)
            pointer = PointerState(**settings.motion_options())
            if ui is not None:
                result["mouse"]["motion_settings"] = settings.motion_options()
            result["input_counts"] = {tracker.spec["name"]: tracker.counts for tracker in state.trackers}
            started = previous = clock()
            if led is not None:
                led.set(())
            ready()
            stop_controls = "D/Ctrl+C" if settings.exit_button else "Ctrl+C/service stop"
            print(f"READY: mouse={settings.mouse_enabled}, RGB={settings.rgb_mode}; {stop_controls} stops.", flush=True)
            while True:
                now = clock()
                elapsed = now - started
                if duration and elapsed >= duration:
                    result["stop_reason"] = "duration_elapsed"
                    break
                pressed, events = state.update(physical.read(), elapsed)
                result["input_samples"] += 1
                result["input_events"] += len(events)
                if settings.exit_button and settings.exit_button in pressed:
                    result["stop_reason"] = "D_exit_button"
                    break
                if ui is not None:
                    emit_frame(ui, evdev.ecodes, pointer.step(pressed, now - previous), result["mouse"])
                if led is not None:
                    color = (RGB_SEQUENCE[int(elapsed / 2) % len(RGB_SEQUENCE)][1]
                             if settings.rgb_mode == "cycle" else activity_color(pressed))
                    before = led.previous
                    led.set(color)
                    result["rgb_updates"] += before != led.previous
                previous = now
                sleep(settings.poll_ms / 1000)
            if led is not None:
                led.set(())
                result["rgb_off_before_release"] = True
    except KeyboardInterrupt:
        result["stop_reason"] = "user_stop"
    except Exception as exc:
        result["stop_reason"] = "error"
        result["error"] = str(exc)
        raise
    finally:
        if "mouse" in result:
            result["mouse"]["stop_reason"] = result["stop_reason"]
        result["elapsed_seconds"] = round(clock() - started, 3)
        result["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    return result
