import argparse
import logging
import os
import re
import shutil
import subprocess as sp
import sys
import unittest
import uuid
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


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestUpgradeCodeTreeToList(BaseCase):
    """Regression tests for upgrade script 17.5-01-tree-to-list."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from odoo.cli.upgrade_code import get_upgrade_code_scripts  # noqa: PLC0415
        from odoo.tools import parse_version  # noqa: PLC0415
        scripts = dict(get_upgrade_code_scripts(parse_version('17.5'), parse_version('17.5')))
        cls.mod = scripts['17.5-01-tree-to-list.py']
        # Split the literal token so test_upgrade_code_migrations leaves this file untouched.
        cls.T = 'tr' + 'ee'
        cls.L = 'li' + 'st'
        cls.TC = 'Tr' + 'ee'
        cls.LC = 'Li' + 'st'

    def _sub(self, template):
        return (
            template
            .replace('@T@', self.T)
            .replace('@L@', self.L)
            .replace('@TC@', self.TC)
            .replace('@LC@', self.LC)
        )

    def _assert_transform(self, fn, src_tmpl, expected_tmpl):
        src = self._sub(src_tmpl)
        expected = self._sub(expected_tmpl)
        result = fn(src)
        self.assertEqual(result, expected)
        # Idempotency check
        self.assertEqual(fn(result), result)
        return result

    def test_xml_one_line_issue_313745(self):
        import xml.etree.ElementTree as ET  # noqa: PLC0415
        src = (
            '<field name="arch" type="xml">\n'
            '    <@T@><field name="code"/></@T@>\n'
            '</field>\n'
        )
        expected = (
            '<field name="arch" type="xml">\n'
            '    <@L@><field name="code"/></@L@>\n'
            '</field>\n'
        )
        result = self._assert_transform(self.mod.transform_xml, src, expected)
        root = ET.fromstring(result)
        self.assertEqual(root[0].tag, self.L)

    def test_xml_single_line_variants(self):
        cases = [
            ('<@T@><field name="code"/></@T@>', '<@L@><field name="code"/></@L@>'),
            (
                '<@T@><field name="a"/></@T@><@T@ string="B"><field name="b"/></@T@>',
                '<@L@><field name="a"/></@L@><@L@ string="B"><field name="b"/></@L@>',
            ),
            (
                '<field name="arch" type="xml"><@T@><field name="code"/></@T@></field>',
                '<field name="arch" type="xml"><@L@><field name="code"/></@L@></field>',
            ),
            ('<@T@/>', '<@L@/>'),
            ('<@T@ />', '<@L@ />'),
            ('<@T@ create="0"/>', '<@L@ create="0"/>'),
            ('<@T@\tstring="Items"></@T@>', '<@L@\tstring="Items"></@L@>'),
            (
                '<field name="arch" type="xml"><@T@ string="@TC@ view"><field name="code"/></@T@></field>',
                '<field name="arch" type="xml"><@L@ string="@LC@ view"><field name="code"/></@L@></field>',
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, expected)

    def test_xml_multiline_and_attributes(self):
        src = (
            '<field name="line_ids">\n'
            '    <@T@ create="false" delete="false" editable="bottom" default_order="date asc">\n'
            '        <field name="date"/>\n'
            '    </@T@>\n'
            '</field>\n'
        )
        expected = (
            '<field name="line_ids">\n'
            '    <@L@ create="false" delete="false" editable="bottom" default_order="date asc">\n'
            '        <field name="date"/>\n'
            '    </@L@>\n'
            '</field>\n'
        )
        self._assert_transform(self.mod.transform_xml, src, expected)

        crlf_src = '<@T@\r\n    string="Items">\r\n    <field name="name"/>\r\n</@T@\r\n>'
        crlf_expected = '<@L@\r\n    string="Items">\r\n    <field name="name"/>\r\n</@L@\r\n>'
        self._assert_transform(self.mod.transform_xml, crlf_src, crlf_expected)

    def test_xml_unrelated_tags_untouched(self):
        cases = [
            '<@T@map><field name="a"/></@T@map>',
            '<@T@_item/>',
            '<my-@T@/>',
            '<ns:@T@/>',
            '<field name="sub@T@">sub@T@</field>',
        ]
        for src in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, src)

    def test_xml_urls_preserved(self):
        cases = [
            (
                '<a href="https://github.com/odoo/odoo/@T@/20.0">repo</a>',
                '<a href="https://github.com/odoo/odoo/@T@/20.0">repo</a>',
            ),
            (
                '<field name="arch" type="xml"><@T@><a href="https://github.com/org/repo/@T@/main">docs</a></@T@></field>',
                '<field name="arch" type="xml"><@L@><a href="https://github.com/org/repo/@T@/main">docs</a></@L@></field>',
            ),
            (
                '<a href="https://example.com/a/@T@/b" view_types="kanban,@T@,form"/>',
                '<a href="https://example.com/a/@T@/b" view_types="kanban,@L@,form"/>',
            ),
            (
                '<field name="url">http://example.com/a/@T@/b</field>',
                '<field name="url">http://example.com/a/@T@/b</field>',
            ),
            (
                '<field name="url">ftp://example.com/a,@T@,b</field>',
                '<field name="url">ftp://example.com/a,@T@,b</field>',
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, expected)

    def test_xml_comments_preserved(self):
        comment_body = (
            '<@T@><field name="code"/></@T@> '
            '<field name="view_mode">@T@,form</field> '
            '@T@_view_ref mode="@T@" '
            '<xpath expr="//@T@"/> @T@ view '
            'https://example.com/@T@/main'
        )
        cases = [
            (f'<!-- {comment_body} -->', f'<!-- {comment_body} -->'),
            (f'<!--\n    {comment_body}\n-->', f'<!--\n    {comment_body}\n-->'),
            (
                '<!-- <@T@/> --><@T@><field name="code"/></@T@><!-- </@T@> -->',
                '<!-- <@T@/> --><@L@><field name="code"/></@L@><!-- </@T@> -->',
            ),
            (
                '<@T@><!-- keep <@T@/> --><field name="code"/></@T@>',
                '<@L@><!-- keep <@T@/> --><field name="code"/></@L@>',
            ),
            (
                '<!-- <![CDATA[<@T@/>]]> -->',
                '<!-- <![CDATA[<@T@/>]]> -->',
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, expected)

    def test_xml_cdata_preserved(self):
        cdata_body = (
            '<@T@><field name="code"/></@T@> '
            '<field name="view_mode">@T@,form</field> '
            '@T@_view_ref mode="@T@" '
            '<xpath expr="//@T@"/> @T@ view '
            'https://example.com/@T@/main'
        )
        cases = [
            (f'<script><![CDATA[{cdata_body}]]></script>', f'<script><![CDATA[{cdata_body}]]></script>'),
            (f'<script><![CDATA[\n{cdata_body}\n]]></script>', f'<script><![CDATA[\n{cdata_body}\n]]></script>'),
            (
                '<![CDATA[<@T@/>]]><@T@><field name="code"/></@T@><![CDATA[<@T@/>]]>',
                '<![CDATA[<@T@/>]]><@L@><field name="code"/></@L@><![CDATA[<@T@/>]]>',
            ),
            (
                '<![CDATA[<!-- <@T@/> -->]]>',
                '<![CDATA[<!-- <@T@/> -->]]>',
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, expected)

    def test_xml_existing_patterns(self):
        cases = [
            ('<field name="view_mode">@T@</field>', '<field name="view_mode">@L@</field>'),
            ('<field name="view_mode">@T@,form</field>', '<field name="view_mode">@L@,form</field>'),
            ('<field name="view_mode">kanban,@T@,form</field>', '<field name="view_mode">kanban,@L@,form</field>'),
            ('<field name="view_mode">form,@T@</field>', '<field name="view_mode">form,@L@</field>'),
            ('<field name="binding_view_types">form,@T@,kanban</field>', '<field name="binding_view_types">form,@L@,kanban</field>'),
            ('<field name="name">@T@</field>', '<field name="name">@L@</field>'),
            ('<xpath expr="//@T@" position="attributes">', '<xpath expr="//@L@" position="attributes">'),
            ('<xpath expr="//@T@/field[@name=\'code\']" position="after">', '<xpath expr="//@L@/field[@name=\'code\']" position="after">'),
            ('<xpath expr="//@T@[@string=\'Foo\']" position="replace">', '<xpath expr="//@L@[@string=\'Foo\']" position="replace">'),
            ('<xpath expr="//field[@name=\'line_ids\']/@T@" position="inside">', '<xpath expr="//field[@name=\'line_ids\']/@L@" position="inside">'),
            ('<xpath expr="//field[@name=\'line_ids\']/@T@/field[@name=\'x\']" position="after">', '<xpath expr="//field[@name=\'line_ids\']/@L@/field[@name=\'x\']" position="after">'),
            ('<xpath expr="//@T@/field[@name=\'line_ids\']/@T@" position="inside">', '<xpath expr="//@L@/field[@name=\'line_ids\']/@L@" position="inside">'),
            ("<xpath expr='//@T@'>", "<xpath expr='//@L@'>"),
            (
                '<xpath expr="//@T@" position="after"><@T@><field name="code"/></@T@></xpath>',
                '<xpath expr="//@L@" position="after"><@L@><field name="code"/></@L@></xpath>',
            ),
            (
                '<field name="context">{\'@T@_view_ref\': \'mod.view_id\'}</field>',
                '<field name="context">{\'@L@_view_ref\': \'mod.view_id\'}</field>',
            ),
            ('<field name="a" mode="@T@"/>', '<field name="a" mode="@L@"/>'),
            ('<field name="a" mode="kanban,@T@,form"/>', '<field name="a" mode="kanban,@L@,form"/>'),
            ('<field name="a" mode="form,@T@"/>', '<field name="a" mode="form,@L@"/>'),
            ('<searchpanel view_types="kanban,@T@,form"/>', '<searchpanel view_types="kanban,@L@,form"/>'),
            ('<field name="a" string="open @T@ view"/>', '<field name="a" string="open @L@ view"/>'),
            ('<field name="a" string="@TC@ view"/>', '<field name="a" string="@LC@ view"/>'),
            ('<div> @T@ view </div>', '<div> @L@ view </div>'),
            ('<field name="context">{\'view_mode\': \'@T@,form\'}</field>', '<field name="context">{\'view_mode\': \'@L@,form\'}</field>'),
            ('<field name="views" eval="[(ref(\'mod.view_id\'), \'@T@\')]"/>', '<field name="views" eval="[(ref(\'mod.view_id\'), \'@L@\')]"/>'),
            (',@T@,@T@,', ',@L@,@L@,'),
            ('/@T@/@T@/', '/@L@/@L@/'),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_xml, src, expected)

    def test_python_comments_and_docstrings_preserved(self):
        src = (
            '"""Module café docstring: <@T@><field name="code"/></@T@> @T@ view\n'
            "'view_mode': '@T@,form'\n"
            'https://github.com/org/repo/@T@/main\n'
            '"""\n'
            '# <@T@><field name="code"/></@T@> @T@_view_ref\n'
            '# Source: https://github.com/org/repo/@T@/main\n'
            'class Example:\n'
            '    """Class docstring with <@T@/> and @T@_view_ref."""\n'
            '    def method(self):\n'
            '        ("""Method docstring """\n'
            '         """continued with <@T@/> and \'view_mode\': \'@T@,form\'.""")\n'
            '        ref = self.env.ref("mod.v")  # keep \'@T@\'\n'
            '        return {\n'
            '            \'view_mode\': \'@T@,form\',  # keep @T@ view\n'
            '            \'views\': [(ref.id, \'@T@\')],\n'
            '            \'context\': {\'@T@_view_ref\': \'mod.v\'},\n'
            '            \'arch\': \'<@T@><field name="code"/></@T@>\',\n'
            '        }\n'
            '    async def async_method(self): """<@T@/>"""; return \'<@T@/>\'\n'
        )
        expected = (
            '"""Module café docstring: <@T@><field name="code"/></@T@> @T@ view\n'
            "'view_mode': '@T@,form'\n"
            'https://github.com/org/repo/@T@/main\n'
            '"""\n'
            '# <@T@><field name="code"/></@T@> @T@_view_ref\n'
            '# Source: https://github.com/org/repo/@T@/main\n'
            'class Example:\n'
            '    """Class docstring with <@T@/> and @T@_view_ref."""\n'
            '    def method(self):\n'
            '        ("""Method docstring """\n'
            '         """continued with <@T@/> and \'view_mode\': \'@T@,form\'.""")\n'
            '        ref = self.env.ref("mod.v")  # keep \'@T@\'\n'
            '        return {\n'
            '            \'view_mode\': \'@L@,form\',  # keep @T@ view\n'
            '            \'views\': [(ref.id, \'@L@\')],\n'
            '            \'context\': {\'@L@_view_ref\': \'mod.v\'},\n'
            '            \'arch\': \'<@L@><field name="code"/></@L@>\',\n'
            '        }\n'
            '    async def async_method(self): """<@T@/>"""; return \'<@L@/>\'\n'
        )
        self._assert_transform(self.mod.transform_python, src, expected)

    def test_python_strings_and_code_safety(self):
        src = (
            "def f(a, @T@, b, path):\n"
            "    if a <@T@> b:\n"
            "        return (a,@T@,b), path / @T@ / 'sub'\n"
            "    url = 'https://github.com/org/repo/@T@/main'\n"
            "    arch = '''\n"
            "        <@T@>\n"
            "            <!-- <@T@/> -->\n"
            "            <![CDATA[<@T@/>]]>\n"
            "            <field name=\"code\"/>\n"
            "        </@T@>\n"
            "    '''\n"
            "    view_type = self.env.ref('mod.view_id').type == '@T@'\n"
            "    msg = 'open @T@ view'\n"
            "    return url, arch, view_type, msg\n"
        )
        expected = (
            "def f(a, @T@, b, path):\n"
            "    if a <@T@> b:\n"
            "        return (a,@T@,b), path / @T@ / 'sub'\n"
            "    url = 'https://github.com/org/repo/@T@/main'\n"
            "    arch = '''\n"
            "        <@L@>\n"
            "            <!-- <@T@/> -->\n"
            "            <![CDATA[<@T@/>]]>\n"
            "            <field name=\"code\"/>\n"
            "        </@L@>\n"
            "    '''\n"
            "    view_type = self.env.ref('mod.view_id').type == '@L@'\n"
            "    msg = 'open @L@ view'\n"
            "    return url, arch, view_type, msg\n"
        )
        self._assert_transform(self.mod.transform_python, src, expected)

        # Python 3.12 is the minimum supported version, so tokenize emits FSTRING_MIDDLE tokens.
        fstr_src = (
            'arch = f"""<@T@ name="{\n'
            '    name  # keep <@T@/>\n'
            '}"><field name="code"/></@T@>"""\n'
        )
        fstr_expected = (
            'arch = f"""<@L@ name="{\n'
            '    name  # keep <@T@/>\n'
            '}"><field name="code"/></@L@>"""\n'
        )
        self._assert_transform(self.mod.transform_python, fstr_src, fstr_expected)

        # Unparseable Python files are left untouched instead of corrupting comments/docstrings.
        invalid_py = 'def broken(:\n    # <@T@/>\n    x = "<@T@/>"\n'
        self._assert_transform(self.mod.transform_python, invalid_py, invalid_py)

    def test_js_existing_behavior_preserved(self):
        cases = [
            ("\nconst a = { 'view_mode': '@T@,form' };", "\nconst a = { 'view_mode': '@L@,form' };"),
            ("\nconst a = { 'views': [[false, '@T@']] };", "\nconst a = { 'views': [[false, '@L@']] };"),
            ("\nconst c = { @T@_view_ref: 'mod.v' };", "\nconst c = { @L@_view_ref: 'mod.v' };"),
            ("\nconst m = 'mode=\"@T@\"';", "\nconst m = 'mode=\"@L@\"';"),
            (
                "\nconst url = 'https://github.com/org/repo/@T@/main';",
                "\nconst url = 'https://github.com/org/repo/@T@/main';",
            ),
            (
                "\nconst arch = `\n    <@T@>\n        <field name=\"code\"/>\n    </@T@>\n`;",
                "\nconst arch = `\n    <@L@>\n        <field name=\"code\"/>\n    </@L@>\n`;",
            ),
        ]
        for src, expected in cases:
            with self.subTest(src=src):
                self._assert_transform(self.mod.transform_js, src, expected)

    @staticmethod
    def _write_file(path, content):
        with open(path, 'w', encoding='utf-8', newline='\n') as file:
            file.write(content)

    @staticmethod
    def _read_file(path):
        with open(path, encoding='utf-8') as file:
            return file.read()

    def test_upgrade_cli_end_to_end_and_idempotency(self):
        from odoo.cli.upgrade_code import FileManager, migrate  # noqa: PLC0415

        # Build the dummy addon in Odoo's test scratch directory (the default
        # --screenshots directory) instead of the repository checkout.
        scratch_root = os.path.join(config['screenshots'], f'upgrade_code_{uuid.uuid4().hex}')
        addon_dir = os.path.join(scratch_root, 'dummy_addon')
        views_dir = os.path.join(addon_dir, 'views')
        xml_file = os.path.join(views_dir, 'view.xml')
        py_file = os.path.join(addon_dir, 'models.py')
        try:
            os.makedirs(views_dir)
            self._write_file(os.path.join(addon_dir, '__manifest__.py'), "{'name': 'dummy'}\n")
            self._write_file(xml_file, self._sub(
                '<odoo>\n'
                '    <field name="arch" type="xml">\n'
                '        <@T@><field name="code"/></@T@>\n'
                '    </field>\n'
                '    <!-- <@T@><field name="code"/></@T@> -->\n'
                '    <script><![CDATA[<@T@/>]]></script>\n'
                '</odoo>\n',
            ))
            self._write_file(py_file, self._sub(
                '"""Docstring <@T@/>"""\n'
                '# Comment <@T@/>\n'
                "ACTION = {'view_mode': '@T@,form', 'arch': '<@T@/>'}\n",
            ))

            fm = FileManager([scratch_root])
            fm.print_progress = fm.print_summary = lambda *a, **kw: None
            self.assertTrue(migrate(fm, glob=None, script='17.5-01-tree-to-list', dry_run=False))
            self.assertEqual(
                self._read_file(xml_file),
                self._sub(
                    '<odoo>\n'
                    '    <field name="arch" type="xml">\n'
                    '        <@L@><field name="code"/></@L@>\n'
                    '    </field>\n'
                    '    <!-- <@T@><field name="code"/></@T@> -->\n'
                    '    <script><![CDATA[<@T@/>]]></script>\n'
                    '</odoo>\n',
                ),
            )
            self.assertEqual(
                self._read_file(py_file),
                self._sub(
                    '"""Docstring <@T@/>"""\n'
                    '# Comment <@T@/>\n'
                    "ACTION = {'view_mode': '@L@,form', 'arch': '<@L@/>'}\n",
                ),
            )

            # Second run must make no further changes.
            fm2 = FileManager([scratch_root])
            fm2.print_progress = fm2.print_summary = lambda *a, **kw: None
            self.assertFalse(migrate(fm2, glob=None, script='17.5-01-tree-to-list', dry_run=False))
        finally:
            shutil.rmtree(scratch_root, ignore_errors=True)
