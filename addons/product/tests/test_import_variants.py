# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestImportTemplateVariants(TransactionCase):
    FIELDS = [
        'id',
        'name',
        'product_variant_ids/id',
        'product_variant_ids/import_attribute_values',
        'product_variant_ids/default_code',
        'product_variant_ids/lst_price',
    ]

    def _ref(self, name):
        return self.env.ref(f'__import__.{name}')

    def _load(self, data, fields=None):
        result = self.env['product.template'].load(fields or self.FIELDS, data)
        self.assertEqual(result['messages'], [])
        return result

    def _variants(self, template):
        return {
            variant.import_attribute_values: variant
            for variant in template.with_context(active_test=False).product_variant_ids
        }

    def test_create_template_with_variants(self):
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s_black', 'Size:S,Color:Black', 'HOODIE-S-B', '15'],
            ['', '', 'variant_hoodie_m_black', 'Size:M,Color:Black', 'HOODIE-M-B', '16'],
            ['', '', 'variant_hoodie_l_black', 'Size:L,Color:Black', 'HOODIE-L-B', '17'],
        ])

        template = self._ref('template_hoodie')
        self.assertEqual(template.name, 'Hoodie')
        variants = self._variants(template)
        self.assertEqual(sorted(variants), ['Color:Black,Size:L', 'Color:Black,Size:M', 'Color:Black,Size:S'])
        self.assertEqual(variants['Color:Black,Size:M'].default_code, 'HOODIE-M-B')
        self.assertEqual(variants['Color:Black,Size:L'].lst_price, 17)
        self.assertEqual(variants['Color:Black,Size:S'], self._ref('variant_hoodie_s_black'))
        self.assertEqual(variants['Color:Black,Size:L'], self._ref('variant_hoodie_l_black'))
        self.assertEqual(
            len(template.product_variant_ids), 3,
            "The variant without attribute values created with the template must be removed")

        attributes = self.env['product.attribute'].search([('name', 'in', ['Size', 'Color'])])
        self.assertEqual(
            attributes.mapped('create_variant'), ['always'] * len(attributes),
            "The attributes must be created with the default creation mode")

    def test_template_names_are_not_unique(self):
        self._load([
            ['template_shirt_a', 'Shirt', 'variant_shirt_a_s', 'Size:S', '', '1'],
            ['', '', 'variant_shirt_a_m', 'Size:M', '', '2'],
            ['template_shirt_b', 'Shirt', 'variant_shirt_b_l', 'Size:L', '', '3'],
            ['', '', 'variant_shirt_b_xl', 'Size:XL', '', '4'],
        ])

        template_a = self._ref('template_shirt_a')
        template_b = self._ref('template_shirt_b')
        self.assertNotEqual(template_a, template_b)
        self.assertEqual(sorted(self._variants(template_a)), ['Size:M', 'Size:S'])
        self.assertEqual(sorted(self._variants(template_b)), ['Size:L', 'Size:XL'])

        self._load([
            ['template_shirt_b', 'Shirt', 'variant_shirt_b_xxl', 'Size:XXL', '', '5'],
        ])
        self.assertEqual(sorted(self._variants(template_a)), ['Size:M', 'Size:S'])
        self.assertEqual(sorted(self._variants(template_b)), ['Size:L', 'Size:XL', 'Size:XXL'])

    def test_add_values_and_attributes_after_initial_import(self):
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:S', '', '15'],
            ['', '', 'variant_hoodie_m', 'Size:M', '', '16'],
        ])
        template = self._ref('template_hoodie')
        hoodie_s = self._ref('variant_hoodie_s')

        self._load([['template_hoodie', 'Hoodie', 'variant_hoodie_l', 'Size:L', '', '17']])
        self.assertEqual(sorted(template.attribute_line_ids.value_ids.mapped('name')), ['L', 'M', 'S'])
        self.assertEqual(sorted(self._variants(template)), ['Size:L', 'Size:M', 'Size:S'])

        self._load([['template_hoodie', 'Hoodie', 'variant_hoodie_xl_red', 'Size:XL,Color:Red', '', '18']])
        self.assertEqual(
            sorted(template.attribute_line_ids.attribute_id.mapped('name')), ['Color', 'Size'])
        self.assertEqual(
            sorted(self._variants(template)),
            ['Color:Red,Size:XL', 'Size:L', 'Size:M', 'Size:S'])
        self.assertEqual(hoodie_s, self._ref('variant_hoodie_s'), "Existing variants are left untouched")

    def test_update_existing_variant(self):
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:S', 'OLD', '15'],
            ['', '', 'variant_hoodie_m', 'Size:M', 'OLD', '16'],
        ])
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_m', 'Size:M', 'NEW', '20'],
        ])
        template = self._ref('template_hoodie')
        variants = self._variants(template)
        self.assertEqual(len(variants), 2)
        self.assertEqual(variants['Size:M'].default_code, 'NEW')
        self.assertEqual(variants['Size:M'].lst_price, 20)
        self.assertEqual(variants['Size:S'].default_code, 'OLD')
        self.assertEqual(variants['Size:S'].lst_price, 15)

    def test_update_template_values(self):
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:S', '', '15'],
            ['', '', 'variant_hoodie_m', 'Size:M', '', '16'],
        ])
        template = self._ref('template_hoodie')
        self._load([['template_hoodie', 'Hoodie Pro', '', '', '', '']])
        self.assertEqual(template.name, 'Hoodie Pro')
        self.assertEqual(len(template.product_variant_ids), 2)

    @mute_logger('odoo.sql_db')
    def test_update_variant_with_other_attribute_values(self):
        self._load([['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:S', '', '15']])
        result = self.env['product.template'].load(self.FIELDS, [
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:M', '', '15'],
        ])
        self.assertTrue(
            any('different attribute value' in message['message'] for message in result['messages']),
            result['messages'])

    @mute_logger('odoo.sql_db')
    def test_variant_of_another_template(self):
        self._load([
            ['template_hoodie', 'Hoodie', 'variant_hoodie_s', 'Size:S', '', '15'],
            ['template_shirt', 'Shirt', 'variant_shirt_s', 'Size:S', '', '15'],
        ])
        result = self.env['product.template'].load(self.FIELDS, [
            ['template_hoodie', 'Hoodie', 'variant_shirt_s', 'Size:S', '', '15'],
        ])
        self.assertTrue(
            any('does not belong to' in message['message'] for message in result['messages']),
            result['messages'])
        self.assertEqual(len(self._ref('template_shirt').product_variant_ids), 1)

    def test_template_without_variant_values(self):
        self._load(
            [['template_simple', 'Simple', '15']],
            fields=['id', 'name', 'list_price'],
        )
        template = self._ref('template_simple')
        self.assertEqual(template.list_price, 15)
        self.assertEqual(len(template.product_variant_ids), 1)
