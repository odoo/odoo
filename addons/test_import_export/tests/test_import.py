import base64
import csv
import datetime
import difflib
import io
import pprint
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from PIL import Image

from odoo.tests.common import tagged, TransactionCase, can_import, RecordCapturer
from odoo.tools import BinaryBytes, mute_logger, DEFAULT_SERVER_DATE_FORMAT, DEFAULT_SERVER_DATETIME_FORMAT
from odoo.addons.base_import.models.base_import import ImportValidationError


def get_id_field(model_name):
    return {
        'id': 'id',
        'name': 'id',
        'string': "External ID",
        'translate': False,
        'required': False,
        'fields': [],
        'type': 'id',
        'model_name': model_name,
    }


def make_field(name='value', string='Value', required=False, fields=None, field_type='id', model_name=None, comodel_name=None, translate=False):
    if fields is None:
        fields = []
    field = {'id': name, 'name': name, 'string': string, 'required': required, 'fields': fields, 'translate': translate, 'type': field_type}
    if model_name:
        field['model_name'] = model_name
    if comodel_name:
        field['comodel_name'] = comodel_name
    return [
        get_id_field(model_name),
        field,
    ]


def sorted_fields(fields):
    """ recursively sort field lists to ease comparison """
    recursed = [dict(field, fields=sorted_fields(field['fields'])) for field in fields]
    return sorted(recursed, key=lambda field: field['id'])


def generate_xlsx(data):
    """
    Generates an XLSX file from the given data dictionary. Each key in the `data` dictionary represents a column header,
    and its corresponding values are written as rows under that column.

    Date and datetime objects in the values will automatically set the style of the cell to a date/datetime.

    :param dict data: keys are column headers, values are rows.
    :return bytes: the xls file as bytes.
    """
    import openpyxl  # noqa: PLC0415

    wb = openpyxl.Workbook()
    ws = wb.active

    date_style = openpyxl.styles.NamedStyle(name="date", number_format='yyyy-mm-dd')
    datetime_style = openpyxl.styles.NamedStyle(name="datetime", number_format='yyyy-mm-dd hh:mm:ss')

    for column, (key, values) in enumerate(data.items(), 1):
        ws.cell(row=1, column=column).value = key
        for row, value in enumerate(values, 2):
            cell = ws.cell(row=row, column=column)
            cell.value = value
            if isinstance(value, datetime.datetime):
                cell.style = datetime_style
            elif isinstance(value, datetime.date):
                cell.style = date_style

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


