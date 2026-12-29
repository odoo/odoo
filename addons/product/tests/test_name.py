# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestName(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product_name = 'Product Test Name'
        cls.product_code = 'PTN'
        cls.product = cls.env['product.product'].create({
            'name': cls.product_name,
            'default_code': cls.product_code,
        })

    def test_10_product_name(self):
        display_name = self.product.display_name
        self.assertEqual(display_name, "[%s] %s" % (self.product_code, self.product_name),
                         "Code should be preprended the name as the context is not preventing it.")
        display_name = self.product.with_context(display_default_code=False).display_name
        self.assertEqual(display_name, self.product_name,
                         "Code should not be preprended to the name as context should prevent it.")

    def test_default_code_and_negative_operator(self):
        res = self.env['product.template'].name_search(name='PTN', operator='not ilike')
        res_ids = [r[0] for r in res]
        self.assertNotIn(self.product.id, res_ids)

    def test_product_template_search_name_no_product_product(self):
        # To be able to test dynamic variant "variants" feature must be set up
        self.env.user.write({'group_ids': [(4, self.env.ref('product.group_product_variant').id)]})
        color_attr = self.env['product.attribute'].create({'name': 'Color', 'create_variant': 'dynamic'})
        color_attr_value_r = self.env['product.attribute.value'].create({'name': 'Red', 'attribute_id': color_attr.id})
        color_attr_value_b = self.env['product.attribute.value'].create({'name': 'Blue', 'attribute_id': color_attr.id})
        template_dyn = self.env['product.template'].create({
            'name': 'Test Dynamical',
            'attribute_line_ids': [(0, 0, {
                'attribute_id': color_attr.id,
                'value_ids': [(4, color_attr_value_r.id), (4, color_attr_value_b.id)],
            })]
        })
        product = self.env['product.product'].create({
            'name': 'Dynamo Lamp',
            'default_code': 'Dynamo',
        })
        self.assertTrue(template_dyn.has_dynamic_attributes())
        # Ensure that template_dyn hasn't any product_product
        self.assertEqual(len(template_dyn.product_variant_ids), 0)
        # Ensure that Dynam search return Dynamo and Test Dynamical as this
        # last have no product_product
        res = self.env['product.template'].name_search(name='Dynam', operator='ilike')
        res_ids = [r[0] for r in res]
        self.assertIn(template_dyn.id, res_ids)
        self.assertIn(product.product_tmpl_id.id, res_ids)

    def test_product_product_search_name_is_case_insensitive(self):
        # case 1: in case of 2 different products with same name but different case in default_code
        product_1 = self.env['product.product'].create({
            'name': 'Test Product',
            'default_code': 'Aa1',
        })

        product_2 = self.env['product.product'].create({
            'name': 'Test Product',
            'default_code': 'aa1',
        })
        res_products = self.env['product.product'].name_search(name='Aa1')
        res_products_ids = [r[0] for r in res_products]
        self.assertIn(product_1.id, res_products_ids)
        self.assertIn(product_2.id, res_products_ids)

        # case 2: in case of 2 variants of the same product template with different case in default_code
        product_template = self.env['product.template'].create({
            'name': 'Test Product Template',
        })
        variant_1 = self.env['product.product'].create({
            'name': 'Test Product',
            'default_code': 'Bb1',
            'product_tmpl_id': product_template.id,
        })
        variant_2 = self.env['product.product'].create({
            'name': 'Test Product',
            'default_code': 'bb1',
            'product_tmpl_id': product_template.id,
        })
        res_variants = self.env['product.product'].name_search(name='Bb1')
        res_variants_ids = [r[0] for r in res_variants]
        self.assertIn(variant_1.id, res_variants_ids)
        self.assertIn(variant_2.id, res_variants_ids)

    def test_name_search_partial_code_match_keeps_name_matches(self):
        """ Doing a name search should return :
        - Only the default_code or barcode exact matches if any
        - Both default_code and name partial matches otherwise
        """
        product_code, product_name = self.env['product.product'].create([
            {'name': 'Plank 1', 'default_code': 'OAK-01'},
            {'name': 'Oak'},
        ])
        res = self.env['product.product'].name_search(name='Oak')
        res_ids = [r[0] for r in res]
        self.assertIn(product_code.id, res_ids)
        self.assertIn(product_name.id, res_ids)

        product_exact, product_underscore, product_percent, product_backslash = self.env['product.product'].create([
            {'name': 'Plank', 'default_code': 'OAK'},
            {'name': 'Underscore reference', 'default_code': 'A_1'},
            {'name': 'Percent reference', 'default_code': 'A%1'},
            {'name': 'Backslash reference', 'default_code': 'A\\'},
        ])
        for name, product in (
            ('Oak', product_exact),
            ('A_1', product_underscore),
            ('A%1', product_percent),
            ('A\\', product_backslash),
        ):
            with self.subTest(name=name):
                res = self.env['product.product'].name_search(name=name)
                self.assertEqual([r[0] for r in res], [product.id])

    def test_product_product_name_search(self):
        attribute = self.env['product.attribute'].create({
            'name': 'Attribute',
            'value_ids': [
                Command.create({'name': f'value {i}'})
                for i in range(3)
            ]
        })
        template = self.env['product.template'].create({
            'name': 'Whatever',
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': attribute.id,
                    'value_ids': [Command.set(attribute.value_ids.ids)]
                })
            ]
        })
        variant1, _variant2, _variant3 = template.product_variant_ids
        variant1.default_code = 'HOHO'
        product_search = self.env['product.product'].with_context(partner_id=33).search([
            ('display_name', '=', 'HOHO'),
        ])
        self.assertEqual(variant1, product_search)

    def test_custom_attribute_value_name_follows_lang(self):
        self.env['res.lang']._activate_lang('fr_FR')
        attribute = self.env['product.attribute'].create({
            'name': 'Size',
            'create_variant': 'no_variant',
            'value_ids': [Command.create({'name': 'Custom', 'is_custom': True})],
        })
        attribute.with_context(lang='fr_FR').name = 'Taille'
        template = self.env['product.template'].create({
            'name': 'Rug',
            'attribute_line_ids': [Command.create({
                'attribute_id': attribute.id,
                'value_ids': [Command.set(attribute.value_ids.ids)],
            })],
        })
        custom_value = self.env['product.attribute.custom.value'].create({
            'custom_product_template_attribute_value_id': template.attribute_line_ids.product_template_value_ids.id,
            'custom_value': '3 x 4 m',
        })
        self.assertEqual(custom_value.with_context(lang='fr_FR').display_name, 'Taille: Custom: 3 x 4 m')
        self.assertEqual(custom_value.with_context(lang='en_US').display_name, 'Size: Custom: 3 x 4 m')

    def test_product_product_name_search_favorite_first(self):
        # `is_favorite` was removed from product.product's `_order` for name_search
        # performance reasons; name_search must still surface favorites first when
        # called without a search term (e.g. opening a many2one dropdown).
        Product = self.env['product.product']
        favorite = Product.create({'name': 'ZZZFavTest Favorite'})
        non_favorite = Product.create({'name': 'AAAFavTest NonFavorite'})
        favorite.product_tmpl_id.is_favorite = True

        domain = [('id', 'in', (favorite + non_favorite).ids)]
        res = Product.name_search(name='', domain=domain, limit=1)
        self.assertEqual(
            [r[0] for r in res], [favorite.id],
            "The favorite product should be suggested first even though it sorts "
            "after the non-favorite one alphabetically.",
        )
        res = Product.name_search(name='', domain=domain, limit=2)
        self.assertEqual(
            [r[0] for r in res], [favorite.id, non_favorite.id],
            "The non-favorite product should still be suggested once the "
            "favorite one(s) have been listed.",
        )

    def test_product_template_pagination_same_name(self):
        """ Paginating through templates sharing the same name must show each
        template exactly once. """
        templates = self.env['product.template'].create([{'name': 'EGR valve'}] * 5)
        # move the rows of the first templates to the end of the table, so that
        # their physical order does not match the order of their ids anymore
        templates[:3].write({'list_price': 2.0})
        templates.flush_recordset()
        domain = [('id', 'in', templates.ids)]
        paginated_ids = []
        for offset in range(0, 5, 1):
            paginated_ids += self.env['product.template'].search(domain, offset=offset, limit=1).ids
        self.assertEqual(paginated_ids, templates.ids)
