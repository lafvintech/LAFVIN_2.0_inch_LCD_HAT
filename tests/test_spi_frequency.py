import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020 import display_setup as setup


class FrequencyTransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.target = setup.Target(*(root / name for name in
            ("config", "firmware", "backup", "state", "hook")))
        self.original = b"# preserve exact bytes\r\ndtoverlay=vc4-kms-v3d\r\n[all]\r\n"
        self.target.config.write_bytes(self.original)
        setup.apply(self.target, *setup.read_assets())
        self.baseline = self.target.config.read_bytes()

    def snapshot(self):
        return {path.name: path.read_bytes() for path in self.target.__dict__.values()}

    def test_preview_does_not_write(self):
        before = self.snapshot()
        result = setup.set_spi_hz(self.target, 24000000)
        self.assertTrue(result["config_would_change"])
        self.assertFalse(result["applied"])
        self.assertEqual(before, self.snapshot())

    def test_tune_revert_and_full_uninstall_preserve_original_backup(self):
        setup.set_spi_hz(self.target, 24000000, write=True)
        self.assertIn(b"speed=24000000", self.target.config.read_bytes())
        self.assertTrue(setup.installation_matches(self.target, setup.read_state(self.target)))
        self.assertFalse(setup.apply(self.target, *setup.read_assets()))
        setup.set_spi_hz(self.target, 8000000, write=True)
        self.assertEqual(self.baseline, self.target.config.read_bytes())
        setup.set_spi_hz(self.target, 16000000, write=True)
        setup.rollback(self.target)
        self.assertEqual(self.original, self.target.config.read_bytes())
        self.assertEqual(self.original, self.target.backup.read_bytes())

    def test_user_edits_or_changed_assets_are_never_overwritten(self):
        for path in (self.target.config, self.target.firmware, self.target.hook, self.target.backup):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b"# external change")
                before = self.snapshot()
                with self.assertRaises(ValueError):
                    setup.set_spi_hz(self.target, 24000000, write=True)
                self.assertEqual(before, self.snapshot())
                path.write_bytes(original)

    def test_interruption_at_each_write_remains_recoverable(self):
        writer = setup.atomic_write
        for failed_write in (1, 2, 3):
            with self.subTest(failed_write=failed_write):
                saved = self.snapshot()
                calls = 0
                def fail(path, data, mode=0o644):
                    nonlocal calls
                    calls += 1
                    if calls == failed_write:
                        raise OSError("simulated interruption")
                    writer(path, data, mode)
                with patch.object(setup, "atomic_write", side_effect=fail):
                    with self.assertRaises(OSError):
                        setup.set_spi_hz(self.target, 24000000, write=True)
                self.assertTrue(setup.installation_matches(self.target, setup.read_state(self.target)))
                # Retry can complete or replace the interrupted change.
                setup.set_spi_hz(self.target, 8000000, write=True)
                self.assertEqual(self.baseline, self.target.config.read_bytes())
                setup.rollback(self.target)
                self.assertEqual(self.original, self.target.config.read_bytes())
                for path in self.target.__dict__.values():
                    path.write_bytes(saved[path.name])

    def test_full_rollback_accepts_both_sides_of_pending_change(self):
        for new_config_written in (False, True):
            with self.subTest(new_config_written=new_config_written):
                saved = self.snapshot()
                tuned = self.baseline.replace(b"speed=8000000", b"speed=24000000")
                state = setup.read_state(self.target)
                state["pending_after_sha256"] = setup.sha(tuned)
                self.target.state.write_text(json.dumps(state))
                if new_config_written:
                    self.target.config.write_bytes(tuned)
                setup.rollback(self.target)
                self.assertEqual(self.original, self.target.config.read_bytes())
                for path in self.target.__dict__.values():
                    path.write_bytes(saved[path.name])

    def test_invalid_rate_and_pending_hash_fail_without_writes(self):
        before = self.snapshot()
        with self.assertRaises(ValueError):
            setup.set_spi_hz(self.target, 48000000, write=True)
        self.assertEqual(before, self.snapshot())
        state = setup.read_state(self.target)
        state["pending_after_sha256"] = "not-a-valid-hash"
        self.target.state.write_text(json.dumps(state))
        before = self.snapshot()
        with self.assertRaises(ValueError):
            setup.set_spi_hz(self.target, 24000000, write=True)
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
