"""Shared LCD game support. Standard library plus the existing libgpiod backend."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020.board import load_board, load_specs
from lb020.display_setup import atomic_write
from lb020.gpio import GPIOBackend
from lb020.inputs import InputState
from lb020.rgb import RGBController
from lb020 import SERVICE, LEGACY_SERVICE

UNITS = (SERVICE, "display-manager.service")
LEGACY_UNITS = (LEGACY_SERVICE, "display-manager.service")
STATE = Path("/run/lb020-game-state.json")
LOCK = Path("/run/lock/lb020-game.lock")
PALETTE = ((9, 18, 28), (23, 42, 53), (79, 210, 133), (165, 242, 138),
           (255, 105, 87), (231, 242, 235), (137, 166, 174), (246, 205, 103), (13, 30, 41))
# Seven rows of five pixels. No external font or graphics package is required.
FONT = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:-/ .", (
    "0E11111F111111", "1E11111E11111E", "0F10101010100F", "1E11111111111E",
    "1F10101E10101F", "1F10101E101010", "0F10101711110F", "1111111F111111",
    "0E04040404040E", "0702020212120C", "11121418141211", "1010101010101F",
    "111B1515111111", "11191513111111", "0E11111111110E", "1E11111E101010",
    "0E11111115120D", "1E11111E141211", "0F10100E01011E", "1F040404040404",
    "1111111111110E", "11111111110A04", "11111115151B11", "11110A040A1111",
    "11110A04040404", "1F01020408101F", "0E11131519110E", "040C040404040E",
    "0E11010204081F", "1E01010E01011E", "02060A121F0202", "1F10101E01011E",
    "0E10101E11110E", "1F010204080808", "0E11110E11110E", "0E11110F01010E",
    "00040400040400", "0000001F000000", "01020204080810", "00000000000000", "00000000000C0C")))


class Canvas:
    width, height = 320, 240
    def __init__(self):
        self.pixels = bytearray(self.width * self.height)

    def rect(self, x, y, width, height, color):
        left, right = max(0, x), min(self.width, x + width)
        top, bottom = max(0, y), min(self.height, y + height)
        if left < right:
            row = bytes([color]) * (right - left)
            for line in range(top, bottom):
                self.pixels[line * self.width + left:line * self.width + right] = row

    def text(self, x, y, text, color=5, scale=2):
        for letter in text.upper():
            glyph = FONT.get(letter, FONT[" "])
            for row in range(7):
                value = int(glyph[row * 2:row * 2 + 2], 16)
                for column in range(5):
                    if value & (1 << (4 - column)):
                        self.rect(x + column * scale, y + row * scale, scale, scale, color)
            x += 6 * scale

    def save_png(self, path):
        def chunk(kind, payload):
            return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
        rgb = [bytes(color) for color in PALETTE]
        rows = [b"\0" + b"".join(rgb[pixel] for pixel in self.pixels[y * 320:(y + 1) * 320]) for y in range(240)]
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 320, 240, 8, 2, 0, 0, 0))
        data += chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def command(argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=30)


def active(unit, run=command):
    result = run(["systemctl", "show", "--property=ActiveState", "--value", unit])
    value = result.stdout.strip()
    if value in {"activating", "deactivating", "reloading"}:
        raise RuntimeError(f"{unit} is {value}; wait before starting a game")
    if result.returncode and not any(text in result.stderr.lower() for text in ("not found", "not be found")):
        raise RuntimeError(result.stderr.strip() or f"Cannot inspect {unit}")
    return value == "active"


def checked(argv, run=command):
    result = run(argv)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Command failed: " + " ".join(argv))


@contextmanager
def locked(path=LOCK):
    import fcntl
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
            raise ValueError("Unexpected game lock owner/type")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another LCD game is running") from exc
        yield
    finally:
        os.close(fd)


def save_state(state, path=STATE):
    atomic_write(path, (json.dumps(state, indent=2) + "\n").encode(), mode=0o600)


def read_state(path=STATE):
    if path.is_symlink() or not path.is_file() or path.stat().st_uid != 0:
        raise ValueError("Unexpected recovery state type/owner")
    state = json.loads(path.read_text())
    if (not isinstance(state, dict) or state.get("project") != "LB020-GAME" or state.get("schema") != 1
            or not isinstance(state.get("active"), dict)
            or set(state.get("active", {})) not in (set(UNITS), set(LEGACY_UNITS))
            or any(type(value) is not bool for value in state["active"].values())):
        raise ValueError("Invalid game recovery record")
    tty = state.get("tty")
    if tty is not None and (not isinstance(tty, dict)
                            or not re.fullmatch(r"/dev/tty[1-9][0-9]*", tty.get("path", ""))
                            or type(tty.get("mode")) is not int or tty["mode"] != 0):
        raise ValueError("Invalid console recovery record")
    return state


def restore_console(tty):
    import fcntl
    fd = os.open(tty["path"], os.O_RDWR | os.O_NOCTTY)
    try:
        fcntl.ioctl(fd, 0x4B3A, tty["mode"])  # KDSETMODE
    finally:
        os.close(fd)


def restore_state(state, path=STATE, run=command):
    errors = []
    if state.get("tty") is not None:
        try:
            restore_console(state["tty"])
            state["tty"] = None
            save_state(state, path)
        except Exception as exc:
            errors.append(f"console: {exc}")
    units = UNITS if SERVICE in state["active"] else LEGACY_UNITS
    for unit in reversed(units):
        if state["active"][unit]:
            try:
                checked(["systemctl", "start", unit], run)
            except Exception as exc:
                errors.append(f"{unit}: {exc}")
    if errors:
        raise RuntimeError("; ".join(errors) + "; retry with --recover")
    path.unlink(missing_ok=True)


def recover():
    with locked():
        if STATE.exists() or STATE.is_symlink():
            restore_state(read_state())


@contextmanager
def desktop_pause(path=STATE, run=command):
    if path.exists() or path.is_symlink():
        raise RuntimeError("Previous game needs recovery; run this script with --recover")
    if active(LEGACY_SERVICE, run):
        raise RuntimeError("Legacy lb020.service is still active; run install.py before starting this game")
    state = {"schema": 1, "project": "LB020-GAME", "active": {unit: active(unit, run) for unit in UNITS}, "tty": None}
    save_state(state, path)  # Record before stopping anything.
    try:
        for unit in UNITS:
            if state["active"][unit]:
                checked(["systemctl", "stop", unit], run)
        # Refuse independently launched compositors that the service did not stop.
        result = run(["pgrep", "-x", "labwc|wayfire|Xorg"])
        if result.returncode == 0:
            raise RuntimeError("A graphical session still runs; close it before starting the game")
        if result.returncode != 1:
            raise RuntimeError("Cannot verify that the graphical session stopped")
        yield state
    finally:
        original = sys.exc_info()[1]
        try:
            restore_state(state, path, run)
        except Exception as exc:
            if original is None:
                raise
            original.add_note(str(exc))


@contextmanager
def graphics_console(state):
    import fcntl
    name = Path("/sys/class/tty/tty0/active").read_text().strip()
    if not re.fullmatch(r"tty[1-9][0-9]*", name):
        raise ValueError("Cannot identify the active local console")
    fd = os.open("/dev/" + name, os.O_RDWR | os.O_NOCTTY)
    try:
        mode = bytearray(4)
        fcntl.ioctl(fd, 0x4B3B, mode, True)  # KDGETMODE
        previous_mode = struct.unpack("=I", mode)[0]
        if previous_mode != 0:
            raise ValueError("Console is still in graphics mode; refusing to take it over")
        state["tty"] = {"path": "/dev/" + name, "mode": previous_mode}
        save_state(state)
        fcntl.ioctl(fd, 0x4B3A, 1)  # KD_GRAPHICS: stop console text overwriting the game.
        try:
            yield
        finally:
            fcntl.ioctl(fd, 0x4B3A, state["tty"]["mode"])
            state["tty"] = None
            save_state(state)
    finally:
        os.close(fd)


def find_framebuffer(sysfs=Path("/sys/class/graphics"), dev=Path("/dev")):
    candidates = []
    for node in sorted(sysfs.glob("fb[0-9]*")):
        name = (node / "name").read_text().strip()
        if name.startswith("panel-mipi-dbi") and "spi0.0" in (node / "device").resolve().parts:
            candidates.append(dev / node.name)
    if len(candidates) != 1:
        raise ValueError(f"Expected one LCD framebuffer on SPI0 CE0, found {candidates}")
    return candidates[0]


@dataclass(frozen=True)
class Geometry:
    stride: int
    frame_bytes: int
    bpp: int
    xoffset: int
    yoffset: int
    fields: tuple


def parse_geometry(variable, fixed, word_bytes):
    if word_bytes not in (4, 8):
        raise ValueError("Unsupported Linux word size")
    values = struct.unpack("=40I", variable)
    width, height, virtual_w, virtual_h, x, y, bpp, grayscale = values[:8]
    base = 16 + word_bytes
    memory, kind, _, visual = struct.unpack_from("=4I", fixed, base)
    stride = struct.unpack_from("=I", fixed, base + 24)[0]
    fields = tuple(tuple(values[start:start + 3]) for start in (8, 11, 14, 17))
    rgb = tuple(field[:2] for field in fields[:3])
    valid = {16: (((11, 5), (5, 6), (0, 5)),),
             32: (((16, 8), (8, 8), (0, 8)), ((0, 8), (8, 8), (16, 8)))}
    if ((width, height) != (240, 320) or bpp not in valid or rgb not in valid[bpp]
            or grayscale or values[20] or kind != 0 or visual != 2 or any(field[2] for field in fields)
            or fields[3][1] not in (0, 8) or (fields[3][1] and (bpp != 32 or fields[3][0] != 24))
            or x + width > virtual_w or y + height > virtual_h
            or stride < (x + width) * (bpp // 8) or stride * (y + height) > memory
            or memory > 8 * 1024 * 1024):
        raise ValueError(f"Unsupported LCD framebuffer: {width}x{height}, bpp={bpp}, stride={stride}, "
                         f"memory={memory}, type={kind}, visual={visual}, fields={fields}")
    return Geometry(stride, stride * (y + height), bpp, x, y, fields)


def inspect_framebuffer(path):
    import fcntl
    if not stat.S_ISCHR(path.stat().st_mode) or os.major(path.stat().st_rdev) != 29:
        raise ValueError("Not a Linux framebuffer character device")
    fd = os.open(path, os.O_RDONLY)
    try:
        variable, fixed = bytearray(160), bytearray(80 if struct.calcsize("P") == 8 else 68)
        fcntl.ioctl(fd, 0x4600, variable, True)
        fcntl.ioctl(fd, 0x4602, fixed, True)
        return parse_geometry(variable, fixed, struct.calcsize("P"))
    finally:
        os.close(fd)


def encode_frame(canvas, geometry, before, rotate=90):
    if rotate not in (90, 270) or len(before) != geometry.frame_bytes:
        raise ValueError("Invalid frame rotation or backing size")
    palette = []
    for color in PALETTE:
        pixel = 0
        for value, (offset, length, _) in zip((*color, 255), geometry.fields):
            if length:
                pixel |= (value * ((1 << length) - 1) // 255) << offset
        palette.append(pixel.to_bytes(geometry.bpp // 8, sys.byteorder))
    output = bytearray(before)
    for y in range(320):
        # Invert the output transform to compensate the physical CCW-90 mounting.
        column = canvas.pixels[y::320][::-1] if rotate == 90 else canvas.pixels[319 - y::320]
        row = b"".join(palette[pixel] for pixel in column)
        start = (geometry.yoffset + y) * geometry.stride + geometry.xoffset * (geometry.bpp // 8)
        output[start:start + len(row)] = row
    return output


def write_all(fd, data):
    os.lseek(fd, 0, os.SEEK_SET)
    remaining = memoryview(data)
    while remaining:
        count = os.write(fd, remaining)
        if count <= 0:
            raise OSError("Short framebuffer write")
        remaining = remaining[count:]


def unblank(fd):
    import fcntl
    fcntl.ioctl(fd, 0x4611, 0)  # FBIOBLANK, reactivate the fbdev output after the compositor exits.


@contextmanager
def framebuffer(path, rotate=90):
    geometry = inspect_framebuffer(path)
    fd = os.open(path, os.O_RDWR)
    before = bytearray()
    try:
        while len(before) < geometry.frame_bytes:
            part = os.read(fd, geometry.frame_bytes - len(before))
            if not part:
                raise OSError("Short framebuffer read")
            before.extend(part)
        try:
            unblank(fd)
            yield lambda canvas: write_all(fd, encode_frame(canvas, geometry, before, rotate))
        finally:
            write_all(fd, before)
    finally:
        os.close(fd)


@contextmanager
def controls(board=ROOT / "config/board.json", rgb_enabled=True):
    load_board(board)
    specs, channels, _ = load_specs(board)
    if any(spec["active_low"] is not True for spec in specs):
        raise ValueError("Game requires the verified active-low input profile")
    backend = GPIOBackend()
    pins = [spec["bcm"] for spec in specs]
    chip, _ = backend.discover(pins + (list(channels.values()) if rgb_enabled else []))
    with ExitStack() as stack:
        inputs = stack.enter_context(backend.request(chip, pins))
        led = None
        if rgb_enabled:
            outputs = stack.enter_context(backend.request(chip, list(channels.values()), output=True))
            led = RGBController(outputs, channels)
            stack.callback(led.set, ())
        deadline = time.monotonic() + 5
        while True:
            initial = inputs.read()
            if all(value == 1 for spec, value in zip(specs, initial) if spec["name"] != "SW5/KEY"):
                break
            if time.monotonic() >= deadline:
                raise ValueError("Release the joystick and buttons before starting the game")
            time.sleep(0.02)
        state = InputState(specs, initial, 0.02)
        yield lambda now: state.update(inputs.read(), now), (led.set if led else lambda color: None)
