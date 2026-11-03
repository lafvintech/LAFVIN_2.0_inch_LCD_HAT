#!/usr/bin/env python3
"""Standalone GPIO snake game; no game installation or new service required."""
import argparse
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import platform
import random
import signal
import sys
import time

import common


class Snake:
    columns, rows = 24, 14
    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.best = 0
        self.reset()

    def reset(self, running=False):
        self.body = [(6, 7), (5, 7), (4, 7)]
        self.direction = (1, 0)
        self.pending = None
        self.score = 0
        self.accumulator = 0.0
        self.state = "running" if running else "title"
        self.food = self.new_food()

    def new_food(self):
        empty = [(x, y) for y in range(self.rows) for x in range(self.columns) if (x, y) not in self.body]
        return self.random.choice(empty) if empty else None

    def button(self, name):
        if name == "SW4/D":
            return True
        if name in {"SW1/A", "JOY_CENTER"}:
            if self.state in {"gameover", "won"}:
                self.reset(running=True)
            elif self.state in {"title", "paused"}:
                self.state = "running"
                self.accumulator = 0
        elif name == "SW2/B" and self.state in {"running", "paused"}:
            self.state = "paused" if self.state == "running" else "running"
            self.accumulator = 0
        elif name == "SW3/C":
            self.reset(running=True)
        return False

    def turn(self, pressed):
        direction = (int("JOY_RIGHT" in pressed) - int("JOY_LEFT" in pressed),
                     int("JOY_DOWN" in pressed) - int("JOY_UP" in pressed))
        if (self.state == "running" and self.pending is None and sum(map(abs, direction)) == 1
                and direction != self.direction and direction != tuple(-value for value in self.direction)):
            self.pending = direction

    def tick(self, elapsed):
        if self.state != "running":
            return False
        interval = max(0.10, 0.24 - self.score / 10 * 0.01)
        self.accumulator = min(self.accumulator + max(0, elapsed), interval)
        if self.accumulator < interval:
            return False
        self.accumulator = 0
        if self.pending is not None:
            self.direction, self.pending = self.pending, None
        head = tuple(a + b for a, b in zip(self.body[0], self.direction))
        eating = head == self.food
        occupied = self.body if eating else self.body[:-1]
        if not (0 <= head[0] < self.columns and 0 <= head[1] < self.rows) or head in occupied:
            self.state = "gameover"
            return True
        self.body.insert(0, head)
        if eating:
            self.score += 10
            self.best = max(self.best, self.score)
            self.food = self.new_food()
            if self.food is None:
                self.state = "won"
        else:
            self.body.pop()
        return True


