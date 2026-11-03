"""User commands; checking/status never allocates GPIO or injects input."""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from .board import load_specs, locate_profile
from .gpio import GPIOBackend
from .platform_info import command
from .runtime import Settings, run
from . import COMMAND, SERVICE

ROOT = Path(__file__).resolve().parents[1]


def default_runtime():
    installed = Path("/etc/lb020/runtime.json")
    return installed if installed.is_file() else ROOT / "config/runtime.json"


def stop_signal(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(prog=COMMAND, description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "run"):
        action = sub.add_parser(name)
        action.add_argument("--config")
        action.add_argument("--runtime-config", default=str(default_runtime()))
    running = sub.choices["run"]
    running.add_argument("--duration", type=float, default=0)
    running.add_argument("--rgb-mode", choices=("off", "activity", "cycle"))
    running.add_argument("--no-mouse", action="store_true")
    running.add_argument("--no-acceleration", action="store_true", help="use constant pointer speed for this run")
    running.add_argument("--report")
    sub.add_parser("status")
    mode = sub.add_parser("mode", help="save the next-boot hat or normal display mode")
    mode.add_argument("target", choices=("normal", "hat"))
    mode.add_argument("--check", action="store_true", help="read-only switch preview")
    mode.add_argument("--user", help="desktop user; normally taken from SUDO_USER")
    mode.add_argument("--user-config", help="desktop user's original XDG config directory")
    args = parser.parse_args(argv)
    report = {}
    exit_code = 0
    try:
        if args.command == "mode":
            from . import modes
            return modes.main(args)
        if args.command == "status":
            panel_state = Path("/boot/firmware/lb020-drm-state.json")
            saved = json.loads(panel_state.read_text()) if panel_state.is_file() else None
            print(json.dumps({"service_name": SERVICE, "service": command(["systemctl", "show", SERVICE,
                "--property=ActiveState,SubState,Result,User,MainPID"]),
                "display_driver": (os.path.realpath("/sys/bus/spi/devices/spi0.0/driver")
                    if Path("/sys/bus/spi/devices/spi0.0/driver").is_symlink() else None),
                "install_state_present": Path("/var/lib/lb020-install/state.json").is_file(),
                "configured_mode": saved.get("display_mode", "hat") if saved else None,
                "mode_applies_after_reboot": True}, indent=2))
            return 0
        settings = Settings.load(args.runtime_config)
        installed_board = Path("/etc/lb020/board.json")
        board = locate_profile(args.config or (str(installed_board) if installed_board.is_file() else None))
        if args.command == "check":
            inputs, rgb, _ = load_specs(board)
            backend = GPIOBackend()
            pins = [item["bcm"] for item in inputs] + (list(rgb.values()) if settings.rgb_mode != "off" else [])
            chip, label = backend.discover(pins)
            if settings.mouse_enabled:
                import evdev
                if not os.access("/dev/uinput", os.R_OK | os.W_OK):
                    raise ValueError("uinput is unavailable to this user; use the installed service or sudo for diagnostics")
            print(json.dumps({"gpio": chip, "label": label, "api": backend.version,
                              "mouse": settings.mouse_enabled, "rgb": settings.rgb_mode,
                              "hardware_requested": False}, indent=2))
            return 0
        if args.rgb_mode:
            settings = replace(settings, rgb_mode=args.rgb_mode)
        if args.no_mouse:
            settings = replace(settings, mouse_enabled=False)
        if args.no_acceleration:
            settings = replace(settings, acceleration_enabled=False)
        previous = signal.signal(signal.SIGTERM, stop_signal)
        try:
            run(board, settings, args.duration, report)
        finally:
            signal.signal(signal.SIGTERM, previous)
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        report.setdefault("error", str(exc))
        exit_code = 1
    finally:
        if args.command == "run" and args.report:
            from .display_setup import atomic_write
            try:
                path = Path(args.report)
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
            except OSError as exc:
                print(f"Cannot save report: {exc}", file=sys.stderr)
                exit_code = 1
    return exit_code
