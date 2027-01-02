# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from lxml import etree

import odoo
from odoo import Command, fields, tools
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, freeze_time

from odoo.addons.point_of_sale.models.pos_order import TRACKING_NUMBER_SEQUENCE_CODE
from odoo.addons.point_of_sale.models.pos_payment_method import PosPaymentMethod
from odoo.addons.point_of_sale.tests.common import CommonPosTest


@odoo.tests.tagged('post_install', '-at_install')
class TestPosConfig(CommonPosTest):
    """ Test PoS with basic configuration

    The tests contain base scenarios in using pos.
    More specialized cases are tested in other tests.
    """
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The settings form would otherwise disable the pricelist feature and archive the fixture pricelists.
        cls.group_user._apply_group(cls.group_product_pricelist)
        cls.config = cls.pos_config_usd
        cls.product0 = cls.create_pos_product('Product 0', 0.0)
        cls.product1 = cls.create_pos_product('Product 1', 10.0, standard_price=5)
        cls.product2 = cls.create_pos_product('Product 2', 20.0, standard_price=10)
        cls.product3 = cls.create_pos_product('Product 3', 30.0, standard_price=15)
        cls.product4 = cls.create_pos_product('Product_4', 9.96)
        cls.product7 = cls.create_pos_product('Product 7', 7, cls.taxes['tax7'].ids, standard_price=7)

    def test_pos_session_name_sequencing(self):
        """ This test check if the session name is correctly set according to the sequence """

        sequence = self.env['ir.sequence'].search([('code', '=', 'pos.session')])
        sequence.prefix = '/'
        sequence.write({'number_next_actual': 1000})
        name = self.config.name

        self.open_new_session(0)
        self.assertEqual(self.pos_session.name, name + '/01000')

        self.close_pos_session()

        sequence.prefix = 'TEST/'

        self.open_new_session(0)
        self.assertEqual(self.pos_session.name, 'TEST/01001')

    def test_load_data_should_not_fail(self):
        """load_data shouldn't fail

        (Include test conditions here if possible)

        - When there are partners that belong to different company
        """
        company_data_2 = self.setup_other_company()
        # create a partner that belongs to different company
        company2 = company_data_2['company']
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
            products |= self.create_pos_product(f'Count Product {i}', 10)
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
        product0 = self.create_pos_product('Priority Product 0', 10)
        product1 = self.create_pos_product('Priority Product 1', 10)
        product2 = self.create_pos_product('Priority Product 2', 10)
        product3 = self.create_pos_product('Priority Product 3', 10)
        product4 = self.create_pos_product('Priority Product 4', 10)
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
        partners_with_orders = self.env['pos.order'].search([]).partner_id
        self.env['ir.config_parameter'].sudo().set_int('point_of_sale.limited_customer_count', len(partners_with_orders) + 5)
        # Archived partners sort before the active ones and must not use up the limit
        self.env['res.partner'].create([{'name': f'000 Archived {i}', 'active': False} for i in range(5)])
        active_partners = self.env['res.partner'].create([{'name': f'001 Active {i}'} for i in range(5)])

        loaded_ids = {p['id'] for p in session.load_data({'only_records': True})['res.partner']}
        self.assertEqual(set(active_partners.ids) - loaded_ids, set())
        # Also used to load the next partners
        limited_partner_ids = {row[0] for row in self.config.get_limited_partners_loading()}
        self.assertEqual(set(active_partners.ids) - limited_partner_ids, set())

    def test_fiscal_positions_of_loaded_partners(self):
        """ The fiscal positions loaded for the customers include the ones set on them,
        without computing each customer's fiscal position. """
        fiscal_position = self.env['account.fiscal.position'].create({'name': 'Set on the customer'})
        partners = self.env['res.partner'].create([
            {'name': 'With a fiscal position', 'property_account_position_id': fiscal_position.id},
            {'name': 'Without'},
        ])
        FiscalPosition = self.env['account.fiscal.position']
        data = {'res.partner': partners, 'pos.config': self.config, 'pos.preset': self.env['pos.preset']}
        with patch.object(self.registry['account.fiscal.position'], '_get_fiscal_position', autospec=True) as get_fiscal_position:
            domain = FiscalPosition._load_pos_data_domain(data)
        get_fiscal_position.assert_not_called()
        self.assertIn(fiscal_position, FiscalPosition.search(domain))

    def test_pos_payment_method_copy(self):
        """
        Test POS payment method copy:
            - Create two payment methods in which one of the payment method's journal type be cash
            - Copy multiple payment methods
            - Check the duplicated cash payment method journal should be empty
        """
        pm_1 = self.cash_pm
        pm_2 = self.bank_pm
        pm_3, pm_4 = (pm_1 + pm_2).copy()

        self.assertTrue(pm_3)
        self.assertFalse(pm_3.journal_id)
        self.assertTrue(pm_4)
        self.assertEqual(pm_4.journal_id.type, "bank")

    def test_single_config_global_invoice(self):
        """For a single POS config, create multiple orders and consolidate them into a single invoice"""
        self.open_new_session()
        orders = self.create_orders([
            {'lines': [[self.product1, 2], [self.product4, 3]], 'payments': [[self.bank_pm, 49.88]]},
            {'lines': [[self.product4, 1], [self.product2, 5]], 'payments': [[self.bank_pm, 109.96]]},
        ])
        self.close_pos_session()
        pos_orders = sum(orders.values(), self.env['pos.order'])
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
        orders = self.create_orders([
            {'lines': [[self.product1, 3], [self.product2, 10]], 'payments': [[self.bank_pm, 230]]},
            {'lines': [[self.product1, 5], [self.product0, 10]], 'payments': [[self.bank_pm, 50]]},
        ])
        self.close_pos_session()

        # Open a second session and create orders.
        self.open_new_session()
        orders2 = self.create_orders([
            {'lines': [[self.product1, 2], [self.product4, 3]], 'payments': [[self.bank_pm, 49.88]]},
            {'lines': [[self.product4, 1], [self.product2, 5]], 'payments': [[self.bank_pm, 109.96]]},
        ])
        self.close_pos_session()
        pos_orders = sum((*orders.values(), *orders2.values()), self.env['pos.order'])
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

        order = self.create_pos_order(
            [[self.product1]],
            payments=[[self.cash_pm, 15]],
            customer=self.customer,
            to_invoice=True,
            amount_return=-5,
        )
        self.assertEqual(order.account_move.payment_state, 'paid')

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
        self.create_pos_order([[sold_variant, 1]])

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
        self.open_new_session()
        orders = list(self.create_orders([
            {'lines': [[self.product1]], 'payments': [[self.bank_pm, 10]]},
            {'lines': [[self.product2]], 'payments': [[self.bank_pm, 20]]},
        ]).values())

        # Create the legacy record through the ORM: sync_from_ui rejects refunds
        # containing lines from multiple original orders.
        refund_data = self._create_ui_order_data(
            [
                [self.product1, 1, 0, {'price_unit': -10, 'refunded_orderline_id': orders[0].lines.id}],
                [self.product2, 1, 0, {'price_unit': -10, 'refunded_orderline_id': orders[1].lines.id}],
            ],
            payments=[],
            state='draft',
        )
        refund_order = self.env['pos.order'].create(refund_data)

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
            'receivable_account_id': self.cash_pm.receivable_account_id.id,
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

        order = self.create_pos_order(
            [[self.product1]],
            payments=[[self.bank_pm, 10]],
            customer=self.customer,
        )

        order.with_user(pos_only_user)._generate_pos_order_invoice()

        self.assertEqual(order.account_move.review_state, 'no_review')

    def test_delete_archive_product_pos_category_with_active_pos_session(self):
        self.env['pos.session'].search([('state', '!=', 'closed')]).state = "closed"
        category1 = self.env['pos.category'].create({'name': 'Category 1'})
        category2 = self.env['pos.category'].create({'name': 'Category 2'})

        product1 = self.create_pos_product('Product 1', 0.0)
        product2 = self.create_pos_product('Product 2', 0.0)

        product1.pos_categ_ids = [(6, 0, [category1.id])]
        product2.pos_categ_ids = [(6, 0, [category2.id])]

        # Open unrestricted session -> everything protected.
        self.pos_config_usd.open_ui()
        self.pos_config_usd.iface_available_categ_ids = []

        with self.assertRaisesRegex(UserError, "active Point of Sale session"):
            product2.action_archive()

        with self.assertRaisesRegex(UserError, "active Point of Sale session"):
            category2.unlink()

        # Open restricted session for category1 only.
        self.pos_config_usd.iface_available_categ_ids = [(6, 0, [category1.id])]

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
        self.pos_config_usd.current_session_id.state = 'closed'

        with self.assertRaisesRegex(UserError, "currently in use in a point of sale"):
            category1.unlink()

    def test_remove_payment_method_with_open_session(self):
        self.config.open_ui()
        self.config.payment_method_ids = [Command.unlink(self.credit_pm.id)]
        self.credit_pm.config_ids = [Command.link(self.config.id)]
        self.credit_pm.config_ids = [Command.unlink(self.config.id)]
        self.assertNotIn(self.credit_pm, self.config.payment_method_ids)

        with self.assertRaisesRegex(UserError, "Cash"):
            self.config.payment_method_ids = [Command.unlink(self.cash_pm.id)]
        with self.assertRaisesRegex(UserError, "Cash"):
            self.cash_pm.config_ids = [Command.unlink(self.config.id)]

        self.config.current_session_id.set_opening_control(0, None)
        self.create_pos_order([[self.product1, 1]], payments=[[self.bank_pm, 10]])
        with self.assertRaisesRegex(UserError, "Bank"):
            self.config.payment_method_ids = [Command.unlink(self.bank_pm.id)]
        with self.assertRaisesRegex(UserError, "Bank"):
            self.bank_pm.config_ids = [Command.unlink(self.config.id)]

    def test_change_rounding_with_open_session(self):
        rounding = self.env['account.cash.rounding'].create({
            'name': 'Round 0.05',
            'rounding': 0.05,
            'strategy': 'add_invoice_line',
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })
        self.open_new_session()
        self.create_pos_order([[self.product0, 1]], state='draft')
        self.config.write({'cash_rounding': True, 'rounding_method': rounding.id})

        self.create_pos_order([[self.product1, 1]], payments=[[self.cash_pm, 10]])
        with self.assertRaisesRegex(UserError, "rounding"):
            self.config.only_round_cash_method = True

    def test_delete_config_with_open_session(self):
        self.config.open_ui()
        with self.assertRaisesRegex(UserError, self.config.name):
            self.config.unlink()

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
            bank_pm.receivable_account_id = self.cash_pm.receivable_account_id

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
        closed_session = self.open_new_session(0)
        amount_paid = self.create_pos_order([[self.product3, 10]], payments=[[self.cash_pm, 300]]).amount_paid
        closed_session.close_session_from_ui({self.cash_pm.id: amount_paid})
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
        open_session.close_session_from_ui({self.cash_pm.id: amount_paid - 100})
        new_lines = open_session.bank_statement_line_ids - open_session_lines
        self.assertFalse(new_lines.filtered(lambda l: l.payment_ref.startswith('Cash correction')))

        # No open session: the cash move is kept on the session it was sent for
        open_session_lines = open_session.bank_statement_line_ids
        open_session.try_cash_in_out('out', 50, 'withdrawal', False)
        self.assertEqual((open_session.bank_statement_line_ids - open_session_lines).amount, -50)

    def test_close_session_negative_bank_total_with_bank_account_payment_method(self):
        method_needing_bank = self.env['account.payment.method'].sudo().create({
            'name': 'Needs Bank Account',
            'code': 'needs_bank_account',
            'payment_type': 'outbound',
        })
        self.bank_pm.journal_id.outbound_payment_method_line_ids = [
            Command.create({'payment_method_id': method_needing_bank.id, 'sequence': 0}),
        ]

        session = self.open_new_session()
        self.create_pos_order([[self.product1, -10]], payments=[[self.bank_pm, -100]])
        self.create_pos_order([[self.product1, 4]], payments=[[self.bank_pm, 40]])
        with patch.object(
            self.env.registry['account.payment'], '_get_method_codes_needing_bank_account',
            return_value=['needs_bank_account'],
        ):
            self.close_pos_session()

        payments = self.env['account.payment'].search([('pos_session_id', '=', session.id)])
        self.assertRecordValues(payments.sorted('amount'), [
            {'amount': 40.0, 'payment_type': 'inbound', 'payment_method_code': 'manual'},
            {'amount': 100.0, 'payment_type': 'outbound', 'payment_method_code': 'manual'},
        ])

    def _create_printer(self, use_type):
        return self.env['pos.printer'].create({
            'name': 'Printer',
            'printer_ip': '127.0.0.1',
            'use_type': use_type,
            'pos_config_ids': [Command.set(self.config.ids)],
        })

    def test_printer_config_link_follows_use_type(self):
        receipt_printer = self._create_printer('receipt')
        self.assertIn(receipt_printer, self.config.receipt_printer_ids)
        self.assertNotIn(receipt_printer, self.config.preparation_printer_ids)
        self.assertEqual(receipt_printer.pos_config_ids, self.config)

        preparation_printer = self._create_printer('preparation')
        self.assertIn(preparation_printer, self.config.preparation_printer_ids)
        self.assertNotIn(preparation_printer, self.config.receipt_printer_ids)
        self.assertEqual(preparation_printer.pos_config_ids, self.config)

        # Changing the type alone moves the link to the matching relation
        receipt_printer.use_type = 'preparation'
        self.assertIn(receipt_printer, self.config.preparation_printer_ids)
        self.assertNotIn(receipt_printer, self.config.receipt_printer_ids)
        self.assertEqual(receipt_printer.pos_config_ids, self.config)

        preparation_printer.write({'use_type': 'receipt', 'pos_config_ids': [Command.clear()]})
        self.assertNotIn(preparation_printer, self.config.preparation_printer_ids)
        self.assertNotIn(preparation_printer, self.config.receipt_printer_ids)
        self.assertFalse(preparation_printer.pos_config_ids)

    def test_printer_form_type_switch_keeps_configs(self):
        printer_form = Form(self.env['pos.printer'].with_context(
            default_use_type='receipt',
            default_pos_config_ids=self.config.ids,
        ))
        printer_form.name = 'Printer'
        printer_form.printer_ip = '127.0.0.1'
        self.assertEqual(printer_form.pos_config_ids[:], self.config)
        printer_form.use_type = 'preparation'
        self.assertEqual(printer_form.pos_config_ids[:], self.config)
        printer_form.product_categories_ids.add(self.env['pos.category'].create({'name': 'Food'}))
        printer = printer_form.save()

        self.assertIn(printer, self.config.preparation_printer_ids)
        self.assertNotIn(printer, self.config.receipt_printer_ids)

    def test_printer_type_from_field(self):
        # A new printer opened from a printer field keeps the field's type
        receipt_form = Form(self.env['pos.printer'].with_context(
            default_use_type='receipt',
            lock_use_type=True,
        ))
        with self.assertRaisesRegex(AssertionError, "readonly"):
            receipt_form.use_type = 'preparation'

    def test_properly_set_pos_config_x2many_fields(self):
        """Simulate what is done from the res.config.settings view when editing x2 many fields."""
        self._remove_on_payment_taxes()
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
            'payment_method_ids': [
                Command.create({
                    'name': 'Bank 1',
                    'receivable_account_id': self.env.company.account_default_pos_receivable_account_id.id,
                    'type': 'bank',
                    'company_id': self.env.company.id,
                }),
                Command.create({
                    'name': 'Bank 2',
                    'receivable_account_id': self.env.company.account_default_pos_receivable_account_id.id,
                    'type': 'bank',
                    'company_id': self.env.company.id,
                }),
                Command.create({
                    'name': 'Cash',
                    'receivable_account_id': self.env.company.account_default_pos_receivable_account_id.id,
                    'type': 'cash',
                    'company_id': self.env.company.id,
                })
            ]
        })

        # Manually simulate the unlinking of the second record and then save the settings.
        # It will be a set of link commands except the one we want to delete.
        linked_ids = pos_config.payment_method_ids.ids
        second_id = linked_ids[1]
        commands = [Command.link(id) for id in linked_ids if id != second_id]

        pos_config.with_context(from_settings_view=True).write({
            'payment_method_ids': commands
        })

        self.assertTrue(second_id not in pos_config.payment_method_ids.ids)
        self.assertTrue(len(pos_config.payment_method_ids) == 2)

    def test_write_default_and_available_presets_on_multiple_pos_configs(self):
        preset = self.env['pos.preset'].create({'name': 'Preset 1'})

        pos_config1 = self.env['pos.config'].create({'name': 'Shop 1', 'module_pos_restaurant': False})
        pos_config2 = self.env['pos.config'].create({'name': 'Shop 2', 'module_pos_restaurant': False})
        pos_config3 = self.env['pos.config'].create({'name': 'Shop 3', 'module_pos_restaurant': False})

        pos_configs = pos_config1 | pos_config2 | pos_config3

        pos_configs.write({
            'use_presets': True,
            'available_preset_ids': [(6, 0, [preset.id])],
            'default_preset_id': preset.id,
        })

    def test_fallback_nomenclature_swapped_when_company_nomenclature_changes(self):
        default_nomenclature = self.env.ref('barcodes.default_barcode_nomenclature')
        gs1_nomenclature = self.env.ref('barcodes_gs1_nomenclature.default_gs1_nomenclature')
        self.env.company.nomenclature_id = default_nomenclature
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
            'fallback_nomenclature_id': gs1_nomenclature.id,
        })

        # e.g. from the Inventory settings
        self.env.company.nomenclature_id = gs1_nomenclature
        self.assertEqual(pos_config.fallback_nomenclature_id, default_nomenclature)

        self.env.company.nomenclature_id = default_nomenclature
        self.assertEqual(pos_config.fallback_nomenclature_id, gs1_nomenclature)

    def test_fallback_nomenclature_swapped_from_pos_settings(self):
        self._remove_on_payment_taxes()
        default_nomenclature = self.env.ref('barcodes.default_barcode_nomenclature')
        gs1_nomenclature = self.env.ref('barcodes_gs1_nomenclature.default_gs1_nomenclature')
        self.env.company.nomenclature_id = default_nomenclature
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
            'fallback_nomenclature_id': gs1_nomenclature.id,
        })

        with Form(self.env['res.config.settings']) as form:
            form.pos_config_id = pos_config
            form.barcode_nomenclature_id = gs1_nomenclature
            self.assertEqual(form.pos_fallback_nomenclature_id, default_nomenclature)

        self.assertEqual(self.env.company.nomenclature_id, gs1_nomenclature)
        self.assertEqual(pos_config.fallback_nomenclature_id, default_nomenclature)

    def test_fallback_nomenclature_kept_empty_when_company_nomenclature_cleared(self):
        default_nomenclature = self.env.ref('barcodes.default_barcode_nomenclature')
        self.env.company.nomenclature_id = default_nomenclature
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
        })

        self.env.company.nomenclature_id = False
        self.assertFalse(pos_config.fallback_nomenclature_id)

    def test_fallback_nomenclature_kept_empty_when_nomenclature_cleared_from_pos_settings(self):
        self._remove_on_payment_taxes()
        self.env.company.nomenclature_id = self.env.ref('barcodes.default_barcode_nomenclature')
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
        })

        with Form(self.env['res.config.settings']) as form:
            form.pos_config_id = pos_config
            form.barcode_nomenclature_id = self.env['barcode.nomenclature']
            self.assertFalse(form.pos_fallback_nomenclature_id)

        self.assertFalse(pos_config.fallback_nomenclature_id)

    def test_fallback_nomenclature_restored_when_nomenclature_switched_back_in_pos_settings(self):
        self._remove_on_payment_taxes()
        default_nomenclature = self.env.ref('barcodes.default_barcode_nomenclature')
        gs1_nomenclature = self.env.ref('barcodes_gs1_nomenclature.default_gs1_nomenclature')
        self.env.company.nomenclature_id = default_nomenclature
        pos_config = self.env['pos.config'].create({
            'name': 'Shop 1',
            'module_pos_restaurant': False,
            'fallback_nomenclature_id': gs1_nomenclature.id,
        })

        with Form(self.env['res.config.settings']) as form:
            form.pos_config_id = pos_config
            form.barcode_nomenclature_id = gs1_nomenclature
            form.barcode_nomenclature_id = default_nomenclature
            self.assertEqual(form.pos_fallback_nomenclature_id, gs1_nomenclature)

        self.assertEqual(self.env.company.nomenclature_id, default_nomenclature)
        self.assertEqual(pos_config.fallback_nomenclature_id, gs1_nomenclature)

    def test_onchange_payment_provider(self):
        pm = self.env['pos.payment.method'].create({'name': 'Test PM', 'type': 'bank'})
        with patch.object(PosPaymentMethod, '_get_terminal_provider_selection', return_value=[('terminal_1', 'Terminal 1'), ('terminal_2', 'Terminal 2')]), \
             patch.object(PosPaymentMethod, '_get_external_qr_provider_selection', return_value=[('qr_1', 'QR Code 1'), ('qr_2', 'QR Code 2')]), \
             patch.object(PosPaymentMethod, '_get_cash_machine_selection', return_value=[('cash_1', 'Cash Machine 1'), ('cash_2', 'Cash Machine 2')]):
            # False --> terminal_1 = terminal
            pm.payment_provider = 'terminal_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'terminal')

            # terminal_1 --> terminal_2 = terminal
            pm.payment_provider = 'terminal_2'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'terminal')

            # terminal_2 --> qr_1 = external_qr
            pm.payment_provider = 'qr_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'external_qr')

            # qr_1 --> qr_2 = external_qr
            pm.payment_provider = 'qr_2'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'external_qr')

            # qr_2 --> False = external_qr
            pm.payment_provider = False
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'external_qr')

            # False --> qr_1 = external_qr
            pm.payment_provider = 'qr_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'external_qr')

            # qr_1 --> cash_1 = cash_machine
            pm.payment_provider = 'cash_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'cash_machine')

            # cash_1 --> terminal_1 = terminal
            pm.payment_provider = 'terminal_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'terminal')

            # terminal_1 --> False = terminal
            pm.payment_provider = False
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'terminal')

            # False --> cash_1 = cash_machine
            pm.payment_provider = 'cash_1'
            pm._onchange_payment_provider()
            self.assertEqual(pm.payment_method_type, 'cash_machine')

    def test_onchange_payment_method_type(self):
        pm = self.env['pos.payment.method'].create({'name': 'Test PM', 'type': 'bank'})
        with patch.object(PosPaymentMethod, '_get_terminal_provider_selection', return_value=[('terminal_1', 'Terminal 1'), ('terminal_2', 'Terminal 2')]), \
             patch.object(PosPaymentMethod, '_get_external_qr_provider_selection', return_value=[('qr_1', 'QR Code 1'), ('qr_2', 'QR Code 2')]), \
             patch.object(PosPaymentMethod, '_get_cash_machine_selection', return_value=[('cash_1', 'Cash Machine 1'), ('cash_2', 'Cash Machine 2')]):
            # (False) none --> terminal = False
            pm.payment_method_type = 'terminal'
            pm._onchange_payment_method_type()
            self.assertFalse(pm.payment_provider)

            # (terminal_1) terminal --> external_qr = False
            pm.payment_provider = 'terminal_1'
            pm.payment_method_type = 'external_qr'
            pm._onchange_payment_method_type()
            self.assertFalse(pm.payment_provider)

            # (qr_1) external_qr --> terminal = False
            pm.payment_provider = 'qr_1'
            pm.payment_method_type = 'terminal'
            pm._onchange_payment_method_type()
            self.assertFalse(pm.payment_provider)

            # (terminal_1) terminal --> cash_machine = False
            pm.payment_provider = 'terminal_1'
            pm.payment_method_type = 'cash_machine'
            pm._onchange_payment_method_type()
            self.assertFalse(pm.payment_provider)

            # (terminal_1) terminal --> none = False
            pm.payment_provider = 'terminal_1'
            pm.payment_method_type = 'none'
            pm._onchange_payment_method_type()
            self.assertFalse(pm.payment_provider)

    def _create_tracking_orders(self, count, config=None, env=None, **order_kwargs):
        order_data = [
            self._create_ui_order_data([[self.ten_dollars_no_tax.product_variant_id, 1]], config=config, **order_kwargs)
            for _ in range(count)
        ]
        return (env or self.env)['pos.order'].create(order_data)

    def _get_tracking_sequence(self, company):
        return self.env['ir.sequence'].sudo().search([
            ('code', '=', TRACKING_NUMBER_SEQUENCE_CODE),
            ('company_id', '=', company.id),
        ])

    @freeze_time('2030-01-01 10:00:00')
    def test_backend_tracking_number(self):
        """ Tracking numbers are shared by all the configs of a company. """
        self.open_new_session()
        orders = self._create_tracking_orders(3)
        self.assertEqual(orders.mapped('tracking_number'), ['1', '2', '3'])

        self.open_new_session(config=self.pos_config_eur)
        orders = self._create_tracking_orders(3, config=self.pos_config_eur)
        self.assertEqual(orders.mapped('tracking_number'), ['4', '5', '6'])

    @freeze_time('2030-01-01 10:00:00')
    def test_backend_tracking_number_kept_when_provided(self):
        """ A tracking number sent by the client (cashier screen) is kept and does not consume the sequence. """
        self.open_new_session()
        order = self._create_tracking_orders(1, tracking_number='0042')
        self.assertEqual(order.tracking_number, '0042')
        order = self._create_tracking_orders(1)
        self.assertEqual(order.tracking_number, '1')

    def test_backend_tracking_number_daily_reset(self):
        """ Tracking numbers restart every day, based on the company timezone. """
        self.env.company.tz = 'Europe/Brussels'  # UTC+1 in January
        with freeze_time('2030-01-01 10:00:00'):
            self.open_new_session()
            orders = self._create_tracking_orders(2)
            self.assertEqual(orders.mapped('tracking_number'), ['1', '2'])
        with freeze_time('2030-01-01 22:30:00'):  # 23:30 in Brussels: same day
            order = self._create_tracking_orders(1)
            self.assertEqual(order.tracking_number, '3')
        with freeze_time('2030-01-01 23:30:00'):  # 00:30 in Brussels: next day
            orders = self._create_tracking_orders(2)
            self.assertEqual(orders.mapped('tracking_number'), ['1', '2'])

    @freeze_time('2030-01-01 10:00:00')
    def test_backend_tracking_number_uses_order_company(self):
        """ The sequence of the order's company is used, not the one of the current company. """
        other_company = self.setup_other_company()['company']
        self.open_new_session()
        orders = self._create_tracking_orders(2, env=self.env['pos.order'].with_company(other_company).env)
        self.assertEqual(orders.mapped('tracking_number'), ['1', '2'])
        self.assertEqual(len(self._get_tracking_sequence(self.env.company)), 1)
        self.assertFalse(self._get_tracking_sequence(other_company))

    @freeze_time('2030-01-10 10:00:00')
    def test_backend_tracking_number_date_range_gc(self):
        """ The autovacuum removes the old daily ranges of the tracking number sequence only. """
        self.open_new_session()
        self._create_tracking_orders(1)
        sequence = self._get_tracking_sequence(self.env.company)
        DateRange = self.env['ir.sequence.date_range'].sudo()
        for day in ('2030-01-01', '2030-01-07', '2030-01-08'):
            DateRange.create({'sequence_id': sequence.id, 'date_from': day, 'date_to': day})
        other_sequence = self.env['ir.sequence'].sudo().create({
            'name': 'Unrelated sequence',
            'use_date_range': True,
        })
        other_range = DateRange.create({'sequence_id': other_sequence.id, 'date_from': '2030-01-01', 'date_to': '2030-01-01'})

        self.env['pos.order']._gc_tracking_number_date_ranges()

        self.assertEqual(
            sorted(str(d) for d in sequence.date_range_ids.mapped('date_from')),
            ['2030-01-08', '2030-01-10'],
        )
        self.assertTrue(other_range.exists())

    def test_no_default_pricelist(self):
        """ Verify that the default pricelist isn't automatically set in the config """
        new_config = self.env['pos.config'].create({
            'name': 'usd config',
            'available_pricelist_ids': [Command.set(self.pricelist_eur.ids)]
        })
        self.assertEqual(
            new_config.pricelist_id,
            self.env['product.pricelist'],
            'POS config incorrectly has pricelist %s' % new_config.pricelist_id.display_name
        )

    def test_pos_bill_digits(self):
        coin = self.env.ref('point_of_sale.0_05')
        coin.value = 0.005
        self.assertEqual(coin.value, 0.005)

    def test_pos_category_display_name_translated(self):
        self.env['res.lang']._activate_lang('fr_FR')
        parent = self.env['pos.category'].create({'name': 'Food'})
        child = self.env['pos.category'].create({'name': 'Fries', 'parent_id': parent.id})
        parent.update_field_translations('name', {'fr_FR': 'Nourriture'})
        child.update_field_translations('name', {'fr_FR': 'Frites'})
        # store complete_name in English
        self.env.flush_all()

        self.assertEqual(child.with_context(lang='en_US').display_name, 'Food / Fries')
        self.assertEqual(child.with_context(lang='fr_FR').display_name, 'Nourriture / Frites')

        PosCategory = self.env['pos.category'].with_context(lang='fr_FR')
        self.assertEqual(PosCategory.name_search('Frites'), [(child.id, 'Nourriture / Frites')])
        self.assertEqual(PosCategory.search([('display_name', 'ilike', 'Food / Fri')]), child)

    def test_pos_category_display_name_parent_renamed_twice(self):
        self.env['res.lang']._activate_lang('fr_FR')
        parent = self.env['pos.category'].create({'name': 'Food'})
        child = self.env['pos.category'].create({'name': 'Fries', 'parent_id': parent.id})
        grandchild = self.env['pos.category'].create({'name': 'Large', 'parent_id': child.id})
        child.update_field_translations('name', {'fr_FR': 'Frites'})
        grandchild.update_field_translations('name', {'fr_FR': 'Grande'})
        parent_fr = parent.with_context(lang='fr_FR')
        child_fr = child.with_context(lang='fr_FR')
        grandchild_fr = grandchild.with_context(lang='fr_FR')

        parent_fr.name = 'Plats'
        self.assertEqual(child_fr.display_name, 'Plats / Frites')
        self.assertEqual(grandchild_fr.display_name, 'Plats / Frites / Grande')
        parent_fr.name = 'Repas'
        self.assertEqual(child_fr.display_name, 'Repas / Frites')
        self.assertEqual(grandchild_fr.display_name, 'Repas / Frites / Grande')

    def test_pos_category_import_translated_path(self):
        self.env['res.lang']._activate_lang('fr_FR')
        food = self.env['pos.category'].create({'name': 'Food'})
        fries = self.env['pos.category'].create({'name': 'Fries', 'parent_id': food.id})
        large = self.env['pos.category'].create({'name': 'Large', 'parent_id': fries.id})
        food.update_field_translations('name', {'fr_FR': 'Nourriture'})
        fries.update_field_translations('name', {'fr_FR': 'Frites'})
        large.update_field_translations('name', {'fr_FR': 'Grande'})
        # store complete_name in English
        self.env.flush_all()

        ProductTemplate = self.env['product.template'].with_context(lang='fr_FR')
        result = ProductTemplate.load(['name', 'pos_categ_ids'], [['Burger', 'Nourriture / Frites / Grande']])
        self.assertFalse(result['messages'])
        self.assertEqual(ProductTemplate.browse(result['ids']).pos_categ_ids, large)

    def test_basic_config_values(self):
        config = self.env['pos.config'].create({'name': 'Basic PoS Config'})
        self.assertEqual(config.currency_id, self.company_currency)
        self.assertFalse(config.use_pricelist)
        self.assertFalse(config.pricelist_id)
        self.assertEqual(self.pos_config_usd.currency_id, self.company_currency)
        self.assertEqual(self.pos_config_usd.pricelist_id.currency_id, self.company_currency)

    def test_other_currency_config_values(self):
        config = self.pos_config_eur
        self.assertEqual(config.currency_id, self.other_currency)
        self.assertEqual(config.pricelist_id.currency_id, self.other_currency)

    def test_product_price(self):
        def get_price(pricelist, product):
            return pricelist._get_product_price(product, 1)

        products = [
            self.create_pos_product('Product 1', lst_price=10.0),
            self.create_pos_product('Product 2', lst_price=20.0),
            self.create_pos_product('Product 3', lst_price=30.0),
        ]
        # check usd pricelist
        pricelist = self.pos_config_usd.pricelist_id
        for product in products:
            self.assertAlmostEqual(get_price(pricelist, product), product.lst_price)

        # check eur pricelist
        # exchange rate to the other currency is set to 0.5, thus, lst_price
        # is expected to have half its original value.
        pricelist = self.pos_config_eur.pricelist_id
        for product in products:
            self.assertAlmostEqual(get_price(pricelist, product), product.lst_price * 0.5)

    def test_taxes(self):
        tax7 = self.taxes['tax7']
        self.assertAlmostEqual(tax7.amount, 7)
        self.assertFalse(tax7.price_include)
        tax10 = self.taxes['tax10']
        self.assertAlmostEqual(tax10.amount, 10)
        self.assertFalse(tax10.price_include)
        self.assertTrue(self.taxes['tax10_incl'].price_include)
        self.assertEqual(self.taxes['tax10_incl'].amount, 10)
        tax_group_7_10 = self.taxes['tax_group_7_10']
        self.assertEqual(tax_group_7_10.amount_type, 'group')
        self.assertEqual(sorted(tax_group_7_10.children_tax_ids.ids), sorted((tax7 | tax10).ids))

    def test_archive_used_journal(self):
        self.create_pos_order([[self.ten_dollars_no_tax.product_variant_id]], payments=[[self.bank_pm, 10]])
        with self.assertRaises(ValidationError):
            self.bank_pm.journal_id.action_archive()

    def test_card_payment_method_initialization(self):
        """Test that the 'Card' payment method created by default has an outstanding account."""
        (self.bank_pm | self.bank_pm2).active = False
        _, payment_method_ids = self.pos_config_usd._create_journal_and_payment_methods()
        card_pm = self.env['pos.payment.method'].browse(payment_method_ids).filtered(lambda pm: pm.name == 'Card')
        self.assertTrue(card_pm)
        self.assertTrue(card_pm.outstanding_account_id)

    def test_01_check_product_cost(self):
        # Product price should be half of the original price because currency rate is 0.5.
        # The shared EUR fixture uses a rate of 0.5.
        # Except for product2 where the price is specified in the pricelist.

        # change the price of product2 to 12.99 fixed. No need to convert.
        pricelist_item = self.env['product.pricelist.item'].create({
            'product_tmpl_id': self.product2.product_tmpl_id.id,
            'fixed_price': 12.99,
        })
        self.pos_config_eur.pricelist_id.write({'item_ids': [(6, 0, (self.pos_config_eur.pricelist_id.item_ids | pricelist_item).ids)]})
        self.assertAlmostEqual(self.pos_config_eur.pricelist_id._get_product_price(self.product1, 1), 5.00)
        self.assertAlmostEqual(self.pos_config_eur.pricelist_id._get_product_price(self.product2, 1), 12.99)
        self.assertAlmostEqual(self.pos_config_eur.pricelist_id._get_product_price(self.product3, 1), 15.00)
        self.assertAlmostEqual(self.pos_config_eur.pricelist_id._get_product_price(self.product7, 1), 3.50)

    def test_bank_journal_balance(self):
        """Verify that debit and credit are balanced when adding a difference to the bank."""

        self.open_new_session(config=self.pos_config_eur)
        session_id = self.pos_session
        self.create_pos_order(
            [[self.product1, 1, 0, {'price_unit': 10}]],
            payments=[[self.bank_pm2, 10]],
            config=self.pos_config_eur,
        )
        session_id.close_session_from_ui({self.bank_pm2.id: 20})
        self.assertEqual(session_id.state, 'closed')

        # Check debit/credit session's balance
        for move in session_id._get_related_account_moves():
            debit = credit = 0.0
            for line in move.line_ids:
                debit += line.debit
                credit += line.credit
            self.assertEqual(tools.float_compare(debit, credit, precision_rounding=self.pos_config_eur.currency_id.rounding), 0)  # debit and credit should be equal

    def test_with_session_check_product_cost(self):
        def find_by(list_of_dicts, key, value):
            return next((d for d in list_of_dicts if d.get(key) == value), None)

        self.pos_config_eur.open_ui()
        product = self.pos_config_eur.current_session_id.load_data({'only_records': True})['product.product']

        self.assertAlmostEqual(find_by(product, 'id', self.product1.id)['lst_price'], 5.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product2.id)['lst_price'], 10.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product3.id)['lst_price'], 15.00)
        self.assertAlmostEqual(find_by(product, 'id', self.product7.id)['lst_price'], 3.50)

    def test_pos_data_standard_price_converted(self):
        self.pos_config_eur.open_ui()
        res = self.pos_config_eur.current_session_id.load_data({'only_records': True})
        product1_data = next(filter(lambda product: product['display_name'] == "Product 1", res['product.product']))
        self.assertEqual(product1_data['standard_price'], 2.5)  # standard price should be converted

    def test_pos_data_shared_product_cost_currency(self):
        """ A product shared across companies (company_id = False) takes its sale-price
        currency from the main company but its cost currency from the active company.
        When the POS runs in a company whose currency differs from the main company, the
        cost (standard_price) must be converted from cost_currency_id, not currency_id,
        otherwise it gets wrongly multiplied by the exchange rate even though it is
        already expressed in the POS currency.
        """
        main_company = self.env['res.company']._get_main_company()
        self.assertNotEqual(main_company.currency_id, self.other_currency)

        other_company = self.env['res.company'].create({
            'name': 'Other Currency Company',
            'currency_id': self.other_currency.id,
        })
        self.env.user.company_ids |= other_company

        self.env['res.currency.rate'].create({
            'name': fields.Date.today(),
            'currency_id': main_company.currency_id.id,
            'rate': 2.0,
            'company_id': other_company.id,
        })

        shared_product = self.env['product.product'].create({
            'name': 'Shared Product',
            'available_in_pos': True,
            'is_storable': True,
            'taxes_id': [(5, 0, 0)],
            'lst_price': 100.0,
            'company_id': False,
        }).with_company(other_company)
        # standard_price is company-dependent: set it for the active company, where it
        # is therefore expressed in that company's currency (the "other" currency).
        shared_product.standard_price = 100.0

        self.assertEqual(shared_product.currency_id, main_company.currency_id)
        self.assertEqual(shared_product.cost_currency_id, self.other_currency)

        self.assertEqual(self.pos_config_eur.currency_id, self.other_currency)
        [data] = shared_product._load_pos_data_read(shared_product, self.pos_config_eur)

        self.assertAlmostEqual(data['standard_price'], 100.0)
        self.assertAlmostEqual(data['lst_price'], 50.0)

    def test_combo_prices_converted_to_pos_currency(self):
        # A combo's `base_price` and its items' `extra_price` are stored in the
        # company currency. When loaded in a PoS running another currency they
        # must be converted, just like standalone product prices (rate 0.5).
        combo = self.env['product.combo'].create({
            'name': 'Combo choice',
            'company_id': self.company.id,
            'combo_item_ids': [
                (0, 0, {'product_id': self.product1.product_variant_id.id, 'extra_price': 20.0}),
                (0, 0, {'product_id': self.product3.product_variant_id.id, 'extra_price': 0.0}),
            ],
        })
        # base_price is the min lst_price among the items, in company currency (product1 = 10.0).
        self.assertAlmostEqual(combo.base_price, 10.0)

        combo_read = self.env['product.combo']._load_pos_data_read(combo, self.pos_config_eur)[0]
        self.assertAlmostEqual(combo_read['base_price'], 5.0)

        combo_item_read = self.env['product.combo.item']._load_pos_data_read(combo.combo_item_ids, self.pos_config_eur)
        extra_prices = {rec['product_id']: rec['extra_price'] for rec in combo_item_read}
        self.assertAlmostEqual(extra_prices[self.product1.product_variant_id.id], 10.0)
        self.assertAlmostEqual(extra_prices[self.product3.product_variant_id.id], 0.0)

    def test_pos_category_search_view_fields(self):
        arch = self.env['pos.category'].get_views([(False, 'search')])['views']['search']['arch']
        search_fields = etree.fromstring(arch).xpath('//field/@name')
        for field_name in ('name', 'parent_id', 'pos_config_ids'):
            self.assertIn(field_name, search_fields)