class BaseImportCase(TransactionCase):

    def assertEqualFields(self, fields1, fields2):
        f1 = sorted_fields(fields1)
        f2 = sorted_fields(fields2)
        assert f1 == f2, '\n'.join(difflib.unified_diff(
            pprint.pformat(f1).splitlines(),
            pprint.pformat(f2).splitlines()
        ))


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestBasicFields(BaseImportCase):

    def get_fields(self, field):
        return self.env['base_import.import'].get_fields_tree(f"import.{field}")

    def test_base(self):
        """ A basic field is not required """
        self.assertEqualFields(self.get_fields('char'), make_field(field_type='char', model_name='import.char'))

    def test_required(self):
        """ Required fields should be flagged (so they can be fill-required) """
        self.assertEqualFields(self.get_fields('char.required'), make_field(required=True, field_type='char', model_name='import.char.required'))

    def test_translatable(self):
        """ Translatable fields should be flagged """
        self.assertEqualFields(self.get_fields('char.translate'), make_field(translate=True, field_type='char', model_name='import.char.translate'))

    def test_readonly(self):
        """ Readonly fields should be filtered out"""
        self.assertEqualFields(self.get_fields('char.readonly'), [get_id_field("import.char.readonly")])

    def test_readonly_states_noreadonly(self):
        """ Readonly fields with states having nothing to do with
        readonly should still be filtered out"""
        self.assertEqualFields(self.get_fields('char.noreadonly'), [get_id_field("import.char.noreadonly")])

    def test_readonly_states_stillreadonly(self):
        """ Readonly fields with readonly states leaving them readonly
        always... filtered out"""
        self.assertEqualFields(self.get_fields('char.stillreadonly'), [get_id_field("import.char.stillreadonly")])

    def test_m2o(self):
        """ M2O fields should allow import of themselves (display_name),
        their id and their xid"""
        self.assertEqualFields(self.get_fields('m2o'), make_field(
            field_type='many2one', comodel_name='import.m2o.related', model_name='import.m2o',
            fields=[
                {'id': 'value', 'name': 'id', 'string': 'External ID', 'required': False, 'translate': False, 'fields': [], 'type': 'id', 'model_name': 'import.m2o.related'},
                {'id': 'value', 'name': '.id', 'string': 'Database ID', 'required': False, 'translate': False, 'fields': [], 'type': 'id', 'model_name': 'import.m2o.related'},
        ]))

    def test_m2o_required(self):
        """ If an m2o field is required, its three sub-fields are
        required as well (the client has to handle that: requiredness
        is id-based)
        """
        self.assertEqualFields(self.get_fields('m2o.required'), make_field(
            field_type='many2one', required=True, comodel_name='import.m2o.required.related', model_name='import.m2o.required',
            fields=[
                {'id': 'value', 'name': 'id', 'string': 'External ID', 'required': True, 'translate': False, 'fields': [], 'type': 'id', 'model_name': 'import.m2o.required.related'},
                {'id': 'value', 'name': '.id', 'string': 'Database ID', 'required': True, 'translate': False, 'fields': [], 'type': 'id', 'model_name': 'import.m2o.required.related'},
        ]))


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestO2M(BaseImportCase):

    def test_shallow(self):
        self.assertEqualFields(
            self.env['base_import.import'].get_fields_tree("import.o2m"),
            [
                get_id_field("import.o2m"),
                {'id': 'name', 'name': 'name', 'string': "Name", 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.o2m'},
                {
                    'id': 'value', 'name': 'value', 'string': 'Value', 'model_name': 'import.o2m',
                    'required': False, 'translate': False, 'type': 'one2many', 'comodel_name': 'import.o2m.child',
                    'fields': [
                        get_id_field("import.o2m.child"),
                        {
                            'id': 'parent_id', 'name': 'parent_id', 'model_name': 'import.o2m.child',
                            'string': 'Parent', 'type': 'many2one', 'comodel_name': 'import.o2m',
                            'required': False, 'translate': False, 'fields': [
                                {'id': 'parent_id', 'name': 'id', 'model_name': 'import.o2m',
                                 'string': 'External ID', 'required': False, 'translate': False,
                                 'fields': [], 'type': 'id'},
                                {'id': 'parent_id', 'name': '.id', 'model_name': 'import.o2m',
                                 'string': 'Database ID', 'required': False, 'translate': False,
                                 'fields': [], 'type': 'id'},
                            ]
                        },
                        {'id': 'name', 'name': 'name', 'string': 'Name',
                         'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.o2m.child',
                        },
                        {'id': 'value', 'name': 'value', 'string': 'Value',
                         'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.o2m.child',
                        },
                    ]
                }
            ]
        )

    def test_shallow_debug(self):
        with self.debug_mode():
            self.assertEqualFields(
                self.env['base_import.import'].get_fields_tree("import.o2m"),
                [
                    get_id_field("import.o2m"),
                    {'id': 'name', 'name': 'name', 'string': "Name", 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.o2m'},
                    {
                        'id': 'value', 'name': 'value', 'string': 'Value', 'model_name': 'import.o2m',
                        'required': False, 'translate': False, 'type': 'one2many', 'comodel_name': 'import.o2m.child',
                        'fields': [
                            get_id_field("import.o2m.child"),
                            {
                                'id': 'parent_id', 'name': 'parent_id', 'model_name': 'import.o2m.child',
                                'string': 'Parent', 'type': 'many2one', 'comodel_name': 'import.o2m',
                                'required': False, 'translate': False, 'fields': [
                                    {'id': 'parent_id', 'name': 'id', 'model_name': 'import.o2m',
                                    'string': 'External ID', 'required': False, 'translate': False,
                                    'fields': [], 'type': 'id'},
                                    {'id': 'parent_id', 'name': '.id', 'model_name': 'import.o2m',
                                    'string': 'Database ID', 'required': False, 'translate': False,
                                    'fields': [], 'type': 'id'},
                                ]
                            },
                            {'id': 'name', 'name': 'name', 'string': 'Name',
                             'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.o2m.child',
                            },
                            {'id': 'value', 'name': 'value', 'string': 'Value',
                            'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.o2m.child',
                            },
                            {'id': 'value', 'name': '.id', 'string': 'Database ID', 'required': False, 'translate': False, 'fields': [], 'type': 'id', 'model_name': 'import.o2m.child'}
                        ]
                    }
                ]
            )


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestMatchHeadersSingle(TransactionCase):

    def test_match_by_name(self):
        match = self.env['base_import.import']._get_mapping_suggestion('f0', [{'name': 'f0'}], [], {})
        self.assertEqual(match, {'field_path': ['f0'], 'distance': 0})

    def test_match_by_string(self):
        match = self.env['base_import.import']._get_mapping_suggestion('some field', [{'name': 'bob', 'string': "Some Field"}], [], {})
        self.assertEqual(match, {'field_path': ['bob'], 'distance': 0})

    def test_match_by_name_before_string(self):
        fields_tree = [
            {'name': 'website_id', 'string': "Website", 'model_name': 'base_import.import'},
            {'name': 'website', 'string': "Website Link", 'model_name': 'base_import.import'},
        ]
        match = self.env['base_import.import']._get_mapping_suggestion('website', fields_tree, [], {})
        self.assertEqual(match, {'field_path': ['website'], 'distance': 0})

    def test_nomatch(self):
        match = self.env['base_import.import']._get_mapping_suggestion('should not be', [{'name': 'bob', 'string': "wheee", 'model_name': 'base_import.import'}], [], {})
        self.assertEqual(match, {})

    def test_close_match(self):
        match = self.env['base_import.import']._get_mapping_suggestion('bobe', [{'name': 'bob', 'type': 'char', 'string': "wheee", 'model_name': 'base_import.import'}], ['char'], {})
        self.assertEqual(match, {'field_path': ['bob'], 'distance': 0.1428571428571429})

    def test_distant_match(self):
        Import = self.env['base_import.import']
        header, field_string = 'same Folding', 'Some Field'
        match = Import._get_mapping_suggestion(header, [{'name': 'bob', 'string': field_string, 'type': 'char', 'model_name': 'base_import.import'}], ['char'], {})
        string_field_dist = Import._get_distance(header.lower(), field_string.lower())
        self.assertEqual(string_field_dist, 0.36363636363636365)
        self.assertEqual(match, {})  # if distance >= 0.2, no match returned

    def test_recursive_match(self):
        f = {
            'name': 'f0',
            'string': "My Field",
            'fields': [
                {'name': 'f0', 'string': "Sub field 0", 'fields': [], 'model_name': 'base_import.import'},
                {'name': 'f1', 'string': "Sub field 2", 'fields': [], 'model_name': 'base_import.import'},
            ]
        }
        match = self.env['base_import.import']._get_mapping_suggestion('f0/f1', [f], [], {})
        self.assertEqual(match, {'field_path': [f['name'], f['fields'][1]['name']]})

    def test_recursive_nomatch(self):
        """ Match first level, fail to match second level
        """
        f = {
            'name': 'f0',
            'string': "My Field",
            'fields': [
                {'name': 'f0', 'string': "Sub field 0", 'fields': [], 'model_name': 'base_import.import'},
                {'name': 'f1', 'string': "Sub field 2", 'fields': [], 'model_name': 'base_import.import'},
            ]
        }
        match = self.env['base_import.import']._get_mapping_suggestion('f0/f2', [f], [], {})
        self.assertEqual(match, {})


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestMatchHeadersMultiple(TransactionCase):

    def test_noheaders(self):
        self.assertEqual(
            self.env['base_import.import']._get_mapping_suggestions([], {}, []), {}
        )

    def test_nomatch(self):
        self.assertEqual(
            self.env['base_import.import']._get_mapping_suggestions(
                ['foo', 'bar', 'baz', 'qux'],
                {
                    (0, 'foo'): ['int'],
                    (1, 'bar'): ['char'],
                    (2, 'baz'): ['text'],
                    (3, 'qux'): ['many2one']
                },
                {}),
            {
                (0, 'foo'): None,
                (1, 'bar'): None,
                (2, 'baz'): None,
                (3, 'qux'): None
            }
        )

    def test_mixed(self):
        self.assertEqual(
            self.env['base_import.import']._get_mapping_suggestions(
                ['foo', 'bar', 'baz', 'qux/corge'],
                {
                    (0, 'foo'): ['int'],
                    (1, 'bar'): ['char'],
                    (2, 'baz'): ['text'],
                    (3, 'qux/corge'): ['text']
                },
                [
                    {'name': 'bar', 'string': 'Bar', 'type': 'char', 'model_name': 'base_import.import'},
                    {'name': 'bob', 'string': 'Baz', 'type': 'text', 'model_name': 'base_import.import'},
                    {'name': 'qux', 'string': 'Qux', 'type': 'many2one', 'fields': [
                        {'name': 'corge', 'type': 'text', 'fields': [], 'model_name': 'base_import.import'},
                     ], 'model_name': 'base_import.import'}
                ]),
            {
                (0, 'foo'): None,
                (1, 'bar'): {'field_path': ['bar'], 'distance': 0},
                (2, 'baz'): {'field_path': ['bob'], 'distance': 0},
                (3, 'qux/corge'): {'field_path': ['qux', 'corge']}
            }
        )


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestColumnMapping(TransactionCase):

    def test_column_mapping(self):
        content = (
            b"Name,Some Value,value\n"
            b"chhagan,10,1\n"
            b"magan,20,2\n"
        )
        import_record = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv',
            'file_name': 'data.csv',
        })
        import_record.execute_import(
            ['name', 'somevalue', 'othervalue'],
            ['Name', 'Some Value', 'value'],
            {'quoting': '"', 'separator': ',', 'has_headers': True},
            True
        )
        fields = self.env['base_import.mapping'].search_fetch(
            [('res_model', '=', 'import.preview')],
            ['column_name', 'field_name']
        )
        self.assertItemsEqual([f.column_name for f in fields], ['Name', 'Some Value', 'value'])
        self.assertItemsEqual([f.field_name for f in fields], ['somevalue', 'name', 'othervalue'])

    def test_fuzzy_match_distance(self):
        values_to_test = [
            ('opportunities', 'opportinuties'),
            ('opportunities', 'opportunate'),
            ('opportunities', 'operable'),
            ('opportunities', 'purchasing'),
            ('lead_id', 'laed_id'),
            ('lead_id', 'leen_id'),
            ('lead_id', 'let_id_be'),
            ('lead_id', 'not related'),
        ]

        Import = self.env['base_import.import']
        max_distance = 0.2  # see FUZZY_MATCH_DISTANCE. We don't use it here to avoid making test work after modifying this constant.
        for value in values_to_test:
            distance = Import._get_distance(value[0].lower(), value[1].lower())
            model_fields_info = [{'name': value[0], 'string': value[0], 'type': 'char', 'model_name': 'base_import.import'}]
            match = self.env['base_import.import']._get_mapping_suggestion(value[1], model_fields_info, ['char'], {})

            self.assertEqual(
                bool(match), distance < max_distance
            )


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestPreview(TransactionCase):

    def make_import(self):
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.users',
            'file': BinaryBytes("로그인,언어\nbob,1\n".encode('euc_kr')),
            'file_type': 'text/csv',
            'file_name': 'kr_data.csv',
        })
        return import_wizard

    @mute_logger('odoo.addons.base_import.models.base_import')
    def test_encoding(self):
        import_wizard = self.make_import()
        result = import_wizard.parse_preview({
            'quoting': '"',
            'separator': ',',
        })
        self.assertFalse('error' in result)

    @mute_logger('odoo.addons.base_import.models.base_import')
    def test_csv_errors(self):
        import_wizard = self.make_import()

        result = import_wizard.parse_preview({
            'quoting': 'foo',
            'separator': ',',
        })
        self.assertTrue('error' in result)

        result = import_wizard.parse_preview({
            'quoting': '"',
            'separator': 'bob',
        })
        self.assertTrue('error' in result)

    def test_csv_success(self):
        content = (
            b'name,Some Value,Counter\n'
            b'foo,,\n'
            b'bar,,4\n'
            b'qux,5,6\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })

        result = import_wizard.parse_preview({
            'quoting': '"',
            'separator': ',',
            'has_headers': True,
        })
        self.assertIsNone(result.get('error'))
        self.assertEqual(result['matches'], {0: ['name'], 1: ['somevalue']})
        self.assertEqual(result['headers'], ['name', 'Some Value', 'Counter'])
        # Order depends on iteration order of fields_get
        self.assertItemsEqual(result['fields'][:4], [
            get_id_field('import.preview'),
            {'id': 'name', 'name': 'name', 'string': 'Name', 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.preview'},
            {'id': 'somevalue', 'name': 'somevalue', 'string': 'Some Value', 'required': True, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
            {'id': 'othervalue', 'name': 'othervalue', 'string': 'Other Variable', 'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
        ])
        self.assertEqual(result['preview'], [['foo', 'bar', 'qux'], ['5'], ['4', '6']])

    def test_xls_success(self):
        file_content = self.file_read('test_import_export/data/test_import.xls')
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': file_content,
            'file_type': 'application/vnd.ms-excel'
        })

        result = import_wizard.parse_preview({
            'has_headers': True,
        })
        self.assertIsNone(result.get('error'))
        self.assertEqual(result['matches'], {0: ['name'], 1: ['somevalue']})
        self.assertEqual(result['headers'], ['name', 'Some Value', 'Counter'])
        self.assertItemsEqual(result['fields'][:4], [
            get_id_field('import.preview'),
            {'id': 'name', 'name': 'name', 'string': 'Name', 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.preview'},
            {'id': 'somevalue', 'name': 'somevalue', 'string': 'Some Value', 'required': True, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
            {'id': 'othervalue', 'name': 'othervalue', 'string': 'Other Variable', 'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
        ])
        self.assertEqual(result['preview'], [['foo', 'bar', 'qux'], ['1', '3', '5'], ['2', '4', '6']])

    def test_xlsx_success(self):
        file_content = self.file_read('test_import_export/data/test_import.xlsx')
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': file_content,
            'file_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        })

        result = import_wizard.parse_preview({
            'has_headers': True,
        })
        self.assertIsNone(result.get('error'))
        self.assertEqual(result['matches'], {0: ['name'], 1: ['somevalue']})
        self.assertEqual(result['headers'], ['name', 'Some Value', 'Counter'])
        self.assertItemsEqual(result['fields'][:4], [
            get_id_field('import.preview'),
            {'id': 'name', 'name': 'name', 'string': 'Name', 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.preview'},
            {'id': 'somevalue', 'name': 'somevalue', 'string': 'Some Value', 'required': True, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
            {'id': 'othervalue', 'name': 'othervalue', 'string': 'Other Variable', 'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
        ])
        self.assertEqual(result['preview'], [['foo', 'bar', 'qux'], ['1', '3', '5'], ['2', '4', '6']])

    def test_rich_text_to_html(self):
        importer = self.env["base_import.import"]

        cases = [
            (InlineFont(b=True), "Bold", "<b>Bold</b>"),
            (InlineFont(i=True), "Italic", "<i>Italic</i>"),
            (InlineFont(color="FFFF0000"), "Red", "<span style='color:#FF0000'>Red</span>"),
            (InlineFont(sz=20), "Large", "<span style='font-size:20px'>Large</span>"),
            (InlineFont(rFont="Century"), "Century", "<span style='font-family:Century'>Century</span>"),
        ]

        for font, text, expected_html in cases:
            with self.subTest(text=text):
                cell = SimpleNamespace(value=CellRichText([TextBlock(font, text)]))
                result_html = "".join(
                    importer._text_to_html(value.text, value.font)
                    for value in cell.value
                )
                self.assertEqual(result_html, expected_html)

    @unittest.skipUnless(can_import('odf'), "ODFPY not available")
    def test_ods_success(self):
        file_content = self.file_read('test_import_export/data/test_import.ods')
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': file_content,
            'file_type': 'application/vnd.oasis.opendocument.spreadsheet'
        })

        result = import_wizard.parse_preview({
            'has_headers': True,
        })
        self.assertIsNone(result.get('error'))
        self.assertEqual(result['matches'], {0: ['name'], 1: ['somevalue']})
        self.assertEqual(result['headers'], ['name', 'Some Value', 'Counter'])
        self.assertItemsEqual(result['fields'][:4], [
            get_id_field('import.preview'),
            {'id': 'name', 'name': 'name', 'string': 'Name', 'required': False, 'translate': False, 'fields': [], 'type': 'char', 'model_name': 'import.preview'},
            {'id': 'somevalue', 'name': 'somevalue', 'string': 'Some Value', 'required': True, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
            {'id': 'othervalue', 'name': 'othervalue', 'string': 'Other Variable', 'required': False, 'translate': False, 'fields': [], 'type': 'integer', 'model_name': 'import.preview'},
        ])
        self.assertEqual(result['preview'], [['foo', 'bar', 'aux'], ['1', '3', '5'], ['2', '4', '6']])


@tagged('at_install', '-post_install')  # LEGACY at_install
class test_convert_import_data(TransactionCase):
    """ Tests conversion of base_import.import input into data which
    can be fed to Model.load
    """
    def test_all(self):
        content = (
            b'name,Some Value,Counter\n'
            b'foo,1,2\n'
            b'bar,3,4\n'
            b'qux,5,6\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'

        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['name', 'somevalue', 'othervalue'],
            {'quoting': '"', 'separator': ',', 'has_headers': True}
        )

        self.assertItemsEqual(fields, ['name', 'somevalue', 'othervalue'])
        self.assertItemsEqual(data, [
            ['foo', '1', '2'],
            ['bar', '3', '4'],
            ['qux', '5', '6'],
        ])

    def test_date_fields(self):
        content = (
            'c,d,create_date\n'
            '"foo","2013年07月18日","2016-10-12 06:06"\n'
        ).encode()
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.complex',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'

        })

        results = import_wizard.execute_import(
            ['c', 'd', 'create_date'],
            [],
            {
                'date_format': '%Y年%m月%d日',
                'datetime_format': '%Y-%m-%d %H:%M',
                'quoting': '"',
                'separator': ',',
                'has_headers': True
            }
        )

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])

    def test_date_fields_no_options(self):
        self.env['res.lang']._activate_lang('de_DE')
        content = (
            b'c,d,dt\n'
            b'"foo","15.10.2023","15.10.2023 15:15:15"\n'
        )
        import_wizard = self.env['base_import.import'].with_context(lang='de_DE').create({
            'res_model': 'import.complex',
            'file': BinaryBytes(content),
            'file_type': 'text/csv',
        })

        opts = {
            'date_format': '',
            'datetime_format': '',
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': '.',
            'float_thousand_separator': ',',
            'has_headers': True,
        }
        result_parse = import_wizard.parse_preview({**opts})

        opts = result_parse['options']
        results = import_wizard.execute_import(
            ['c', 'd', 'dt'],
            [],
            {**opts},
        )

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])

    def test_date_fields_with_slash_ymd(self):
        self.env['res.lang']._activate_lang('de_DE')
        import_wizard = self.env['base_import.import'].with_context(lang='de_DE').create({
            'res_model': 'import.complex',
            'file': BinaryBytes(
                b'c,d,create_date\n'
                b'"foo","2023/01/01","2023.01.01 15:15:15"\n',
            ),
            'file_type': 'text/csv',
        })

        opts = {
            'date_format': '',
            'datetime_format': '',
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': '.',
            'float_thousand_separator': ',',
            'has_headers': True
        }
        result_parse = import_wizard.parse_preview({**opts})

        opts = result_parse['options']
        results = import_wizard.execute_import(
            ['c', 'd', 'create_date'],
            [],
            {**opts}
        )

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])

    def test_date_fields_with_slash_dmy(self):
        self.env['res.lang']._activate_lang('de_DE')
        import_wizard = self.env['base_import.import'].with_context(lang='de_DE').create({
            'res_model': 'import.complex',
            'file': BinaryBytes(
                b'c,d,create_date\n'
                b'"foo","01/01/2023","2023.01.01 15:15:15"\n',
            ),
            'file_type': 'text/csv',
        })

        opts = {
            'date_format': '',
            'datetime_format': '',
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': '.',
            'float_thousand_separator': ',',
            'has_headers': True
        }
        result_parse = import_wizard.parse_preview({**opts})

        opts = result_parse['options']
        results = import_wizard.execute_import(
            ['c', 'd', 'create_date'],
            [],
            {**opts}
        )

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])

    def test_parse_relational_fields(self):
        """ Ensure that relational fields float and date are correctly
        parsed during the import call.
        """
        content = (
            'name,parent_id/id,parent_id/date,parent_id/partner_latitude\n'
            '"foo","__export__.res_partner_1","2017年10月12日","5,69"\n'
        ).encode()
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.complex',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'

        })
        options = {
            'date_format': '%Y年%m月%d日',
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': ',',
            'float_thousand_separator': '.',
            'has_headers': True
        }
        data, import_fields, file_rows = import_wizard._convert_import_data(
            ['name', 'parent_id/.id', 'parent_id/d', 'parent_id/f'],
            options
        )
        result, _file_rows = import_wizard._parse_import_data(data, import_fields, options, file_rows, [])
        # Check if the data 5,69 as been correctly parsed.
        self.assertEqual(float(result[0][-1]), 5.69)
        self.assertEqual(str(result[0][-2]), '2017-10-12')

    def test_parse_nested_relational_fields(self):
        import_wizard = self.env['base_import.import'].create({'res_model': 'import.complex', 'file_type': 'text/csv'})
        options = {'date_format': '%d/%m/%Y', 'float_decimal_separator': ',', 'float_thousand_separator': '.'}
        data = [['foo', '5,69', '12,34567', '12/10/2017']]
        import_fields = ['c', 'parent_id/f', 'parent_id/parent_id/f', 'parent_id/parent_id/d']
        result = import_wizard._parse_import_data(data, import_fields, options)
        self.assertEqual([str(value) for value in result[0][1:]], ['5.69', '12.34567', '2017-10-12'])

    def test_parse_scientific_notation(self):
        """ Ensure that scientific notation is correctly converted to decimal """
        import_wizard = self.env['base_import.import']

        test_options = {}
        test_data = [
            ["1E+05"],
            ["1.20E-05"],
            ["1,9e5"],
            ["9,5e-5"],
        ]
        expected_result = [
            ["100000.000000"],
            ["0.000012"],
            ["190000.000000"],
            ["0.000095"],
        ]

        import_wizard._parse_float_from_data(test_data, 0, 'test-name', test_options, [])
        self.assertEqual(test_data, expected_result)

    def test_filtered(self):
        """ If ``False`` is provided as field mapping for a column,
        that column should be removed from importable data
        """
        content = (
            b'name,Some Value,Counter\n'
            b'foo,1,2\n'
            b'bar,3,4\n'
            b'qux,5,6\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['name', False, 'othervalue'],
            {'quoting': '"', 'separator': ',', 'has_headers': True}
        )

        self.assertItemsEqual(fields, ['name', 'othervalue'])
        self.assertItemsEqual(data, [
            ['foo', '2'],
            ['bar', '4'],
            ['qux', '6'],
        ])

    def test_norow(self):
        """ If a row is composed only of empty values (due to having
        filtered out non-empty values from it), it should be removed
        """
        content = (
            b'name,Some Value,Counter\n'
            b'foo,1,2\n'
            b',3,\n'
            b',5,6\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['name', False, 'othervalue'],
            {'quoting': '"', 'separator': ',', 'has_headers': True}
        )

        self.assertItemsEqual(fields, ['name', 'othervalue'])
        self.assertItemsEqual(data, [
            ['foo', '2'],
            ['', '6'],
        ])

    def test_empty_rows(self):
        content = (
            b'name,Some Value\n'
            b'foo,1\n'
            b'\n'
            b'bar,2\n'
            b'     \n'
            b'\t \n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['name', 'somevalue'],
            {'quoting': '"', 'separator': ',', 'has_headers': True}
        )

        self.assertItemsEqual(fields, ['name', 'somevalue'])
        self.assertItemsEqual(data, [
            ['foo', '1'],
            ['bar', '2'],
        ])

    def test_num_rows_trailing_blank_rows(self):
        content = (
            b'name,Some Value\n'
            b'foo,1\n'
            b',\n'
            b'bar,2\n'
            + b',\n' * 200
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })
        result = import_wizard.parse_preview({'quoting': '"', 'separator': ',', 'has_headers': True})
        self.assertEqual(result['num_rows'], 4)
        self.assertEqual(result['blank_rows'], [2])

    def test_nofield(self):
        content = (
            b'name,Some Value,Counter\n'
            b'foo,1,2\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'

        })
        self.assertRaises(ImportValidationError, import_wizard._convert_import_data, [], {'quoting': '"', 'separator': ',', 'has_headers': True})

    def test_falsefields(self):
        content = (
            b'name,Some Value,Counter\n'
            b'foo,1,2\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(content),
            'file_type': 'text/csv'
        })

        self.assertRaises(
            ImportValidationError,
            import_wizard._convert_import_data,
            [False, False, False],
            {'quoting': '"', 'separator': ',', 'has_headers': True})

    def test_newline_import(self):
        """
        Ensure importing keep newlines
        """
        output = io.StringIO()
        writer = csv.writer(output, quoting=1)

        data_row = ["\tfoo\n\tbar", " \"hello\" \n\n 'world' "]

        writer.writerow(["name", "Some Value"])
        writer.writerow(data_row)

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(output.getvalue().encode()),
            'file_type': 'text/csv',
        })
        data, _fields, _file_rows = import_wizard._convert_import_data(
            ['name', 'somevalue'],
            {'quoting': '"', 'separator': ',', 'has_headers': True}
        )

        self.assertItemsEqual(data, [data_row])

    def test_resolutions_import(self):
        """ Each error can be recovered from on the offending value only: the
        other lines of the same column keep being imported as they were. """
        partners = self.env['res.partner']
        # 'Ambiguous' matches two partners: the value alone cannot say which
        _ambiguous1, ambiguous2 = partners.create([
            {'name': 'Ambiguous'},
            {'name': 'Ambiguous'},
        ])
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"""\
foo,Ambiguous\n
foo1,Unknown Parent\n
foo2,Ambiguous\n"""),
            'file_type': 'text/csv'
        })

        with RecordCapturer(self.env['res.partner'], []) as capture:
            results = import_wizard.execute_import(
                ['name', 'parent_id'],
                [],
                {
                    'quoting': '"',
                    'separator': ',',
                    'resolutions': {
                        'parent_id': [
                            {'value': 'Ambiguous', 'rows': [0, 4], 'resolution': {'action': 'set', 'value': ambiguous2.id}},
                            {'value': 'Unknown Parent', 'rows': [2], 'resolution': {'action': 'empty'}},
                        ],
                    },
                }
            )

        self.assertEqual(results['messages'], [])
        self.assertEqual(
            [(partner.name, partner.parent_id) for partner in capture.records],
            [('foo', ambiguous2), ('foo1', partners), ('foo2', ambiguous2)],
        )

    def test_resolutions_parsing_import(self):
        """ A value that cannot even be parsed aborts the whole import, so its
        correction has to be applied before parsing. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.float',
            'file': BinaryBytes(b"""\
