import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_installation as fixtures
import uninstall as entry
from lb020 import installation, modes, uninstallation


class FullUninstallTests(unittest.TestCase):
    def setUp(self):
        fixtures.InstallerTransactionTests.setUp(self)

    def install(self):
        self.installer.install(True, skip_packages=True)

    def files(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob('*') if path.is_file()}

    def report(self, valid=True):
        path = self.installer.at('/var/lib/lb020/last-run.json')
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'schema_version': 1, 'config_sha256': 'a' * 64,
                                   'started_at_utc': 'test'}) if valid else 'not our report')
        return path

    def test_purge_restores_boot_and_removes_configs_backups_reports_caches_and_deployment(self):
        self.install()
        runtime = self.installer.at('/etc/lb020/runtime.json')
        runtime.write_bytes(runtime.read_bytes() + b'\n')
        cache = self.installer.deployed / 'lb020/__pycache__/runtime.cpython-311.pyc'
        cache.parent.mkdir()
        cache.write_bytes(b'generated cache')
        report = self.report()
        source = self.installer.source / 'install.py'
        self.installer.uninstall(purge=True)
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)
        for path in (runtime, cache, report, self.installer.deployed, self.installer.state_path,
                     self.installer.display_target.backup, self.installer.user_config / 'kanshi/config',
                     self.installer.user_config / 'kanshi/config.lb020-before'):
            self.assertFalse(path.exists(), str(path))
        self.assertTrue(source.exists())
        self.assertFalse(any(cmd[0] in ('apt', 'apt-get', 'dpkg') for cmd in self.commands))

    def test_purge_works_after_normal_mode_without_reenabling_hat(self):
        self.install()
        modes.switch(self.installer, 'normal')
        self.commands.clear()
        self.installer.uninstall(purge=True)
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)
        self.assertFalse(any(cmd[:2] == ['systemctl', 'start'] for cmd in self.commands))

    def test_preview_is_read_only_and_lists_owned_files(self):
        self.install()
        before = self.files()
        self.commands.clear()
        with patch.object(uninstallation, 'cleanup_identity') as identities:
            result = self.installer.uninstall(purge=True, check=True)
        self.assertTrue(result['check_only'])
        self.assertIn(str(self.installer.display_target.backup), result['cleanup_files'])
        self.assertEqual(before, self.files())
        self.assertEqual(self.commands, [])
        identities.assert_not_called()

    def test_regular_uninstall_retains_custom_configuration_backups_and_report(self):
        self.install()
        config = self.installer.at('/etc/lb020/runtime.json')
        config.write_bytes(config.read_bytes() + b'\n')
        report = self.report()
        self.installer.uninstall()
        self.assertTrue(config.exists())
        self.assertTrue(report.exists())
        self.assertTrue(self.installer.display_target.backup.exists())

    def test_unknown_files_are_not_recursively_removed(self):
        self.install()
        unknown = self.installer.deployed / 'my-notes.txt'
        unknown.write_text('keep me')
        extra_config = self.installer.at('/etc/lb020/user.ini')
        extra_config.write_text('keep this too')
        result = self.installer.uninstall(purge=True)
        self.assertEqual(unknown.read_text(), 'keep me')
        self.assertEqual(extra_config.read_text(), 'keep this too')
        self.assertTrue(any('nonempty' in name for name in result['preserved']))

    def test_changed_desktop_backup_and_unknown_report_are_preserved_and_reported(self):
        self.install()
        backup = self.installer.user_config / 'kanshi/config.lb020-before'
        backup.write_text('my changed backup')
        report = self.report(valid=False)
        result = self.installer.uninstall(purge=True)
        self.assertTrue(backup.exists())
        self.assertTrue(report.exists())
        self.assertTrue(any(str(backup) in name for name in result['preserved']))
        self.assertTrue(any(str(report) in name for name in result['preserved']))

    def test_external_desktop_rules_survive_purge(self):
        self.install()
        path = self.installer.user_config / 'kanshi/config'
        path.write_bytes(path.read_bytes() + b'# user HDMI rule\n')
        self.installer.uninstall(purge=True)
        self.assertEqual(path.read_bytes(), b'# user HDMI rule\n')

    def test_changed_boot_config_or_owned_code_is_refused_before_stopping_services(self):
        self.install()
        for path in (self.installer.display_target.config, self.installer.deployed / 'lb020/cli.py'):
            with self.subTest(path=path):
                original = path.read_bytes()
                path.write_bytes(original + b'# external change\n')
                before = self.files()
                self.commands.clear()
                with self.assertRaises(ValueError):
                    self.installer.uninstall(purge=True)
                self.assertEqual(before, self.files())
                self.assertEqual(self.commands, [])
                path.write_bytes(original)

    def test_failed_initramfs_refresh_is_journaled_and_retry_completes_it(self):
        self.install()
        self.installer.refresh.reset_mock()
        self.installer.refresh.side_effect = [RuntimeError('refresh failed'), None]
        with self.assertRaises(RuntimeError):
            self.installer.uninstall(purge=True)
        state = self.installer.read_state()
        self.assertTrue(state['pending_uninstall']['refresh_needed'])
        self.assertFalse(self.installer.display_target.state.exists())
        with self.assertRaisesRegex(ValueError, 'uninstall'):
            self.install()
        with self.assertRaisesRegex(ValueError, 'uninstall'):
            modes.switch(self.installer, 'hat')
        self.installer.uninstall(purge=True)
        self.assertFalse(self.installer.state_path.exists())
        self.assertEqual(self.installer.refresh.call_count, 2)
        self.assertEqual(self.installer.display_target.config.read_bytes(), self.original_boot)

    def test_interrupted_file_removal_can_resume(self):
        self.install()
        real_restore = uninstallation.restore
        failed = False
        def fail(path, saved):
            nonlocal failed
            if path.name == 'runtime.py' and not failed:
                failed = True
                raise OSError('interrupted removal')
            real_restore(path, saved)
        with patch.object(uninstallation, 'restore', side_effect=fail), self.assertRaises(OSError):
            self.installer.uninstall(purge=True)
        self.assertIn('pending_uninstall', self.installer.read_state())
        self.installer.uninstall(purge=True)
        self.assertFalse(self.installer.state_path.exists())
        self.assertFalse(self.installer.deployed.exists())

    def test_game_recovery_record_blocks_uninstall_before_mutation(self):
        self.install()
        game = self.installer.at('/run/lb020-game-state.json')
        game.parent.mkdir(parents=True)
        game.write_text('{}')
        before = self.files()
        self.commands.clear()
        with self.assertRaisesRegex(ValueError, 'game'):
            self.installer.uninstall(purge=True)
        self.assertEqual(before, self.files())
        self.assertEqual(self.commands, [])

    def test_repeated_purge_is_a_noop(self):
        self.install()
        self.installer.uninstall(purge=True)
        before = self.files()
        self.commands.clear()
        self.assertFalse(self.installer.uninstall(purge=True)['installed'])
        self.assertEqual(before, self.files())
        self.assertEqual(self.commands, [])

    def test_identity_creation_is_recorded_for_future_owned_account_cleanup(self):
        record = {'user': {'uid': 987}, 'group': {'gid': 986}}
        self.installer.ensure_identity.return_value = record
        self.install()
        self.assertEqual(self.installer.read_state()['identity_created'], record)


