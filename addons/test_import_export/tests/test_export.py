import io
import json
from datetime import date
from unittest.mock import patch

import openpyxl

from odoo import Command, http
from odoo.tests import common, tagged, warmup
from odoo.tools.constants import IN_MAX
from odoo.tools.misc import get_lang
from odoo.addons.web.controllers.export import ExportXlsxWriter


class XlsxCreatorCase(common.HttpCase):

    def setUp(self):
        super().setUp()
        self.model_name = 'export.aggregator'
        self.model = self.env[self.model_name]

        self.session = self.authenticate('admin', 'admin')

        self.worksheet = {}  # mock worksheet

        self.default_params = {
            'domain': [],
            'fields': [{'name': field.name, 'label': field.string} for field in self.model._fields.values()],
            'groupby': [],
            'ids': False,
            'import_compat': False,
            'model': self.model_name,
        }

    def _mock_write(self, row, column, value, style=None):
        if isinstance(value, float):
            decimal_places = style.num_format[::-1].find('.')
            style_format = "{:." + str(decimal_places) + "f}"
            self.worksheet[row, column] = style_format.format(value)
        else:
            self.worksheet[row, column] = str(value)

    def make(self, values, context=None):
        return self.model.with_context(**(context or {})).create(values)

    def export(self, fields=[], params={}):
        self.worksheet = {}

        if fields and 'fields' not in params:
            params['fields'] = [
                {
                    'name': self.model._fields[f].name,
                    'label': self.model._fields[f].string,
                    'type': self.model._fields[f].type,
                }
                for f in fields
            ]

        with patch.object(ExportXlsxWriter, 'write', self._mock_write):
            self.url_open(
                '/web/export/xlsx',
                data={
                    'data': json.dumps(dict(self.default_params, **params)),
                    'csrf_token': self.csrf_token(),
                },
            )
        return self.worksheet

    def assertExportEqual(self, value, expected):
        for row in range(len(expected)):
            for column in range(len(expected[row])):
                cell_value = value.pop((row, column), '')
                expected_value = expected[row][column]
                self.assertEqual(cell_value, expected_value, "Cell %s, %s have a wrong value" % (row, column))
        self.assertFalse(value, "There are unexpected cells in the export")


