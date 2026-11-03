from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020 import desktop_setup as rotation


class RotationConfigTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.config = Path(temporary.name) / "kanshi/config"
        self.profile = rotation.read_profile()

    def test_preview_writes_nothing_and_apply_does_not_duplicate(self):
        self.assertTrue(rotation.configure(self.config, self.profile))
        self.assertFalse(self.config.parent.exists())
        self.assertTrue(rotation.configure(self.config, self.profile, "apply"))
        self.assertFalse(rotation.configure(self.config, self.profile, "apply"))
        self.assertEqual(self.config.read_bytes(), self.profile)
        self.assertIn(b"transform 90", self.profile)

    def test_preserves_existing_profiles_bytes_and_later_edits_on_removal(self):
        self.config.parent.mkdir()
        original = b'# user profile\r\nprofile hdmi {\r\n output HDMI-A-1 enable\r\n}\r\n'
        self.config.write_bytes(original)
        rotation.configure(self.config, self.profile, "apply")
        self.assertEqual(self.config.read_bytes(), self.profile + original)
        backup = self.config.with_name("config.lb020-before")
        self.assertEqual(backup.read_bytes(), original)
        edited = original + b"# later user edit\n"
        self.config.write_bytes(self.profile + edited)
        rotation.configure(self.config, self.profile, "rollback")
        self.assertEqual(self.config.read_bytes(), edited)
        self.assertEqual(backup.read_bytes(), original)

    def test_changed_managed_block_and_different_backup_are_not_overwritten(self):
        rotation.configure(self.config, self.profile, "apply")
        changed = self.profile.replace(b"transform 90", b"transform 270")
        self.config.write_bytes(changed)
        for mode in ("check", "apply", "rollback"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                rotation.configure(self.config, self.profile, mode)
        self.assertEqual(changed, self.config.read_bytes())
        self.config.write_bytes(b"# unrelated config\n")
        with self.assertRaises(ValueError):
            rotation.configure(self.config, self.profile, "apply")
        self.assertEqual(b"# unrelated config\n", self.config.read_bytes())

    def test_config_write_failure_leaves_original_and_backup_intact(self):
        self.config.parent.mkdir()
        original = b"# preserve me\n"
        self.config.write_bytes(original)
        with patch.object(rotation, "atomic_write", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                rotation.configure(self.config, self.profile, "apply")
        self.assertEqual(original, self.config.read_bytes())
        self.assertEqual(original, self.config.with_name("config.lb020-before").read_bytes())

    def test_custom_kanshi_config_is_not_silently_ignored(self):
        path = self.config.parent / "autostart"
        path.parent.mkdir()
        path.write_text('/usr/bin/kanshi --config /another/config &\n')
        with self.assertRaises(ValueError):
            rotation.has_kanshi_startup([path])
        path.write_text('# kanshi is disabled\necho kanshi-disabled\n')
        with self.assertRaises(ValueError):
            rotation.has_kanshi_startup([path])

    def test_scales_keep_native_mode_and_rotation_with_expected_logical_size(self):
        for scale, dimensions in ((1, (320, 240)), (0.8, (400, 300)), (0.5, (640, 480)), (0.4, (800, 600))):
            with self.subTest(scale=scale):
                profile = rotation.read_profile(scale)
                self.assertIn(b"mode 240x320", profile)
                self.assertIn(b"transform 90", profile)
                self.assertEqual(rotation.logical_size(profile), dimensions)
        for invalid in (True, 0, -1, 0.25, float("nan"), "0.5"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rotation.read_profile(invalid)

    def test_scale_switch_preserves_other_profiles_and_original_backup(self):
        self.config.parent.mkdir()
        original = b"# user config\r\nprofile external {\r\n output HDMI-A-1 enable\r\n}\r\n"
        self.config.write_bytes(original)
        rotation.configure(self.config, self.profile, "apply")
        backup = self.config.with_name("config.lb020-before")
        user_tail = original + b"# edited after install\n"
        self.config.write_bytes(self.profile + user_tail)
        for scale in (0.5, 0.8, 0.4, 1):
            with self.subTest(scale=scale):
                profile = rotation.read_profile(scale)
                prior = self.config.read_bytes()
                self.assertTrue(rotation.configure(self.config, profile, "check"))
                self.assertEqual(self.config.read_bytes(), prior)
                self.assertTrue(rotation.configure(self.config, profile, "apply"))
                self.assertEqual(self.config.read_bytes(), profile + user_tail)
                self.assertEqual(backup.read_bytes(), original)
                self.assertEqual(rotation.select_profile(self.config), profile)
                self.assertFalse(rotation.configure(self.config, profile, "apply"))
        rotation.configure(self.config, rotation.read_profile(0.5), "apply")
        rotation.configure(self.config, self.profile, "rollback")
        self.assertEqual(self.config.read_bytes(), user_tail)

    def test_unknown_scale_or_duplicate_block_is_not_overwritten(self):
        self.config.parent.mkdir()
        for data in (self.profile.replace(b"scale 1 ", b"scale 0.6 "),
                     rotation.read_profile(0.5) + self.profile):
            with self.subTest(data=data):
                self.config.write_bytes(data)
                for mode in ("check", "apply", "rollback"):
                    with self.assertRaises(ValueError):
                        rotation.configure(self.config, self.profile, mode)
                self.assertEqual(self.config.read_bytes(), data)

    def test_scale_update_failure_keeps_previous_working_profile(self):
        rotation.configure(self.config, self.profile, "apply")
        with patch.object(rotation, "atomic_write", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                rotation.configure(self.config, rotation.read_profile(0.5), "apply")
        self.assertEqual(self.config.read_bytes(), self.profile)
        self.assertEqual(rotation.select_profile(self.config, 0.4), rotation.read_profile(0.4))

    def test_new_desktop_defaults_to_0_8_without_replacing_existing_choice(self):
        self.assertEqual(rotation.select_profile(self.config), rotation.read_profile(0.8))
        rotation.configure(self.config, rotation.read_profile(0.5), "apply")
        self.assertEqual(rotation.select_profile(self.config), rotation.read_profile(0.5))


if __name__ == "__main__":
    unittest.main()
