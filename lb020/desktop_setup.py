#!/usr/bin/env python3
"""Persist single-LCD labwc rotation and scale using the existing kanshi startup.

Run as the desktop user, without sudo. Default --check is read-only. --apply
sets a managed profile and saves a backup; --rollback removes that profile.
Changes take effect at the next desktop login/reboot, not on the current screen.
"""

import argparse
import os
from pathlib import Path
import platform
import shlex
import shutil
import sys

from .display_setup import atomic_write

ROOT = Path(__file__).resolve().parents[1]
BEGIN = b"# BEGIN LB020 LCD ROTATION"
END = b"# END LB020 LCD ROTATION"
SCALES = (1.0, 0.8, 0.5, 0.4)
DEFAULT_SCALE = 0.8


def regular_file(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Refusing non-regular file: {path}")


def read_profile(scale=1.0):
    if type(scale) not in (int, float) or scale not in SCALES:
        raise ValueError("Desktop scale must be 1, 0.8, 0.5 or 0.4")
    data = (ROOT / "config/desktop/lb020-kanshi.conf").read_bytes().replace(b"\r\n", b"\n").rstrip(b"\n") + b"\n"
    if not data.startswith(BEGIN + b"\n") or not data.endswith(END + b"\n"):
        raise ValueError("Unexpected managed profile markers")
    if b"output SPI-1 enable mode 240x320 scale 1 transform 90 position 0,0" not in data:
        raise ValueError("Unexpected reviewed display profile")
    return data.replace(b"scale 1 transform", f"scale {scale:g} transform".encode("ascii")) + b"\n"


def managed_prefix(data):
    # Recognize only complete reviewed profiles. A changed rotation, moved block
    # or arbitrary kanshi command remains an external edit, never overwritten.
    for scale in SCALES:
        profile = read_profile(scale)
        if data.startswith(profile):
            if BEGIN in data[len(profile):] or END in data[len(profile):]:
                raise ValueError("Duplicate managed profile; review the kanshi config")
            return profile
    if BEGIN in data or END in data:
        raise ValueError("Managed profile changed or moved; no config overwritten")
    return None


def select_profile(path, scale=None):
    regular_file(path)
    existing = managed_prefix(path.read_bytes()) if path.exists() else None
    return read_profile(scale) if scale is not None else (existing or read_profile(DEFAULT_SCALE))


def profile_scale(profile):
    for scale in SCALES:
        if profile == read_profile(scale):
            return scale
    raise ValueError("Unknown managed display profile")


def logical_size(profile):
    scale = profile_scale(profile)
    return round(320 / scale), round(240 / scale)


def split_managed(data, profile):
    profile_scale(profile)
    current = managed_prefix(data)
    return data[len(current):] if current is not None else None


def configure(path, profile, mode="check"):
    if mode not in {"check", "apply", "rollback"}:
        raise ValueError("Unknown configuration mode")
    backup = path.with_name(path.name + ".lb020-before")
    regular_file(path)
    regular_file(backup)
    existed = path.exists()
    before = path.read_bytes() if existed else b""
    before.decode("utf-8")
    remainder = split_managed(before, profile)
    if mode == "rollback":
        if remainder is None:
            return False
        # Remove only our exact prefix, preserving any later user edits.
        atomic_write(path, remainder, mode=path.stat().st_mode & 0o777)
        return True
    if remainder is not None:
        if before == profile + remainder:
            return False
        if mode == "apply":
            if path.read_bytes() != before:
                raise ValueError("Config changed while preparing; no config overwritten")
            atomic_write(path, profile + remainder, mode=path.stat().st_mode & 0o777)
        return True
    if backup.exists() and backup.read_bytes() != before:
        raise ValueError(f"Existing backup differs; preserve and review it: {backup}")
    if mode == "check":
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        with backup.open("xb") as stream:
            stream.write(before)
            stream.flush()
            os.fsync(stream.fileno())
        backup.chmod(0o600)
    if path.exists() != existed or (existed and path.read_bytes() != before):
        raise ValueError("Config changed while preparing; no config overwritten")
    permissions = path.stat().st_mode & 0o777 if existed else 0o600
    atomic_write(path, profile + before, mode=permissions)
    return True


def has_kanshi_startup(paths):
    # Inspect only; never source or run an existing shell file.
    for path in paths:
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    words = shlex.split(line, comments=True)
                except ValueError:
                    continue
                for index, word in enumerate(words):
                    if Path(word).name != "kanshi":
                        continue
                    if any(token == "-c" or token.startswith("--config") for token in words[index + 1:]):
                        raise ValueError("kanshi uses a custom config path; review it before applying the default profile")
                    return path
    raise ValueError("No kanshi startup found in labwc autostart files; collect the local desktop setup first")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="read-only preview (default)")
    modes.add_argument("--apply", action="store_true", help="save the next-login rotation profile")
    modes.add_argument("--rollback", action="store_true", help="remove only the managed rotation profile")
    parser.add_argument("--scale", type=float, choices=SCALES,
                        help="1=320x240, 0.8=400x300, 0.5=640x480, 0.4=800x600; preserves saved scale, fresh uses 0.8")
    args = parser.parse_args(argv)
    if args.rollback and args.scale is not None:
        parser.error("--rollback removes the profile; use --apply --scale 1 to restore native desktop size")
    try:
        if platform.system() != "Linux":
            raise ValueError("Run on the Raspberry Pi as the desktop user")
        if os.geteuid() == 0:
            raise ValueError("Run as the desktop user without sudo; root has a different config directory")
        directory = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        if not directory.is_absolute():
            raise ValueError("XDG_CONFIG_HOME must be absolute")
        config = directory / "kanshi/config"
        profile = select_profile(config, args.scale)
        if not args.rollback:
            if not shutil.which("kanshi"):
                raise ValueError("kanshi is missing; install the distro package with sudo apt install kanshi")
            startup = has_kanshi_startup([directory / "labwc/autostart", Path("/etc/xdg/labwc/autostart")])
            print(f"Existing kanshi startup: {startup}")
        mode = "apply" if args.apply else "rollback" if args.rollback else "check"
        changed = configure(config, profile, mode)
        print(f"Config: {config}")
        if mode != "rollback":
            width, height = logical_size(profile)
            print(f"Logical desktop: {width}x{height}; scale={profile_scale(profile):g}; CCW 90 degrees.")
        if mode == "check":
            print(profile.decode("ascii").rstrip())
            print(f"CHECK ONLY passed. Would add/update profile: {changed}. No files changed.")
        elif mode == "apply":
            print(f"Profile {'saved' if changed else 'already present'}. Log in again or reboot to verify.")
        else:
            print(f"Managed profile {'removed' if changed else 'absent'}. Other config and backup kept.")
        return 0
    except (OSError, ValueError, UnicodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
