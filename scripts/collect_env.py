#!/usr/bin/env python3
"""Read-only environment collection for Raspberry Pi LCD HAT validation.

Uses only the Python 3 standard library. It does not install packages, load
modules, request GPIO lines, change configuration, or contact the network.
"""

import argparse
import datetime
import glob
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys


def read_text(path, limit=16000):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[:limit].strip("\x00\n ")
    except OSError as exc:
        return {"unavailable": str(exc)}


def command(argv, limit=16000):
    if not shutil.which(argv[0]):
        return {"available": False}
    try:
        result = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=5)
        return {"available": True, "returncode": result.returncode,
                "stdout": result.stdout[:limit].strip(), "stderr": result.stderr[:limit].strip()}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": True, "error": str(exc)}


def node_info(pattern):
    return [{"path": p, "readable": os.access(p, os.R_OK),
             "writable": os.access(p, os.W_OK)} for p in sorted(glob.glob(pattern))]


def collect():
    memory = read_text("/proc/meminfo")
    if isinstance(memory, str):
        memory = "\n".join(line for line in memory.splitlines()
                           if line.split(":", 1)[0] in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"})
    boot_config = {}
    for path in ["/boot/firmware/config.txt", "/boot/config.txt"]:
        if Path(path).exists():
            content = read_text(path)
            if isinstance(content, str):
                boot_config[path] = [line.strip() for line in content.splitlines()
                                     if line.strip().startswith(("[", "dtparam=", "dtoverlay=", "include "))]
            else:
                boot_config[path] = content
    connectors = []
    for status_path in sorted(glob.glob("/sys/class/drm/card*-*/status")):
        connector = Path(status_path).parent
        connectors.append({"name": connector.name, "status": read_text(status_path),
                           "modes": read_text(connector / "modes")})
    sessions = []
    seat = command(["loginctl", "show-seat", "seat0", "--property=Sessions", "--value"])
    if seat.get("returncode") == 0:
        for session_id in seat.get("stdout", "").split()[:8]:
            sessions.append(command(["loginctl", "show-session", session_id,
                                     "--property=Type", "--property=Class", "--property=Active",
                                     "--property=Remote", "--property=State"]))
    packages = ["python3", "python3-spidev", "python3-lgpio", "python3-libgpiod", "gpiod",
                "libgpiod2", "libgpiod3", "libevdev2", "python3-evdev", "labwc", "wayfire",
                "xserver-xorg-core", "wl-mirror"]
    return {
        "schema_version": 1,
        "collected_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "scope": "Environment inventory only; not a hardware function test or compatibility pass.",
        "model": read_text("/proc/device-tree/model"),
        "os_release": read_text("/etc/os-release"),
        "kernel": platform.release(), "kernel_machine": platform.machine(),
        "userspace_architecture": command(["dpkg", "--print-architecture"]),
        "userspace_bits": command(["getconf", "LONG_BIT"]),
        "python": {"version": platform.python_version(), "process_bits": struct.calcsize("P") * 8},
        "memory_kib": memory,
        "spi_nodes": node_info("/dev/spidev*"),
        "gpio_nodes": node_info("/dev/gpiochip*"),
        "gpio_controllers": command(["gpiodetect"]),
        "gpiod_tools_version": command(["gpiodetect", "--version"]),
        "drm_nodes": node_info("/dev/dri/*"), "drm_connectors": connectors,
        "uinput_nodes": node_info("/dev/uinput"),
        "module_availability": {name: command(["modinfo", "-F", "filename", name])
                                for name in ["panel_mipi_dbi", "uinput"]},
        "seat0_sessions": sessions,
        "invoking_session": {name: os.environ.get(name) for name in
                             ["XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY"]},
        "packages": command(["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Architecture}\n"] + packages),
        "boot_config_excerpt": boot_config,
        "interpretation_notes": [
            "An SSH shell's XDG_SESSION_TYPE does not identify the active local desktop.",
            "Missing device nodes may mean disabled SPI or an unloaded module, not unsupported hardware.",
            "A kernel display driver can own SPI without exposing a spidev node.",
            "A module may be built in; modinfo failure alone is not a compatibility failure.",
            "Boot excerpts retain conditional sections and include directives; they are not a resolved device tree.",
            "Package query can return nonzero when optional packages are absent. No packages are installed.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if platform.system() != "Linux":
        parser.error("Run this collector on the target Raspberry Pi Linux system.")
    json.dump(collect(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
