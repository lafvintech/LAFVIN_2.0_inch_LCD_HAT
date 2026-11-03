"""Input debounce and sampling logic, without mouse or RGB dependencies."""

class DebouncedInput:
    def __init__(self, spec, initial_level, debounce_seconds):
        self.spec = spec
        self.level = initial_level
        self.candidate = initial_level
        self.candidate_since = 0.0
        self.debounce_seconds = debounce_seconds
        self.counts = {"changes": 0, "presses": 0, "releases": 0, "low_events": 0, "high_events": 0}

    def state_name(self, level):
        polarity = self.spec["active_low"]
        if polarity is None:
            return "LOW" if level == 0 else "HIGH"
        pressed = level == (0 if polarity else 1)
        return "PRESS" if pressed else "RELEASE"

    def sample(self, level, now):
        if level not in (0, 1):
            raise ValueError("A raw input sample must be zero or one.")
        if level != self.candidate:
            self.candidate = level
            self.candidate_since = now
        if level == self.level or now - self.candidate_since < self.debounce_seconds:
            return None
        self.level = level
        action = self.state_name(level)
        self.counts["changes"] += 1
        self.counts["low_events" if level == 0 else "high_events"] += 1
        if action == "PRESS":
            self.counts["presses"] += 1
        elif action == "RELEASE":
            self.counts["releases"] += 1
        return {"name": self.spec["name"], "bcm": self.spec["bcm"], "raw_level": level,
                "action": action, "elapsed_seconds": round(now, 6)}

def input_settings(gpiod, line, inputs):
    # Read physical levels. SW5 keeps unknown semantics until its contacts are tested.
    return {spec["bcm"]: gpiod.LineSettings(direction=line.Direction.INPUT,
            bias=line.Bias.PULL_UP, active_low=False) for spec in inputs}

def sample_levels(request, pins, value_type):
    values = request.get_values(pins)
    if len(values) != len(pins):
        raise RuntimeError("GPIO read returned an unexpected number of values.")
    return [1 if value == value_type.ACTIVE else 0 for value in values]


class InputState:
    """One physical sample fans out to all applications; no GPIO requests here."""
    def __init__(self, specs, initial, debounce_seconds):
        self.trackers = [DebouncedInput(spec, level, debounce_seconds)
                         for spec, level in zip(specs, initial)]
        if len(self.trackers) != len(specs) or len(initial) != len(specs):
            raise ValueError("Unexpected initial input sample count")

    def update(self, levels, now):
        if len(levels) != len(self.trackers):
            raise ValueError("Unexpected input sample count")
        events = [event for tracker, level in zip(self.trackers, levels)
                  if (event := tracker.sample(level, now)) is not None]
        pressed = {tracker.spec["name"] for tracker in self.trackers
                   if tracker.level == (0 if tracker.spec["active_low"] else 1)}
        return pressed, events
