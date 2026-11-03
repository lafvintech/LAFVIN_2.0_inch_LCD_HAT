"""Hardware-free input test doubles."""
from types import SimpleNamespace


CODES = SimpleNamespace(EV_KEY="key", EV_REL="rel", BTN_LEFT="left", BTN_RIGHT="right",
                        BTN_MIDDLE="middle", REL_X="x", REL_Y="y", BUS_VIRTUAL=6)


class FakeUI:
    def __init__(self):
        self.events = []
        self.closed = False
        self.syncs = 0
        self.device = SimpleNamespace(path="/dev/input/fake")

    def write(self, kind, code, value):
        self.events.append((kind, code, value))

    def syn(self):
        self.syncs += 1

    def close(self):
        self.closed = True


class FakeEvdev:
    ecodes = CODES
    def __init__(self):
        self.ui = FakeUI()
        self.created = 0

    def UInput(self, capabilities, **kwargs):
        self.created += 1
        self.capabilities = capabilities
        return self.ui
