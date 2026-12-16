# Part of Odoo. See LICENSE file for full copyright and licensing details.

import unittest

from odoo.tests import TransactionCase, can_import, loaded_demo_data, tagged
from odoo.tools import mute_logger
from odoo.tools.misc import file_open


@tagged("post_install", "-at_install")
class TestImportFiles(TransactionCase):

    def _import_ref(self, name):
        return self.env.ref(f'__import__.{name}')

    def import_product_xls(self, model, filepath=None):
        if filepath is None:
            model_str = model.replace(".", "_")
            filepath = f"product/static/xls/{model_str}.xls"
        file_content = file_open(filepath, "rb").read()
        import_wizard = self.env["base_import.import"].create(  # noqa: OLS03001
            {
                "res_model": model,
                "file": file_content,
                "file_type": "application/vnd.ms-excel",
            }
        )

        result = import_wizard.parse_preview(
            {
                "has_headers": True,
            }
        )
        self.assertIsNone(result.get("error"))
        field_names = ['/'.join(v) for v in result["matches"].values()]
        results = import_wizard.execute_import(
            field_names,
            [r.lower() for r in result["headers"]],
            {
                "import_skip_records": [],
                "import_set_empty_fields": [],
                "fallback_values": {},
                "name_create_enabled_fields": {},
                "encoding": "",
                "separator": "",
                "quoting": '"',
                "date_format": "",
                "datetime_format": "",
                "float_thousand_separator": ",",
                "float_decimal_separator": ".",
                "advanced": True,
                "has_headers": True,
                "keep_matches": False,
                "limit": 2000,
                "skip": 0,
                "tracking_disable": True,
            },
        )
        return results

    @unittest.skipUnless(
        can_import("xlrd.xlsx") or can_import("openpyxl"), "XLRD/XLSX not available"
    )
    def test_import_create_product_demo_xls(self):
        if not loaded_demo_data(self.env):
            self.skipTest('Needs demo data to be able to import those files')

        for model in ("product.pricelist", "product.supplierinfo", "product.template"):
            with self.subTest(model):
                results = self.import_product_xls(model)
                self.assertFalse(
                    results["messages"],
                    "results should be empty on successful import of ",
                )

        with self.subTest("product.product"):
            results = self.import_product_xls("product.product")
            results = self.assertFalse(
                results["messages"],
                "results should be empty on successful import of ",
            )

            template = self.env.ref('__import__.product_template_BB')  # noqa: OLS05003
            self.assertEqual(self.env.ref('__import__.product_product_1').list_price, 110)
            self.assertEqual(len(template.product_variant_ids), 8)
            self.assertEqual([
                p.import_attribute_values
                for p in template.product_variant_ids
            ], [
                'Color:Red,Size:S',
                'Color:Red,Size:M',
                'Color:Red,Size:L',
                'Color:Blue,Size:XL',
                'Color:Blue,Size:S',
                'Color:Blue,Size:M',
                'Color:Blue,Size:L',
                'Color:Red,Size:XL'
            ])

    def test_import_write_product_demo_xls(self):
        self.import_product_xls("product.product")  # create products
        template = self.env.ref('__import__.product_template_BB')  # noqa: OLS05003
        self.assertEqual(len(template.product_variant_ids), 8)
        self.assertEqual(self.env.ref('__import__.product_product_1').standard_price, 40)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_m').standard_price, 45)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_l').standard_price, 50)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_blue_xl').standard_price, 55)
        self.assertEqual(self.env.ref('__import__.product_product_1').lst_price, 110)
        self.assertEqual(self.env.ref('__import__.product_product_6').lst_price, 110)
        # self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_l').lst_price, 0)  # TODO: the price can be imported for each product regardless of others

        self.import_product_xls("product.product", filepath="product/static/xls/test_import_update_product_price.xls")  # update products

        self.assertEqual(len(template.product_variant_ids), 8)

        self.assertEqual(self.env.ref('__import__.product_product_1').standard_price, 1000)
        self.assertEqual(self.env.ref('__import__.product_product_2').standard_price, 40)
        self.assertEqual(self.env.ref('__import__.product_product_6').standard_price, 1001)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_m').standard_price, 45)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_l').standard_price, 1002)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_blue_xl').standard_price, 55)
        # self.assertEqual(self.env.ref('__import__.product_product_1').lst_price, 2000)  # TODO: the price can be imported for each product regardless of others
        self.assertEqual(self.env.ref('__import__.product_product_6').lst_price, 2001)
        self.assertEqual(self.env.ref('__import__.product_tshirt_SW_red_l').lst_price, 2002)

    @mute_logger('odoo.sql_db')
    def test_import_write_product_xls_error(self):
        results = self.import_product_xls("product.product")  # create products
        self.assertFalse(
            results["messages"],
            "results should be empty on successful import of ",
        )

        results = self.import_product_xls("product.product", filepath="product/static/xls/test_import_update_error.xls")  # update products
        self.assertIn(
            'The exitings product has different attribute value. "Color:Yellow,Size:M" is not equivalent to "Color:Blue,Size:M" for "__import__.product_product_6"',
            results["messages"][0]["message"])
        self.assertIn(
            'The exitings product has different attribute value. "Color:Black,Size:L" is not equivalent to "Color:Red,Size:L" for "__import__.product_tshirt_SW_red_l"',
            results["messages"][-1]["message"])

        results = self.import_product_xls("product.product", filepath="product/static/xls/test_import_update_error_2.xls")  # update products
        self.assertIn('already exists', results["messages"][0]["message"])

    def test_import_product_without_values_xls(self):
        # Some field must be imported only once and only on product.product like
        # qty_available. If the field is imported when we create the
        # product.template the quantity should be add on the the default first
        # product.product. But the product should be removed after import some
        # variant.

        prod_ids = self.env['product.product'].search([]).ids
        attr_ids = self.env['product.attribute'].search([]).ids
        val_ids = self.env['product.attribute.value'].search([]).ids

        test_file = "product/static/xls/test_import_product_without_values.xls"
        addons = tuple(self.env.registry._init_modules) + (self.env.context.get('install_module'),)
        if 'stock' in addons:
            test_file = "product/static/xls/test_import_product_without_values_stock.xls"

        self.import_product_xls("product.product", filepath=test_file)

        products = self.env['product.product'].search([('id', 'not in', prod_ids)])
        self.assertEqual(products.mapped('name'), ['Apple juice', 'Ananas juice', 'Orange juice', 'Orange juice', 'Lemon juice', 'Lemon juice'])
        self.assertEqual(products.mapped('display_name'), ['[JUICE-1] Apple juice', '[JUICE-2] Ananas juice', '[JUICE-3] Orange juice (Orange)', '[JUICE-4] Orange juice (Red)', '[JUICE-5] Lemon juice (Orange)', '[JUICE-6] Lemon juice (Red)'])

        attributes = self.env['product.attribute'].search([('id', 'not in', attr_ids)])
        self.assertEqual(attributes.mapped('name'), ['ColorTest'])

        values = self.env['product.attribute.value'].search([('id', 'not in', val_ids)])
        self.assertEqual(values.mapped('name'), ['Orange', 'Red'])
        self.assertEqual(values.mapped('display_name'), ['ColorTest: Orange', 'ColorTest: Red'])

        if 'stock' in addons:
            self.assertEqual(self.env.ref('__import__.product_template_1').qty_available, 3.0)
            self.assertEqual(self.env.ref('__import__.product_product_1').qty_available, 100.0)

            results = self.import_product_xls("product.product", filepath=test_file)
            self.assertFalse(results["messages"])
            self.env.invalidate_all()
            self.assertEqual(self.env.ref('__import__.product_template_1').qty_available, 3.0)
            self.assertEqual(self.env.ref('__import__.product_product_1').qty_available, 100.0)

    def test_import_create_product_template_xls(self):
        results = self.import_product_xls("product.template", filepath="product/static/xls/test_import_template.xls")

        self.assertFalse(results["messages"])

        product = self.env['product.product'].search([('default_code', '=', 'CERT20')])
        self.assertEqual(product.list_price, 200)
        self.assertEqual(product.standard_price, 5)

    def test_import_product_ignores_archived_attribute(self):
        attr_name = 'TestImportSleeves'
        archived_attribute = self.env['product.attribute'].create({
            'name': attr_name,
            'value_ids': [(0, 0, {'name': name}) for name in ('Short', 'Middle', 'Long')],
        })
        archived_attribute.action_archive()
        attribute = self.env['product.attribute'].create({
            'name': attr_name,
            'value_ids': [(0, 0, {'name': name}) for name in ('Short', 'Long')],
        })

        self.env['product.product']._load_records_create([{
            'name': 'Test Polo',
            'import_attribute_values': f'{attr_name}:Long',
        }, {
            'name': 'Test Polo',
            'import_attribute_values': f'{attr_name}:Middle',
        }])

        template = self.env['product.template'].search([('name', '=', 'Test Polo')])
        self.assertEqual(template.attribute_line_ids.attribute_id, attribute)
        self.assertEqual(attribute.value_ids.mapped('name'), ['Short', 'Long', 'Middle'])
        self.assertEqual(len(archived_attribute.value_ids), 3)

    def test_import_product_with_no_variant_attribute(self):
        self.env['product.attribute'].create([
            {'name': 'TestColor', 'create_variant': 'always'},
            {'name': 'TestEngraving', 'create_variant': 'no_variant'},
        ])
        fields = ['id', 'name', 'import_attribute_values', 'default_code']
        rows = [
            ['shirt_red', 'Test Shirt', 'TestColor:Red,TestEngraving:Yes', 'SH-RED'],
            ['shirt_blue', 'Test Shirt', 'TestColor:Blue,TestEngraving:Yes', 'SH-BLUE'],
            ['shirt_red_no', 'Test Shirt', 'TestColor:Red,TestEngraving:No', ''],
        ]
        result = self.env['product.template'].load(fields, rows)
        self.assertFalse(result['messages'])

        template = self.env['product.template'].search([('name', '=', 'Test Shirt')])
        engraving_line = template.attribute_line_ids.filtered(lambda l: l.attribute_id.name == 'TestEngraving')
        self.assertEqual(set(engraving_line.value_ids.mapped('name')), {'Yes', 'No'})
        self.assertEqual(sorted(template.product_variant_ids.mapped('import_attribute_values')), ['TestColor:Blue', 'TestColor:Red'])
        self.assertEqual(sorted(template.product_variant_ids.mapped('default_code')), ['SH-BLUE', 'SH-RED'])
        self.assertEqual(self._import_ref('shirt_red'), self._import_ref('shirt_red_no'))

        variants = template.product_variant_ids
        template._create_variant_ids()
        self.assertEqual(template.product_variant_ids, variants)

        rows[0][3] = 'SH-RED-2'
        result = self.env['product.template'].load(fields, rows[:2])
        self.assertFalse(result['messages'])
        self.assertEqual(template.product_variant_ids, variants)
        self.assertEqual(self._import_ref('shirt_red').default_code, 'SH-RED-2')

        rows[0][2] = 'TestColor:Red,TestEngraving:Maybe'
        result = self.env['product.template'].load(fields, rows[:1])
        self.assertFalse(result['messages'])
        self.assertEqual(set(engraving_line.value_ids.mapped('name')), {'Yes', 'No', 'Maybe'})
        self.assertEqual(template.product_variant_ids, variants)

    def test_import_product_with_no_variant_attribute_in_separate_batches(self):
        self.env['product.attribute'].create([
            {'name': 'TestColor', 'create_variant': 'always'},
            {'name': 'TestEngraving', 'create_variant': 'no_variant'},
        ])
        fields = ['id', 'name', 'import_attribute_values', 'default_code']
        result = self.env['product.template'].load(fields, [['shirt_red', 'Test Shirt', 'TestColor:Red,TestEngraving:Yes', 'SH-RED']])
        self.assertFalse(result['messages'])
        result = self.env['product.template'].load(fields, [['shirt_red_no', 'Test Shirt', 'TestColor:Red,TestEngraving:No', '']])
        self.assertFalse(result['messages'])

        template = self.env['product.template'].search([('name', '=', 'Test Shirt')])
        self.assertEqual(len(template.product_variant_ids), 1)
        self.assertEqual(template.product_variant_ids.default_code, 'SH-RED')
        self.assertEqual(self._import_ref('shirt_red'), self._import_ref('shirt_red_no'))

    def test_import_product_with_mixed_no_variant_rows(self):
        self.env['product.attribute'].create([
            {'name': 'TestColor', 'create_variant': 'always'},
            {'name': 'TestEngraving', 'create_variant': 'no_variant'},
        ])
        result = self.env['product.template'].load(['name', 'import_attribute_values'], [
            ['Test Shirt', 'TestColor:Red,TestEngraving:Yes'],
            ['Test Shirt', 'TestEngraving:No'],
        ])
        self.assertFalse(result['ids'])
        self.assertIn('without variant attribute values', result['messages'][0]['message'])

    def test_import_product_with_only_no_variant_attributes(self):
        self.env['product.attribute'].create({'name': 'TestEngraving', 'create_variant': 'no_variant'})
        result = self.env['product.template'].load(['name', 'import_attribute_values', 'default_code'], [
            ['Test Mug', 'TestEngraving:Yes', 'MUG'],
            ['Test Mug', 'TestEngraving:No', ''],
        ])
        self.assertFalse(result['messages'])

        template = self.env['product.template'].search([('name', '=', 'Test Mug')])
        self.assertEqual(set(template.attribute_line_ids.value_ids.mapped('name')), {'Yes', 'No'})
        self.assertEqual(len(template.product_variant_ids), 1)
        self.assertFalse(template.product_variant_ids.product_template_attribute_value_ids)
        self.assertEqual(template.product_variant_ids.default_code, 'MUG')
