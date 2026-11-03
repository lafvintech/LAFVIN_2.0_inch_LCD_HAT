import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020.firmware import encode_commands
from lb020 import display_setup as setup


class FirmwareTests(unittest.TestCase):
    def test_wire_format_matches_kernel_v1_example(self):
        result = encode_commands("command 0x11\ndelay 120\ncommand 0xb1 0x01 0x2c 0x2d\ncommand 0x29")
        expected = bytes.fromhex("4d4950492044424900000000000000011100000178b103012c2d2900")
        self.assertEqual(result, expected)

    def test_rejects_ambiguous_nop_delay_and_invalid_bytes(self):
        for text in ("command 0x00 20", "command 256", "delay 256", "delay -1", "delay 0", "# empty", "bogus 1"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                encode_commands(text)

    def test_repository_binary_matches_source_and_overlay_is_native(self):
        fragment, firmware, hook = setup.read_assets()
        self.assertIn(b"width=240,height=320", fragment)
        self.assertIn(b"speed=8000000", fragment)
        self.assertIn(b"lb020-st7789p3\\0panel-mipi-dbi-spi", fragment)
        self.assertIn(b"cp -p /lib/firmware/lb020-st7789p3.bin", hook)
        # Decode all command records independently and check the panel settings.
        records = []
        offset = 16
        while offset < len(firmware):
            command, size = firmware[offset:offset + 2]
            parameters = firmware[offset + 2:offset + 2 + size]
            self.assertEqual(len(parameters), size)
            records.append((command, parameters))
            offset += 2 + size
        self.assertEqual(offset, len(firmware))
        self.assertIn((0x3a, b"\x55"), records)
        self.assertIn((0x36, b"\x00"), records)
        self.assertIn((0x21, b""), records)
        self.assertIn((0x29, b""), records)

    def test_early_boot_image_requires_firmware_during_install_only(self):
        for required, listing, should_fail in (
            (True, "usr/lib/firmware/lb020-st7789p3.bin\n", False),
            (True, "usr/lib/firmware/other.bin\n", True),
            (False, "usr/lib/firmware/other.bin\n", False),
        ):
            with self.subTest(required=required, listing=listing):
                with patch.object(setup.platform, "release", return_value="6.18.50+rpt-rpi-2712"), \
                     patch.object(setup.Path, "is_file", return_value=True), \
                     patch.object(setup.subprocess, "run", side_effect=[
                         SimpleNamespace(), SimpleNamespace(stdout=listing)]):
                    if should_fail:
                        with self.assertRaises(ValueError):
                            setup.refresh_initramfs(expect_firmware=required)
                    else:
                        setup.refresh_initramfs(expect_firmware=required)


class BootMutationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        directory = Path(self.temporary.name)
        self.target = setup.Target(directory / "config.txt", directory / "panel.bin",
            directory / "config.before", directory / "state.json", directory / "hook")
        self.original = b"# keep comments\r\ndtoverlay=vc4-kms-v3d\r\n[pi5]\r\ndtoverlay=nospi10"
        self.target.config.write_bytes(self.original)
        self.fragment, self.firmware, self.hook = setup.read_assets()

    def apply(self, **kwargs):
        return setup.apply(self.target, self.fragment, self.firmware, self.hook, **kwargs)

    def test_apply_is_idempotent_and_rollback_restores_exact_bytes(self):
        def refresh():
            self.assertEqual(self.target.config.read_bytes(), self.original)
            self.assertTrue(self.target.firmware.exists())
            self.assertTrue(self.target.hook.exists())
        self.assertTrue(self.apply(refresh=refresh))
        installed = self.target.config.read_bytes()
        self.assertTrue(installed.startswith(self.original))
        self.assertEqual(installed.count(setup.BEGIN), 1)
        self.assertIn(b"[all]", installed)
        self.assertFalse(self.apply())
        setup.rollback(self.target)
        self.assertEqual(self.target.config.read_bytes(), self.original)
        self.assertEqual(self.target.backup.read_bytes(), self.original)
        self.assertFalse(self.target.firmware.exists())
        self.assertFalse(self.target.hook.exists())
        self.assertFalse(self.target.state.exists())
        self.assertTrue(self.apply())  # A retained, identical backup can be reused.

    def test_rollback_refuses_to_overwrite_later_config_edits(self):
        self.apply()
        changed = self.target.config.read_bytes() + b"\n# user edit\n"
        self.target.config.write_bytes(changed)
        with self.assertRaises(ValueError):
            setup.rollback(self.target)
        self.assertEqual(self.target.config.read_bytes(), changed)
        self.assertTrue(self.target.firmware.exists())

    def test_existing_firmware_or_hook_is_not_overwritten(self):
        for path in (self.target.firmware, self.target.hook):
            with self.subTest(path=path):
                path.write_bytes(b"other owner's file")
                with self.assertRaises(ValueError):
                    self.apply()
                self.assertEqual(path.read_bytes(), b"other owner's file")
                self.assertEqual(self.target.config.read_bytes(), self.original)
                self.assertFalse(self.target.backup.exists())
                path.unlink()

    def test_changed_managed_firmware_blocks_rollback_before_any_changes(self):
        self.apply()
        installed = self.target.config.read_bytes()
        self.target.firmware.write_bytes(b"later firmware")
        with self.assertRaises(ValueError):
            setup.rollback(self.target)
        self.assertEqual(self.target.config.read_bytes(), installed)
        self.assertTrue(self.target.hook.exists())

    def test_initramfs_failure_restores_files_before_boot_config_is_enabled(self):
        def fail():
            raise RuntimeError("simulated image generation failure")
        with self.assertRaises(RuntimeError):
            self.apply(refresh=fail)
        self.assertEqual(self.target.config.read_bytes(), self.original)
        self.assertFalse(self.target.firmware.exists())
        self.assertFalse(self.target.hook.exists())
        self.assertFalse(self.target.state.exists())

    def test_interrupted_preparation_can_be_rolled_back(self):
        self.apply()
        self.target.config.write_bytes(self.original)
        setup.rollback(self.target)
        self.assertEqual(self.target.config.read_bytes(), self.original)
        self.assertFalse(self.target.firmware.exists())

    def test_unreviewed_include_or_existing_panel_is_rejected(self):
        for extra in (b"\ninclude extra.txt", b"\ndtoverlay=mipi-dbi-spi,spi0-0"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                setup.append_config(self.original + extra, self.fragment)

    def test_config_write_failure_cleans_up_prepared_files(self):
        writer = setup.atomic_write
        def fail_config(path, data, mode=0o644):
            if path == self.target.config:
                raise OSError("simulated boot config write failure")
            return writer(path, data, mode)
        with patch.object(setup, "atomic_write", side_effect=fail_config):
            with self.assertRaises(OSError):
                self.apply()
        self.assertEqual(self.target.config.read_bytes(), self.original)
        self.assertFalse(self.target.firmware.exists())
        self.assertFalse(self.target.hook.exists())
        self.assertFalse(self.target.state.exists())

    def test_corrupt_backup_blocks_rollback_before_any_changes(self):
        self.apply()
        installed = self.target.config.read_bytes()
        self.target.backup.write_bytes(b"damaged backup")
        with self.assertRaises(ValueError):
            setup.rollback(self.target)
        self.assertEqual(self.target.config.read_bytes(), installed)
        self.assertTrue(self.target.firmware.exists())


if __name__ == "__main__":
    unittest.main()