1.5\n
not a number\n
2.5\n
not a number\n"""),
            'file_type': 'text/csv'
        })
        options = {
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': '.',
            'float_thousand_separator': ',',
        }

        # every row holding the value is reported, as the correction only applies to those
        results = import_wizard.execute_import(['value'], [], dict(options))
        self.assertEqual(
            [(message['value'], message['rows']) for message in results['messages']],
            [('not a number', {'from': 2, 'to': 2}), ('not a number', {'from': 6, 'to': 6})],
        )

        # the rows are the file's, whichever batch is being imported
        results = import_wizard.execute_import(['value'], [], dict(options, skip=1))
        self.assertEqual(
            [message['rows'] for message in results['messages']],
            [{'from': 2, 'to': 2}, {'from': 6, 'to': 6}],
        )

        with RecordCapturer(self.env['import.float'], []) as capture:
            results = import_wizard.execute_import(['value'], [], dict(
                options,
                resolutions={'value': [
                    {'value': 'not a number', 'rows': [2, 6], 'resolution': {'action': 'set', 'value': '4.5'}},
                ]},
            ))

        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.mapped('value'), [1.5, 4.5, 2.5, 4.5])

    def test_unparseable_numbers_reported_at_once(self):
        """ Every unparseable number of the file is reported in the same run,
        whichever its column. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.float',
            'file': BinaryBytes(b"""\
1.5,abc\n
foo,2.5\n
bar,3.5\n
foo,def\n"""),
            'file_type': 'text/csv'
        })
        results = import_wizard.execute_import(['value', 'value2'], [], {
            'quoting': '"',
            'separator': ',',
            'float_decimal_separator': '.',
            'float_thousand_separator': ',',
        })
        self.assertItemsEqual(
            [(message['field'], message['value'], message['rows']) for message in results['messages']],
            [
                ('value', 'foo', {'from': 2, 'to': 2}),
                ('value', 'foo', {'from': 6, 'to': 6}),
                ('value', 'bar', {'from': 4, 'to': 4}),
                ('value2', 'abc', {'from': 0, 'to': 0}),
                ('value2', 'def', {'from': 6, 'to': 6}),
            ],
        )

    def test_unparseable_date_cannot_be_recovered(self):
        """ A date the file's format cannot parse is only reported. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(b"""\