def draw(game, test_pattern=False):
    image = common.Canvas()
    if test_pattern:
        for x, y, color, text in ((0, 0, 4, "TL"), (256, 0, 2, "TR"),
                                  (0, 208, 7, "BL"), (256, 208, 5, "BR")):
            image.rect(x, y, 64, 32, color)
            image.text(x + 10, y + 9, text, color=0)
        image.text(40, 100, "LCD 320 X 240", scale=2)
        image.text(40, 130, "D EXIT", scale=2)
        return image
    image.text(16, 10, "SNAKE", color=3)
    image.text(172, 10, f"SCORE {game.score:04}", color=5)
    image.rect(14, 46, 292, 172, 6)
    image.rect(16, 48, 288, 168, 1)
    for cell in game.body:
        image.rect(17 + cell[0] * 12, 49 + cell[1] * 12, 10, 10, 2)
    x, y = game.body[0]
    image.rect(17 + x * 12, 49 + y * 12, 10, 10, 3)
    if game.food is not None:
        x, y = game.food
        image.rect(19 + x * 12, 51 + y * 12, 6, 6, 4)
    image.text(16, 225, "A START   B PAUSE   C RESET   D EXIT", scale=1, color=6)
    if game.state != "running":
        image.rect(36, 87, 248, 86, 8)
        heading = {"title": "SNAKE", "paused": "PAUSED", "gameover": "GAME OVER", "won": "YOU WIN"}[game.state]
        image.text((320 - len(heading) * 12) // 2, 100, heading, color=7)
        subtitle = "A TO START" if game.state == "title" else "A RESUME" if game.state == "paused" else "A RESTART"
        image.text((320 - len(subtitle) * 12) // 2, 130, subtitle, scale=2)
        image.text(88, 153, f"BEST {game.best:04}", scale=1, color=6)
    return image


def play(sample, display, set_rgb, duration=0, fps=10, test_pattern=False, report=None,
         clock=time.monotonic, sleep=time.sleep):
    game = Snake()
    report = report if report is not None else {}
    report.update(frames_sent=0, stop_reason=None, hardware_passed=None)
    started = previous = clock()
    next_frame = started
    dirty = True
    try:
        while True:
            now = clock()
            if duration and now - started >= duration:
                report["stop_reason"] = "duration_elapsed"
                break
            pressed, events = sample(now - started)
            old_state = game.state
            for event in events:
                if event["action"] == "PRESS":
                    if game.button(event["name"]):
                        report["stop_reason"] = "D_exit"
                        return report
                    dirty = True
            if not test_pattern:
                game.turn(pressed)
                dirty = game.tick(now - previous) or dirty
            dirty = dirty or old_state != game.state
            color = {"title": ("green", "blue"), "running": ("green",), "paused": ("blue",),
                     "gameover": ("red",), "won": ("red", "green")}[game.state]
            set_rgb(color)
            if dirty and now >= next_frame:
                display(draw(game, test_pattern))
                report["frames_sent"] += 1
                next_frame = now + 1 / fps
                dirty = False
            previous = now
            sleep(0.005)
    except KeyboardInterrupt:
        report["stop_reason"] = "interrupted"
    finally:
        set_rgb(())
        report.update(score=game.score, best_score=game.best, final_state=game.state,
                      elapsed_seconds=round(clock() - started, 3))
    return report


def interrupted(signum, frame):
    raise KeyboardInterrupt


def install_handlers():
    previous = {}
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        value = getattr(signal, name, None)
        if value is None or (name == "SIGHUP" and signal.getsignal(value) == signal.SIG_IGN):
            continue  # Honor nohup when explicitly launched as a background process.
        previous[value] = signal.signal(value, interrupted)
    return previous


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="read-only hardware and service checks")
    mode.add_argument("--recover", action="store_true", help="recover services after an unclean termination")
    mode.add_argument("--preview", type=Path, help="write a PNG preview without hardware access")
    parser.add_argument("--preview-state", choices=("title", "running", "paused", "gameover", "won"), default="title")
    parser.add_argument("--duration", type=float, default=0, help="seconds, 0 until D/Ctrl+C")
    parser.add_argument("--fps", type=float, default=10, help="maximum submitted frames per second")
    parser.add_argument("--rotate", type=int, choices=(90, 270), default=270)
    parser.add_argument("--no-rgb", action="store_true")
    parser.add_argument("--test-pattern", action="store_true", help="show orientation/corner markers instead of playing")
    parser.add_argument("--report", type=Path, default=common.ROOT / "validation/local/snake-last-run.json")
    args = parser.parse_args(argv)
    if not math.isfinite(args.duration) or not 0 <= args.duration <= 86400 or not math.isfinite(args.fps) or not 2 <= args.fps <= 20:
        parser.error("duration must be 0..86400 and fps must be 2..20")
    if args.preview:
        game = Snake(seed=1)
        game.state = args.preview_state
        draw(game, args.test_pattern).save_png(args.preview)
        print(f"Preview: {args.preview}")
        return 0
    report = {"game": "snake", "version": "0.1.0", "hardware_passed": None,
              "rotate": args.rotate, "fps_limit": args.fps, "desktop_baseline": "0.1.3"}
    handlers = {}
    code = 0
    try:
        if platform.system() != "Linux":
            raise ValueError("Run hardware mode on the Raspberry Pi; --preview also works on a PC")
        if args.recover:
            if os.geteuid() != 0:
                raise ValueError("Use sudo for --recover")
            common.recover()
            print("Recovery complete; originally inactive services are not started.")
            return 0
        common.load_board(common.ROOT / "config/board.json")
        device = common.find_framebuffer()
        geometry = common.inspect_framebuffer(device)
        common.GPIOBackend()  # Check the existing dependency before stopping services.
        status = {unit: common.active(unit) for unit in common.UNITS}
        report.update(framebuffer=str(device), geometry=asdict(geometry), services_before=status)
        if args.check:
            print(json.dumps(report, indent=2))
            return 0
        if os.geteuid() != 0:
            raise ValueError("Use sudo python3 games/snake.py to temporarily stop and restore services")
        session = common.command(["loginctl", "show-session", "auto", "--property=Type", "--value"])
        if session.stdout.strip() in {"wayland", "x11"} or os.environ.get("XDG_SESSION_TYPE") in {"wayland", "x11"}:
            raise ValueError("Start from SSH or a text console; stopping the desktop would close this graphical terminal")
        handlers = install_handlers()
        print("Pausing desktop and HAT services. Save work first. D exits and restores them.", flush=True)
        with common.locked():
            with common.desktop_pause() as saved:
                report["services_paused"] = True
                with common.graphics_console(saved):
                    with common.framebuffer(device, args.rotate) as display:
                        with common.controls(rgb_enabled=not args.no_rgb) as (sample, led):
                            play(sample, display, led, args.duration, args.fps, args.test_pattern, report)
        report["services_restored"] = True
    except KeyboardInterrupt:
        report["stop_reason"] = "interrupted"
        code = 130
    except Exception as exc:
        report.update(stop_reason="error", error=str(exc), error_notes=getattr(exc, "__notes__", []))
        print(f"ERROR: {exc}", file=sys.stderr)
        code = 1
    finally:
        for value, handler in handlers.items():
            signal.signal(value, handler)
        if report.get("services_paused"):
            report["recovery_pending"] = common.STATE.exists()
            report["services_restored"] = not report["recovery_pending"]
        if not args.check and not args.recover:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            common.atomic_write(args.report, (json.dumps(report, indent=2) + "\n").encode(), mode=0o644)
    return code


if __name__ == "__main__":
    sys.exit(main())
