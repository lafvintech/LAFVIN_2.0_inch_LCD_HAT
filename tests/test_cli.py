from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lb020 import cli


class CommandIdentityTests(unittest.TestCase):
    def test_status_queries_new_service_and_names_it_in_json_without_gpio(self):
        output = io.StringIO()
        with patch.object(cli, 'command', return_value={'available': True, 'returncode': 0}) as command, \
             patch.object(cli, 'GPIOBackend') as gpio, redirect_stdout(output):
            self.assertEqual(cli.main(['status']), 0)
        self.assertEqual(json.loads(output.getvalue())['service_name'], 'lafvin-lcd-hat.service')
        self.assertEqual(command.call_args.args[0][:3], ['systemctl', 'show', 'lafvin-lcd-hat.service'])
        gpio.assert_not_called()

    def test_help_exposes_the_branded_command(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as stopped:
            cli.main(['--help'])
        self.assertEqual(stopped.exception.code, 0)
        self.assertIn('usage: lafvin-lcd-hat', output.getvalue())

    def test_mode_command_dispatches_without_loading_gpio(self):
        from lb020 import modes
        with patch.object(modes, 'main', return_value=0) as switch, patch.object(cli, 'GPIOBackend') as gpio:
            self.assertEqual(cli.main(['mode', 'normal', '--check', '--user', 'pi']), 0)
        self.assertEqual(switch.call_args.args[0].target, 'normal')
        self.assertTrue(switch.call_args.args[0].check)
        gpio.assert_not_called()