foo,1,2026-01-30\n
foo1,2,not a date\n"""),
            'file_type': 'text/csv'
        })
        results = import_wizard.execute_import(
            ['name', 'somevalue', 'date'],
            [],
            {'quoting': '"', 'separator': ',', 'date_format': '%Y-%m-%d'},
        )
        self.assertEqual(len(results['messages']), 1)
        self.assertNotIn('value', results['messages'][0])

    def test_record_error_on_its_column(self):
        """ An error raised on a whole record is reported on one of its columns,
        along with the value it holds, so that it can be recovered from too. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"""\
foo,contact\n
,contact\n
,contact\n"""),
            'file_type': 'text/csv'
        })
        options = {'quoting': '"', 'separator': ','}

        with mute_logger('odoo.sql_db'):
            results = import_wizard.execute_import(['name', 'type'], [], dict(options))

        # the constraint spans 'name' and 'type': it lands on the former, the
        # first of them, in the constraint's order, that the file maps
        self.assertEqual(len(results['messages']), 2)
        message = results['messages'][0]
        self.assertEqual(message['message'], "Contacts require a name")
        self.assertEqual((message['field'], message['value']), ('name', ''))
        self.assertNotIn('fields', message)
        self.assertEqual([message['rows']['from'] for message in results['messages']], [2, 4])

        # each missing value is given its own
        with RecordCapturer(self.env['res.partner'], []) as capture:
            results = import_wizard.execute_import(['name', 'type'], [], dict(
                options,
                resolutions={'name': [
                    {'value': '', 'rows': [2], 'resolution': {'action': 'set', 'value': 'bar'}},
                    {'value': '', 'rows': [4], 'resolution': {'action': 'set', 'value': 'baz'}},
                ]},
            ))

        self.assertEqual(results['messages'], [])
        self.assertEqual([partner.name for partner in capture.records], ['foo', 'bar', 'baz'])

        # the rows are the file's, whichever batch is being imported
        with RecordCapturer(self.env['res.partner'], []) as capture:
            results = import_wizard.execute_import(['name', 'type'], [], dict(
                options,
                skip=4,
                resolutions={'name': [{'value': '', 'rows': [4], 'resolution': {'action': 'set', 'value': 'qux'}}]},
            ))

        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.mapped('name'), ['qux'])

    def test_error_rows_of_the_file(self):
        """ The rows are those of the file, headers and lines with nothing to
        import included, both to report errors and to start a batch from. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(b"name,somevalue,othervalue\n\nfoo,1,\n,,42\nbar,not an integer,\nbaz,2,\n"),
            'file_type': 'text/csv'
        })
        options = {'quoting': '"', 'separator': ',', 'has_headers': True}
        import_fields = ['name', 'somevalue', False]

        for skip in (0, 3):
            with self.subTest(skip=skip), mute_logger('odoo.sql_db'):
                results = import_wizard.execute_import(import_fields, [], dict(options, skip=skip))
                # the value is both invalid and missing from a required field
                self.assertEqual({message['rows']['from'] for message in results['messages']}, {4})
                self.assertEqual(results['name'][4], 'bar')

        with RecordCapturer(self.env['import.preview'], []) as capture:
            results = import_wizard.execute_import(['name', 'somevalue', False], [], dict(options, limit=1))
        self.assertEqual(capture.records.mapped('name'), ['foo'])
        self.assertEqual(results['nextrow'], 4)

        with RecordCapturer(self.env['import.preview'], []) as capture:
            results = import_wizard.execute_import(import_fields, [], dict(options, skip=5))
        self.assertEqual(capture.records.mapped('name'), ['baz'])

    @unittest.skipUnless(can_import('openpyxl'), "openpyxl not available")
    def test_error_rows_of_a_spreadsheet(self):
        """ The rows of a spreadsheet count those before its first one holding
        data too. """
        import openpyxl  # noqa: PLC0415
        book = openpyxl.Workbook()
        sheet = book.active
        sheet['A3'], sheet['B3'] = 'name', 'somevalue'
        sheet['A4'], sheet['B4'] = 'foo', '1'
        sheet['A6'], sheet['B6'] = 'bar', 'not an integer'
        file = io.BytesIO()
        book.save(file)
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(file.getvalue()),
            'file_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })

        with mute_logger('odoo.sql_db'):
            results = import_wizard.execute_import(['name', 'somevalue'], [], {'has_headers': True})
        self.assertEqual({message['rows']['from'] for message in results['messages']}, {5})

    @unittest.skipUnless(can_import('odf'), "ODFPY not available")
    def test_rows_of_an_ods_sheet(self):
        """ The rows of an ODS sheet count those it repeats, and the blank ones
        before its data, but not those ending it. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': self.file_read('test_import_export/data/test_import_ods_rows.ods'),
            'file_type': 'application/vnd.oasis.opendocument.spreadsheet',
        })

        result = import_wizard.parse_preview({'has_headers': True})
        self.assertEqual(result['num_rows'], 5)
        data, _fields, file_rows = import_wizard._convert_import_data(['name', 'somevalue'], {'has_headers': True})
        self.assertEqual(data, [['foo', '1'], ['foo', '1'], ['bar', '2']])
        self.assertEqual(file_rows, [2, 3, 4])

    def test_unique_error_corrects_only_its_row(self):
        """ A value only offends as a duplicate of another line's: correcting it
        leaves alone the line it was first imported with. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'export.unique',
            'file': BinaryBytes(b"""\
