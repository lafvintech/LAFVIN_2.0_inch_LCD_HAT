# LAFVIN 2.0 inch LCD HAT

Version **0.1.7**. Run the Raspberry Pi desktop on the HAT's 240 × 320 ST7789P3
SPI display. The project includes joystick mouse control, RGB feedback, a Snake
game, and a Python example for the buttons and RGB indicator.

## User Guide

**[Read the English tutorial](https://lafvin-20-inch-lcd-hat.readthedocs.io/en/latest/)**

The guide takes you from mounting the HAT and installing the software through
desktop controls, game setup, and troubleshooting.

## Compatibility

- Raspberry Pi Zero 2 W, Pi 3B+, Pi 4B, or Pi 5 with a 40-pin GPIO header.
- Raspberry Pi OS Bookworm or Trixie. The LCD desktop uses labwc on Wayland
  with kanshi. The initial validation used 64-bit Raspberry Pi OS.

## Common Commands

Run these on the Raspberry Pi. Run the installation check from the directory
containing `install.py`.

| Task | Command |
| --- | --- |
| Check the system before installing | `python3 install.py --check` |
| Check the status after installation | `lafvin-lcd-hat status` |
| View the HAT service log for this boot | `sudo journalctl -u lafvin-lcd-hat -b --no-pager` |

## Repository Layout

| Path | Purpose |
| --- | --- |
| `install.py`, `install.sh`, `uninstall.py` | Installation, updates, and removal |
| `hatctl.py`, `lb020/` | Command-line tools, display setup, input, and RGB |
| `config/` | Board and runtime settings, display firmware, and service files |
| `games/` | Standalone Snake game |
| `examples/` | Buttons and RGB Python example |
| `scripts/` | Read-only system and desktop diagnostics |
| `docs/` | Technical reference for this branch |
| `tests/` | Offline regression tests |

The [documentation source](https://github.com/lafvintech/LAFVIN_2.0_inch_LCD_HAT/tree/docs/docs/source)
is maintained on the `docs` branch.

## Offline Tests

Run the tests from the repository root. They use simulated hardware and services.

```bash
python3 -m unittest discover -s tests
```