@tagged('post_install', '-at_install')
class TestExport(XlsxCreatorCase):

    def test_int_monetary_float(self):
        # FIXME the currency is actually not used but still change the behavior of the export (see ExportXlsxWriter.__init__)
        self.env['res.currency'].create(
            {
                'name': "bottlecap",
                'symbol': "b",
                'rounding': 0.001,
                'decimal_places': 3,
            }
        )

        values = [
            {'int_sum': 1, 'float_monetary': 60739.2000000004, 'bool_and': True, 'float_min': 60739.2000000004},
            {'int_sum': 2, 'float_monetary': 999.9995999, 'bool_and': True, 'float_min': 999.9995999},
            {'int_sum': 0, 'float_monetary': 0.0, 'bool_and': False, 'float_min': 0.0},
            {},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_monetary', 'bool_and', 'float_min'])
        # FIXME assertExportEqual doesn't test the real information show in the export file
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Monetary', 'Bool And', 'Float Min'],
                ['1', '60739.200', 'True', '60739.20'],
                ['2', '1000.000', 'True', '1000.00'],
                ['0', '0.000', 'False', '0.00'],
                ['0', '0.000', 'False', '0.00'],
            ],
        )

    def test_export_without_field_type(self):
        self.env['res.currency'].create({
            'name': "bottlecap",
            'symbol': "b",
            'rounding': 0.001,
            'decimal_places': 3,
        })
        self.make([{'float_min': 42.5, 'float_monetary': 10.0}])
        params = {
            'fields': [
                {'name': 'float_min', 'label': 'Float Min'},
                {'name': 'float_monetary', 'label': 'Float Monetary'},
            ]
        }
        export = self.export(params=params)
        self.assertExportEqual(
            export,
            [
                ['Float Min', 'Float Monetary'],
                ['42.50', '10.000'],
            ],
        )

    def test_export_template(self):
        def get_namelist(export_id):
            res = self.url_open(
                "/web/export/namelist",
                data=json.dumps({"params": {"model": 'res.users', 'export_id': export_id}}),
                headers={"Content-Type": "application/json"}
            )
            return json.loads(res.content)['result']

        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        export = self.env['ir.exports'].create([{
            'name': 'Export of 3 fields',
            'resource': 'res.users',
            'export_fields': [Command.create({'name': 'partner_id'}),
                              Command.create({'name': 'login'}),
                              Command.create({'name': 'active'})],
            'export_language_ids': [Command.set(lang_fr.ids)],
        }])

        self.assertEqual(get_namelist(export.id), {
            'fields': [{'field_type': 'many2one', 'id': 'partner_id', 'string': 'Related Partner', 'translate': False},
                       {'field_type': 'char', 'id': 'login', 'string': 'Login', 'translate': False},
                       {'field_type': 'boolean', 'id': 'active', 'string': 'Active', 'translate': False}],
            'export_languages': ['fr_FR'],
        })

        # languages that are uninstalled afterwards are not part of the template anymore
        lang_fr.active = False
        self.assertEqual(get_namelist(export.id)['export_languages'], [])

    def test_import_compatible_export(self):
        test_model = 'res.company'

        res = self.url_open(
            "/web/export/get_fields",
            data=json.dumps({"params": {"model": test_model,
                                        'import_compat': True,
                                        'domain': []}}),
            headers={"Content-Type": "application/json"}
        )
        res = json.loads(res.content)['result']

        model_fields = self.env['ir.model.fields'].search([('model', '=', test_model)])
        expected_fields = set(f.name for f in model_fields.filtered(lambda field: field.readonly == False)) | {'id'}

        self.assertEqual(expected_fields, set(field['id'] for field in res))

    def test_export_several_batches(self):
        count = IN_MAX + 1
        self.make([{'int_sum': i} for i in range(count)])

        export = self.export(fields=['int_sum'], params={})
        self.assertExportEqual(export, [['Int Sum']] + [[str(i)] for i in range(count)])

        response = self.url_open('/web/export/csv', data={
            'data': json.dumps(dict(self.default_params, fields=[{'name': 'int_sum', 'label': 'Int Sum'}])),
            'csrf_token': self.csrf_token(),
        })
        self.assertEqual(response.text.splitlines(), ['"Int Sum"'] + [f'"{i}"' for i in range(count)])

    def test_export_char_values(self):
        names = ['Deco Addict', '=Sale= Promo', '{=Office=}', 'https://www.odoo.com', 'mailto:info@odoo.com', '+32 470 12 34 56']
        self.env['export.aggregator.one2many'].create([{'name': name} for name in names])
        for groupby, expected in (
            ([], set(names)),
            (['name'], set(names) | {f'{name} (1)' for name in names}),
        ):
            with self.subTest(groupby=groupby):
                response = self.url_open(
                    '/web/export/xlsx',
                    data={
                        'data': json.dumps({
                            'domain': [],
                            'fields': [{'name': 'name', 'label': 'Name', 'type': 'char'}],
                            'groupby': groupby,
                            'ids': False,
                            'import_compat': False,
                            'model': 'export.aggregator.one2many',
                        }),
                        'csrf_token': self.csrf_token(),
                    },
                )
                sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
                cells = [cell for row in sheet.iter_rows(min_row=2) for cell in row]
                self.assertEqual({cell.value for cell in cells}, expected)
                for cell in cells:
                    self.assertEqual(cell.data_type, 's')
                    self.assertIsNone(cell.hyperlink)


