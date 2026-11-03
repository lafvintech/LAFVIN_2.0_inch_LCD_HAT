#!/usr/bin/env python3
"""Build or check the panel-mipi-dbi v1 command file, without hardware access."""

import argparse
from pathlib import Path
import sys

MAGIC = b"MIPI DBI" + b"\0" * 7 + b"\x01"
ROOT = Path(__file__).resolve().parents[1]


def encode_commands(text):
    output = bytearray(MAGIC)
    records = 0
    for number, raw in enumerate(text.splitlines(), 1):
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        try:
            values = [int(value, 0) for value in parts[1:]]
            if not values or any(not 0 <= value <= 255 for value in values):
                raise ValueError("values must be bytes")
            if parts[0] == "command" and len(values) <= 256:
                if values[0] == 0 and len(values) == 2:
                    raise ValueError("NOP with one parameter is reserved for delays")
                output.extend((values[0], len(values) - 1, *values[1:]))
            elif parts[0] == "delay" and len(values) == 1 and values[0] > 0:
                output.extend((0, 1, values[0]))
            else:
                raise ValueError("expected command <byte> [bytes...] or delay <1..255>")
        except ValueError as exc:
            raise ValueError(f"Line {number}: {exc}") from exc
        records += 1
    if not records:
        raise ValueError("The command file must not be empty")
    return bytes(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="check the committed binary (default)")
    modes.add_argument("--write", action="store_true", help="regenerate the repository binary")
    args = parser.parse_args(argv)
    directory = ROOT / "config" / "drm"
    try:
        data = encode_commands((directory / "lb020-init.txt").read_text(encoding="utf-8"))
        destination = directory / "lb020-st7789p3.bin"
        if args.write:
            destination.write_bytes(data)
            print(f"Wrote {destination}: {len(data)} bytes")
        elif not destination.is_file() or destination.read_bytes() != data:
            raise ValueError("Binary differs from its text source; use --write to regenerate it")
        else:
            print(f"Firmware matches text source: {len(data)} bytes; no files changed")
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
