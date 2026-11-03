import copy
import json
import shutil
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lb020 import display_setup as display
from lb020 import installation
from lb020 import desktop_setup as desktop
from lb020.managed_files import FileTransaction, digest, restore, snapshot
from lb020.platform_info import Host, choose_initramfs, classify_model, detect


class HostDetectionTests(unittest.TestCase):
    def test_model_and_kernel_selection_distinguish_zero2_from_zero(self):
        for model, family in (("Raspberry Pi 3 Model B Plus Rev 1.3", "pi3"),
                              ("Raspberry Pi 4 Model B Rev 1.4", "pi4"),
                              ("Raspberry Pi 5 Model B Rev 1.1", "pi5"),
                              ("Raspberry Pi Zero 2 W Rev 1.0", "zero2w")):
            self.assertEqual(classify_model(model), family)
        with self.assertRaises(ValueError):
            classify_model("Raspberry Pi Zero W Rev 1.1")
        self.assertEqual(choose_initramfs("6.18-rpt-rpi-2712", "arm64", "pi5"), "initramfs_2712")
        self.assertEqual(choose_initramfs("6.12-rpt-rpi-v8", "armhf", "pi3"), "initramfs8")
        self.assertEqual(choose_initramfs("6.1-v7l+", "armhf", "pi4"), "initramfs7l")
        self.assertEqual(choose_initramfs("6.1-v7+", "armhf", "zero2w"), "initramfs7")

    def test_detect_records_userspace_separately_from_kernel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in (("proc/device-tree/model", "Raspberry Pi Zero 2 W Rev 1.0\0"),
                               ("etc/os-release", 'ID=debian\nVERSION_CODENAME="bookworm"\n'),
                               ("boot/firmware/config.txt", "auto_initramfs=1\n")):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data)
            host = detect(root, architecture="armhf", bits=32, kernel="6.12-rpt-rpi-v8")
            self.assertEqual(host.family, "zero2w")
            self.assertEqual(host.user_bits, 32)
            self.assertEqual(host.initramfs_name, "initramfs8")
            with self.assertRaises(ValueError):
                detect(root, architecture="amd64", bits=64, kernel="test")


class InstallerTransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        boot = self.root / "boot/firmware"
        boot.mkdir(parents=True)
        self.original_boot = b"dtparam=spi=on\nauto_initramfs=1\ndtoverlay=vc4-kms-v3d\n[all]\n"
        (boot / "config.txt").write_bytes(self.original_boot)
        self.user = SimpleNamespace(pw_name="pi", pw_dir=str(self.root / "home/pi"), pw_uid=0, pw_gid=0)
        self.host = Host("Raspberry Pi 5 Model B Rev 1.1", "pi5", "trixie", "arm64", 64,
                         "6.18-rpt-rpi-2712", str(boot), "initramfs_2712", True)
        self.installer = installation.Installer(self.host, self.user, Path(self.user.pw_dir) / ".config", self.root)
        for path in (self.installer.display_target.firmware.parent, self.installer.display_target.hook.parent):
            path.mkdir(parents=True, exist_ok=True)
        self.commands = []
        def fake_run(argv, **kwargs):
            self.commands.append(list(map(str, argv)))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        self.addCleanup(patch.stopall)
        patch.object(installation, "run", side_effect=fake_run).start()
        patch.object(installation.subprocess, "run", side_effect=fake_run).start()
        patch.object(installation.importlib, "import_module", return_value=SimpleNamespace()).start()
        patch.object(installation, "GPIOBackend", return_value=SimpleNamespace(version=2, discover=lambda pins: ("/dev/fake", "pinctrl-rp1"))).start()
        patch.object(self.installer, "validate_display", return_value=display.read_assets()).start()
        patch.object(self.installer, "validate_desktop").start()
        patch.object(self.installer, "ensure_identity").start()
        patch.object(self.installer, "chown_desktop").start()
        patch.object(self.installer, "refresh").start()
        patch.object(self.installer, "service_flags", return_value={"active": False, "enabled": False}).start()
        patch.object(installation.shutil, "which", return_value="/usr/bin/fake").start()

    def install(self, **kwargs):
        self.installer.install(desktop_enabled=True, skip_packages=True, **kwargs)

    def legacy_install(self):
        self.install()
        state = self.installer.read_state()
        new_unit = self.installer.service_path(installation.SERVICE)
        old_unit = self.installer.service_path(installation.LEGACY_SERVICE)
        old_bytes = new_unit.read_bytes().replace(
            b'LAFVIN 2.0 inch LCD HAT input', b'LB020 HAT input')
        old_unit.write_bytes(old_bytes)
        new_unit.unlink()
        record = state['files'].pop(str(new_unit))
        record['after_sha256'] = digest(old_bytes)
        state['files'][str(old_unit)] = record
        new_command = self.installer.at('/usr/local/bin/lafvin-lcd-hat')
        old_command = self.installer.at('/usr/local/bin/lb020')
        old_command.write_bytes(new_command.read_bytes())
        new_command.unlink()
        state['files'][str(old_command)] = state['files'].pop(str(new_command))
        state.pop('service_name', None)
        state['version'] = '0.1.4'
        self.installer.save(state)
        self.installer.service_flags.side_effect = lambda unit=installation.SERVICE: {
            'active': unit == installation.LEGACY_SERVICE, 'enabled': unit == installation.LEGACY_SERVICE}
        self.commands.clear()
        return state, old_unit, old_command

    def test_new_install_uses_only_branded_service_and_command(self):
        self.install()
        self.assertTrue(self.installer.service_path(installation.SERVICE).is_file())
        self.assertFalse(self.installer.service_path(installation.LEGACY_SERVICE).exists())
        self.assertTrue(self.installer.at('/usr/local/bin/lafvin-lcd-hat').is_file())
        self.assertFalse(self.installer.at('/usr/local/bin/lb020').exists())
        self.assertEqual(self.installer.read_state()['service_name'], installation.SERVICE)
        self.assertIn(['systemctl', 'enable', installation.SERVICE], self.commands)
        self.assertIn(['systemctl', 'start', installation.SERVICE], self.commands)

    def test_update_keeps_normal_mode_without_allocating_gpio_or_starting_runtime(self):
        from lb020 import modes
        self.install()
        modes.switch(self.installer, 'normal')
        before_boot = self.installer.display_target.config.read_bytes()
        self.commands.clear()
        with patch.object(installation, 'GPIOBackend', side_effect=AssertionError('must not probe GPIO')):
            self.install()
        self.assertEqual(self.installer.read_state()['mode'], 'normal')
        self.assertEqual(self.installer.display_target.config.read_bytes(), before_boot)
        self.assertNotIn(['systemctl', 'start', installation.SERVICE], self.commands)
        self.assertIn(['systemctl', 'disable', installation.SERVICE], self.commands)
        self.assertNotIn(desktop.BEGIN, (self.installer.user_config / 'kanshi/config').read_bytes())

    def test_update_in_normal_mode_can_save_frequency_scale_then_enable_them(self):
        from lb020 import modes
        self.install()
        modes.switch(self.installer, 'normal')
        self.install(spi_hz=16000000, desktop_scale=0.5)
        startup = self.installer.user_config / 'labwc/autostart'
        startup.parent.mkdir(parents=True)
        startup.write_text('kanshi &\n')
        modes.switch(self.installer, 'hat')
        self.assertIn(b'speed=16000000', self.installer.display_target.config.read_bytes())
        self.assertTrue((self.installer.user_config / 'kanshi/config').read_bytes().startswith(desktop.read_profile(0.5)))

    def test_failed_normal_mode_update_restores_normal_configuration_and_flags(self):
        from lb020 import modes
        self.install()
        modes.switch(self.installer, 'normal')
        previous = self.installer.read_state()
        boot = self.installer.display_target.config.read_bytes()
        original_run = installation.run
        def fail(argv, **kwargs):
            if argv[:2] == ['modprobe', 'uinput']:
                raise RuntimeError('update failed')
            return original_run(argv, **kwargs)
        with patch.object(installation, 'run', side_effect=fail), self.assertRaises(RuntimeError):
            self.install(spi_hz=8000000)
        self.assertEqual(self.installer.read_state(), previous)
        self.assertEqual(self.installer.display_target.config.read_bytes(), boot)
        self.assertEqual(display.read_state(self.installer.display_target)['requested_spi_hz'], 24000000)
        self.assertEqual(self.installer.read_state()['mode'], 'normal')

    def test_legacy_upgrade_stops_old_service_before_starting_new_and_keeps_settings(self):
        previous, old_unit, old_command = self.legacy_install()
        boot = self.installer.display_target.config.read_bytes()
        config = self.installer.at('/etc/lb020/runtime.json')
        custom = config.read_bytes().replace(b'"speed": 100', b'"speed": 75')
        config.write_bytes(custom)
        self.install()
        self.assertLess(self.commands.index(['systemctl', 'disable', '--now', installation.LEGACY_SERVICE]),
                        self.commands.index(['systemctl', 'start', installation.SERVICE]))
        self.assertFalse(old_unit.exists())
        self.assertFalse(old_command.exists())
        self.assertEqual(self.installer.display_target.config.read_bytes(), boot)
        self.assertEqual(config.read_bytes(), custom)
        self.install()
        self.assertFalse(old_unit.exists())
        self.installer.uninstall()
        self.assertFalse(old_unit.exists())
        self.assertFalse(old_command.exists())
        self.assertFalse(self.installer.service_path(installation.SERVICE).exists())

    def test_failed_migration_restores_old_unit_command_flags_and_manifest(self):
        previous, old_unit, old_command = self.legacy_install()
        old_bytes, command_bytes = old_unit.read_bytes(), old_command.read_bytes()
        original_run = installation.run
        def fail(argv, **kwargs):
            if argv == ['systemctl', 'start', installation.SERVICE]:
                raise RuntimeError('new service failed')
            return original_run(argv, **kwargs)
        with patch.object(installation, 'run', side_effect=fail), self.assertRaises(RuntimeError):
            self.install()
        self.assertEqual(old_unit.read_bytes(), old_bytes)
        self.assertEqual(old_command.read_bytes(), command_bytes)
        self.assertEqual(self.installer.read_state(), previous)
        self.assertFalse(self.installer.service_path(installation.SERVICE).exists())
        self.assertIn(['systemctl', 'enable', installation.LEGACY_SERVICE], self.commands)
        self.assertIn(['systemctl', 'start', installation.LEGACY_SERVICE], self.commands)

    def test_interrupted_retirement_recovers_deleted_unit_from_write_ahead_record(self):
        previous, old_unit, old_command = self.legacy_install()
        old_bytes = old_unit.read_bytes()
        state = copy.deepcopy(previous)
        state['service_name'] = installation.SERVICE
        state['pending'] = {'previous': previous, 'changes': [], 'display_added': False,
                            'rotation_added': False, 'service_name': installation.SERVICE,
                            'service_before': {'active': False, 'enabled': False},
                            'legacy_service_before': {'active': True, 'enabled': True}}
        state['pending']['changes'].append({'path': str(old_unit), 'before': snapshot(old_unit),
                                             'after_sha256': None})
        self.installer.save(state)
        old_unit.unlink()  # Simulate losing power before the post-delete manifest write.
        self.installer.recover(self.installer.read_state())
        self.assertEqual(old_unit.read_bytes(), old_bytes)
        self.assertEqual(self.installer.read_state(), previous)
        self.assertIn(['systemctl', 'start', installation.LEGACY_SERVICE], self.commands)

    def test_unowned_legacy_unit_is_rejected_before_commands_or_state_changes(self):
        old_unit = self.installer.service_path(installation.LEGACY_SERVICE)
        old_unit.parent.mkdir(parents=True)
        old_unit.write_bytes(b'someone else owns this service')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.commands, [])
        self.assertFalse(self.installer.state_path.exists())
        self.assertEqual(old_unit.read_bytes(), b'someone else owns this service')

    def test_changed_legacy_unit_or_command_is_preserved_before_migration(self):
        previous, old_unit, old_command = self.legacy_install()
        original = old_unit.read_bytes()
        old_unit.write_bytes(b'external service edit')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.commands, [])
        old_unit.write_bytes(original)
        old_command.write_bytes(b'external command edit')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.commands, [])
        self.assertEqual(old_command.read_bytes(), b'external command edit')
        self.assertEqual(self.installer.read_state(), previous)

    def test_old_pending_transaction_restores_the_old_service_name(self):
        previous, old_unit, old_command = self.legacy_install()
        state = copy.deepcopy(previous)
        state['pending'] = {'previous': previous, 'changes': [], 'display_added': False,
                            'rotation_added': False, 'service_before': {'active': True, 'enabled': True}}
        self.installer.save(state)
        self.installer.recover(state)
        self.assertIn(['systemctl', 'start', installation.LEGACY_SERVICE], self.commands)
        self.assertNotIn(['systemctl', 'start', installation.SERVICE], self.commands)
        self.assertEqual(self.installer.read_state(), previous)

    def test_game_recovery_record_blocks_install_before_service_changes(self):
        game_state = self.installer.at('/run/lb020-game-state.json')
        game_state.parent.mkdir(parents=True)
        game_state.write_text('recover the existing game first')
        with self.assertRaisesRegex(ValueError, 'game'):
            self.install()
        self.assertEqual(self.commands, [])
        self.assertFalse(self.installer.state_path.exists())

    def test_fresh_install_persists_24mhz_and_scale_0_8_then_reinstall_keeps_them(self):
        self.install()
        boot = self.installer.display_target.config.read_bytes()
        config = self.installer.user_config / "kanshi/config"
        self.assertIn(b"speed=24000000", boot)
        self.assertEqual(config.read_bytes(), desktop.read_profile(0.8))
        self.assertEqual(self.installer.read_state()["desktop_scale"], 0.8)
        self.assertTrue(display.installation_matches(
            self.installer.display_target, display.read_state(self.installer.display_target)))
        self.install()
        self.assertEqual(self.installer.display_target.config.read_bytes(), boot)
        self.assertEqual(config.read_bytes(), desktop.read_profile(0.8))

    def test_legacy_8mhz_and_later_16mhz_are_kept_without_explicit_parameters(self):
        display.apply(self.installer.display_target, *display.read_assets())
        self.install(desktop_scale=0.5)
        config = self.installer.user_config / "kanshi/config"
        for frequency in (8000000, 16000000):
            with self.subTest(frequency=frequency):
                display.set_spi_hz(self.installer.display_target, frequency, write=True)
                before = self.installer.display_target.config.read_bytes()
                self.install()
                self.assertEqual(self.installer.display_target.config.read_bytes(), before)
                self.assertIn(f"speed={frequency}".encode(), before)
                self.assertEqual(config.read_bytes(), desktop.read_profile(0.5))

    def test_explicit_8mhz_on_fresh_install_overrides_default_and_survives_update(self):
        self.install(spi_hz=8000000)
        before = self.installer.display_target.config.read_bytes()
        self.assertIn(b"speed=8000000", before)
        self.install()
        self.assertEqual(self.installer.display_target.config.read_bytes(), before)

    def test_explicit_24mhz_and_0_8_upgrade_legacy_settings_together(self):
        self.install(spi_hz=8000000, desktop_scale=0.5)
        self.install(spi_hz=24000000, desktop_scale=0.8)
        self.assertIn(b"speed=24000000", self.installer.display_target.config.read_bytes())
        config = self.installer.user_config / "kanshi/config"
        self.assertEqual(config.read_bytes(), desktop.read_profile(0.8))
        self.assertNotIn("pending", self.installer.read_state())
        self.assertTrue(display.installation_matches(
            self.installer.display_target, display.read_state(self.installer.display_target)))

    def test_install_adopts_existing_24mhz_and_is_repeatable(self):
        display.apply(self.installer.display_target, *display.read_assets())
        display.set_spi_hz(self.installer.display_target, 24000000, write=True)
        before = self.installer.display_target.config.read_bytes()
        self.install()
        state = self.installer.read_state()
        self.assertEqual(state["phase"], "configured")
        self.assertNotIn("pending", state)
        self.assertEqual(before, self.installer.display_target.config.read_bytes())
        self.install()
        self.assertEqual(before, self.installer.display_target.config.read_bytes())
        profile = self.installer.user_config / "kanshi/config"
        self.assertEqual(profile.read_bytes().count(b"profile lb020_lcd"), 1)
        self.assertTrue(self.installer.at("/opt/lb020/lb020/runtime.py").is_file())

    def test_install_then_uninstall_restores_boot_and_preserves_user_edits(self):
        self.install()
        runtime = self.installer.at("/etc/lb020/runtime.json")
        customized = runtime.read_bytes().replace(b'"speed": 100', b'"speed": 80')
        runtime.write_bytes(customized)
        self.installer.uninstall()
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)
        self.assertEqual(runtime.read_bytes(), customized)
        self.assertFalse(self.installer.at("/etc/systemd/system/lafvin-lcd-hat.service").exists())
        self.assertFalse(self.installer.state_path.exists())

    def test_service_failure_rolls_back_new_install(self):
        original = installation.run
        def fail_start(argv, **kwargs):
            if argv == ["systemctl", "start", "lafvin-lcd-hat.service"]:
                raise RuntimeError("simulated startup failure")
            return original(argv, **kwargs)
        with patch.object(installation, "run", side_effect=fail_start):
            with self.assertRaises(RuntimeError):
                self.install()
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)
        self.assertFalse(self.installer.state_path.exists())
        self.assertFalse(self.installer.at("/etc/systemd/system/lafvin-lcd-hat.service").exists())
        self.assertFalse(self.installer.display_target.state.exists())

    def test_failed_adoption_preserves_preexisting_display(self):
        display.apply(self.installer.display_target, *display.read_assets())
        before = self.installer.display_target.config.read_bytes()
        original = installation.run
        def fail(argv, **kwargs):
            if argv[:2] == ["modprobe", "uinput"]:
                raise RuntimeError("simulated modprobe failure")
            return original(argv, **kwargs)
        with patch.object(installation, "run", side_effect=fail), self.assertRaises(RuntimeError):
            self.install(spi_hz=24000000)
        self.assertEqual(before, self.installer.display_target.config.read_bytes())
        self.assertTrue(self.installer.display_target.state.exists())

    def test_unowned_file_not_overwritten_and_changed_managed_file_not_removed(self):
        path = self.installer.at("/usr/local/bin/lafvin-lcd-hat")
        path.parent.mkdir(parents=True)
        path.write_bytes(b"someone else's command")
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(path.read_bytes(), b"someone else's command")
        path.unlink()
        self.install()
        unit = self.installer.at("/etc/systemd/system/lafvin-lcd-hat.service")
        unit.write_bytes(b"external edited unit")
        commands_before = len(self.commands)
        with self.assertRaises(ValueError):
            self.installer.uninstall()
        self.assertEqual(len(self.commands), commands_before)
        self.assertTrue(self.installer.display_target.state.exists())

    def test_interrupted_file_write_can_be_recovered_before_next_install(self):
        state = {"schema_version": 1, "project": "LB020", "files": {}, "desktop_user": "pi",
                 "user_config": str(self.installer.user_config), "pending": {
                     "previous": None, "changes": [], "display_added": False, "rotation_added": False,
                     "service_before": {"active": False, "enabled": False}}}
        self.installer.save(state)
        transaction = FileTransaction(self.installer.state_path, state, self.installer.save, self.installer.allowed_file)
        path = self.installer.at("/opt/lb020/interrupted.py")
        transaction.put(path, b"partial deployment")
        self.installer.recover(self.installer.read_state())
        self.assertFalse(path.exists())
        self.assertFalse(self.installer.state_path.exists())

    def test_manifest_cannot_remove_outside_install_locations(self):
        state = {"files": {str(self.root / "unrelated.txt"): {"before": None, "after_sha256": "0" * 64}}}
        transaction = FileTransaction(self.installer.state_path, state, self.installer.save, self.installer.allowed_file)
        with self.assertRaises(ValueError):
            transaction.removal_plan()

    def test_failed_update_restores_previous_deployed_code_and_state(self):
        self.install()
        previous = copy.deepcopy(self.installer.read_state())
        path = self.installer.deployed / "lb020/runtime.py"
        original = path.read_bytes()
        state = copy.deepcopy(previous)
        state["pending"] = {"previous": previous, "changes": [], "display_added": False,
                            "rotation_added": False, "service_before": {"active": False, "enabled": False}}
        self.installer.save(state)
        FileTransaction(self.installer.state_path, state, self.installer.save, self.installer.allowed_file).put(
            path, b"# simulated new version\n")
        self.installer.recover(self.installer.read_state())
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.installer.read_state(), previous)

    def test_upgrade_updates_stock_D_default_but_preserves_customized_config(self):
        legacy = self.root / "legacy-source"
        for name in ("lb020", "config"):
            shutil.copytree(ROOT / name, legacy / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("hatctl.py", "install.py", "uninstall.py"):
            shutil.copyfile(ROOT / name, legacy / name)
        defaults = json.loads((legacy / "config/runtime.json").read_text())
        defaults["exit_button"] = "SW4/D"
        for key in tuple(defaults):
            if key.startswith("acceleration_"):
                defaults.pop(key)
        (legacy / "config/runtime.json").write_text(json.dumps(defaults, indent=2) + "\n")
        self.installer.source = legacy
        self.install()
        path = self.installer.at("/etc/lb020/runtime.json")
        self.assertEqual(json.loads(path.read_text())["exit_button"], "SW4/D")
        self.installer.source = ROOT
        self.install()
        self.assertIsNone(json.loads(path.read_text())["exit_button"])
        self.assertTrue(json.loads(path.read_text())["acceleration_enabled"])
        customized = json.loads(path.read_text())
        customized.update(speed=75, exit_button="SW4/D", acceleration_enabled=False)
        custom_bytes = (json.dumps(customized, indent=2) + "\n").encode()
        path.write_bytes(custom_bytes)
        self.install()
        self.assertEqual(path.read_bytes(), custom_bytes)

    def test_runtime_settings_are_kept_on_reinstall(self):
        self.install()
        path = self.installer.at("/etc/lb020/runtime.json")
        customized = path.read_bytes().replace(b'"speed": 100', b'"speed": 75')
        path.write_bytes(customized)
        self.install()
        self.assertEqual(path.read_bytes(), customized)

    def test_desktop_scale_survives_reinstall_and_standalone_change_then_uninstalls(self):
        self.install(desktop_scale=0.5)
        config = self.installer.user_config / "kanshi/config"
        self.assertEqual(self.installer.read_state()["desktop_scale"], 0.5)
        self.install()
        self.assertEqual(config.read_bytes(), desktop.read_profile(0.5))
        desktop.configure(config, desktop.read_profile(0.4), "apply")
        self.install()
        self.assertEqual(self.installer.read_state()["desktop_scale"], 0.4)
        self.installer.uninstall()
        self.assertEqual(config.read_bytes(), b"")
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)

    def test_install_switches_0_5_to_0_8_and_retains_it_on_regular_update(self):
        self.install(desktop_scale=0.5)
        config = self.installer.user_config / "kanshi/config"
        self.install(desktop_scale=0.8)
        self.assertEqual(config.read_bytes(), desktop.read_profile(0.8))
        self.install()
        self.assertEqual(self.installer.read_state()["desktop_scale"], 0.8)

    def test_failed_scale_update_restores_previous_profile_and_user_tail(self):
        self.install()
        config = self.installer.user_config / "kanshi/config"
        original = config.read_bytes() + b"# later desktop user edit\n"
        config.write_bytes(original)
        previous = copy.deepcopy(self.installer.read_state())
        original_run = installation.run
        def fail(argv, **kwargs):
            if argv[:2] == ["modprobe", "uinput"]:
                self.assertIn(b"scale 0.5", config.read_bytes())
                raise RuntimeError("simulated failure after changing scale")
            return original_run(argv, **kwargs)
        with patch.object(installation, "run", side_effect=fail), self.assertRaises(RuntimeError):
            self.install(desktop_scale=0.5)
        self.assertEqual(config.read_bytes(), original)
        self.assertEqual(self.installer.read_state(), previous)

    def test_desktop_scale_is_rejected_without_desktop_before_mutations(self):
        with self.assertRaises(ValueError):
            self.installer.install(desktop_enabled=False, skip_packages=True, desktop_scale=0.5)
        self.assertFalse(self.installer.state_path.exists())
        self.assertEqual(self.commands, [])

    def test_interrupted_scale_change_recovers_old_profile(self):
        self.install()
        config = self.installer.user_config / "kanshi/config"
        previous = copy.deepcopy(self.installer.read_state())
        old_bytes = config.read_bytes()
        updated = desktop.read_profile(0.5)
        state = copy.deepcopy(previous)
        state["pending"] = {"previous": previous, "changes": [], "display_added": False,
                            "rotation_added": False, "service_before": {"active": False, "enabled": False},
                            "rotation_change": {"before": snapshot(config), "after_sha256": digest(updated)}}
        self.installer.save(state)
        config.write_bytes(updated)
        self.installer.recover(self.installer.read_state())
        self.assertEqual(config.read_bytes(), old_bytes)
        self.assertEqual(self.installer.read_state(), previous)

    def test_interrupted_scale_change_does_not_overwrite_external_edit(self):
        self.install()
        config = self.installer.user_config / "kanshi/config"
        previous = copy.deepcopy(self.installer.read_state())
        state = copy.deepcopy(previous)
        state["pending"] = {"previous": previous, "changes": [], "display_added": False,
                            "rotation_added": False, "service_before": {"active": False, "enabled": False},
                            "rotation_change": {"before": snapshot(config),
                                                "after_sha256": digest(desktop.read_profile(0.5))}}
        self.installer.save(state)
        external = desktop.read_profile(0.5) + b"# edit during interrupted install\n"
        config.write_bytes(external)
        with self.assertRaises(ValueError):
            self.installer.recover(self.installer.read_state())
        self.assertEqual(config.read_bytes(), external)

    def test_created_desktop_directories_are_assigned_to_desktop_user(self):
        path = self.installer.user_config / "kanshi/config"
        with patch.object(self.installer, "chown_desktop") as chown:
            self.installer.prepare_desktop_directory(path)
        self.assertTrue(path.parent.is_dir())
        self.assertIn(((path.parent,),), [(call.args,) for call in chown.call_args_list])

    def test_conditional_boot_defaults_are_not_assumed_active(self):
        self.installer.display_target.config.write_bytes(
            b'[pi4]\nauto_initramfs=1\ndtoverlay=vc4-kms-v3d\n[all]\n')
        with self.assertRaisesRegex(ValueError, "unconditional"):
            installation.Installer.validate_display(self.installer)


if __name__ == "__main__":
    unittest.main()
