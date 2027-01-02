import argparse
import importlib.util
import logging
import os
import re
import subprocess as sp
import sys
import unittest
from contextlib import redirect_stdout
from io import BytesIO, TextIOWrapper
from pathlib import Path

from odoo.cli.command import commands, load_addons_commands, load_internal_commands
from odoo.cli.i18n import I18n
from odoo.tests import BaseCase, TransactionCase, tagged
from odoo.tests.common import Like
from odoo.tools import config, file_path

_logger = logging.getLogger(__name__)


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestCommand(BaseCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.odoo_bin = Path(__file__).parents[5].resolve() / 'odoo-bin'
        addons_path = config.format('addons_path', config['addons_path'])
        cls.run_args = (sys.executable, cls.odoo_bin, f'--addons-path={addons_path}')

    def run_command(self, *args, check=True, capture_output=True, text=True, **kwargs):
        return sp.run(
            [*self.run_args, *args],
            capture_output=capture_output,
            check=check,
            text=text,
            **kwargs,
        )

    def popen_command(self, *args, capture_output=True, text=True, **kwargs):
        if capture_output:
            kwargs['stdout'] = kwargs['stderr'] = sp.PIPE
        return sp.Popen(
            [*self.run_args, *args],
            text=text,
            **kwargs,
        )

    def test_docstring(self):
        load_internal_commands()
        load_addons_commands()
        for name, cmd in commands.items():
            self.assertTrue(cmd.__doc__,
                msg=f"Command {name} needs a docstring to be displayed with 'odoo-bin help'")
            self.assertFalse('\n' in cmd.__doc__ or len(cmd.__doc__) > 120,
                msg=f"Command {name}'s docstring format is invalid for 'odoo-bin help'")

    def test_unknown_command(self):
        for name in ('bonbon', 'café'):
            with self.subTest(name):
                command_output = self.run_command(name, check=False).stderr.strip()
                self.assertEqual(
                    command_output,
                    f"Unknown command '{name}'.\n"
                    "Use 'odoo-bin --help' to see the list of available commands.",
                )

    def test_help(self):
        expected = {
            'cloc',
            'db',
            'deploy',
            'help',
            'neutralize',
            'obfuscate',
            'populate',
            'scaffold',
            'server',
            'shell',
            'start',
            'upgrade_code',
        }
        for option in ('help', '-h', '--help'):
            with self.subTest(option=option):
                actual = set()
                for line in self.run_command(option).stdout.splitlines():
                    if line.startswith("   ") and (result := re.search(r'    (\w+)\s+(\w.*)$', line)):
                        actual.add(result.groups()[0])
                self.assertGreaterEqual(actual, expected, msg="Help is not showing required commands")

    def test_help_subcommand(self):
        """Just execute the help for each internal sub-command"""
        load_internal_commands()
        for name in commands:
            with self.subTest(command=name):
                self.run_command(name, '--help', timeout=10)

    def test_upgrade_code_example(self):
        proc = self.run_command('upgrade_code', '--script', '17.5-00-example', '--dry-run')
        self.assertFalse(proc.stdout, "there should be no file modified by the example script")
        self.assertFalse(proc.stderr)

    def test_upgrade_code_help(self):
        proc = self.run_command('upgrade_code', '--help')
        self.assertIn("usage: ", proc.stdout)
        self.assertIn("Rewrite the entire source code", proc.stdout)
        self.assertFalse(proc.stderr)

    def test_upgrade_code_standalone(self):
        from odoo.cli import upgrade_code  # noqa: PLC0415
        proc = sp.run(
            [sys.executable, upgrade_code.__file__, '--help'],
            check=True, capture_output=True, text=True,
        )
        self.assertIn("usage: ", proc.stdout)
        self.assertIn("Rewrite the entire source code", proc.stdout)
        self.assertFalse(proc.stderr)

    def test_upgrade_code_owl3_services_mapping(self):
        from odoo.cli.upgrade_code import UPGRADE  # noqa: PLC0415
        from odoo.modules.module import Manifest  # noqa: PLC0415
        spec = importlib.util.spec_from_file_location('owl3-migration.py', UPGRADE / 'owl3-migration.py')
        owl3_migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(owl3_migration)
        for service, (plugin_class, import_path) in owl3_migration.SERVICES_MAPPING.items():
            module, _, path = import_path.removeprefix('@').partition('/')
            manifest = Manifest.for_addon(module, display_warning=False)
            if not manifest:
                continue  # not in the addons path, e.g. an enterprise module
            with self.subTest(service=service):
                js_file = Path(manifest.path, 'static', 'src', f'{path}.js')
                self.assertTrue(js_file.is_file(), f"{import_path} does not exist")
                exported = re.search(rf'export class {plugin_class}\b', js_file.read_text(encoding='utf-8'))
                self.assertTrue(exported, f"{import_path} does not export {plugin_class}")

    def test_upgrade_code_migrations(self):
        from odoo import addons  # noqa: PLC0415
        from odoo.cli.upgrade_code import FileManager, UPGRADE, migrate  # noqa: PLC0415
        file_manager = FileManager(list(addons.__path__))
        file_manager.print_progress = file_manager.print_summary = lambda *a, **kw: None  # disable output
        for script in sorted(UPGRADE.iterdir()):
            if not re.fullmatch(r'\d.*\.py', script.name):
                continue
            script_name = script.name
            script_content = script.read_text()
            # Check for tag to skip testing
            if '# test: skip' in script_content:
                # skip testing the upgrade_code script entirely
                _logger.info("  skip upgrade_code %s", script_name)
                continue
            # the test may change files because of false-positive changes
            accept_changes = '# test: false' in script_content
            # Reset changed files by the previous test
            file_manager.reset()
            with self.subTest(script_name, accept_changes=accept_changes):
                _logger.info("  upgrade_code %s", script_name)
                result = migrate(file_manager, glob=None, script=script_name, dry_run=True)
                if not accept_changes and result:
                    self.fail("files should not be changed")

    @unittest.skipIf(os.name != 'posix', '`os.openpty` only available on POSIX systems')
    def test_shell(self):

        main, child = os.openpty()

        shell = self.popen_command(
            'shell',
            '--shell-interface=python',
            '--shell-file', file_path('test_base/tests/test_core/shell_file.txt'),
            '--database=',
            stdin=main,
            close_fds=True,
        )
        with os.fdopen(child, 'w', encoding="utf-8") as stdin_file:
            stdin_file.write(
                'print(message)\n'
                'exit()\n',
            )
        self.assertFalse(shell.wait(), "exited with a non 0 code")

        # we skip local variables as they differ based on configuration (e.g.: if a database is specified or not)
        lines = [line for line in shell.stdout.read().splitlines() if line.startswith('>>>')]
        self.assertEqual(lines, [">>> Hello from Python!", '>>> '])


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestCommandUsingDb(TestCommand, TransactionCase):

    def test_i18n_export(self):
        reader_mock_result = [
            ('base', 'code', 'addons/template_inheritance.py', 331,
             "Invalid position attribute: '%s'", '', ('odoo-python',)),
            ('base', 'code', 'addons/template_inheritance.py', 341,
             "Element '%s' cannot be located in parent view", '', ('odoo-python',)),
        ]
        expected_text = [
            "# Translation of Odoo Server.",
            "# This file contains the translation of the following modules:",
            '# \t* base',
            "#",
            'msgid ""',
            'msgstr ""',
            Like('"Project-Id-Version: ..."'),
            '"Report-Msgid-Bugs-To: \\n"',
            Like('"POT-Creation-Date: ...'),
            Like('"PO-Revision-Date: ...'),
            '"Last-Translator: \\n"',
            '"Language-Team: \\n"',
            '"MIME-Version: 1.0\\n"',
            '"Content-Type: text/plain; charset=UTF-8\\n"',
            '"Content-Transfer-Encoding: \\n"',
            '"Plural-Forms: \\n"',
            '#. module: base',
            '#. odoo-python',
            '#: code:addons/template_inheritance.py:0',
            'msgid "Element \'%s\' cannot be located in parent view"',
            'msgstr ""',
            '#. module: base',
            '#. odoo-python',
            '#: code:addons/template_inheritance.py:0',
            'msgid "Invalid position attribute: \'%s\'"',
            'msgstr ""',
        ]

        def mock_result():
            def inner(env, modules, lang):
                return reader_mock_result
            return inner

        with unittest.mock.patch('odoo.tools.translate.TranslationModuleReader', new_callable=mock_result):
            output_buffer = BytesIO()
            output_wrapper = TextIOWrapper(output_buffer, encoding="utf-8")
            with redirect_stdout(output_wrapper):
                # Do not call ``config.parse_args(...)`` in tests.
                # It would modify the global ``config`` object and disable
                # the ``--test-enable`` flag, breaking the ``at-install``
                # CI test build.
                I18n()._export(argparse.Namespace(
                    db_name=self.env.cr.dbname,
                    output='-',
                    modules=['base'],
                    languages=['pot'],
                ))
                output_wrapper.flush()

            actual_text = [
                stripped
                for line in output_buffer.getvalue().decode().splitlines()
                if (stripped := line.strip()) and stripped
            ]
            self.assertEqual(actual_text, expected_text)
