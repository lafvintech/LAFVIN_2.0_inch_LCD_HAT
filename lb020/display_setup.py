#!/usr/bin/env python3
"""Experimental LB020 DRM setup: read-only check by default; explicit apply/rollback.

Apply only prepares the next boot. It does not reboot, load modules or alter the
current desktop. Scope: the reviewed Pi 5 + Trixie trial, not a release installer.
"""

import argparse
from dataclasses import dataclass
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from .firmware import encode_commands
from .platform_info import command
from .gpio import find_header_chip
from .board import load_board

ROOT = Path(__file__).resolve().parents[1]
BEGIN = b"# BEGIN LB020 LCD DRM TEST\n"
END = b"# END LB020 LCD DRM TEST\n"
SPI_TRIAL_HZ = (8000000, 16000000, 24000000)


@dataclass(frozen=True)
class Target:
    config: Path
    firmware: Path
    backup: Path
    state: Path
    hook: Path

    @classmethod
    def system(cls):
        boot = Path("/boot/firmware")
        return cls(boot / "config.txt", Path("/lib/firmware/lb020-st7789p3.bin"),
                   boot / "config.txt.lb020-before", boot / "lb020-drm-state.json",
                   Path("/etc/initramfs-tools/hooks/lb020-panel"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data, mode=0o644):
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def regular_targets(target):
    for path in (target.config, target.firmware, target.backup, target.state, target.hook):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Refusing non-regular target: {path}")


def append_config(original, fragment):
    text = original.decode("utf-8")
    active = [line.split("#", 1)[0].strip() for line in text.splitlines()]
    if BEGIN.strip() in original or END.strip() in original:
        raise ValueError("Managed markers already exist; use the saved installation state")
    if any(line.startswith("include ") for line in active):
        raise ValueError("Review included boot files before using this limited trial installer")
    if not any(line == "dtoverlay=vc4-kms-v3d" or line.startswith("dtoverlay=vc4-kms-v3d,") for line in active):
        raise ValueError("Expected the reviewed vc4-kms-v3d configuration")
    if any(line.startswith("dtoverlay=") and any(name in line for name in
           ("mipi-dbi", "fbtft", "st7789", "spi0-")) for line in active):
        raise ValueError("Review the existing SPI/display overlay before installing")
    separator = b"\n" if original.endswith(b"\n") else b"\n\n"
    return original + separator + BEGIN + fragment.rstrip(b"\r\n") + b"\n" + END


def read_state(target):
    regular_targets(target)
    state = json.loads(target.state.read_text(encoding="utf-8"))
    if state.get("schema_version") != 1 or state.get("board") != "LB020":
        raise ValueError("Unrecognized installation state")
    keys = ["before_sha256", "after_sha256", "firmware_sha256", "hook_sha256"]
    if "pending_after_sha256" in state:
        keys.append("pending_after_sha256")
    for key in keys:
        value = state.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ValueError("Invalid installation state hash")
    if sha(target.backup.read_bytes()) != state["before_sha256"]:
        raise ValueError("Backup hash does not match; no files changed")
    return state


def managed_config_hashes(state):
    # The journal is saved before a frequency change. Both versions remain
    # recoverable if interrupted between the config and final journal writes.
    hashes = {state["after_sha256"]}
    if "pending_after_sha256" in state:
        hashes.add(state["pending_after_sha256"])
    return hashes


def installation_matches(target, state):
    return (sha(target.config.read_bytes()) in managed_config_hashes(state) and
            target.firmware.is_file() and sha(target.firmware.read_bytes()) == state["firmware_sha256"] and
            target.hook.is_file() and sha(target.hook.read_bytes()) == state["hook_sha256"])


def apply(target, fragment, firmware, hook, refresh=lambda: None):
    regular_targets(target)
    if target.state.exists():
        state = read_state(target)
        if installation_matches(target, state) and state["firmware_sha256"] == sha(firmware) and state["hook_sha256"] == sha(hook):
            return False
        raise ValueError("Existing installation differs or is incomplete; use --rollback first")
    if target.firmware.exists():
        raise ValueError(f"Existing firmware will not be overwritten: {target.firmware}")
    if target.hook.exists():
        raise ValueError(f"Existing hook will not be overwritten: {target.hook}")
    before = target.config.read_bytes()
    after = append_config(before, fragment)
    if target.backup.exists():
        if target.backup.read_bytes() != before:
            raise ValueError(f"Existing backup differs; preserve and review it: {target.backup}")
    else:
        with target.backup.open("xb") as stream:
            stream.write(before)
            stream.flush()
            os.fsync(stream.fileno())
    state = {"schema_version": 1, "board": "LB020", "before_sha256": sha(before),
             "after_sha256": sha(after), "firmware_sha256": sha(firmware), "hook_sha256": sha(hook)}
    atomic_write(target.state, (json.dumps(state, indent=2) + "\n").encode())
    try:
        atomic_write(target.firmware, firmware)
        atomic_write(target.hook, hook, mode=0o755)
        refresh()
        if target.config.read_bytes() != before:
            raise ValueError("Boot config changed during preparation")
        atomic_write(target.config, after)
    except BaseException:
        rollback(target)
        raise
    return True


def rollback(target):
    state = read_state(target)
    current = sha(target.config.read_bytes())
    if current not in managed_config_hashes(state) | {state["before_sha256"]}:
        raise ValueError("Boot config changed since setup; use the documented manual block removal to preserve those edits")
    if target.firmware.exists() and sha(target.firmware.read_bytes()) != state["firmware_sha256"]:
        raise ValueError("Managed firmware changed since setup; no files changed")
    if target.hook.exists() and sha(target.hook.read_bytes()) != state["hook_sha256"]:
        raise ValueError("Managed hook changed since setup; no files changed")
    if current != state["before_sha256"]:
        atomic_write(target.config, target.backup.read_bytes())
    if target.firmware.exists():
        target.firmware.unlink()
    if target.hook.exists():
        target.hook.unlink()
    target.state.unlink()


def read_assets():
    load_board(ROOT / "config" / "board.json")
    directory = ROOT / "config" / "drm"
    firmware = (directory / "lb020-st7789p3.bin").read_bytes()
    if firmware != encode_commands((directory / "lb020-init.txt").read_text(encoding="utf-8")):
        raise ValueError("Firmware differs from its reviewed text source")
    fragment = (directory / "lb020-config.txt").read_bytes()
    required = [b"[all]", b"dtoverlay=mipi-dbi-spi,spi0-0,speed=8000000",
                b"dtparam=compatible=lb020-st7789p3\\0panel-mipi-dbi-spi", b"dtparam=write-only",
                b"dtparam=width=240,height=320", b"dtparam=dc-gpio=25,reset-gpio=27",
                b"dtparam=backlight-gpio=24"]
    if fragment.splitlines() != required:
        raise ValueError("Overlay fragment differs from the reviewed 8 MHz native-orientation trial")
    hook = (directory / "lb020-firmware-hook").read_bytes().replace(b"\r\n", b"\n")
    return fragment, firmware, hook


def set_spi_hz(target, frequency, write=False):
    """Check/change only this trial's SPI boot setting; no reboot or GPIO I/O."""
    if frequency not in SPI_TRIAL_HZ:
        raise ValueError("Allowed trial frequencies: 8000000, 16000000, 24000000")
    fragment, firmware, hook = read_assets()
    state = read_state(target)
    if (not installation_matches(target, state) or sha(firmware) != state["firmware_sha256"]
            or sha(hook) != state["hook_sha256"]):
        raise ValueError("Installation changed or is incomplete; no files changed")
    before = target.config.read_bytes()
    original = target.backup.read_bytes()

    def config_at(hz):
        changed = fragment.replace(b"speed=8000000", f"speed={hz}".encode("ascii"))
        return append_config(original, changed)

    if state.get("display_mode") == "normal":
        from .modes import NORMAL_FRAGMENT
        previous = state.get("requested_spi_hz")
        if previous not in SPI_TRIAL_HZ or before != append_config(original, NORMAL_FRAGMENT):
            raise ValueError("Normal-mode boot config or saved SPI setting differs; no files changed")
        if write:
            atomic_write(target.state, (json.dumps(dict(state, requested_spi_hz=frequency), indent=2) + "\n").encode())
        return {"previous_requested_spi_hz": previous, "requested_spi_hz": frequency,
                "config_would_change": False, "applied": write,
                "effective_after_reboot": True, "actual_spi_clock_measured": False}

    previous = next((hz for hz in SPI_TRIAL_HZ if config_at(hz) == before), None)
    if previous is None:
        raise ValueError("Boot config does not exactly match a managed frequency trial")
    after = config_at(frequency)
    changed = before != after
    if write:
        if target.config.read_bytes() != before:
            raise ValueError("Boot config changed during frequency preparation")
        if changed:
            journal = dict(state, after_sha256=sha(before), pending_after_sha256=sha(after))
            atomic_write(target.state, (json.dumps(journal, indent=2) + "\n").encode())
            if target.config.read_bytes() != before:
                raise ValueError("Boot config changed during frequency preparation; no config overwritten")
            atomic_write(target.config, after)
        # Also finalizes a previously interrupted transaction, when requested.
        final = dict(state, after_sha256=sha(after))
        if "display_mode" in final:
            final["requested_spi_hz"] = frequency
        final.pop("pending_after_sha256", None)
        atomic_write(target.state, (json.dumps(final, indent=2) + "\n").encode())
    return {"previous_requested_spi_hz": previous, "requested_spi_hz": frequency,
            "config_would_change": changed, "applied": write,
            "effective_after_reboot": True, "actual_spi_clock_measured": False}


def refresh_initramfs(expect_firmware=True, boot_image=None):
    subprocess.run(["update-initramfs", "-u", "-k", platform.release()], check=True)
    boot_image = Path(boot_image) if boot_image is not None else Path("/boot/firmware/initramfs_2712")
    if not boot_image.is_file():
        raise ValueError(f"Boot initramfs was not updated: {boot_image}; review the distro hook")
    listing = subprocess.run(["lsinitramfs", str(boot_image)], check=True,
                             capture_output=True, text=True).stdout
    present = any(line.strip().lstrip("./") in {
        "lib/firmware/lb020-st7789p3.bin", "usr/lib/firmware/lb020-st7789p3.bin"}
        for line in listing.splitlines())
    if expect_firmware and not present:
        raise ValueError("Panel firmware is absent from the Pi 5 boot initramfs; boot config has not been enabled")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="read-only pre-install checks (default)")
    mode.add_argument("--apply", action="store_true", help="back up and configure the next boot; requires sudo")
    mode.add_argument("--rollback", action="store_true", help="restore this trial's backup; requires sudo")
    mode.add_argument("--set-spi-hz", type=int, choices=SPI_TRIAL_HZ,
                      help="change an installed trial's next-boot SPI rate; requires sudo")
    parser.add_argument("--spi-hz", type=int, choices=SPI_TRIAL_HZ,
                        help="with --check only: preview a frequency change without writing")
    args = parser.parse_args(argv)
    if args.spi_hz is not None and (args.apply or args.rollback or args.set_spi_hz is not None):
        parser.error("--spi-hz is a read-only preview; use --check --spi-hz or --set-spi-hz")
    try:
        if platform.system() != "Linux":
            raise ValueError("Run setup on the target Raspberry Pi Linux system")
        if (args.apply or args.rollback or args.set_spi_hz is not None) and os.geteuid() != 0:
            raise ValueError("Use sudo for --apply, --rollback or --set-spi-hz")
        target = Target.system()
        regular_targets(target)
        if args.set_spi_hz is not None or args.spi_hz is not None:
            frequency = args.set_spi_hz if args.set_spi_hz is not None else args.spi_hz
            result = set_spi_hz(target, frequency, write=args.set_spi_hz is not None)
            print(json.dumps(result, indent=2))
            if result["applied"]:
                print("Next-boot SPI setting saved. Reboot to use it; no initramfs update required.")
            else:
                print("CHECK ONLY passed. No files changed.")
            return 0
        if args.rollback:
            rollback(target)
            print("Restored boot config; removed the managed firmware and hook. Backup kept.", flush=True)
            refresh_initramfs(expect_firmware=False)
            print("Reboot to release the LCD driver.")
            return 0
        fragment, firmware, hook = read_assets()
        if target.state.exists():
            state = read_state(target)
            if not installation_matches(target, state) or state["firmware_sha256"] != sha(firmware) or state["hook_sha256"] != sha(hook):
                raise ValueError("Existing installation differs or is incomplete; use --rollback first")
            print("Trial already configured; no files changed. Verify the running display after reboot.")
            return 0
        model = Path("/proc/device-tree/model").read_text().rstrip("\0\n")
        if not model.startswith("Raspberry Pi 5") or 'VERSION_CODENAME=trixie' not in Path("/etc/os-release").read_text():
            raise ValueError("This first trial is scoped to the reviewed Pi 5 + Trixie system")
        if not Path("/boot/firmware/overlays/mipi-dbi-spi.dtbo").is_file():
            raise ValueError("mipi-dbi-spi overlay not found")
        if not target.hook.parent.is_dir() or not all(shutil.which(name) for name in ("update-initramfs", "lsinitramfs")):
            raise ValueError("initramfs-tools hook directory or required tools are unavailable")
        if not Path(f"/boot/initrd.img-{platform.release()}").is_file():
            raise ValueError("The running kernel's initramfs image is missing; review boot layout before installing")
        if not Path("/boot/firmware/initramfs_2712").is_file():
            raise ValueError("Expected the reviewed Pi 5 initramfs_2712 boot layout")
        boot_lines = [line.split("#", 1)[0].strip() for line in target.config.read_text().splitlines()]
        if "auto_initramfs=1" not in boot_lines or any(line.startswith(("initramfs ", "kernel=", "os_prefix=")) for line in boot_lines):
            raise ValueError("Review the changed initramfs/kernel boot settings before this trial")
        module = command(["modinfo", "-F", "filename", "panel_mipi_dbi"])
        if module.get("returncode") != 0 and not Path("/sys/module/panel_mipi_dbi").is_dir():
            raise ValueError("panel_mipi_dbi module is unavailable")
        append_config(target.config.read_bytes(), fragment)
        if target.backup.exists() and target.backup.read_bytes() != target.config.read_bytes():
            raise ValueError(f"Existing backup differs; preserve and review it: {target.backup}")
        if target.firmware.exists():
            raise ValueError(f"Existing firmware will not be overwritten: {target.firmware}")
        if target.hook.exists():
            raise ValueError(f"Existing hook will not be overwritten: {target.hook}")
        chip, label = find_header_chip(importlib.import_module("gpiod"), [25, 27, 24])
        print(f"LCD controls available on {chip} [{label}].")
        print(fragment.decode("ascii").rstrip())
        if args.apply:
            apply(target, fragment, firmware, hook, refresh=refresh_initramfs)
            print(f"Prepared next boot. Backup: {target.backup}")
            print("Run sudo reboot when ready; this command has not rebooted or loaded the driver.")
        else:
            print("CHECK ONLY passed. No files changed. Use --apply to prepare the next boot.")
        return 0
    except (OSError, ValueError, RuntimeError, ImportError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
