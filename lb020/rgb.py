"""Common-anode RGB primitives, independent of input and display code."""

RGB_SEQUENCE = (
    ("OFF", ()),
    ("RED", ("red",)),
    ("GREEN", ("green",)),
    ("BLUE", ("blue",)),
    ("YELLOW", ("red", "green")),
    ("CYAN", ("green", "blue")),
    ("MAGENTA", ("red", "blue")),
    ("WHITE", ("red", "green", "blue")),
    ("OFF", ()),
)

def rgb_settings(gpiod, line, rgb):
    # With active_low=True, INACTIVE is physical HIGH and means LED OFF.
    return {pin: gpiod.LineSettings(direction=line.Direction.OUTPUT, active_low=True,
            output_value=line.Value.INACTIVE) for pin in rgb.values()}

def rgb_values(rgb, enabled, value_type):
    return {pin: value_type.ACTIVE if name in enabled else value_type.INACTIVE for name, pin in rgb.items()}


def activity_color(pressed):
    if pressed & {"SW4/D", "SW5/KEY"}:
        return ("red",)
    if pressed & {"SW1/A", "SW2/B", "SW3/C", "JOY_CENTER"}:
        return ("green",)
    if pressed:
        return ("blue",)
    return ()


class RGBController:
    def __init__(self, lines, channels):
        self.lines = lines
        self.channels = tuple(channels)
        self.previous = None

    def set(self, enabled):
        desired = frozenset(enabled)
        if not desired <= set(self.channels):
            raise ValueError("Unknown RGB channel")
        if desired != self.previous:
            self.lines.write([0 if channel in desired else 1 for channel in self.channels])
            self.previous = desired