class AccountCleanupTests(unittest.TestCase):
    def fake_modules(self, uid=987):
        self.account = SimpleNamespace(pw_uid=uid, pw_gid=986, pw_dir='/nonexistent', pw_shell='/usr/sbin/nologin')
        self.accounts = [self.account]
        def get_user(name):
            if not self.accounts:
                raise KeyError(name)
            return self.accounts[0]
        return {'pwd': SimpleNamespace(getpwnam=get_user, getpwall=lambda: self.accounts),
                'grp': SimpleNamespace(getgrnam=lambda name: SimpleNamespace(gr_gid=986, gr_mem=[]))}

    def test_only_recorded_matching_unused_identity_is_removed(self):
        modules = self.fake_modules()
        commands, retained = [], []
        def run(argv):
            commands.append(argv)
            if argv[0] == 'userdel':
                self.accounts.clear()
        with patch.dict(sys.modules, modules), patch.object(uninstallation.subprocess, 'run', return_value=SimpleNamespace(returncode=1)):
            uninstallation.cleanup_identity({'identity_created': {'user': {'uid': 987}, 'group': {'gid': 986}}}, retained, run)
        self.assertEqual(commands, [['userdel', 'lb020'], ['groupdel', 'lb020']])
        self.assertEqual(retained, [])

    def test_legacy_or_reused_identity_is_preserved(self):
        for state, uid in (({}, 987), ({'identity_created': {'user': {'uid': 987}, 'group': {'gid': 986}}}, 1001)):
            commands, retained = [], []
            with patch.dict(sys.modules, self.fake_modules(uid)):
                uninstallation.cleanup_identity(state, retained, commands.append)
            self.assertEqual(commands, [])
            self.assertTrue(retained)

    def test_busy_service_account_is_preserved(self):
        commands, retained = [], []
        with patch.dict(sys.modules, self.fake_modules()), patch.object(uninstallation.subprocess, 'run', return_value=SimpleNamespace(returncode=0)):
            uninstallation.cleanup_identity({'identity_created': {'user': {'uid': 987}, 'group': {'gid': 986}}}, retained, commands.append)
        self.assertEqual(commands, [])
        self.assertTrue(retained)

    def test_missing_process_checker_preserves_identity_without_blocking_cleanup(self):
        commands, retained = [], []
        with patch.dict(sys.modules, self.fake_modules()), patch.object(uninstallation.subprocess, 'run', side_effect=FileNotFoundError('pgrep')):
            uninstallation.cleanup_identity({'identity_created': {'user': {'uid': 987}, 'group': {'gid': 986}}}, retained, commands.append)
        self.assertEqual(commands, [])
        self.assertTrue(retained)


class UninstallEntryTests(unittest.TestCase):
    def test_default_entry_requests_project_purge(self):
        with patch.object(entry, 'install_main', return_value=0) as main:
            self.assertEqual(entry.main([]), 0)
        self.assertEqual(main.call_args.args[0], ['--purge', '--uninstall'])

    def test_preview_and_identity_arguments_are_forwarded(self):
        with patch.object(entry, 'install_main', return_value=0) as main:
            entry.main(['--check', '--user', 'pi', '--user-config', '/home/pi/.config'])
        self.assertEqual(main.call_args.args[0], ['--purge', '--check', '--user', 'pi', '--user-config', '/home/pi/.config'])