@tagged('-at_install', 'post_install')
class TestGroupedExport(XlsxCreatorCase):

    def test_archived_grouped(self):
        values = [
            {'int_sum': 1, 'active': False},
            {'int_sum': 1, 'active': True},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'active'], params={'groupby': ['int_sum'], 'domain': [('active', '=', False)]})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Active'],
                ['1 (1)', ''],
                ['1', 'False'],
            ],
        )

    def test_unarchived_grouped(self):
        values = [
            {'int_sum': 1, 'active': False},
            {'int_sum': 1, 'active': True},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'active'], params={'groupby': ['int_sum']})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Active'],
                ['1 (1)', ''],
                ['1', 'True'],
            ],
        )

    def test_archived_grouped_by_ids(self):
        values = [
            {'int_sum': 1, 'active': False},
            {'int_sum': 1, 'active': True},
        ]
        ids = [rec.id for rec in self.make(values)]
        export = self.export(fields=['int_sum', 'active'], params={'groupby': ['int_sum'], 'ids': ids})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Active'],
                ['1 (2)', ''],
                ['1', 'False'],
                ['1', 'True'],
            ],
        )

    def test_archived_grouped_by_ids_one2many(self):
        sub_rec_active = self.env['export.aggregator.one2many'].create({ 'name': 'active', 'active': True })
        sub_rec_non_active = self.env['export.aggregator.one2many'].create({ 'name': 'non active', 'active': False })
        values = [
            { 'int_sum': 1, 'active': False, 'one2many': [sub_rec_active.id, sub_rec_non_active.id]},
        ]
        ids = [rec.id for rec in self.make(values)]
        export = self.export(fields=['int_sum', 'active', 'one2many'], params={'groupby': ['int_sum'], 'ids': ids})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Active', 'One2Many'],
                ['1 (1)', '', ''],
                ['1', 'False', 'active'],
            ],
        )

    def test_int_sum_max(self):
        values = [
            {'int_sum': 10, 'int_max': 20},
            {'int_sum': 10, 'int_max': 50},
            {'int_sum': 20, 'int_max': 30},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'int_max'], params={'groupby': ['int_sum', 'int_max']})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Int Max'],
                ['10 (2)', '50'],
                ['    20 (1)', '20'],
                ['10', '20'],
                ['    50 (1)', '50'],
                ['10', '50'],
                ['20 (1)', '30'],
                ['    30 (1)', '30'],
                ['20', '30'],
            ],
        )

        export = self.export(fields=['int_max', 'int_sum'], params={'groupby': ['int_sum', 'int_max']})

        self.assertExportEqual(
            export,
            [
                ['Int Max', 'Int Sum'],
                ['10 (2)', '20'],
                ['    20 (1)', '10'],
                ['20', '10'],
                ['    50 (1)', '10'],
                ['50', '10'],
                ['20 (1)', '20'],
                ['    30 (1)', '20'],
                ['30', '20'],
            ],
        )

    def test_float_min(self):
        values = [
            {'int_sum': 10, 'float_min': 111.0},
            {'int_sum': 10, 'float_min': 222.0},
            {'int_sum': 20, 'float_min': 333.0},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_min'], params={'groupby': ['int_sum', 'float_min']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Min'],
                ['10 (2)', '111.00'],
                ['    111.0 (1)', '111.00'],
                ['10', '111.00'],
                ['    222.0 (1)', '222.00'],
                ['10', '222.00'],
                ['20 (1)', '333.00'],
                ['    333.0 (1)', '333.00'],
                ['20', '333.00'],
            ],
        )

    def test_float_avg(self):
        values = [
            {'int_sum': 10, 'float_avg': 100.0},
            {'int_sum': 10, 'float_avg': 200.0},
            {'int_sum': 20, 'float_avg': 300.0},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_avg'], params={'groupby': ['int_sum', 'float_avg']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Avg'],
                ['10 (2)', '150.00'],
                ['    100.0 (1)', '100.00'],
                ['10', '100.00'],
                ['    200.0 (1)', '200.00'],
                ['10', '200.00'],
                ['20 (1)', '300.00'],
                ['    300.0 (1)', '300.00'],
                ['20', '300.00'],
            ],
        )

    def test_float_avg_nested(self):
        """With more than one nested level (avg aggregation)"""
        values = [
            {'int_sum': 10, 'int_max': 30, 'float_avg': 100.0},
            {'int_sum': 10, 'int_max': 30, 'float_avg': 200.0},
            {'int_sum': 10, 'int_max': 20, 'float_avg': 600.0},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_avg'], params={'groupby': ['int_sum', 'int_max', 'float_avg']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Avg'],
                ['10 (3)', '300.00'],
                ['    20 (1)', '600.00'],
                ['        600.0 (1)', '600.00'],
                ['10', '600.00'],
                ['    30 (2)', '150.00'],
                ['        100.0 (1)', '100.00'],
                ['10', '100.00'],
                ['        200.0 (1)', '200.00'],
                ['10', '200.00'],
            ],
        )

    def test_float_avg_nested_no_value(self):
        """With more than one nested level (avg aggregation is done on 0, not False)"""
        values = [
            {'int_sum': 10, 'int_max': 20, 'float_avg': False},
            {'int_sum': 10, 'int_max': 30, 'float_avg': False},
            {'int_sum': 10, 'int_max': 30, 'float_avg': False},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_avg'], params={'groupby': ['int_sum', 'int_max', 'float_avg']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Avg'],
                ['10 (3)', '0.00'],
                ['    20 (1)', '0.00'],
                ['        Undefined (1)', '0.00'],
                ['10', '0.00'],
                ['    30 (2)', '0.00'],
                ['        Undefined (2)', '0.00'],
                ['10', '0.00'],
                ['10', '0.00'],
            ],
        )

    def test_date_max(self):
        values = [
            {'int_sum': 10, 'date_max': date(2019, 1, 1)},
            {'int_sum': 10, 'date_max': date(2000, 1, 1)},
            {'int_sum': 20, 'date_max': date(1980, 1, 1)},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'date_max'], params={'groupby': ['int_sum', 'date_max:month']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Date Max'],
                ['10 (2)', '2019-01-01'],
                ['    January 2000 (1)', '2000-01-01'],
                ['10', '2000-01-01'],
                ['    January 2019 (1)', '2019-01-01'],
                ['10', '2019-01-01'],
                ['20 (1)', '1980-01-01'],
                ['    January 1980 (1)', '1980-01-01'],
                ['20', '1980-01-01'],
            ],
        )

    def test_bool_and(self):
        values = [
            {'int_sum': 10, 'bool_and': True},
            {'int_sum': 10, 'bool_and': True},
            {'int_sum': 20, 'bool_and': True},
            {'int_sum': 20, 'bool_and': False},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'bool_and'], params={'groupby': ['int_sum', 'bool_and']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Bool And'],
                ['10 (2)', 'True'],
                ['    True (2)', 'True'],
                ['10', 'True'],
                ['10', 'True'],
                ['20 (2)', 'False'],
                ['    False (1)', 'False'],
                ['20', 'False'],
                ['    True (1)', 'True'],
                ['20', 'True'],
            ],
        )

    def test_bool_or(self):
        values = [
            {'int_sum': 10, 'bool_or': True},
            {'int_sum': 10, 'bool_or': False},
            {'int_sum': 20, 'bool_or': False},
            {'int_sum': 20, 'bool_or': False},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'bool_or'], params={'groupby': ['int_sum', 'bool_or']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Bool Or'],
                ['10 (2)', 'True'],
                ['    False (1)', 'False'],
                ['10', 'False'],
                ['    True (1)', 'True'],
                ['10', 'True'],
                ['20 (2)', 'False'],
                ['    False (2)', 'False'],
                ['20', 'False'],
                ['20', 'False'],
            ],
        )

    def test_many2one(self):
        values = [
            {'int_sum': 10, 'many2one': self.env['export.integer'].create({}).id},
            {'int_sum': 10},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'many2one'], params={'groupby': ['int_sum', 'many2one']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Many2One'],
                ['10 (2)', ''],
                ['    export.integer:4 (1)', ''],
                ['10', 'export.integer:4'],
                ['    Undefined (1)', ''],
                ['10', ''],
            ],
        )

    def test_nested_records(self):
        """
        aggregated values currently not supported for nested record export, but it should not crash
        e.g. export 'many2one/const'
        """
        values = [
            {
                'int_sum': 10,
                'date_max': date(2019, 1, 1),
                'many2one': self.env['export.integer'].create({}).id,
            },
            {
                'int_sum': 10,
                'date_max': date(2000, 1, 1),
                'many2one': self.env['export.integer'].create({}).id,
            },
        ]
        self.make(values)
        export = self.export(
            params={
                'groupby': ['int_sum', 'date_max:month'],
                'fields': [
                    {'name': 'int_sum', 'label': 'Int Sum', 'type': 'integer'},
                    {'name': 'date_max', 'label': 'Date Max', 'type': 'date'},
                    {'name': 'many2one/value', 'label': 'Many2One/Value', 'type': 'many2one'},
                ],
            },
        )

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Date Max', 'Many2One/Value'],
                ['10 (2)', '2019-01-01', ''],
                ['    January 2000 (1)', '2000-01-01', ''],
                ['10', '2000-01-01', '4'],
                ['    January 2019 (1)', '2019-01-01', ''],
                ['10', '2019-01-01', '4'],
            ],
        )

    def test_one2many(self):
        values = [
            {
                'int_sum': 10,
                'one2many': [
                    (0, 0, {'value': 8}),
                    (0, 0, {'value': 9}),
                ],
            }
        ]
        self.make(values)
        export = self.export(
            params={
                'groupby': ['int_sum'],
                'fields': [
                    {'name': 'int_sum', 'label': 'Int Sum', 'type': 'integer'},
                    {'name': 'one2many/value', 'label': 'One2many/Value', 'type': 'integer'},
                ],
            },
        )
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'One2many/Value'],
                ['10 (1)', ''],
                ['10', '8'],
                ['', '9'],
            ],
        )

    def test_unset_date_values(self):
        values = [
            {'int_sum': 10, 'date_max': date(2019, 1, 1)},
            {'int_sum': 10, 'date_max': False},
        ]
        # Group and aggregate by date, but date fields are not set for all records
        self.make(values)
        export = self.export(fields=['int_sum', 'date_max'], params={'groupby': ['int_sum', 'date_max:month']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Date Max'],
                ['10 (2)', '2019-01-01'],
                ['    January 2019 (1)', '2019-01-01'],
                ['10', '2019-01-01'],
                ['    Undefined (1)', ''],
                ['10', ''],
            ],
        )

    def test_float_representation(self):
        currency = self.env['res.currency'].create(
            {
                'name': "bottlecap",
                'symbol': "b",
                'rounding': 0.001,
                'decimal_places': 3,
            }
        )

        values = [
            {'int_sum': 1, 'currency_id': currency.id, 'float_monetary': 60739.2000000004},
            {'int_sum': 2, 'currency_id': currency.id, 'float_monetary': 2.0},
            {'int_sum': 3, 'currency_id': currency.id, 'float_monetary': 999.9995999},
            {'int_sum': 3, 'currency_id': currency.id, 'float_monetary': 0.0},
            {'currency_id': currency.id},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_monetary'], params={'groupby': ['int_sum', 'float_monetary']})
        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Monetary'],
                ['1 (1)', '60739.200'],
                ['    60739.2 (1)', '60739.200'],
                ['1', '60739.200'],
                ['2 (1)', '2.000'],
                ['    2.0 (1)', '2.000'],
                ['2', '2.000'],
                ['3 (2)', '1000.000'],
                ['    Undefined (1)', '0.000'],
                ['3', '0.000'],
                ['    1000.0 (1)', '1000.000'],
                ['3', '1000.000'],
                ['Undefined (1)', '0.000'],
                ['    Undefined (1)', '0.000'],
                ['0', '0.000'],
            ],
        )

    def test_decimal_separator(self):
        """The decimal separator of the language used shouldn't impact the float representation in the exported xlsx"""
        lang_data = get_lang(self.env)
        lang = self.env['res.lang'].browse(lang_data.id)
        lang.decimal_point = ','
        lang.thousands_sep = '.'

        values = [
            {'int_sum': 1, 'float_min': 86420.864},
        ]
        self.make(values)
        export = self.export(fields=['int_sum', 'float_min'], params={'groupby': ['int_sum', 'float_min']})

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Float Min'],
                ['1 (1)', '86420.86'],
                ['    86420.864 (1)', '86420.86'],
                ['1', '86420.86'],
            ],
        )

    def test_order(self):
        self.make([
            {'date_max': '2025-04-01', 'int_sum': 1},
            {'date_max': '2025-12-12', 'int_sum': 1},
            {'date_max': '2025-12-12', 'int_sum': 2},
            {'date_max': '2025-04-01', 'int_sum': 2},
        ])
        self.patch(self.registry[self.model_name], '_order', 'date_max DESC')
        export = self.export(fields=['date_max'], params={'groupby': ['int_sum'], 'domain': []})
        self.assertExportEqual(
            export,
            [
                ['Date Max'],
                ['1 (2)'],
                ['2025-12-12'],
                ['2025-04-01'],
                ['2 (2)'],
                ['2025-12-12'],
                ['2025-04-01'],
            ],
        )

    def test_order_many2many(self):
        self.patch(self.registry[self.model_name], '_order', 'date_max DESC')

        partner1, partner2, partner3, partner4 = self.env["res.partner"].create([
            {'name': 'foo'},
            {'name': 'bar'},
            {'name': 'baz'},
            {'name': 'xyz'},
        ])
        self.make([
            {'many2many': [Command.link(partner1.id), Command.link(partner2.id)], 'date_max': '2025-04-01'},
            {'many2many': [Command.link(partner2.id), Command.link(partner3.id)], 'date_max': '2025-12-12'},
            {'many2many': [Command.link(partner3.id), Command.link(partner4.id)], 'date_max': '2025-12-12'},
            {'many2many': [Command.link(partner4.id), Command.link(partner1.id)], 'date_max': '2025-04-01'},
        ])
        export = self.export(fields=['date_max'], params={'groupby': ['many2many']})
        self.assertExportEqual(
            export,
            [
                ['Date Max'],
                ['foo (2)'],
                ['2025-04-01'],
                ['2025-04-01'],
                ['bar (2)'],
                ['2025-12-12'],
                ['2025-04-01'],
                ['baz (2)'],
                ['2025-12-12'],
                ['2025-12-12'],
                ['xyz (2)'],
                ['2025-12-12'],
                ['2025-04-01'],
            ],
        )

    @warmup
    def test_performance_export_data(self):
        """ Tests the number of calls to `export_data` and the number of sql queries during a grouped export"""
        self.make([
            {'int_sum': 1, 'int_max': 1},
            {'int_sum': 1, 'int_max': 2},
            {'int_sum': 1, 'int_max': 3},
            {'int_sum': 2, 'int_max': 4},
            {'int_sum': 2, 'int_max': 5},
            {'int_sum': 3, 'int_max': 6},
            {'int_sum': 4, 'int_max': 7},
            {'int_sum': 5, 'int_max': 8},
        ])
        with self.assertQueryCount(5), patch.object(
            self.env.registry[self.model_name],
            'export_data',
            autospec=True,
            side_effect=self.env.registry[self.model_name].export_data,
        ) as mock:
            export = self.export(fields=['int_sum', 'int_max'], params={'groupby': ['int_sum'], 'domain': []})

        self.assertEqual(mock.call_count, 1, "`export_data` should be called only one time")

        self.assertExportEqual(
            export,
            [
                ['Int Sum', 'Int Max'],
                ['1 (3)', '3'],
                ['1', '1'],
                ['1', '2'],
                ['1', '3'],
                ['2 (2)', '5'],
                ['2', '4'],
                ['2', '5'],
                ['3 (1)', '6'],
                ['3', '6'],
                ['4 (1)', '7'],
                ['4', '7'],
                ['5 (1)', '8'],
                ['5', '8'],
            ],
        )

    def test_groupby_properties_type_field(self):
        """Test that exporting works for record grouped by a property field."""

        property_def = [{'name': 'date', 'type': 'date', 'string': 'Date', 'default': '2025-11-11'}]
        record = self.env['export.aggregator'].create({'definition_properties': property_def})
        values = [
            {'int_sum': 10, 'properties': {'date': '2025-11-09'}, 'parent_id': record.id, 'float_min': 86.8},
            {'int_sum': 10, 'properties': {'date': '2025-11-12'}, 'parent_id': record.id, 'float_min': 82.8},
            {'int_sum': 10, 'properties': {'date': '2025-09-09'}, 'parent_id': record.id, 'float_min': 20.8},
        ]
        self.make(values)
        export = self.export(
            fields=['int_sum', 'properties'],
            params={
                'groupby': ['properties.date:month'],
                'domain': [('int_sum', '=', 10)],
            },
        )

        self.assertExportEqual(export, [
            ['Int Sum', 'Properties'],
            ['September 2025 (1)', ''],
            ['10', "{'date': '2025-09-09'}"],
            ['November 2025 (2)', ''],
            ['10', "{'date': '2025-11-09'}"],
            ['10', "{'date': '2025-11-12'}"],
        ])

    def test_groupby_avg_empty_group(self):
        """
        Test that exporting a grouped view does not crash
        when encountering an empty group.
        """
        self.make({'date_max': '2026-01-01', 'float_avg': 100.0})

        # Sepcify min_groups which sets the number of groups in the view
        export = self.export(
            fields=['float_avg'],
            params={
                'groupby': ['date_max:month'],
                'context': {
                    'fill_temporal': {
                        'min_groups': 4,
                        'fill_from': '2026-01-01',
                    }
                }
            }
        )

        self.assertExportEqual(
            export,
            [
                ['Float Avg'],
                ['January 2026 (1)'],
                ['100.00'],
                ['February 2026 (0)'],
                ['March 2026 (0)'],
                ['April 2026 (0)'],
            ],
        )