123\n
123\n"""),
            'file_type': 'text/csv'
        })
        options = {'quoting': '"', 'separator': ','}

        with mute_logger('odoo.sql_db'):
            results = import_wizard.execute_import(['value'], [], dict(options))
        self.assertEqual(
            [(message['field'], message['value'], message['unique'], message['rows']) for message in results['messages']],
            [('value', '123', True, {'from': 2, 'to': 2})],
        )

        for correction, expected in (
            ({'action': 'empty'}, [123, 0]),
            ({'action': 'set', 'value': '456'}, [123, 456]),
        ):
            with self.subTest(correction=correction), RecordCapturer(self.env['export.unique'], []) as capture:
                results = import_wizard.execute_import(['value'], [], dict(
                    options,
                    resolutions={'value': [{'value': '123', 'rows': [2], 'resolution': correction}]},
                ))
                self.assertEqual(results['messages'], [])
                self.assertEqual(capture.records.mapped('value'), expected)
            capture.records.unlink()

    def test_record_picked_for_a_single_row(self):
        """ A record picked for the value of a single row is not used for the
        other rows holding the same value. """
        partners = self.env['res.partner']
        _ambiguous1, ambiguous2 = partners.create([
            {'name': 'Ambiguous'},
            {'name': 'Ambiguous'},
        ])
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"""\
foo,Ambiguous\n
foo1,Ambiguous\n"""),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(['name', 'parent_id'], [], {
            'quoting': '"',
            'separator': ',',
            'resolutions': {
                'parent_id': [
                    {'value': 'Ambiguous', 'rows': [2], 'resolution': {'action': 'set', 'value': ambiguous2.id}},
                ],
            },
        })

        self.assertEqual(
            [(message['value'], message['rows']) for message in results['messages']],
            [('Ambiguous', {'from': 0, 'to': 0})],
        )

    def test_x2many_reports_every_offending_value(self):
        """ Every reference of an x2many column fails on its own, so that the
        whole column can be recovered from in a single run. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b'''\
foo,"Unknown Tag,Other Unknown Tag"\n
foo1,"Yet Another Unknown Tag"\n'''),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(
            ['name', 'category_id'],
            [],
            {'quoting': '"', 'separator': ','},
        )

        self.assertEqual(
            [(message['value'], message['rows']) for message in results['messages']],
            [
                ('Unknown Tag', {'from': 0, 'to': 0}),
                ('Other Unknown Tag', {'from': 0, 'to': 0}),
                ('Yet Another Unknown Tag', {'from': 2, 'to': 2}),
            ],
        )

    def test_o2m_reports_every_offending_line(self):
        """ Every line of a one2many fails on its own, just like the references
        of a many2many. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b'''\
foo,"Unknown Child,Other Unknown Child"\n'''),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(
            ['name', 'child_ids'],
            [],
            {'quoting': '"', 'separator': ','},
        )

        self.assertEqual(
            [message['value'] for message in results['messages']],
            ['Unknown Child', 'Other Unknown Child'],
        )

    def test_x2many_resolutions_import(self):
        """ The values of an x2many column are recovered from one by one, the
        others of the same cell being imported as they were. """
        known, picked = self.env['res.partner.category'].create([
            {'name': 'Known Tag'},
            {'name': 'Picked Tag'},
        ])
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b'''\
foo,"Known Tag,Unknown Tag,Other Unknown Tag"\n'''),
            'file_type': 'text/csv'
        })

        with RecordCapturer(self.env['res.partner'], []) as capture:
            results = import_wizard.execute_import(
                ['name', 'category_id'],
                [],
                {
                    'quoting': '"',
                    'separator': ',',
                    'resolutions': {
                        'category_id': [
                            {'value': 'Unknown Tag', 'rows': [0], 'resolution': {'action': 'set', 'value': picked.id}},
                            {'value': 'Other Unknown Tag', 'rows': [0], 'resolution': {'action': 'empty'}},
                        ],
                    },
                },
            )

        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.category_id, known + picked)

    def test_x2many_resolutions_on_external_ids(self):
        """ A column mapped on the 'id' subfield of a relation still holds
        references of that relation, which the corrections are applied to. """
        tag, picked = self.env['res.partner.category'].create([
            {'name': 'Known Tag'},
            {'name': 'Picked Tag'},
        ])
        self.env['ir.model.data'].create({
            'name': 'known_tag',
            'module': 'base',
            'model': 'res.partner.category',
            'res_id': tag.id,
        })
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b'''\
foo,"base.known_tag,base.missing_tag"\n
foo1,"base.other_missing_tag"\n'''),
            'file_type': 'text/csv'
        })

        with RecordCapturer(self.env['res.partner'], []) as capture:
            results = import_wizard.execute_import(
                ['name', 'category_id/id'],
                [],
                {
                    'quoting': '"',
                    'separator': ',',
                    'resolutions': {
                        'category_id/id': [
                            {'value': 'base.missing_tag', 'rows': [0], 'resolution': {'action': 'empty'}},
                            {'value': 'base.other_missing_tag', 'rows': [2], 'resolution': {'action': 'set', 'value': picked.id}},
                        ],
                    },
                },
            )

        self.assertEqual(results['messages'], [])
        self.assertEqual(
            [(partner.name, partner.category_id) for partner in capture.records],
            [('foo', tag), ('foo1', picked)],
        )

    def test_validation_error_without_value(self):
        """ A validation error that cannot be traced back to a cell carries no
        value, so that the import UI does not offer to correct one. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"foo\n"),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import([False], [], {'quoting': '"', 'separator': ','})

        self.assertEqual(len(results['messages']), 1)
        self.assertNotIn('value', results['messages'][0])

    def test_resolutions_leave_o2m_lines_alone(self):
        """ A correction of an empty value leaves alone the lines only adding
        one2many values to the record above them, which would otherwise each
        become a record of their own. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"""\
