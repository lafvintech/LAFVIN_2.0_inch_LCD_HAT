import hashlib
import json
from pathlib import Path

def load_board(path):
    board = json.loads(Path(path).read_text(encoding="utf-8"))
    display = board["display"]
    expected = {"mosi": 10, "sclk": 11, "cs": 8, "dc": 25, "reset": 27, "backlight": 24}
    if board.get("pin_numbering") != "BCM":
        raise ValueError("This test requires a BCM-numbered board profile.")
    if (display["width"], display["height"]) != (240, 320):
        raise ValueError("This stage targets the documented 240x320 panel only.")
    if {name: display["pins"][name]["bcm"] for name in expected} != expected:
        raise ValueError("LCD pin map differs from the reviewed schematic.")
    if (display["spi_bus"], display["spi_chip_select"]) != (0, 0):
        raise ValueError("This stage targets SPI0 CE0 only.")
    return board

INPUT_LAYOUT = (
    ("switches", "sw1", "SW1/A", 21),
    ("switches", "sw2", "SW2/B", 20),
    ("switches", "sw3", "SW3/C", 16),
    ("switches", "sw4", "SW4/D", 17),
    ("switches", "sw5", "SW5/KEY", 22),
    ("joystick", "up", "JOY_UP", 5),
    ("joystick", "left", "JOY_LEFT", 6),
    ("joystick", "down", "JOY_DOWN", 19),
    ("joystick", "right", "JOY_RIGHT", 26),
    ("joystick", "center", "JOY_CENTER", 13),
)

RGB_PINS = {"red": 23, "green": 12, "blue": 18}

def load_specs(path):
    data = Path(path).read_bytes()
    board = json.loads(data.decode("utf-8-sig"))
    if board.get("pin_numbering") != "BCM":
        raise ValueError("The board profile must use BCM numbering.")
    inputs = []
    for group, key, name, expected_pin in INPUT_LAYOUT:
        spec = board[group][key]
        if type(spec.get("bcm")) is not int or spec["bcm"] != expected_pin:
            raise ValueError(f"Unexpected pin for {name}; expected BCM GPIO{expected_pin}.")
        if spec.get("bias") != "pull_up":
            raise ValueError(f"{name} must use the reviewed pull-up wiring.")
        polarity = spec.get("active_low")
        if group == "switches" and key == "sw5":
            if polarity is not None and type(polarity) is not bool:
                raise ValueError("SW5 polarity must be true, false, or null while unverified.")
        elif polarity is not True:
            raise ValueError(f"{name} must be active-low according to the reviewed schematic.")
        inputs.append({"name": name, "bcm": expected_pin, "active_low": polarity})
    if board["rgb"].get("type") != "common_anode" or board["rgb"].get("active_low") is not True:
        raise ValueError("This test targets the reviewed common-anode, active-low RGB LED.")
    rgb = {}
    for name, expected_pin in RGB_PINS.items():
        pin = board["rgb"][name]["bcm"]
        if type(pin) is not int or pin != expected_pin:
            raise ValueError(f"Unexpected {name} LED pin; expected BCM GPIO{expected_pin}.")
        rgb[name] = pin
    return inputs, rgb, hashlib.sha256(data).hexdigest()


def locate_profile(explicit=None):
    if explicit:
        return Path(explicit)
    repository = Path(__file__).resolve().parents[1] / "config/board.json"
    if repository.is_file():
        return repository
    installed = Path("/etc/lb020/board.json")
    if installed.is_file():
        return installed
    raise ValueError("Cannot find a board profile; provide --config")
