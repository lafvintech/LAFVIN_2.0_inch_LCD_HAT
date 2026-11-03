import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020 import SERVICE
from lb020 import desktop_setup as desktop, display_setup as display, installation, modes
from lb020.managed_files import digest, snapshot
from lb020.platform_info import Host


class ModeSwitchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        boot = self.root / 'boot/firmware'
        boot.mkdir(parents=True)
        self.original = b'# original HDMI settings\r\nauto_initramfs=1\r\ndtoverlay=vc4-kms-v3d\r\n[all]\r\n'
        (boot / 'config.txt').write_bytes(self.original)
        user = SimpleNamespace(pw_name='pi', pw_dir=str(self.root / 'home/pi'), pw_uid=0, pw_gid=0)
        host = Host('Raspberry Pi 5 Model B Rev 1.1', 'pi5', 'trixie', 'arm64', 64,
                    '6.18-rpt-rpi-2712', str(boot), 'initramfs_2712', True)
        self.installer = installation.Installer(host, user, Path(user.pw_dir) / '.config', self.root)
        self.panel = self.installer.display_target
        for path in (self.panel.firmware.parent, self.panel.hook.parent):
            path.mkdir(parents=True, exist_ok=True)
        display.apply(self.panel, *display.read_assets())
        display.set_spi_hz(self.panel, 24000000, write=True)
        self.boot_hat = self.panel.config.read_bytes()
        self.kanshi = self.installer.user_config / 'kanshi/config'
        self.kanshi.parent.mkdir(parents=True)
        self.previous_desktop = b'# keep the users original layout\n'
        self.kanshi.write_bytes(self.previous_desktop)
        desktop.configure(self.kanshi, desktop.read_profile(0.8), 'apply')
        startup = self.installer.user_config / 'labwc/autostart'
        startup.parent.mkdir()
        startup.write_text('kanshi &\n')
        unit = self.installer.service_path(SERVICE)
        unit.parent.mkdir(parents=True)
        unit.write_bytes(b'[Service]\nUser=lb020\n')
        self.installer.save({'schema_version': 1, 'project': 'LB020', 'desktop_user': 'pi',
            'user_config': str(self.installer.user_config), 'version': '0.1.5', 'phase': 'configured',
            'service_name': SERVICE, 'desktop_rotation': True, 'desktop_scale': 0.8,
            'files': {str(unit): {'before': None, 'after_sha256': digest(unit.read_bytes())}}})
        self.commands = []
        self.addCleanup(patch.stopall)
        patch.object(installation, 'run', side_effect=lambda argv, **kw: self.commands.append(argv)).start()
        patch.object(self.installer, 'service_flags', return_value={'active': True, 'enabled': True}).start()

    def files(self):
        return {str(path): snapshot(path) for path in (*modes.mode_files(self.installer), self.installer.state_path)}

    def switch(self, target, **kw):
        return modes.switch(self.installer, target, **kw)

    def test_normal_disables_only_hat_and_keeps_assets_and_settings_for_return(self):
        result = self.switch('normal')
        active = [line for line in self.panel.config.read_bytes().splitlines() if not line.startswith(b'#')]
        self.assertFalse(any(b'mipi-dbi-spi' in line for line in active))
        self.assertTrue(self.panel.config.read_bytes().startswith(self.original))
        self.assertEqual(self.kanshi.read_bytes(), self.previous_desktop)
        self.assertEqual(self.panel.backup.read_bytes(), self.original)
        self.assertTrue(self.panel.firmware.exists())
        self.assertTrue(self.panel.hook.exists())
        self.assertEqual(result['requested_spi_hz'], 24000000)
        self.assertEqual(self.installer.read_state()['desktop_scale'], 0.8)
        self.assertEqual(self.commands, [['systemctl', 'disable', '--now', SERVICE]])

    def test_hat_restores_exact_layout_and_enables_next_boot_without_starting_gpio(self):
        self.switch('normal')
        self.commands.clear()
        self.switch('hat')
        self.assertEqual(self.panel.config.read_bytes(), self.boot_hat)
        self.assertEqual(self.kanshi.read_bytes(), desktop.read_profile(0.8) + self.previous_desktop)
        self.assertEqual(self.commands, [['systemctl', 'enable', SERVICE]])
        self.assertEqual(self.installer.read_state()['mode'], 'hat')

    def test_repeated_switches_do_not_duplicate_or_accumulate_configuration(self):
        self.switch('normal')
        normal = self.files()
        self.switch('normal')
        self.assertEqual(self.files(), normal)
        self.switch('hat')
        hat = self.files()
        self.switch('hat')
        self.assertEqual(self.files(), hat)
        self.assertEqual(self.panel.config.read_bytes().count(display.BEGIN), 1)

    def test_read_only_preview_never_changes_files_or_service(self):
        before = self.files()
        self.assertTrue(self.switch('normal', check=True)['files_would_change'])
        self.assertEqual(before, self.files())
        self.assertEqual(self.commands, [])

    def test_user_desktop_edits_in_normal_mode_survive_enable_disable_and_keep_backup(self):
        self.switch('normal')
        custom = self.previous_desktop + b'profile work { output HDMI-A-1 mode preferred }\n'
        self.kanshi.write_bytes(custom)
        self.switch('hat')
        self.assertEqual(self.kanshi.read_bytes(), desktop.read_profile(0.8) + custom)
        self.switch('normal')
        self.assertEqual(self.kanshi.read_bytes(), custom)
        self.assertEqual(self.kanshi.with_name('config.lb020-before').read_bytes(), self.previous_desktop)

    def test_custom_frequency_and_scale_survive_both_modes(self):
        display.set_spi_hz(self.panel, 8000000, write=True)
        desktop.configure(self.kanshi, desktop.read_profile(0.5), 'apply')
        self.switch('normal')
        self.switch('hat')
        self.assertIn(b'speed=8000000', self.panel.config.read_bytes())
        self.assertTrue(self.kanshi.read_bytes().startswith(desktop.read_profile(0.5)))

    def test_spi_setting_can_change_in_normal_mode_without_activating_lcd(self):
        self.switch('normal')
        before = self.panel.config.read_bytes()
        display.set_spi_hz(self.panel, 16000000, write=True)
        self.assertEqual(self.panel.config.read_bytes(), before)
        self.switch('hat')
        self.assertIn(b'speed=16000000', self.panel.config.read_bytes())

    def test_lite_mode_does_not_add_a_desktop_profile(self):
        state = self.installer.read_state()
        state['desktop_rotation'] = False
        state['desktop_scale'] = None
        self.installer.save(state)
        self.kanshi.unlink()
        self.switch('normal')
        self.switch('hat')
        self.assertFalse(self.kanshi.exists())

    def test_external_boot_profile_or_firmware_edits_are_refused_before_service_changes(self):
        for path in (self.panel.config, self.panel.firmware, self.kanshi):
            with self.subTest(path=path):
                original = path.read_bytes()
                changed = original.replace(b'transform 90', b'transform 180') if path == self.kanshi else original + b'# changed\n'
                path.write_bytes(changed)
                before = self.files()
                with self.assertRaises(ValueError):
                    self.switch('normal')
                self.assertEqual(self.files(), before)
                self.assertEqual(self.commands, [])
                path.write_bytes(original)

    def test_failed_file_write_rolls_back_files_state_and_service_flags(self):
        before = self.files()
        writer = modes.restore
        failed = False
        def fail(path, saved):
            nonlocal failed
            if path == self.panel.state and not failed:
                failed = True
                raise OSError('simulated disk failure')
            return writer(path, saved)
        with patch.object(modes, 'restore', side_effect=fail), self.assertRaises(OSError):
            self.switch('normal')
        self.assertEqual(self.files(), before)
        self.assertIn(['systemctl', 'enable', SERVICE], self.commands)
        self.assertIn(['systemctl', 'start', SERVICE], self.commands)

    def test_final_state_save_failure_is_also_rolled_back(self):
        before = self.files()
        saver = self.installer.save
        failed = False
        def fail(state):
            nonlocal failed
            if state.get('mode') == 'normal' and not state.get('pending_mode') and not failed:
                failed = True
                raise OSError('final save failed')
            saver(state)
        with patch.object(self.installer, 'save', side_effect=fail), self.assertRaises(OSError):
            self.switch('normal')
        self.assertEqual(self.files(), before)

    def interrupt_switch(self):
        writer = modes.restore
        def fail(path, saved):
            if path == self.panel.state:
                raise OSError('power lost')
            writer(path, saved)
        with patch.object(modes, 'restore', side_effect=fail), \
             patch.object(modes, 'recover', side_effect=RuntimeError('process terminated')), \
             self.assertRaises(RuntimeError):
            self.switch('normal')

    def test_next_command_recovers_a_partially_written_switch(self):
        self.interrupt_switch()
        self.assertIn('pending_mode', self.installer.read_state())
        self.assertNotEqual(self.panel.config.read_bytes(), self.boot_hat)
        self.switch('normal')
        self.assertEqual(self.installer.read_state()['mode'], 'normal')
        self.assertNotIn('pending_mode', self.installer.read_state())
        self.assertEqual(self.kanshi.read_bytes(), self.previous_desktop)

    def test_recovery_refuses_external_edits_before_restoring_other_files(self):
        self.interrupt_switch()
        self.kanshi.write_bytes(self.kanshi.read_bytes() + b'# new user edit\n')
        before = self.files()
        self.commands.clear()
        with self.assertRaises(ValueError):
            modes.recover(self.installer, self.installer.read_state())
        self.assertEqual(self.files(), before)
        self.assertEqual(self.commands, [])

    def test_game_recovery_record_blocks_switch_without_mutation(self):
        game = self.installer.at('/run/lb020-game-state.json')
        game.parent.mkdir(parents=True)
        game.write_text('{}')
        before = self.files()
        with self.assertRaisesRegex(ValueError, 'game'):
            self.switch('normal')
        self.assertEqual(self.files(), before)
        self.assertEqual(self.commands, [])

    def test_uninstall_after_normal_mode_restores_original_boot_and_desktop(self):
        self.switch('normal')
        with patch.object(self.installer, 'refresh'), patch.object(self.installer, 'chown_desktop'):
            self.installer.uninstall()
        self.assertEqual(self.panel.config.read_bytes(), self.original)
        self.assertEqual(self.kanshi.read_bytes(), self.previous_desktop)
        self.assertFalse(self.installer.state_path.exists())

    def test_no_gpio_discovery_is_needed_for_switching(self):
        with patch.object(installation, 'GPIOBackend', side_effect=AssertionError('GPIO must not be probed')):
            self.switch('normal')
            self.switch('hat')