,Child A\n
,Child B\n"""),
            'file_type': 'text/csv'
        })

        with RecordCapturer(self.env['res.partner'], [('parent_id', '=', False)]) as capture:
            results = import_wizard.execute_import(
                ['name', 'child_ids/name'],
                [],
                {
                    'quoting': '"',
                    'separator': ',',
                    'resolutions': {'name': [{'value': '', 'rows': [0], 'resolution': {'action': 'set', 'value': 'Parent'}}]},
                },
            )

        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.mapped('name'), ['Parent'])
        self.assertItemsEqual(capture.records.child_ids.mapped('name'), ['Child A', 'Child B'])

    def test_resolutions_on_o2m_lines(self):
        """ A one2many spread over several lines takes each cell as a single
        reference, which is then what the correction applies to. """
        known, picked = self.env['res.partner'].create([
            {'name': 'Known Child'},
            {'name': 'Picked Child'},
        ])
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b'''\
foo,"Known Child"\n
,"Other, Unknown Child"\n'''),
            'file_type': 'text/csv'
        })
        import_fields = ['name', 'child_ids']
        options = {'quoting': '"', 'separator': ','}

        results = import_wizard.execute_import(import_fields, [], dict(options))
        self.assertEqual(
            [(message['value'], message['rows']) for message in results['messages']],
            [('Other, Unknown Child', {'from': 0, 'to': 2})],
        )

        # the value may be on any row of the record
        with RecordCapturer(self.env['res.partner'], [('name', '=', 'foo')]) as capture:
            results = import_wizard.execute_import(import_fields, [], dict(
                options,
                resolutions={'child_ids': [
                    {'value': 'Other, Unknown Child', 'rows': [0, 1, 2], 'resolution': {'action': 'set', 'value': picked.id}},
                ]},
            ))

        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.child_ids, known + picked)

    def test_resolution_on_deleted_record(self):
        """ A record picked for a value that has been deleted since is not
        linked: the value fails as if nothing had been picked. """
        deleted = self.env['res.partner'].create({'name': 'Deleted'})
        deleted_id = deleted.id
        deleted.unlink()
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"foo,Unknown Parent\n"),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(
            ['name', 'parent_id'],
            [],
            {
                'quoting': '"',
                'separator': ',',
                'resolutions': {'parent_id': [
                    {'value': 'Unknown Parent', 'rows': [0], 'resolution': {'action': 'set', 'value': deleted_id}},
                ]},
            },
        )

        self.assertEqual(
            [(message['field'], message['value']) for message in results['messages']],
            [('parent_id', 'Unknown Parent')],
        )

    def test_resolutions_on_empty_relational_value(self):
        """ A record can be picked for an empty relational value too, although
        an empty cell never reaches the converters. """
        Related = self.env['import.m2o.required.related']
        picked, deleted = Related.create([{}, {}])
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.m2o.required',
            'file': BinaryBytes(b"rec1,\n"),
            'file_type': 'text/csv'
        })
        import_fields = ['id', 'value']
        options = {'quoting': '"', 'separator': ','}

        with mute_logger('odoo.sql_db'):
            results = import_wizard.execute_import(import_fields, [], dict(options))
        self.assertEqual(
            [(message['field'], message['value']) for message in results['messages']],
            [('value', '')],
        )

        with RecordCapturer(self.env['import.m2o.required'], []) as capture:
            results = import_wizard.execute_import(import_fields, [], dict(
                options,
                resolutions={'value': [{'value': '', 'rows': [0], 'resolution': {'action': 'set', 'value': picked.id}}]},
            ))
        self.assertEqual(results['messages'], [])
        self.assertEqual(capture.records.value, picked)

        # the record picked is gone: the empty value is reported again, for
        # another one to be picked
        deleted_id = deleted.id
        deleted.unlink()
        results = import_wizard.execute_import(import_fields, [], dict(
            options,
            resolutions={'value': [{'value': '', 'rows': [0], 'resolution': {'action': 'set', 'value': deleted_id}}]},
        ))
        self.assertEqual(
            [(message['field'], message['value']) for message in results['messages']],
            [('value', '')],
        )

    def test_record_error_on_reshaped_data(self):
        """ Parsing may reshape the data, as long as it reshapes the rows of
        the file along: the errors still point at the file's rows and values. """
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file': BinaryBytes(b"""\
foo,contact\n
,contact\n"""),
            'file_type': 'text/csv'
        })
        Import = self.registry['base_import.import']
        parse_import_data = Import._parse_import_data

        def drop_first_line(self, data, import_fields, options, file_rows, messages):
            data, file_rows = parse_import_data(self, data, import_fields, options, file_rows, messages)
            return data[1:], file_rows[1:]

        with patch.object(Import, '_parse_import_data', drop_first_line), mute_logger('odoo.sql_db'):
            results = import_wizard.execute_import(
                ['name', 'type'], [], {'quoting': '"', 'separator': ','})

        self.assertEqual(
            [(message['field'], message['value'], message['rows']) for message in results['messages']],
            [('name', '', {'from': 2, 'to': 2})],
        )

    def test_multi_mapping(self):
        """ Test meant specifically for the '_handle_multi_mapping' that allows mapping multiple
        columns to the same field and merging the values together.

        It makes sure that values of type Char and Many2many are correctly merged. """

        tag1, tag2, tag3 = self.env['res.partner.category'].create([{
            'name': 'tag1',
        }, {
            'name': 'tag2',
        }, {
            'name': 'tag3',
        }])

        file_partner_values = [
            ['Mitchel', 'US', 'Admin', 'The Admin User', 'tag1,tag2', 'tag3'],
            ['Marc', 'US', 'Demo', 'The Demo User', '', 'tag3'],
            ['Joel', 'US', 'Portal', '', 'tag1', 'tag3'],
        ]

        with RecordCapturer(self.env['res.partner']) as capture:
            import_wizard = self.env['base_import.import'].create({
                'res_model': 'res.partner',
                'file': BinaryBytes('\n'.join([';'.join(partner_values) for partner_values in file_partner_values]).encode()),
                'file_type': 'text/csv',
            })

            results = import_wizard.execute_import(
                ['name', 'country_id', 'name', 'name', 'category_id', 'category_id'],
                [],
                {
                    'quoting': '"',
                    'separator': ';',
                },
            )

        # if result is empty, no import error
        self.assertItemsEqual(results['messages'], [])

        partners = capture.records

        self.assertEqual(3, len(partners))
        self.assertEqual('Mitchel Admin The Admin User', partners[0].name)
        self.assertEqual('Marc Demo The Demo User', partners[1].name)
        self.assertEqual('Joel Portal', partners[2].name)

        self.assertEqual(tag1 | tag2 | tag3, partners[0].category_id)
        self.assertEqual(tag3, partners[1].category_id)
        self.assertEqual(tag1 | tag3, partners[2].category_id)

    def test_multi_mapping_hmtl(self):
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.complex',
            'file': BinaryBytes(b'html,html\n"<p>foo</p>","<p>bar</p>"\n'),
            'file_type': 'text/csv',
        })

        results = import_wizard.execute_import(
            ['html', 'html'],
            [],
            {
                'quoting': '"',
                'separator': ',',
                'has_headers': True,
            },
        )
        self.assertItemsEqual(results['messages'], [])  # No error

        last_record = self.env['import.complex'].search([], order='id DESC', limit=1)
        self.assertItemsEqual(last_record.html, "<p>foo</p><br><p>bar</p>")

    @mute_logger('odoo.addons.base_import.models.base_import')
    def test_xls_datetime_values(self):
        """ Test the support of having dates set as strings with the user format and date/datetime objects
        in the same xls(x) file.

        xls(x) allows to set a date/datetime format on a cell.
        e.g.
        foo,06/30/2025
        bar,datetime.date(2025, 7, 1)

        In particular, Google Spreadsheet tends to automatically convert cells to date/datetime when it detects
        their value is a date.
        e.g. create a new google spreadsheet
        in the first cell, enter `foo`
        in the second cell, enter `01/07/2025`.
        Notice that the date has been aligned to the right of the cell, while foo remained on the left.
        It's because the cell holding the date has been automatically converted into a date format.
        In a third cell, enter `30/07/2025`. It's possible it stays aligned to the left,
        because it wasn't converted automatically into the date format.
        It's because the day is higher than 12, and Google spreadsheet didn't detect it was a date
        because it was expecting the Americam date format `%d/%m/%Y`.

        In such a case, you have a file with dates visually looking using the same format in the user interface,
        but in reality some are stored as simple strings, some are stored as date objects within the xls(x) file.

        Given how easy this is to land in such a situation using Google Spreadhseet, Odoo should support it.
        """
        GENERATE_DATA_DATETIME = [
            ({
                'Some Value': [1, 2],
                'Date': ['06/30/2025', datetime.date(2025, 7, 1)],
                'Datetime': ['06/30/2025 13:37:42', datetime.datetime(2025, 7, 1, 9, 8, 7)],
            }, [
                ['1', '2'],
                # /!\ American format, July 1st is 07/01
                ['06/30/2025', '07/01/2025'],
                ['06/30/2025 13:37:42', '07/01/2025 09:08:07'],
            ]),
            ({
                'Some Value': [1, 2],
                'Date': ['2025-06-30', datetime.date(2025, 7, 1)],
                'Datetime': ['2025-06-30 13:37:42', datetime.datetime(2025, 7, 1, 9, 8, 7)],
            }, [
                ['1', '2'],
                ['2025-06-30', '2025-07-01'],
                ['2025-06-30 13:37:42', '2025-07-01 09:08:07'],
            ])
        ]

        for index, (_data, expected_preview) in enumerate(GENERATE_DATA_DATETIME):
            for extension in ('xls', 'xlsx'):
                file_type = 'application/vnd.ms-excel' if extension == 'xls' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                # content was generate with generate_xls/generate_xls(_data)
                file_content = self.file_read(f'test_import_export/data/generated_{index}.{extension}').content
                import_wizard = self.env['base_import.import'].create({
                    'res_model': 'import.preview',
                    'file': BinaryBytes(file_content),
                    'file_type': file_type,
                })
                result = import_wizard.parse_preview({'has_headers': True})

                self.assertEqual(result['preview'], expected_preview)
                options = result.get('options', {})

                response = import_wizard.execute_import(
                    ['somevalue', 'date', 'datetime'],
                    ['Some Value', 'Date', 'Datetime'],
                    {
                        'has_headers': True, 'quoting': '"', 'separator': ',',
                        'date_format': options.get('date_format'), 'datetime_format': options.get('datetime_format'),
                    },
                )

                self.assertFalse(response.get('messages'))

    def test_xlsx_datetime_values_assigned_to_char_field(self):
        """Test that importing datetime values to char field is converted"""

        file_content = generate_xlsx({
            'Some Value': [1, 3, 5],
            'Name': ['foo', datetime.datetime(2020, 1, 6, 8, 10), datetime.date(2025, 7, 1)]   # Invalid Date like object in a char field
        })

        file_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file': BinaryBytes(file_content),
            'file_type': file_type,
        })

        import_wizard.parse_preview({'has_headers': True})

        response = import_wizard.execute_import(
            ['somevalue', 'name'],
            ['Some Value', 'Name'],
            {
                'has_headers': True,
                'quoting': '"',
                'separator': ',',
                'datetime_format': '%H:%M:%S %d/%m/%Y',
                'date_format': '%d/%m/%Y',
            }
        )
        self.assertFalse(response.get('messages'))
        self.assertEqual(response['name'], ['', 'foo', '08:10:00 06/01/2020', '01/07/2025'])

    def test_xlsx_datetime_values_assigned_to_related_char_field(self):
        """Test that importing datetime values to a related char field is converted"""
        file_content = generate_xlsx(
            {
                'Child/Name': ['foo', datetime.datetime(2020, 1, 6, 8, 10), datetime.date(2024, 7, 1)],
            }
        )
        file_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        import_wizard = self.env["base_import.import"].create({
            'res_model': "import.o2m",
            'file': BinaryBytes(file_content),
            'file_type': file_type,
        })
        import_wizard.parse_preview({'has_headers': True})
        response = import_wizard.execute_import(
            ["value/name"],
            ["Child/Name"],
            {
                'quoting': '"', 'separator': ',', 'has_headers': True,
                'datetime_format': '%H:%M:%S %d/%m/%Y', 'date_format': '%d/%m/%Y',
            }
        )
        self.assertFalse(response.get('messages'))
        self.assertEqual(
            self.env['import.o2m'].browse(response['ids']).value.mapped('name'),
            ['foo', '08:10:00 06/01/2020', '01/07/2024']
        )

    def test_xlsx_datetime_values_assigned_to_property_char_field(self):
        """Test that importing datetime values to a property char field is converted"""
        def_record = self.env['import.properties.definition'].create([
            {
                'properties_definition': [
                    {'name': 'char_prop', 'type': 'char', 'string': 'TextType'},
                    {'name': 'date_prop', 'type': 'date', 'string': 'DateType'},
                ]
            },
        ])
        file_content = generate_xlsx({
            "Property Definition": [def_record.id, def_record.id],
            f"TextType ({def_record.display_name})": [datetime.datetime(2020, 1, 6, 8, 10), datetime.date(2025, 7, 1)],
            f"DateType ({def_record.display_name})": [datetime.datetime(2020, 2, 6, 8, 10), datetime.date(2025, 7, 2)],
        })
        file_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.properties',
            'file': BinaryBytes(file_content),
            'file_type': file_type,
        })
        import_wizard.parse_preview({'has_headers': True})
        response = import_wizard.execute_import(
            ["record_definition_id", "properties.char_prop", "properties.date_prop"],
            ["Property Definition", "Property/TextType", "Property/DateType"],
            {
                'quoting': '"', 'separator': ',', 'has_headers': True,
            }
        )
        self.assertFalse(response.get('messages'))
        self.assertEqual(
            [prop['char_prop'] for prop in self.env['import.properties'].browse(response['ids']).mapped('properties')],
            [
                datetime.datetime(2020, 1, 6, 8, 10).strftime(DEFAULT_SERVER_DATETIME_FORMAT),
                datetime.date(2025, 7, 1).strftime(DEFAULT_SERVER_DATE_FORMAT),
            ],
        )

    def test_extract_translation(self):
        content = (
            b'.id,name,name@fr_FR,osef,normal,name@it_IT,description,description@fr_FR,name@fr_FR\n'
            b'1,Test,Test,osef,normal,Prova,Desc 1,Desc 1 Fr,Concat\n'
            b'2,Yes,Oui,osef,normal,Si,Desc 2,Desc 2 Fr,Concat\n'
            b'3,No,Non,osef,normal,No,Desc 3,Desc 3 Fr,Concat\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(content),
            'file_type': 'text/csv',
        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['.id', 'name', 'name@fr_FR', False, 'normal', 'name@it_IT', 'description', 'description@fr_FR', 'name@fr_FR'],
            {'quoting': '"', 'separator': ',', 'has_headers': True},
        )

        self.assertEqual(fields, ['.id', 'name', 'normal', 'description'])
        self.assertEqual(data, [
            [
                '1',
                {
                    'en_US': ['Test'],
                    'fr_FR': ['Test', 'Concat'],
                    'it_IT': ['Prova'],
                },
                'normal',
                {
                    'en_US': ['Desc 1'],
                    'fr_FR': ['Desc 1 Fr'],
                },
            ],
            [
                '2',
                {
                    'en_US': ['Yes'],
                    'fr_FR': ['Oui', 'Concat'],
                    'it_IT': ['Si'],
                },
                'normal',
                {
                    'en_US': ['Desc 2'],
                    'fr_FR': ['Desc 2 Fr'],
                },
            ],
            [
                '3',
                {
                    'en_US': ['No'],
                    'fr_FR': ['Non', 'Concat'],
                    'it_IT': ['No'],
                },
                'normal',
                {
                    'en_US': ['Desc 3'],
                    'fr_FR': ['Desc 3 Fr'],
                },
            ],
        ])

    def test_extract_translation_mix(self):
        content = (
            b'.id,name,name@fr_FR,name\n'
            b'1,Test,TestFr,TestEn\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(content),
            'file_type': 'text/csv',
        })
        data, fields, _file_rows = import_wizard._convert_import_data(
            ['.id', 'name', 'name@fr_FR', 'name'],
            {'quoting': '"', 'separator': ',', 'has_headers': True},
        )

        self.assertEqual(fields, ['.id', 'name'])
        self.assertEqual(data, [
            [
                '1',
                {
                    'en_US': ['Test', 'TestEn'],
                    'fr_FR': ['TestFr'],
                },
            ],
        ])

    def test_extract_translation_not_adjacent(self):
        """ A translated field column without language, followed by other
        columns before its first language column, must not break extraction.
        """
        content = (
            b'.id,name,normal,name@fr_FR\n'
            b'1,Test,normal,TestFr\n'
        )
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(content),
            'file_type': 'text/csv',
        })
        data, fields = import_wizard._convert_import_data(
            ['.id', 'name', 'normal', 'name@fr_FR'],
            {'quoting': '"', 'separator': ',', 'has_headers': True},
        )

        self.assertEqual(fields, ['.id', 'name', 'normal'])
        self.assertEqual(data, [
            [
                '1',
                {
                    'en_US': ['Test'],
                    'fr_FR': ['TestFr'],
                },
                'normal',
            ],
        ])

    def test_import_translation(self):
        self.env['res.lang']._activate_lang('fr_FR')
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(b"""Product 1,Produit 1,concat 1,concat_fr_1,<p>My product 1</p><p>Product 1-1</p>,<p>Mon produit 1</p><p>Produit 1-1</p>,My product 1,Mon produit 1
Product 2,Produit 2,concat 2,concat_fr_2,<p>My product 2</p><p>Product 2-2</p>,<p>Mon produit 2</p><p>Produit 2-2</p>,My product 2,Mon produit 2"""),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(
            ['name', 'name@fr_FR', 'name@en_US', 'name@fr_FR', 'html', 'html@fr_FR', 'description', 'description@fr_FR'],
            [],
            {
                'quoting': '"',
                'separator': ',',
            }
        )
        self.assertEqual(len(results['ids']), 2, "should have imported 2 records")

        product = self.env['import.base.translation'].browse(results['ids'])
        product_fr = self.env['import.base.translation'].with_context(lang="fr_FR").browse(results['ids'])

        self.assertEqual(product[0].name, 'Product 1 concat 1')
        self.assertEqual(product[0].html, '<p>My product 1</p><p>Product 1-1</p>')
        self.assertEqual(product[0].description, 'My product 1')

        self.assertEqual(product_fr[0].name, 'Produit 1 concat_fr_1')
        self.assertEqual(product_fr[0].html, '<p>Mon produit 1</p><p>Produit 1-1</p>')
        self.assertEqual(product_fr[0].description, 'Mon produit 1')

        self.assertEqual(product[1].name, 'Product 2 concat 2')
        self.assertEqual(product[1].html, '<p>My product 2</p><p>Product 2-2</p>')
        self.assertEqual(product[1].description, 'My product 2')

        self.assertEqual(product_fr[1].name, 'Produit 2 concat_fr_2')
        self.assertEqual(product_fr[1].html, '<p>Mon produit 2</p><p>Produit 2-2</p>')
        self.assertEqual(product_fr[1].description, 'Mon produit 2')

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])

    def test_import_translation_empty_languages(self):
        self.env['res.lang']._activate_lang('fr_FR')
        empty_all, empty_fr, empty_en = self.env['import.base.translation'].create([
            {'name': 'Product'},
            {'name': 'Product'},
            {'name': 'Product'},
        ])
        (empty_all | empty_fr | empty_en).with_context(lang='fr_FR').write({'name': 'Produit'})

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(
                f"{empty_all.id},,\n"
                f"{empty_fr.id},Product,\n"
                f"{empty_en.id},,Produit\n".encode()
            ),
            'file_type': 'text/csv',
        })
        results = import_wizard.execute_import(
            ['.id', 'name', 'name@fr_FR'],
            [],
            {'quoting': '"', 'separator': ','},
        )
        self.assertFalse(results.get('messages'))
        self.assertEqual(results['ids'], [empty_all.id, empty_fr.id, empty_en.id])

        self.assertEqual(empty_all.name, False)
        self.assertEqual(empty_all.with_context(lang='fr_FR').name, False)

        self.assertEqual(empty_fr.name, 'Product')
        self.assertEqual(empty_fr.with_context(lang='fr_FR').name, '')

        self.assertEqual(empty_en.name, '')
        self.assertEqual(empty_en.with_context(lang='fr_FR').name, 'Produit')

    def test_import_translation_latin(self):
        self.env['res.lang']._activate_lang('sr@latin')
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.base.translation',
            'file': BinaryBytes(b"""Product 1,P1 sr@latin
