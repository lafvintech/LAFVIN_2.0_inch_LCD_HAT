from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "games"))
import common
spec = importlib.util.spec_from_file_location("lb020_snake_demo", ROOT / "games/snake.py")
snake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snake)
from test_runtime_modules import FakeGPIO


def geometry_buffers(word_bytes=8, bpp=32, padding=0):
    variable = [0] * 40
    variable[:8] = [240, 320, 240, 320, 0, 0, bpp, 0]
    variable[8:20] = ([16, 8, 0, 8, 8, 0, 0, 8, 0, 0, 0, 0] if bpp == 32
                        else [11, 5, 0, 5, 6, 0, 0, 5, 0, 0, 0, 0])
    stride = 240 * (bpp // 8) + padding
    fixed = bytearray(80 if word_bytes == 8 else 68)
    struct.pack_into("=4I", fixed, 16 + word_bytes, stride * 320, 0, 0, 2)
    struct.pack_into("=I", fixed, 40 + word_bytes, stride)
    return struct.pack("=40I", *variable), fixed


class SnakeLogicTests(unittest.TestCase):
    def game(self):
        game = snake.Snake(seed=1)
        game.button("SW1/A")
        return game

    def test_start_pause_resume_reset_and_exit_are_separate_actions(self):
        game = self.game()
        self.assertEqual(game.state, "running")
        game.button("SW2/B")
        before = list(game.body)
        game.tick(10)
        self.assertEqual(game.body, before)
        game.button("JOY_CENTER")
        self.assertEqual(game.state, "running")
        self.assertTrue(game.button("SW4/D"))
        self.assertFalse(game.button("SW5/KEY"))
        game.score = 30
        game.button("SW3/C")
        self.assertEqual((game.state, game.score), ("running", 0))

    def test_reverse_and_two_turns_before_a_tick_cannot_enter_the_neck(self):
        game = self.game()
        game.turn({"JOY_LEFT"})
        self.assertIsNone(game.pending)
        game.turn({"JOY_UP"})
        game.turn({"JOY_LEFT"})
        game.tick(0.24)
        self.assertEqual(game.body[0], (6, 6))
        self.assertEqual(game.state, "running")

    def test_food_grows_body_increases_score_and_respawns_only_on_empty_cells(self):
        game = self.game()
        game.food = (7, 7)
        game.tick(0.24)
        self.assertEqual(len(game.body), 4)
        self.assertEqual((game.score, game.best), (10, 10))
        self.assertNotIn(game.food, game.body)

    def test_wall_and_body_collisions_end_the_round(self):
        game = self.game()
        game.body = [(23, 7), (22, 7), (21, 7)]
        game.tick(0.24)
        self.assertEqual(game.state, "gameover")
        game.reset(running=True)
        game.body = [(3, 3), (3, 4), (4, 4), (4, 3), (5, 3)]
        game.tick(0.24)
        self.assertEqual(game.state, "gameover")

    def test_vacated_tail_cell_is_safe_and_last_food_wins(self):
        game = self.game()
        game.body = [(3, 3), (3, 4), (4, 4), (4, 3)]
        game.food = (10, 10)
        game.tick(0.24)
        self.assertEqual(game.state, "running")
        game.body = [(0, 0), (0, 1), (1, 1)]
        game.columns = game.rows = 2
        game.food = (1, 0)
        game.tick(0.24)
        self.assertEqual(game.state, "won")
        self.assertIsNone(game.food)

    def test_large_scheduling_gap_only_advances_one_cell(self):
        game = self.game()
        game.food = (20, 10)
        game.tick(60)
        self.assertEqual(game.body[0], (7, 7))


class FramebufferTests(unittest.TestCase):
    def test_linux_32_and_64_bit_metadata_and_rgb565_are_supported(self):
        for word_bytes in (4, 8):
            for bpp in (16, 32):
                with self.subTest(word_bytes=word_bytes, bpp=bpp):
                    geometry = common.parse_geometry(*geometry_buffers(word_bytes, bpp), word_bytes)
                    self.assertEqual(geometry.bpp, bpp)
                    self.assertEqual(geometry.frame_bytes, 240 * 320 * (bpp // 8))

    def test_wrong_size_color_layout_and_insufficient_memory_are_rejected(self):
        variable, fixed = geometry_buffers()
        for offset, value in ((0, 800), (28, 1), (32, 12)):
            changed = bytearray(variable)
            struct.pack_into("=I", changed, offset, value)
            with self.assertRaises(ValueError):
                common.parse_geometry(changed, fixed, 8)
        broken = bytearray(fixed)
        struct.pack_into("=I", broken, 24, 100)
        with self.assertRaises(ValueError):
            common.parse_geometry(variable, broken, 8)

    def test_rotation_preserves_corner_mapping_and_stride_padding(self):
        geometry = common.parse_geometry(*geometry_buffers(padding=16), 8)
        image = common.Canvas()
        for x, y, color in ((0, 0, 4), (319, 0, 2), (0, 239, 7), (319, 239, 5)):
            image.rect(x, y, 1, 1, color)
        before = b"\xAA" * geometry.frame_bytes
        for rotation, expected in ((90, (7, 4, 5, 2)), (270, (2, 5, 4, 7))):
            data = common.encode_frame(image, geometry, before, rotation)
            for (x, y), color in zip(((0, 0), (239, 0), (0, 319), (239, 319)), expected):
                offset = y * geometry.stride + x * 4
                red, green, blue = common.PALETTE[color]
                self.assertEqual(data[offset:offset + 4], bytes((blue, green, red, 0)))
            for y in range(320):
                self.assertEqual(data[y * geometry.stride + 960:(y + 1) * geometry.stride], b"\xAA" * 16)

    def test_framebuffer_original_pixels_are_restored_after_drawing_error(self):
        geometry = common.parse_geometry(*geometry_buffers(bpp=16), 8)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fake-fb"
            before = b"\xAA" * geometry.frame_bytes
            path.write_bytes(before)
            with patch.object(common, "inspect_framebuffer", return_value=geometry), patch.object(common, "unblank"):
                with self.assertRaises(RuntimeError):
                    with common.framebuffer(path) as display:
                        display(common.Canvas())
                        raise RuntimeError("game error")
            self.assertEqual(path.read_bytes(), before)

    def test_discovery_ignores_hdmi_and_rejects_ambiguous_lcd_devices(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, driver in (("fb0", "vc4drmfb"), ("fb1", "panel-mipi-dbid")):
                (root / name).mkdir()
                (root / name / "name").write_text(driver)
            with patch.object(Path, "resolve", return_value=Path("/sys/devices/spi0.0/drm/card2")):
                self.assertEqual(common.find_framebuffer(root), Path("/dev/fb1"))
                (root / "fb0/name").write_text("panel-mipi-dbid")
                with self.assertRaises(ValueError):
                    common.find_framebuffer(root)


class DesktopRecoveryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name) / "state.json"
        self.active = {"lafvin-lcd-hat.service": True, "display-manager.service": True}
        self.commands = []

    def run_command(self, argv):
        self.commands.append(argv)
        if argv[0] == "pgrep":
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        if argv[1] == "show":
            return SimpleNamespace(returncode=0, stdout="active" if self.active.get(argv[-1], False) else "inactive", stderr="")
        self.active[argv[-1]] = argv[1] == "start"
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def test_only_originally_running_services_are_paused_and_restored(self):
        self.active["lafvin-lcd-hat.service"] = False
        with common.desktop_pause(self.state, self.run_command):
            self.assertFalse(any(self.active.values()))
            self.assertTrue(self.state.exists())
        self.assertEqual(self.active, {"lafvin-lcd-hat.service": False, "display-manager.service": True})
        self.assertFalse(self.state.exists())
        self.assertFalse(any(cmd[1] in {"enable", "disable"} for cmd in self.commands))

    def test_active_legacy_service_is_rejected_before_stopping_desktop(self):
        self.active['lb020.service'] = True
        with self.assertRaisesRegex(RuntimeError, 'install.py'):
            with common.desktop_pause(self.state, self.run_command):
                self.fail('must update the service name first')
        self.assertFalse(self.state.exists())
        self.assertFalse(any(cmd[1] in {'stop', 'start'} for cmd in self.commands))

    def test_legacy_recovery_record_is_accepted_without_renaming_its_restore_target(self):
        legacy = {'schema': 1, 'project': 'LB020-GAME',
                  'active': {'lb020.service': True, 'display-manager.service': True}, 'tty': None}
        common.save_state(legacy, self.state)
        with patch.object(Path, 'stat', return_value=SimpleNamespace(st_uid=0, st_mode=0o100600)), \
             patch.object(Path, 'is_file', return_value=True):
            loaded = common.read_state(self.state)
        common.restore_state(loaded, self.state, self.run_command)
        self.assertIn(['systemctl', 'start', 'lb020.service'], self.commands)
        self.assertNotIn(['systemctl', 'start', 'lafvin-lcd-hat.service'], self.commands)
        self.assertFalse(self.state.exists())

    def test_game_exception_and_interrupt_restore_services(self):
        for exception in (RuntimeError, KeyboardInterrupt):
            with self.subTest(exception=exception), self.assertRaises(exception):
                with common.desktop_pause(self.state, self.run_command):
                    raise exception("simulated game stop")
            self.assertTrue(all(self.active.values()))
            self.assertFalse(self.state.exists())

    def test_failed_stop_restores_previously_running_services(self):
        def fail(argv):
            if argv[:2] == ["systemctl", "stop"] and argv[-1] == "display-manager.service":
                return SimpleNamespace(returncode=1, stdout="", stderr="stop failed")
            return self.run_command(argv)
        with self.assertRaises(RuntimeError):
            with common.desktop_pause(self.state, fail):
                self.fail("game must not start")
        self.assertTrue(all(self.active.values()))

    def test_independent_compositor_and_stale_record_are_not_overwritten(self):
        def compositor(argv):
            return SimpleNamespace(returncode=0, stdout="123 labwc", stderr="") if argv[0] == "pgrep" else self.run_command(argv)
        with self.assertRaises(RuntimeError):
            with common.desktop_pause(self.state, compositor):
                self.fail("game must not start")
        self.assertTrue(all(self.active.values()))
        self.state.write_text("old state")
        self.commands.clear()
        with self.assertRaises(RuntimeError):
            with common.desktop_pause(self.state, self.run_command):
                self.fail("stale state must be recovered first")
        self.assertEqual(self.commands, [])

    def test_restore_attempts_both_services_and_keeps_record_on_failure(self):
        state = {"schema": 1, "project": "LB020-GAME", "active": dict(self.active), "tty": None}
        common.save_state(state, self.state)
        def fail(argv):
            if argv[-1] == "display-manager.service":
                return SimpleNamespace(returncode=1, stdout="", stderr="start failed")
            return self.run_command(argv)
        with self.assertRaises(RuntimeError):
            common.restore_state(state, self.state, fail)
        self.assertIn(["systemctl", "start", "lafvin-lcd-hat.service"], self.commands)
        self.assertTrue(self.state.exists())

    def test_recovery_record_cannot_name_other_services_or_console_paths(self):
        valid = {"schema": 1, "project": "LB020-GAME", "active": dict(self.active), "tty": None}
        for invalid in ([], {**valid, "active": {"another.service": True}},
                        {**valid, "active": {unit: "true" for unit in common.UNITS}},
                        {**valid, "tty": {"path": "/etc/config", "mode": 0}}):
            self.state.write_text(json.dumps(invalid))
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                common.read_state(self.state)


class GameLoopTests(unittest.TestCase):
    def test_nohup_inherited_ignore_is_preserved_for_background_game(self):
        with patch.object(snake.signal, "SIGHUP", 999, create=True), \
             patch.object(snake.signal, "getsignal", return_value=snake.signal.SIG_IGN), \
             patch.object(snake.signal, "signal", return_value=snake.signal.SIG_DFL) as setter:
            handlers = snake.install_handlers()
        self.assertNotIn(999, handlers)
        self.assertTrue(all(call.args[0] != 999 for call in setter.call_args_list))
        self.assertIn(snake.signal.SIGTERM, handlers)

    def test_D_exit_and_draw_error_turn_off_rgb(self):
        for failure in (False, True):
            now = [0.0]
            colors, frames = [], []
            report = {}
            def sample(elapsed):
                return set(), [{"name": "SW4/D", "action": "PRESS"}] if elapsed >= 0.02 else []
            def display(frame):
                if failure:
                    raise OSError("display failed")
                frames.append(frame)
            def sleep(elapsed):
                now[0] += elapsed
            if failure:
                with self.assertRaises(OSError):
                    snake.play(sample, display, colors.append, report=report, clock=lambda: now[0], sleep=sleep)
            else:
                snake.play(sample, display, colors.append, report=report, clock=lambda: now[0], sleep=sleep)
                self.assertEqual(report["stop_reason"], "D_exit")
                self.assertEqual(len(frames), 1)
            self.assertEqual(colors[-1], ())
            self.assertIsNone(report["hardware_passed"])

    def test_gpio_uses_existing_input_backend_and_never_claims_lcd_pins(self):
        backend = FakeGPIO(lambda pin: 1)
        with patch.object(common, "GPIOBackend", return_value=backend):
            with common.controls() as (sample, led):
                self.assertEqual(sample(0), (set(), []))
                led(("green",))
        self.assertEqual(len(backend.requests), 2)
        pins = {pin for resource in backend.requests for pin in resource.pins}
        self.assertFalse(pins & {8, 10, 11, 24, 25, 27})
        self.assertTrue(all(resource.closed for resource in backend.requests))
        self.assertEqual(backend.requests[1].writes[-1], [1, 1, 1])

    def test_previews_need_no_hardware_and_all_glyphs_are_valid(self):
        self.assertEqual(set(common.FONT), set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:-/ ."))
        self.assertTrue(all(len(glyph) == 14 for glyph in common.FONT.values()))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preview.png"
            with patch.object(common, "command", side_effect=AssertionError("must not call Linux tools")):
                self.assertEqual(snake.main(["--preview", str(path)]), 0)
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
