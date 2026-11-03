#!/usr/bin/env python3
"""Read-only inventory before configuring the LCD as a DRM desktop output.

Run on the target Pi. JSON goes to stdout. No root privileges, package installs,
GPIO requests, module loads, boot edits, or Wayland output changes are made.
"""

import argparse
import glob
import json
import os
from pathlib import Path
import platform
import sys

from collect_env import collect, command, node_info, read_text


def file_info(path):
    path = Path(path)
    try:
        info = path.stat()
        return {"path": str(path), "exists": True, "size_bytes": info.st_size,
                "readable": os.access(path, os.R_OK)}
    except FileNotFoundError:
        return {"path": str(path), "exists": False}
    except OSError as exc:
        return {"path": str(path), "error": str(exc)}


def spi_bindings():
    devices = []
    for name in sorted(glob.glob("/sys/bus/spi/devices/spi*")):
        device = Path(name)
        driver = device / "driver"
        devices.append({"device": device.name,
                        "driver": driver.resolve().name if driver.is_symlink() else None,
                        "modalias": read_text(device / "modalias")})
    return devices


def collect_desktop():
    report = collect()
    report["stage"] = "V06_preflight"
    report["scope"] = "Read-only desktop preflight; not a DRM or desktop function pass."
    report["boot_config_full"] = {
        path: read_text(path, limit=64000) for path in
        ["/boot/firmware/config.txt", "/boot/config.txt"] if Path(path).is_file()}
    report["mipi_dbi_overlay_files"] = [file_info(path) for path in
        ["/boot/firmware/overlays/mipi-dbi-spi.dtbo", "/boot/overlays/mipi-dbi-spi.dtbo"]]
    report["mipi_dbi_overlay_help"] = command(["dtoverlay", "-h", "mipi-dbi-spi"])
    report["existing_panel_firmware"] = [file_info(path) for path in
        ["/lib/firmware/panel.bin", "/lib/firmware/lb020-st7789p3.bin"]]
    report["spi_driver_bindings"] = spi_bindings()
    report["drm_card_drivers"] = []
    for path in sorted(glob.glob("/sys/class/drm/card*")):
        card = Path(path)
        if not card.name[4:].isdigit():
            continue
        driver = card / "device" / "driver"
        report["drm_card_drivers"].append({"card": card.name,
            "driver": driver.resolve().name if driver.is_symlink() else None})
    report["trial_resources"] = [file_info(path) for path in [
        f"/boot/initrd.img-{platform.release()}", "/boot/firmware/initramfs_2712",
        "/etc/initramfs-tools/hooks/lb020-panel", "/boot/firmware/lb020-drm-state.json"]]
    report["kernel_display_log"] = command([
        "journalctl", "-k", "-b", "--no-pager", "-n", "200",
        "--grep=drm|mipi|spi0|lb020|lafvin|firmware"])
    report["wayland_sockets"] = node_info(f"/run/user/{os.getuid()}/wayland-*")
    report["desktop_tool_packages"] = command([
        "dpkg-query", "-W", "-f=${Package}\t${Version}\t${Architecture}\n",
        "wlr-randr", "wayland-utils", "libdrm-tests", "wl-mirror", "kanshi", "wf-panel-pi"])
    config_directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    report["desktop_user_configuration"] = {
        "directory": str(config_directory),
        "files": [{**file_info(path), "content": read_text(path, limit=32000)} for path in
                  (config_directory / "kanshi/config", config_directory / "wf-panel-pi.ini")],
    }
    if os.environ.get("WAYLAND_DISPLAY"):
        report["invoking_wayland_outputs"] = command(["wlr-randr"])
    else:
        report["invoking_wayland_outputs"] = {
            "not_run": "This shell has no WAYLAND_DISPLAY; see the seat0 session inventory."}
    report["interpretation_notes"].extend([
        "Full boot config is limited to 64000 characters per file; include directives are not expanded.",
        "Review include files and conditional sections before changing boot configuration.",
        "Missing optional tools are inventory results, not a hardware failure.",
        "A disconnected HDMI connector has no active physical source to mirror.",
        "Do not overwrite an existing panel firmware file without checking its owner and taking a backup.",
        "A future panel driver will own SPI0 CE0 and LCD control GPIO; stop direct-display scripts first.",
        "A DRM connector alone does not prove that labwc can render the desktop on this panel.",
    ])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    if platform.system() != "Linux":
        parser.error("Run this collector on the target Raspberry Pi Linux system.")
    json.dump(collect_desktop(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
