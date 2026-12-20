# Part of Odoo. See LICENSE file for full copyright and licensing details.

from copy import deepcopy

from dateutil.relativedelta import relativedelta
from lxml import etree

import odoo
from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import freeze_time

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@odoo.tests.tagged('post_install', '-at_install')
class TestPoSBasicConfig(TestPoSCommon):
    """ Test PoS with basic configuration

    The tests contain base scenarios in using pos.
    More specialized cases are tested in other tests.
    """
    _test_user_groups = None  # FIXME list needed groups

    def setUp(self):
        super(TestPoSBasicConfig, self).setUp()
        self.config = self.basic_config
        self.product0 = self.create_product('Product 0', self.categ_basic, 0.0, 0.0)
        self.product1 = self.create_product('Product 1', self.categ_basic, 10.0, 5)
        self.product2 = self.create_product('Product 2', self.categ_basic, 20.0, 10)
        self.product3 = self.create_product('Product 3', self.categ_basic, 30.0, 15)
        self.product4 = self.create_product('Product_4', self.categ_basic, 9.96, 4.98)
        self.product99 = self.create_product('Product_99', self.categ_basic, 99, 50)
        self.product_multi_tax = self.create_product('Multi-tax product', self.categ_basic, 100, 100, (self.taxes['tax8'] | self.taxes['tax9']).ids)
        self.company_data_2 = self.setup_other_company()

    def test_pos_session_name_sequencing(self):
        """ This test check if the session name is correctly set according to the sequence """

        sequence = self.env['ir.sequence'].search([('code', '=', 'pos.session')])
        sequence.prefix = '/'
        sequence.write({'number_next_actual': 1000})
        name = self.config.name

        self.open_new_session(0)
        self.assertEqual(self.pos_session.name, name + '/01000')

        self.pos_session.close_session_from_ui()

        sequence.prefix = 'TEST/'

        self.open_new_session(0)
        self.assertEqual(self.pos_session.name, 'TEST/01001')

    def test_load_data_should_not_fail(self):
        """load_data shouldn't fail

        (Include test conditions here if possible)

        - When there are partners that belong to different company
        """

        # create a partner that belongs to different company
        company2 = self.company_data_2['company']
        self.env['res.partner'].create({
            'name': 'Test',
            'company_id': company2.id,
        })

        self.open_new_session()

        # calling load_data should not raise an error
        self.pos_session.load_data()

    def test_load_data_picks_the_company_website_domain(self):
        if self.env['ir.module.module']._get('website').state != 'installed':
            self.skipTest("website module is required for this test")

        company_website = self.config.company_id.website_id

        if company_website:
            company_website.write({'domain': 'https://custom.test.domain.com'})
            self.open_new_session()
            response = self.pos_session.load_data({'only_records': True})

            self.assertEqual(response['pos.config'][0]['_base_url'], company_website.domain)

    def _get_loaded_product_ids(self, session):
        data = session.load_data()
        special_product = session.config_id._get_special_products().ids
        return [p['product_variant_ids'][0] for p in data['product.template']['records']
                if p['active'] and p['product_variant_ids'][0] not in special_product]

    def test_limited_products_loading(self):
        """
        This test makes sure that the limited products loading feature loads
        at most `point_of_sale.limited_product_count` product templates,
        regardless of which specific criteria decides which ones make the
        cut. That ordering is a separate concern which can be overridden by
        other modules.
        """
        # Restrict the loaded-product domain to our own POS category so any
        # other available_in_pos product (demo data, combos, setUp fixtures)
        # never competes for the limited slots.
        test_categ = self.env['pos.category'].create({'name': 'Limited Loading Test Category'})
        self.config.write({
            'limit_categories': True,
            'iface_available_categ_ids': [(6, 0, test_categ.ids)],
        })
        products = self.env['product.product']
        for i in range(5):
            products |= self.create_product(f'Count Product {i}', self.categ_basic, 10)
        products.product_tmpl_id.write({'pos_categ_ids': [(6, 0, test_categ.ids)]})
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_product_count', 3)
        self.env.flush_all()
        session = self.open_new_session(0)

        self.assertEqual(len(self._get_loaded_product_ids(session)), 3)

    def test_limited_products_loading_priority(self):
        """
        This test makes sure that our limited products loading feature
        prioritizes product templates in this order, with ties being broken
        by the next trait:
        1st. "Favorited" products (is_favorite)
        2nd. "Service" type products (type)
        3rd. Recently written to products (write_date)
        """
        if 'pos_stock' in self.env['ir.module.module']._installed():
            self.skipTest(
                "The module pos_stock is installed and defines a conflicting ordering.")
        # Restrict the loaded-product domain to our own POS category so any
        # other available_in_pos product (demo data, combos, setUp fixtures)
        # never competes for the limited spots.
        test_categ = self.env['pos.category'].create({'name': 'Priority Test Category'})
        self.config.write({
            'limit_categories': True,
            'iface_available_categ_ids': [(6, 0, test_categ.ids)],
        })
        product0 = self.create_product('Priority Product 0', self.categ_basic, 10)
        product1 = self.create_product('Priority Product 1', self.categ_basic, 10)
        product2 = self.create_product('Priority Product 2', self.categ_basic, 10)
        product3 = self.create_product('Priority Product 3', self.categ_basic, 10)
        product4 = self.create_product('Priority Product 4', self.categ_basic, 10)
        (product0 | product1 | product2 | product3 | product4).product_tmpl_id.write({
            'pos_categ_ids': [(6, 0, test_categ.ids)],
        })
        product2.product_tmpl_id.write({"is_favorite": True, "type": "consu"})
        product3.product_tmpl_id.write({"is_favorite": False, "type": "service"})
        product4.product_tmpl_id.write({"is_favorite": False, "type": "consu"})

        # product0 and product1 are tied on (is_favorite, type); only
        # write_date should decide between them.
        now = fields.Datetime.now()
        self.patch(self.env.cr, 'now', lambda: now - relativedelta(minutes=1))
        product1.product_tmpl_id.write({"is_favorite": True, "type": "service"})
        self.env.flush_all()
        self.patch(self.env.cr, 'now', lambda: now)
        product0.product_tmpl_id.write({"is_favorite": True, "type": "service"})
        self.env.flush_all()

        session = self.open_new_session(0)

        def loaded_ids(limit):
            self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_product_count', limit)
            return self._get_loaded_product_ids(session)

        # write_date breaks the tie between product0 and product1.
        self.assertCountEqual(loaded_ids(1), [product0.id])
        # is_favorite outranks type: both favorited products beat any non-favorite.
        self.assertCountEqual(loaded_ids(3), [product0.id, product1.id, product2.id])
        # type breaks ties among non-favorited products too.
        self.assertCountEqual(loaded_ids(4), [product0.id, product1.id, product2.id, product3.id])

    def test_limited_partners_loading_skips_archived(self):
        session = self.open_new_session(0)
        self.env['res.partner'].create([{'name': f'000 Archived {i}', 'active': False} for i in range(5)])
        self.env['res.partner'].create([{'name': f'001 Active {i}'} for i in range(5)])
        # The limit fits every active partner exactly, archived ones must not use any of it
        active_partners = self.env['res.partner'].search([('company_id', 'in', [self.config.company_id.id, False])])
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_customer_count', len(active_partners))

        loaded_ids = {p['id'] for p in session.load_data({'only_records': True})['res.partner']}
        self.assertEqual(set(active_partners.ids) - loaded_ids, set())
        # Also used to load the next partners
        limited_partner_ids = {row[0] for row in self.config.get_limited_partners_loading()}
        self.assertEqual(set(active_partners.ids) - limited_partner_ids, set())

    def test_pos_payment_method_copy(self):
        """
        Test POS payment method copy:
            - Create two payment methods in which one of the payment method's journal type be cash
            - Copy multiple payment methods
            - Check the duplicated cash payment method journal should be empty
        """
        pm_1 = self.cash_pm1
        pm_2 = self.bank_pm1
        pm_3, pm_4 = (pm_1 + pm_2).copy()

        self.assertTrue(pm_3)
        self.assertFalse(pm_3.journal_id)
        self.assertTrue(pm_4)
        self.assertEqual(pm_4.journal_id.type, "bank")

    def test_single_config_global_invoice(self):
        """For a single POS config, create multiple orders and consolidate them into a single invoice"""
        self.open_new_session()
        # create orders
        orders = []
        orders.append(self.create_ui_order_data(
            [(self.product1, 2), (self.product4, 3)],
            payments=[(self.bank_pm1, 49.88)]
        ))
        orders.append(self.create_ui_order_data(
            [(self.product4, 1), (self.product2, 5)],
            payments=[(self.bank_pm1, 109.96)]
        ))

        # sync orders
        self.env['pos.order'].sync_from_ui(orders)
        # close the session
        self.pos_session.close_session_from_ui()

        pos_orders = self.env['pos.order'].search([])
        # set customer for the orders
        pos_orders.write({'partner_id': self.customer.id})

        # create consolidated invoice
        self.env['pos.make.invoice'].create({
            "consolidated_billing": True,
        }).with_context({
            "active_ids": pos_orders.ids,
        }).action_create_invoices()
        # check if have single invoice
        self.assertEqual(len(pos_orders), 2)
        self.assertEqual(len(pos_orders.account_move), 1)
        self.assertEqual(pos_orders.account_move.partner_id, self.customer)
        self.assertEqual(pos_orders.account_move.amount_total, sum(pos_orders.mapped('amount_total')))
        self.assertEqual(pos_orders.account_move.payment_state, 'paid')
        self.assertEqual(pos_orders.account_move.state, 'posted')
        self.assertEqual(pos_orders.account_move.amount_residual, 0)

    def test_multi_config_global_invoice(self):
        self.open_new_session()
        orders = []
        orders.append(self.create_ui_order_data(
            [(self.product1, 3), (self.product2, 10)],
            payments=[(self.bank_pm1, 230)]
        ))
        orders.append(self.create_ui_order_data(
            [(self.product1, 5), (self.product0, 10)],
            payments=[(self.bank_pm1, 50)]
        ))
        self.env['pos.order'].sync_from_ui(orders)
        self.pos_session.close_session_from_ui()

        # open new session & create orders
        self.open_new_session()
        orders2 = []
        orders2.append(self.create_ui_order_data(
            [(self.product1, 2), (self.product4, 3)],
            payments=[(self.bank_pm1, 49.88)]
        ))
        orders2.append(self.create_ui_order_data(
            [(self.product4, 1), (self.product2, 5)],
            payments=[(self.bank_pm1, 109.96)]
        ))
        self.env['pos.order'].sync_from_ui(orders2)
        self.pos_session.close_session_from_ui()

        pos_orders = self.env['pos.order'].search([])
        # set customer for the orders
        pos_orders.write({'partner_id': self.customer.id})

        # create consolidated invoice
        self.env['pos.make.invoice'].create({
            "consolidated_billing": True,
        }).with_context({
            "active_ids": pos_orders.ids,
        }).action_create_invoices()
        # check if have single invoice
        self.assertEqual(len(pos_orders), 4)
        self.assertTrue(all(order.state == 'done' for order in pos_orders))
        self.assertEqual(len(pos_orders.account_move), 1)
        self.assertNotEqual(self.pos_session.move_ids, pos_orders.account_move)
        self.assertEqual(pos_orders.account_move.partner_id, self.customer)
        self.assertEqual(pos_orders.account_move.amount_total, round(sum(pos_orders.mapped('amount_total')), 2))
        self.assertEqual(pos_orders.account_move.payment_state, 'paid')
        self.assertEqual(pos_orders.account_move.state, 'posted')
        self.assertEqual(pos_orders.account_move.amount_residual, 0)

    def test_invoice_paid_with_cash_change_same_receivable_account(self):
        """ Test that when the PoS receivable account and the partner
        account_receivable are the same, an invoiced order paid in cash
        with change is correctly marked as paid.
        """
        self.config.default_partner_id.property_account_receivable_id = self.customer.property_account_receivable_id
        self.open_new_session()

        order_data = self.create_ui_order_data(
            [(self.product1, 1)],
            pos_order_ui_args={'amount_return': -5},
            payments=[(self.cash_pm1, 15)],
            customer=self.customer,
            is_invoiced=True,
        )
        res = self.env['pos.order'].sync_from_ui([order_data])
        order = self.env['pos.order'].browse(res['pos.order'][0]['id'])
        self.assertEqual(order.account_move.payment_state, 'paid')

    def test_change_payment_date_on_delayed_sync(self):
        self.open_new_session()
        order_date = fields.Datetime.to_datetime('2026-01-01 23:55:00')
        payment_date = fields.Datetime.to_datetime('2026-01-01 23:54:00')
        order_data = self.create_ui_order_data(
            [(self.product1, 1)],
            pos_order_ui_args={
                'date_order': order_date,
                'amount_return': -5,
                'state': 'paid',
            },
            payments=[(self.cash_pm1, 15)],
        )
        for field in ('lines', 'payment_ids'):
            order_data[field] = [list(command) for command in order_data[field]]
        order_data['lines'][0][2]['uuid'] = f"{order_data['uuid']}-line"
        order_data['payment_ids'][0][2].update({
            'uuid': f"{order_data['uuid']}-payment",
            'payment_date': payment_date,
        })

        for sync_date in ('2026-01-02 08:00:00', '2026-01-02 09:00:00'):
            with self.subTest(sync_date=sync_date), freeze_time(sync_date):
                res = self.env['pos.order'].sync_from_ui([deepcopy(order_data)])
                order = self.env['pos.order'].browse(res['pos.order'][0]['id'])
                self.assertEqual(order.state, 'paid')
                self.assertEqual(order.date_order, order_date)
                self.assertRecordValues(order.payment_ids.sorted('amount'), [{
                    'amount': -5,
                    'is_change': True,
                    'payment_date': order_date,
                }, {
                    'amount': 15,
                    'is_change': False,
                    'payment_date': payment_date,
                }])

    def test_pos_archived_combination(self):
        product = self.env['product.template'].create({
            'name': 'Product Test',
            'available_in_pos': True,
            'list_price': 10,
            'taxes_id': False,
        })

        attribute_1, attribute_2, attribute_3 = self.env['product.attribute'].create([{
            'name': 'Attribute 1',
            'create_variant': 'always',
            'value_ids': [(0, 0, {
                'name': 'Value 1',
            }), (0, 0, {
                'name': 'Value 2',
            })],
        }, {
            'name': 'Attribute 2',
            'create_variant': 'always',
            'value_ids': [(0, 0, {
                'name': 'Value 1',
            }), (0, 0, {
                'name': 'Value 2',
            })],
        }, {
            'name': 'Attribute 3',
            'create_variant': 'always',
            'value_ids': [(0, 0, {
                'name': 'Value 1',
            }), (0, 0, {
                'name': 'Value 2',
            })],
        }])

        _, _, ptal = self.env['product.template.attribute.line'].create([{
            'product_tmpl_id': product.id,
            'attribute_id': attribute_1.id,
            'value_ids': [(6, 0, attribute_1.value_ids.ids)],
            'sequence': 3,
        }, {
            'product_tmpl_id': product.id,
            'attribute_id': attribute_2.id,
            'value_ids': [(6, 0, attribute_2.value_ids.ids)],
            'sequence': 2,
        }, {
            'product_tmpl_id': product.id,
            'attribute_id': attribute_3.id,
            'value_ids': [(6, 0, attribute_3.value_ids.ids)],
            'sequence': 1,
        }])

        product.write({
            'attribute_line_ids': [(2, ptal.id)],
        })

        self.open_new_session()
        response = self.pos_session.load_data()
        product_data = next((item for item in response['product.template']['records'] if item['id'] == product.id), None)

        self.assertEqual(len(product_data['_archived_combinations']), 0, "There should be no archived combinations for the product")

        first_variant = product.product_variant_ids[0]
        first_variant.write({'active': False})

        response = self.pos_session.load_data()
        product_data = next((item for item in response['product.template']['records'] if item['id'] == product.id), None)

        self.assertEqual(len(product_data['_archived_combinations']), 1, "There should be one archived combination for the product")
        self.assertEqual(len(product_data['_archived_combinations'][0]), 2, "Archived combination should have two values")
        self.assertTrue(all(value in product_data['_archived_combinations'][0] for value in first_variant.product_template_attribute_value_ids.ids), "Archived combination should match the first variant's attribute values")

    def test_load_product_from_pos_archived_attribute_line(self):
        """ Loading the archived variant of a past order must not link the archived
        attribute line and variants to the template used for new sales. """
        size_attribute, color_attribute = self.env['product.attribute'].create([{
            'name': 'Size',
            'create_variant': 'dynamic',
            'value_ids': [(0, 0, {'name': 'S'}), (0, 0, {'name': 'M'})],
        }, {
            'name': 'Color',
            'create_variant': 'always',
            'value_ids': [(0, 0, {'name': 'Red'}), (0, 0, {'name': 'Blue'})],
        }])
        product = self.env['product.template'].create({
            'name': 'Product Test',
            'available_in_pos': True,
            'list_price': 10,
            'taxes_id': False,
            'attribute_line_ids': [(0, 0, {
                'attribute_id': size_attribute.id,
                'value_ids': [(6, 0, size_attribute.value_ids.ids)],
            }), (0, 0, {
                'attribute_id': color_attribute.id,
                'value_ids': [(6, 0, color_attribute.value_ids.ids)],
            })],
        })
        size_line = product.attribute_line_ids.filtered(lambda l: l.attribute_id == size_attribute)
        color_line = product.attribute_line_ids - size_line
        sold_variant = product._create_product_variant(
            product.attribute_line_ids.product_template_value_ids.filtered(lambda v: v.name in ('S', 'Red'))
        )

        self.open_new_session()
        self._create_orders([{'pos_order_lines_ui_args': [(sold_variant, 1)]}])

        # The sold variant can't be deleted, so removing the line archives both
        product.write({'attribute_line_ids': [(2, size_line.id)]})
        self.assertFalse(size_line.active)
        self.assertFalse(sold_variant.active)

        # Same call as when the POS loads a past order containing the archived variant
        result = self.pos_session.load_data({
            'models': ['product.template', 'product.product', 'product.template.attribute.line', 'product.template.attribute.value'],
            'search_params': {
                'product.product': {'domain': [('id', 'in', sold_variant.ids)], 'context': {'active_test': False}},
                'product.template': {'domain': [('product_variant_ids', 'in', sold_variant.ids)], 'context': {'active_test': False}},
            },
            'only_records': True,
        })
        product_data = next(item for item in result['product.template'] if item['id'] == product.id)
        self.assertEqual(product_data['attribute_line_ids'], color_line.ids, "The archived attribute line should not be linked to the template")
        self.assertNotIn(sold_variant.id, product_data['product_variant_ids'], "The archived variant should not be linked to the template")
        # The archived variant is still loaded so that the past order can be displayed
        self.assertIn(sold_variant.id, [p['id'] for p in result['product.product']])

    def test_refunded_order_id(self):
        """
        An order containing refunded lines from two different orders is no longer allowed,
        but some legacy records of this kind may still exist.
        This test ensures that the refunded_order_id is correctly computed in such cases.
        """
        current_session = self.open_new_session()
        orders = list(self._create_orders([
            {'pos_order_lines_ui_args': [(self.product1, 1)]},
            {'pos_order_lines_ui_args': [(self.product2, 1)]}
        ]).values())

        refund_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'lines': [
                (0, 0, {
                    'product_id': self.product1.id,
                    'price_unit': -10,
                    'qty': 1,
                    'tax_ids': [[6, False, []]],
                    'price_subtotal': -10,
                    'price_subtotal_incl': -10,
                    'refunded_orderline_id': orders[0].lines[0].id
                }),
                (0, 0, {
                    'product_id': self.product2.id,
                    'price_unit': -10,
                    'qty': 1,
                    'tax_ids': [[6, False, []]],
                    'price_subtotal': -10,
                    'price_subtotal_incl': -10,
                    'refunded_orderline_id': orders[1].lines[0].id
                })
            ],
            'amount_paid': -10,
            'amount_total': -10,
            'amount_tax': 0.0,
            'amount_return': 0.0,
        })

        self.assertEqual(refund_order.refunded_order_id, orders[0])

    def test_cannot_archive_journal_linked_to_pos_payment_method(self):
        """Test that archiving a journal linked to a POS payment method is blocked, and allowed when not linked."""

        test_journal = self.env['account.journal'].create({
            'name': 'Test POS Journal',
            'type': 'cash',
            'code': 'TPJ',
            'company_id': self.env.company.id,
        })
        test_payment_method = self.env['pos.payment.method'].create({
            'name': 'Test PM',
            'type': 'cash',
            'journal_id': test_journal.id,
            'receivable_account_id': self.cash_pm1.receivable_account_id.id,
        })

        with self.assertRaises(ValidationError):
            test_journal.action_archive()

        # Unlink the payment method and try again (should succeed)
        test_payment_method.journal_id = False
        test_journal.action_archive()
        self.assertFalse(test_journal.active, "Journal should be archived when not linked to a POS payment method.")

    def test_archive_delete_special_product(self):
        self.config.iface_tipproduct = True
        special_product = self.env.ref('point_of_sale.product_product_tip')
        with self.assertRaisesRegex(UserError, "a special product in a Point of Sale configuration"):
            special_product.action_archive()
        with self.assertRaisesRegex(UserError, "a special product in a Point of Sale configuration"):
            special_product.product_variant_ids[0].action_archive()
        with self.assertRaisesRegex(UserError, "a special product in a Point of Sale configuration"):
            special_product.unlink()
        with self.assertRaisesRegex(UserError, "a special product in a Point of Sale configuration"):
            special_product.product_variant_ids[0].unlink()

    def test_pos_invoice_not_to_review_pos_only_user(self):
        """POS invoices must not be 'marked as 'to review' even when
        the invoicing user has no accounting review permissions."""
        self.open_new_session()

        pos_only_user = self.env['res.users'].create({
            'name': 'POS Only User',
            'login': 'pos_only_user',
            'password': 'pos_only_user',
            'group_ids': [self.env.ref('point_of_sale.group_pos_manager').id],
        })

        orders = self._create_orders([{
            'pos_order_lines_ui_args': [(self.product1, 1)],
            'customer': self.customer,
            'is_invoiced': False,
        }])
        orders = sum(orders.values(), self.env['pos.order'])

        orders.with_user(pos_only_user)._generate_pos_order_invoice()

        self.assertEqual(orders.account_move.review_state, 'no_review')

    def test_delete_archive_product_pos_category_with_active_pos_session(self):
        self.env['pos.session'].search([('state', '!=', 'closed')]).state = "closed"
        category1 = self.env['pos.category'].create({'name': 'Category 1'})
        category2 = self.env['pos.category'].create({'name': 'Category 2'})

        product1 = self.create_product('Product 1', self.categ_basic, 0.0, 0.0)
        product2 = self.create_product('Product 2', self.categ_basic, 0.0, 0.0)

        product1.pos_categ_ids = [(6, 0, [category1.id])]
        product2.pos_categ_ids = [(6, 0, [category2.id])]

        # Open unrestricted session -> everything protected.
        self.basic_config.open_ui()
        self.basic_config.iface_available_categ_ids = []

        with self.assertRaisesRegex(UserError, "active Point of Sale session"):
            product2.action_archive()

        with self.assertRaisesRegex(UserError, "active Point of Sale session"):
            category2.unlink()

        # Open restricted session for category1 only.
        self.basic_config.iface_available_categ_ids = [(6, 0, [category1.id])]

        # category1/product1 still protected.
        with self.assertRaisesRegex(UserError, "active Point of Sale session"):
            product1.product_variant_id.action_archive()

        with self.assertRaisesRegex(UserError, "currently in use in a point of sale"):
            category1.action_archive()

        # category2/product2 no longer protected.
        product2.action_archive()
        product2.unlink()

        category2.action_archive()
        category2.unlink()

        # After session close, only config protection remains.
        self.basic_config.current_session_id.state = 'closed'

        with self.assertRaisesRegex(UserError, "currently in use in a point of sale"):
            category1.unlink()

    def test_pos_category_search_view_fields(self):
        arch = self.env['pos.category'].get_views([(False, 'search')])['views']['search']['arch']
        search_fields = etree.fromstring(arch).xpath('//field/@name')
        for field_name in ('name', 'parent_id', 'pos_config_ids'):
            self.assertIn(field_name, search_fields)

    def test_set_journal_on_bank_payment_method_with_open_session(self):
        bank_pm = self.env['pos.payment.method'].create({
            'name': 'Bank without journal',
            'type': 'bank',
            'receivable_account_id': self.pos_receivable_bank.id,
            'config_ids': [Command.link(self.config.id)],
        })
        self.open_new_session()
        self.assertTrue(bank_pm.open_session_ids)

        # Other protected fields remain locked
        with self.assertRaisesRegex(UserError, "close and validate"):
            bank_pm.receivable_account_id = self.cash_pm1.receivable_account_id

        bank_pm.write({
            'journal_id': self.company_data['default_journal_bank'].id,
            'outstanding_account_id': self.outstanding_bank.id,
        })
        self.assertEqual(bank_pm.journal_id, self.company_data['default_journal_bank'])
        self.assertEqual(bank_pm.outstanding_account_id, self.outstanding_bank)

        with self.assertRaisesRegex(UserError, "close and validate"):
            bank_pm.journal_id = False

    def test_cash_move_on_closed_session(self):
        """ A cash move sent for a closed session (e.g. by a PoS that missed the closing)
        must be registered on the open session of the same PoS, so that its expected cash
        matches the counted cash. Without open session, it is kept on the closed session.
        """
        cash_pm = self.config._get_cash_payment_method()
        closed_session = self.open_new_session(0)
        order_data = self.create_ui_order_data([(self.product3, 10)])
        amount_paid = order_data['amount_paid']
        self.env['pos.order'].sync_from_ui([order_data])
        closed_session.close_session_from_ui({cash_pm.id: amount_paid})
        self.assertEqual(closed_session.state, 'closed')

        # Stale PoS sends a cash-out for the closed session while a new one is open
        open_session = self.open_new_session(amount_paid)
        closed_session_lines = closed_session.bank_statement_line_ids
        open_session_lines = open_session.bank_statement_line_ids
        closed_session.try_cash_in_out('out', 100, 'withdrawal', False)
        self.assertEqual(closed_session.bank_statement_line_ids, closed_session_lines)
        self.assertEqual((open_session.bank_statement_line_ids - open_session_lines).amount, -100)
        self.assertEqual(open_session.bank_statement_id.balance_end, amount_paid - 100)

        # Closing with the real drawer count gives no cash correction
        open_session_lines = open_session.bank_statement_line_ids
        open_session.close_session_from_ui({cash_pm.id: amount_paid - 100})
        new_lines = open_session.bank_statement_line_ids - open_session_lines
        self.assertFalse(new_lines.filtered(lambda l: l.payment_ref.startswith('Cash correction')))

        # No open session: the cash move is kept on the session it was sent for
        open_session_lines = open_session.bank_statement_line_ids
        open_session.try_cash_in_out('out', 50, 'withdrawal', False)
        self.assertEqual((open_session.bank_statement_line_ids - open_session_lines).amount, -50)
