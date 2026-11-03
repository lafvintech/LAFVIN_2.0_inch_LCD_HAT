#!/usr/bin/env python3
"""Small foreground input/RGB example. Stop the HAT runtime service first."""
import argparse
from contextlib import ExitStack
import math
import os
from pathlib import Path
import platform
import signal
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020.board import load_specs
from lb020.gpio import GPIOBackend
from lb020.inputs import InputState
from lb020.rgb import RGBController

# Change these actions to start experimenting. This example sends no keyboard input.
COLORS = {'SW1/A': ('red',), 'SW2/B': ('green',), 'SW3/C': ('blue',),
          'SW4/D': (), 'SW5/KEY': ('red', 'green', 'blue')}


def on_press(name, led):
    print('PRESS', name, flush=True)
    if name in COLORS:
        led.set(COLORS[name])


def interrupted(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration', type=float, default=0, help='seconds; 0 runs until Ctrl+C')
    args = parser.parse_args(argv)
    if not math.isfinite(args.duration) or not 0 <= args.duration <= 86400:
        parser.error('--duration must be 0..86400 seconds')
    try:
        if platform.system() != 'Linux':
            raise ValueError('Run this example on the Raspberry Pi after installing the project')
        if os.geteuid() != 0:
            raise ValueError('Use sudo python3 examples/buttons_rgb.py')
        inputs, rgb, _ = load_specs(ROOT / 'config/board.json')
        if any(item['active_low'] is not True for item in inputs):
            raise ValueError('This example requires the verified active-low input profile')
        backend = GPIOBackend()
        pins = [item['bcm'] for item in inputs]
        chip, _ = backend.discover(pins + list(rgb.values()))
        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            with ExitStack() as stack:
                physical = stack.enter_context(backend.request(chip, pins))
                outputs = stack.enter_context(backend.request(chip, list(rgb.values()), output=True))
                led = RGBController(outputs, rgb)
                stack.callback(led.set, ())
                led.set(())
                state = InputState(inputs, physical.read(), debounce_seconds=0.02)
                start = time.monotonic()
                print('Ready: A=red B=green C=blue D=off SW5=white; Ctrl+C exits.', flush=True)
                while True:
                    elapsed = time.monotonic() - start
                    if args.duration and elapsed >= args.duration:
                        break
                    pressed, events = state.update(physical.read(), elapsed)
                    for event in events:
                        if event['action'] == 'PRESS':
                            on_press(event['name'], led)
                        elif event['action'] == 'RELEASE':
                            print('RELEASE', event['name'], flush=True)
                    time.sleep(0.005)
        finally:
            signal.signal(signal.SIGTERM, previous)
    except KeyboardInterrupt:
        print('Stopped; RGB off and GPIO released.')
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