Product 2,P2 sr@latin"""),
            'file_type': 'text/csv'
        })

        results = import_wizard.execute_import(
            ['name', 'name@sr@latin'],
            [],
            {
                'quoting': '"',
                'separator': ',',
            }
        )
        self.assertEqual(len(results['ids']), 2, "should have imported 2 records")

        product = self.env['import.base.translation'].browse(results['ids'])
        product_latin = self.env['import.base.translation'].with_context(lang="sr@latin").browse(results['ids'])

        self.assertEqual(product[0].name, 'Product 1')
        self.assertEqual(product_latin[0].name, 'P1 sr@latin')
        self.assertEqual(product[1].name, 'Product 2')
        self.assertEqual(product_latin[1].name, 'P2 sr@latin')

        # if results empty, no errors
        self.assertItemsEqual(results['messages'], [])


@tagged('at_install', '-post_install')  # LEGACY at_install
class TestBatching(TransactionCase):
    def _makefile(self, rows):
        f = io.StringIO()
        writer = csv.writer(f, quoting=1)
        writer.writerow(['name', 'counter'])
        for i in range(rows):
            writer.writerow(['n_%d' % i, str(i)])
        return f.getvalue().encode()

    def test_recognize_batched(self):
        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.preview',
            'file_type': 'text/csv',
        })

        import_wizard.file = BinaryBytes(self._makefile(10))
        result = import_wizard.parse_preview({
            'quoting': '"',
            'separator': ',',
            'has_headers': True,
            'limit': 100,
        })
        self.assertIsNone(result.get('error'))
        self.assertIs(result['batch'], False)

        result = import_wizard.parse_preview({
            'quoting': '"',
            'separator': ',',
            'has_headers': True,
            'limit': 5,
        })
        self.assertIsNone(result.get('error'))
        self.assertIs(result['batch'], True)

    def test_limit_on_lines(self):
        """ The limit option should be a limit on the number of *lines*
        imported at at time, not the number of *records*. This is relevant
        when it comes to embedded o2m.

        A big question is whether we want to round up or down (if the limit
        brings us inside a record). Rounding up (aka finishing up the record
        we're currently parsing) seems like a better idea:

        * if the first record has so many sub-lines it hits the limit we still
          want to import it (it's probably extremely rare but it can happen)
        * if we have one line per record, we probably want to import <limit>
          records not <limit-1>, but if we stop in the middle of the "current
          record" we'd always ignore the last record (I think)
        """
        f = io.StringIO()
        writer = csv.writer(f, quoting=1)
        writer.writerow(['name', 'value/value'])
        for record in range(10):
            writer.writerow(['record_%d' % record, '0'])
            for row in range(1, 10):
                writer.writerow(['', str(row)])

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'import.o2m',
            'file_type': 'text/csv',
            'file_name': 'things.csv',
            'file': BinaryBytes(f.getvalue().encode()),
        })
        opts = {'quoting': '"', 'separator': ',', 'has_headers': True}
        preview = import_wizard.parse_preview({**opts, 'limit': 15})
        self.assertIs(preview['batch'], True)

        results = import_wizard.execute_import(
            ['name', 'value/value'], [],
            {**opts, 'limit': 5}
        )
        self.assertFalse(results['messages'])
        self.assertEqual(len(results['ids']), 1, "should have imported the first record in full, got %s" % results['ids'])
        self.assertEqual(results['nextrow'], 11)

        results = import_wizard.execute_import(
            ['name', 'value/value'], [],
            {**opts, 'limit': 15}
        )
        self.assertFalse(results['messages'])
        self.assertEqual(len(results['ids']), 2, "should have importe the first two records, got %s" % results['ids'])
        self.assertEqual(results['nextrow'], 21)

    def test_batches(self):
        partners_before = self.env['res.partner'].search([])
        opts = {'has_headers': True, 'separator': ',', 'quoting': '"'}

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'res.partner',
            'file_type': 'text/csv',
            'file_name': 'clients.csv',
            'file': BinaryBytes(b"""name,email
a,a@example.com
b,b@example.com
,
c,c@example.com
d,d@example.com
e,e@example.com
f,f@example.com
g,g@example.com
""")
        })

        results = import_wizard.execute_import(['name', 'email'], [], {**opts, 'limit': 1})
        self.assertFalse(results['messages'])
        self.assertEqual(len(results['ids']), 1)
        # the title row is counted
        self.assertEqual(results['nextrow'], 2)
        partners_1 = self.env['res.partner'].search([]) - partners_before
        self.assertEqual(partners_1.name, 'a')

        results = import_wizard.execute_import(['name', 'email'], [], {**opts, 'limit': 2, 'skip': 2})
        self.assertFalse(results['messages'])
        self.assertEqual(len(results['ids']), 2)
        self.assertEqual(results['nextrow'], 5)
        partners_2 = self.env['res.partner'].search([]) - (partners_before | partners_1)
        self.assertEqual(partners_2.mapped('name'), ['b', 'c'])

        results = import_wizard.execute_import(['name', 'email'], [], {**opts, 'limit': 10, 'skip': 5})
        self.assertFalse(results['messages'])
        self.assertEqual(len(results['ids']), 4)
        self.assertEqual(results['nextrow'], 0)
        partners_3 = self.env['res.partner'].search([]) - (partners_before | partners_1 | partners_2)
        self.assertEqual(partners_3.mapped('name'), ['d', 'e', 'f', 'g'])


class TestImageImport(TransactionCase):
    webp = base64.b64decode(
        b'UklGRjoAAABXRUJQVlA4IC4AAAAwAQCdASoBAAEAAUAmJaAAA3AA/u/uY//8s//2W/7LeM///5Bj'
    )

    def _import_image(self, content):
        response = unittest.mock.Mock(
            headers={},
            iter_content=unittest.mock.Mock(return_value=[content]),
        )
        session = unittest.mock.Mock()
        session.get.return_value = response
        return bytes(self.env['base_import.import']._import_file_by_url(
            'https://example.com/image.webp', session, 'image', 0,
        ))

    def test_import_webp_by_url(self):
        self.assertEqual(self._import_image(self.webp), self.webp)

    def test_import_unsupported_webp_by_url(self):
        # ImageProcess accepts unknown WebP codecs and returns the source bytes.
        content = b'RIFF\x08\x00\x00\x00WEBPVP8?'
        self.assertEqual(self._import_image(content), content)

    def test_import_oversized_webp_by_url(self):
        # Above IMAGE_MAX_RESOLUTION (50e6); 8000x8000 = 64e6
        width = height = 8000
        dimensions = b''.join(
            (size - 1).to_bytes(3, 'little') for size in (width, height)
        )
        chunk = b'VP8X' + (10).to_bytes(4, 'little') + b'\x00\x00\x00\x00' + dimensions
        content = b'RIFF' + (len(chunk) + 4).to_bytes(4, 'little') + b'WEBP' + chunk

        with mute_logger('odoo.addons.base_import.models.base_import'), \
             self.assertRaisesRegex(ImportValidationError, r'Too large image \(above 50\.0Mpx\)'):
            self._import_image(content)


class test_failures(TransactionCase):
    def test_big_attachments(self):
        """
        Ensure big fields (e.g. b64-encoded image data) can be imported and
        we're not hitting limits of the default CSV parser config
        """
        im = Image.new('RGB', (1920, 1080))
        fout = io.StringIO()

        writer = csv.writer(fout, dialect=None)
        writer.writerows([
            ['name', 'db_datas'],
            ['foo', base64.b64encode(im.tobytes()).decode()]
        ])

        import_wizard = self.env['base_import.import'].create({
            'res_model': 'ir.attachment',
            'file': BinaryBytes(fout.getvalue().encode()),
            'file_type': 'text/csv'
        })
        results = import_wizard.execute_import(
            ['name', 'db_datas'],
            [],
            {'has_headers': True, 'separator': ',', 'quoting': '"'})
        self.assertFalse(results['messages'], "results should be empty on successful import")


@tagged('at_install', '-post_install')
class TestUrlImport(TransactionCase):
    def test_import_image_by_url_as_non_admin_user(self):
        img_buf = io.BytesIO()
        Image.new('RGB', (1, 1), '#FF0000').save(img_buf, 'PNG')
        image_data = img_buf.getvalue()

        with patch(
            "odoo.addons.base_import.models.base_import.Base_ImportImport._import_file_by_url",
            return_value=image_data,
        ):
            demo_user = self.env['res.users'].create({
                'name': 'Demo User',
                'login': 'demo_user',
                'group_ids': [
                    (6, 0, [
                        self.env.ref('base.group_user').id,
                        self.env.ref('base.group_partner_manager').id,
                    ]),
                ],
            })
            self.env = self.env(user=demo_user)

            file_content = generate_xlsx({
                'name': ['Test Partner'],
                'image_1920': ['https://example.com/logo.png'],
            })
            import_wizard = self.env["base_import.import"].create(
                {
                    "res_model": "res.partner",
                    "file": BinaryBytes(file_content),
                    "file_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                }
            )
            results = import_wizard.execute_import(
                ['name', 'image_1920'],
                ['Name', 'Image'],
                {
                    "has_headers": True,
                    "limit": 1,
                },
            )

        self.assertFalse(
            results["messages"],
            f"Non-admin user should be able to import images via URL, but got errors: {results['messages']}",
        )
        self.assertEqual(results['name'], ['', 'Test Partner'])

    def test_import_svg_by_url_mimetype(self):
        """SVG imported via URL: text/plain for non-admin (XSS prevention), image/svg+xml for admin."""
        svg_data = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'

        def _run_import(env):
            file_content = generate_xlsx({
                'name': ['Test Partner'],
                'image_1920': ['https://example.com/logo.svg'],
            })
            import_wizard = env["base_import.import"].create({
                "res_model": "res.partner",
                "file": BinaryBytes(file_content),
                "file_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            })
            return import_wizard.execute_import(
                ['name', 'image_1920'],
                ['Name', 'Image'],
                {"has_headers": True, "limit": 1},
            )

        with patch(
            "odoo.addons.base_import.models.base_import.Base_ImportImport._import_file_by_url",
            return_value=svg_data,
        ):
            # Non-admin user
            demo_user = self.env['res.users'].create({
                'name': 'Demo User',
                'login': 'demo_user',
                'group_ids': [(6, 0, [
                    self.env.ref('base.group_user').id,
                    self.env.ref('base.group_partner_manager').id,
                ])],
            })
            results = _run_import(self.env(user=demo_user))
            self.assertEqual(results['name'], ['', 'Test Partner'])

            partner = self.env['res.partner'].search([('name', '=', 'Test Partner')], limit=1)
            attachment = self.env['ir.attachment'].search([
                ('res_model', '=', 'res.partner'),
                ('res_id', '=', partner.id),
                ('res_field', '=', 'image_1920'),
            ], limit=1)
            self.assertEqual(attachment.mimetype, 'text/plain',
                "SVG should be stored as text/plain for non-admin users to prevent XSS")

            # Admin user
            results = _run_import(self.env)
            partner = self.env['res.partner'].search([('name', '=', 'Test Partner')], order='id desc', limit=1)
            attachment = self.env['ir.attachment'].search([
                ('res_model', '=', 'res.partner'),
                ('res_id', '=', partner.id),
                ('res_field', '=', 'image_1920'),
            ], limit=1)
            self.assertEqual(attachment.mimetype, 'image/svg+xml',
                "SVG should be stored as image/svg+xml for admin users")
