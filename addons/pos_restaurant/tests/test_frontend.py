# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import odoo.tests
from odoo.addons.point_of_sale.tests.common import archive_products
from odoo.addons.point_of_sale.tests.common import CommonPosTest
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
from odoo import Command, fields
import json
from datetime import datetime, timedelta
from uuid import uuid4

@odoo.tests.tagged('post_install', '-at_install')
class TestFrontendCommon(TestPointOfSaleHttpCommon, CommonPosTest):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        archive_products(cls.env)

        food_category = cls.env['pos.category'].create({'name': 'Food', 'sequence': 1})
        drinks_category = cls.env['pos.category'].create({'name': 'Drinks', 'sequence': 2})
        breads_category = cls.env['pos.category'].create({'name': 'Breads', 'sequence': 3})

        printer = cls.env['pos.printer'].create({
            'name': 'Preparation Printer',
            'printer_ip': '127.0.0.1',
            'printer_type': 'epson_epos',
            'product_categories_ids': [drinks_category.id],
            'use_type': 'preparation',
        })

        main_company = cls.env.company
        cls.env.user.company_ids = main_company
        test_sale_journal_2 = cls.env['account.journal'].create({
            'name': 'Sales Journal - Test2',
            'code': 'TSJ2',
            'type': 'sale',
            'company_id': main_company.id
            })
        cash_journal_2 = cls.env['account.journal'].create({
            'name': 'Cash 2',
            'type': 'cash',
            'company_id': main_company.id,
        })
        cls.pos_config = cls.env['pos.config'].create({
            'name': 'Bar Prout',
            'module_pos_restaurant': True,
            'iface_printbill': True,
            'use_order_printer': True,
            'preparation_printer_ids': [(4, printer.id)],
            'iface_tipproduct': False,
            'company_id': cls.env.company.id,
            'journal_id': test_sale_journal_2.id,
            'payment_method_ids': [
                (4, cls.bank_payment_method.id),
                (0, 0, {
                    'name': 'Cash',
                    'receivable_account_id': cls.account_receivable.id,
                    'journal_id': cash_journal_2.id,
                    'type': 'cash',
                }),
            ],
        })
        cls.main_pos_config = cls.pos_config

        cls.pos_config.floor_ids.unlink()

        cls.main_floor = cls.env['restaurant.floor'].create({
            'name': 'Main Floor',
            'pos_config_ids': [(4, cls.pos_config.id)],
        })
        cls.second_floor = cls.env['restaurant.floor'].create({
            'name': 'Second Floor',
            'pos_config_ids': [(4, cls.pos_config.id)],
        })

        cls.main_floor_table_5 = cls.env['restaurant.table'].create([{
            'table_number': 5,
            'floor_id': cls.main_floor.id,
            'seats': 4,
            'floor_plan_layout': {'top': 100, 'left': 100, 'width': 100, 'height': 100, 'color': 'green'},
        }])
        cls.env['restaurant.table'].create([{
            'table_number': 4,
            'floor_id': cls.main_floor.id,
            'seats': 4,
            'floor_plan_layout': {'top': 100, 'left': 350, 'width': 100, 'height': 100, 'color': 'green'},
        },
        {
            'table_number': 2,
            'floor_id': cls.main_floor.id,
            'seats': 4,
            'floor_plan_layout': {'top': 100, 'left': 250, 'width': 100, 'height': 100, 'color': 'green'},
        },
        {

            'table_number': 1,
            'floor_id': cls.second_floor.id,
            'seats': 4,
            'floor_plan_layout': {'top': 150, 'left': 100, 'width': 100, 'height': 100, 'color': 'green'},
        },
        {
            'table_number': 3,
            'floor_id': cls.second_floor.id,
            'seats': 4,
            'floor_plan_layout': {'top': 250, 'left': 100, 'width': 100, 'height': 100, 'color': 'green'},
        }])

        cls.env['ir.default'].set(
            'res.partner',
            'property_account_receivable_id',
            cls.account_receivable.id,
            company_id=main_company.id,
        )

        cls.coca_cola_test = cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 2.20,
            'name': 'Coca-Cola',
            'weight': 0.01,
            'pos_categ_ids': [(4, drinks_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        cls.water_test = cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 2.20,
            'name': 'Water',
            'weight': 0.01,
            'pos_categ_ids': [(4, drinks_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        cls.minute_maid_test = cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 2.20,
            'name': 'Minute Maid',
            'weight': 0.01,
            'pos_categ_ids': [(4, drinks_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        cls.bruschetta = cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 8.50,
            'name': 'Bruschetta',
            'pos_categ_ids': [(4, food_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        cls.wholemeal_loaf = cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 2.99,
            'name': 'Wholemeal loaf',
            'pos_categ_ids': [(4, breads_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        # multiple categories product
        cls.env['product.product'].create({
            'available_in_pos': True,
            'list_price': 2.20,
            'name': 'Test Multi Category Product',
            'weight': 0.01,
            'pos_categ_ids': [(4, drinks_category.id), (4, food_category.id)],
            'taxes_id': [(6, 0, [])],
        })

        # desk organizer (variant product)
        cls.desk_organizer = cls.env['product.product'].create({
            'name': 'Desk Organizer',
            'available_in_pos': True,
            'list_price': 5.10,
            'pos_categ_ids': [(4, drinks_category.id)],  # will put it as a drink for convenience
        })
        desk_size_attribute = cls.env['product.attribute'].create({
            'name': 'Size',
            'display_type': 'radio',
            'create_variant': 'no_variant',
        })
        desk_size_s = cls.env['product.attribute.value'].create({
            'name': 'S',
            'attribute_id': desk_size_attribute.id,
        })
        desk_size_m = cls.env['product.attribute.value'].create({
            'name': 'M',
            'attribute_id': desk_size_attribute.id,
        })
        desk_size_l = cls.env['product.attribute.value'].create({
            'name': 'L',
            'attribute_id': desk_size_attribute.id,
        })
        cls.env['product.template.attribute.line'].create({
            'product_tmpl_id': cls.desk_organizer.product_tmpl_id.id,
            'attribute_id': desk_size_attribute.id,
            'value_ids': [(6, 0, [desk_size_s.id, desk_size_m.id, desk_size_l.id])]
        })
        desk_fabrics_attribute = cls.env['product.attribute'].create({
            'name': 'Fabric',
            'display_type': 'select',
            'create_variant': 'no_variant',
        })
        desk_fabrics_leather = cls.env['product.attribute.value'].create({
            'name': 'Leather',
            'attribute_id': desk_fabrics_attribute.id,
        })
        desk_fabrics_other = cls.env['product.attribute.value'].create({
            'name': 'Custom',
            'attribute_id': desk_fabrics_attribute.id,
            'is_custom': True,
        })
        cls.env['product.template.attribute.line'].create({
            'product_tmpl_id': cls.desk_organizer.product_tmpl_id.id,
            'attribute_id': desk_fabrics_attribute.id,
            'value_ids': [(6, 0, [desk_fabrics_leather.id, desk_fabrics_other.id])]
        })

        pricelist = cls.env['product.pricelist'].create({'name': 'Restaurant Pricelist'})
        second_pricelist = cls.env['product.pricelist'].create({'name': 'Second Pricelist'})
        cls.pos_config.write({'pricelist_id': pricelist.id})
        cls.pos_config.write({'available_pricelist_ids': [(6, 0, [pricelist.id, second_pricelist.id])]})

        cls.starter_course = cls.env['pos.course'].create({
            'name': 'Test - Starter',
            'category_ids': [(4, drinks_category.id)],
        })

        cls.main_course = cls.env['pos.course'].create({
            'name': 'Test - Main',
            'category_ids': [(4, food_category.id)],
        })


class TestFrontend(TestFrontendCommon):

    _test_user_groups = None  # FIXME list needed groups

    def _create_synced_table_order(self):
        self.pos_config.with_user(self.pos_user).open_ui()
        data = self.env['pos.order'].with_user(self.pos_user).sync_from_ui([{
            'uuid': str(uuid4()),
            'session_id': self.pos_config.current_session_id.id,
            'table_id': self.main_floor_table_5.id,
            'state': 'draft',
            'amount_total': 4.4,
            'amount_tax': 0,
            'amount_paid': 0,
            'amount_return': 0,
            'lines': [Command.create({
                'uuid': str(uuid4()),
                'product_id': self.coca_cola_test.id,
                'qty': 2,
                'price_unit': 2.2,
                'price_subtotal': 4.4,
                'price_subtotal_incl': 4.4,
            })],
        }])
        return self.env['pos.order'].browse(data['pos.order'][0]['id'])

    def _sync_table_order_update(self, order, **values):
        self.env['pos.order'].with_user(self.pos_user).sync_from_ui([{
            'id': order.id,
            'uuid': order.uuid,
            'session_id': order.session_id.id,
            'state': 'draft',
            'lines': [],
            **values,
        }])

    def test_01_pos_restaurant(self):
        self.pos_user.write({
            'group_ids': [
                (4, self.env.ref('account.group_account_invoice').id),
            ]
        })

        self.pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('pos_restaurant_sync', login="pos_admin")

        orders = self.pos_config.current_session_id.order_ids

        def table_orders(table_number, state):
            return orders.search([
                ('session_id', '=', self.pos_config.current_session_id.id),
                ('table_id.table_number', '=', table_number),
                ('state', '=', state),
            ])

        self.assertEqual(orders.filtered(lambda o: not o.table_id).floating_order_name, 'Test')
        sent_order = table_orders(5, 'draft')
        self.assertEqual(sent_order.prep_order_ids.prep_line_ids.product_id, self.desk_organizer)
        self.assertEqual(table_orders(4, 'paid').user_id, self.pos_admin)
        payment_order = table_orders(4, 'draft')
        self.assertEqual(payment_order.payment_ids.mapped('amount'), [2.2])
        transferred_order = table_orders(2, 'draft')
        self.assertEqual(transferred_order.amount_total, 4.4)
        self.assertEqual(transferred_order.user_id, self.pos_admin)

        self.start_pos_tour('pos_restaurant_sync_second_login')

        self.assertEqual(payment_order.state, 'draft')
        self.assertEqual(sorted(payment_order.payment_ids.mapped('amount')), [2.2, 4.4])
        self.assertEqual(table_orders(1, 'paid'), transferred_order)
        self.assertEqual(transferred_order.amount_total, 4.4)
        self.assertEqual(transferred_order.user_id, self.pos_user)
        self.assertNotEqual(sent_order.exists().state, 'draft')

    def test_05_tip_screen(self):
        self.pos_config.write({
            'set_tip_after_payment': True,
            'iface_tipproduct': True,
            'preparation_printer_ids': False,
        })
        self.pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('PosResTipScreenTour')

        order1, order2, order3 = [
            self.env['pos.order'].search([('pos_reference', 'ilike', f'%-00000{number}')], limit=1, order='id desc')
            for number in (1, 2, 3)
        ]
        tip_product = self.env.ref('point_of_sale.product_product_tip')

        # tip settled from the ticket screen
        self.assertTrue(order1.is_tipped)
        self.assertEqual(order1.tip_amount, 0.4)
        self.assertEqual(order1.lines.filtered(lambda l: l.product_id == tip_product).price_unit, 0.4)
        self.assertEqual(order1.customer_count, 2)

        # tip settled from the tip screen
        self.assertTrue(order2.is_tipped)
        self.assertEqual(order2.tip_amount, 1.0)
        self.assertEqual(order2.lines.filtered(lambda l: l.product_id == tip_product).price_unit, 1.0)

        # tip added during the payment, then changed while editing the payments
        payments = {p.payment_method_id.name: p.amount for p in order3.payment_ids}
        self.assertEqual(payments, {'Cash': 6.0, 'Bank': 2.0})
        self.assertEqual(order3.amount_total, 8.0)
        self.assertEqual(order3.amount_paid, 8.0)
        tip_line = order3.lines.filtered(lambda l: l.product_id == tip_product)
        self.assertEqual(tip_line.price_unit, 5.0)
        self.assertEqual(tip_line.price_subtotal, 5.0)
        self.assertEqual(tip_line.price_subtotal_incl, 5.0)

    def test_05_tip_screen_receipt(self):
        self.pos_config.write({'set_tip_after_payment': True, 'iface_tipproduct': True})
        self.pos_config.with_user(self.pos_user).open_ui()
        table = self.main_floor_table_5
        order, _ = self.create_backend_pos_order({
            'pos_config': self.pos_config,
            'order_data': {'table_id': table.id},
            'line_data': [{'product_id': self.minute_maid_test.id, 'qty': 3}],
        })

        html = order.order_receipt_generate_html()

        self.assertIn(f"Table {table.table_number}", html)
        self.assertIn("15%", html)
        self.assertIn("20%", html)
        self.assertIn("25%", html)

    def test_12_order_tracking(self):
        order = self._create_synced_table_order()
        self._sync_table_order_update(order, lines=[Command.update(order.lines.id, {'qty': 0})])
        self.assertTrue(order.is_edited)

    def test_13_crm_team(self):
        if self.env['ir.module.module']._get('pos_sale').state != 'installed':
            self.skipTest("'pos_sale' module is required")
        sale_team = self.env['crm.team'].search([], limit=1)
        self.pos_config.crm_team_id = sale_team
        order = self._create_synced_table_order()
        self.assertEqual(order.crm_team_id, sale_team)
        # The PoS sends every field of the order, an unset sales team included
        self._sync_table_order_update(order, crm_team_id=False)
        self.assertEqual(order.crm_team_id, sale_team)

    def test_pos_restaurant_course(self):
        order = self._create_synced_table_order()
        course = self.env['restaurant.order.course'].create({'order_id': order.id, 'fired': True})
        self.assertTrue(course.fired_date)
        # A later sync of a fired course without a date keeps the original one
        fired_date = datetime(2020, 1, 1, 12, 0)
        course.fired_date = fired_date
        course.write({'fired': True, 'fired_date': False})
        self.assertEqual(course.fired_date, fired_date)

    def test_no_ghost_floor(self):
        self.pos_config.use_order_printer = False
        self.pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('no_ghost_floor', login="pos_admin")

    def test_preset_future_timing_restaurant(self):
        """
        An order planned for a later day can still be cancelled from the PoS.
        """
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.coca_cola_test.id}],
            'order_data': {'preset_time': fields.Datetime.now() + timedelta(days=1)},
        })

        order.cancel_order_from_pos()

        self.assertEqual(order.state, 'cancel')

    def test_close_with_planned_order_later_today(self):
        """
        This test ensures that an order planned for later today is not cancelled when the PoS session is closed,
        and that the session can be closed successfully.
        """
        self.main_pos_config.with_user(self.pos_user).open_ui()
        session = self.main_pos_config.current_session_id
        product = self.env['product.product'].search([('available_in_pos', '=', True)], limit=1)

        planned_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': session.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': product.id,
                'price_unit': 10.0,
                'qty': 1.0,
                'price_subtotal': 10.0,
                'price_subtotal_incl': 10.0,
            })],
            'amount_tax': 0.0,
            'amount_total': 10.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
            'preset_time': fields.Datetime.now() + timedelta(hours=4),
        })

        session.close_session_from_ui()

        self.assertEqual(session.state, 'closed')
        self.assertEqual(planned_order.state, 'draft')
        self.assertFalse(planned_order.session_id)

    def test_cancel_order_from_ui(self):
        order = self._create_synced_table_order()
        order.cancel_order_from_pos()
        self.assertEqual(order.state, "cancel")

        def history(state_filter):
            result = self.env['pos.order'].search_order_ids(self.pos_config.id, [], 80, 0, state_filter)
            return [order_id for order_id, _date in result['ordersInfo']]

        self.assertIn(order.id, history('cancelled'))
        self.assertNotIn(order.id, history('paid'))

    def test_sync_order_changes_from_ui(self):
        order = self._create_synced_table_order()
        partner = self.env['res.partner'].create({'name': 'Acme Corporation'})
        pricelist = self.pos_config.available_pricelist_ids - self.pos_config.pricelist_id
        note = json.dumps([{'text': "Hello world", 'colorIndex': 0}])
        line_note = json.dumps([{'text': "Demo note", 'colorIndex': 0}])

        self._sync_table_order_update(
            order,
            partner_id=partner.id,
            internal_note=note,
            pricelist_id=pricelist.id,
            floating_order_name="Test",
            lines=[Command.update(order.lines.id, {'qty': 3, 'note': line_note})],
        )

        self.assertEqual(order.lines.qty, 3)
        self.assertEqual(order.lines.note, line_note)
        self.assertEqual(order.partner_id, partner)
        self.assertEqual(order.internal_note, note)
        self.assertEqual(order.pricelist_id, pricelist)
        self.assertEqual(order.floating_order_name, "Test")

    def test_global_discount_split(self):
        if self.env['ir.module.module']._get('pos_discount').state != 'installed':
            self.skipTest("pos_discount module is required for this test")

        self.discount_product = self.env["product.product"].create({
            "name": "Discount Product",
            "type": "service",
            "list_price": 0,
            "available_in_pos": True,
        })

        self.pos_config.write({
            'iface_discount': True,
            'module_pos_discount': True,
            'discount_product_id': self.discount_product.id,
        })

        self.pos_config.with_user(self.pos_user).open_ui()
        self.start_pos_tour('SplitBillScreenTourTransfer')

        def lines_of(table_number):
            order = self.pos_config.current_session_id.order_ids.filtered(lambda o: o.table_id.table_number == table_number)
            return sorted((line.product_id.name, line.qty, line.price_subtotal_incl) for line in order.lines)

        # the discount is recomputed on what is left and does not follow the transferred lines
        self.assertEqual(lines_of(2), [('Discount Product', 1.0, -10.0), ('Minute Maid', 3.0, 6.0), ('Water', 2.0, 4.0)])
        self.assertEqual(lines_of(5), [('Coca-Cola', 1.0, 2.0), ('Water', 3.0, 6.0)])

    def test_future_orders_are_not_cancelled(self):
        """
        This test ensures that a future order is not cancelled when the PoS session is closed.
        """
        self.pos_config.with_user(self.pos_user).open_ui()
        session = self.pos_config.current_session_id
        present_order, future_order = [
            self.create_backend_pos_order({
                'pos_config': self.pos_config,
                'line_data': [{'product_id': self.coca_cola_test.id}],
                'order_data': {'preset_time': preset_time},
            })[0]
            for preset_time in (fields.Datetime.now(), fields.Datetime.now() + timedelta(days=1))
        ]

        # What the closing popup does when the user picks "Cancel Orders"
        self.assertEqual(session.close_session_from_ui()['type'], 'draft_orders')
        present_order.cancel_order_from_pos()
        session.close_session_from_ui()

        self.assertEqual(session.state, 'closed')
        self.assertEqual(present_order.state, 'cancel')
        self.assertEqual(future_order.state, 'draft')
        self.assertFalse(future_order.session_id)

    def test_service_fee(self):
        """
        The PoS loads the fee settings of a preset and the product of its fee line.
        """
        preset = self.env['pos.preset'].create({
            'name': 'Percentage after discount',
            'service_fee': True,
            'service_fee_type': 'percent',
            'service_fee_amount': 0.1,
            'service_fee_based_on': 'post_discount',
        })
        fee_product = self.env['product.product'].create({
            'name': 'Room Service Fee',
            'type': 'service',
            'available_in_pos': False,
        })
        preset_own_product = preset.copy({'service_fee_product_id': fee_product.id})
        self.main_pos_config.write({
            'use_presets': True,
            'default_preset_id': preset.id,
            'available_preset_ids': [Command.set((preset | preset_own_product).ids)],
        })
        self.pos_config.with_user(self.pos_user).open_ui()

        data = self.pos_config.current_session_id.load_data({'only_records': True})

        loaded_preset = next(record for record in data['pos.preset'] if record['id'] == preset.id)
        self.assertEqual(
            {name: loaded_preset[name] for name in (
                'service_fee', 'service_fee_product_id', 'service_fee_type',
                'service_fee_amount', 'service_fee_based_on',
            )},
            {
                'service_fee': True,
                'service_fee_product_id': preset.service_fee_product_id.id,
                'service_fee_type': 'percent',
                'service_fee_amount': 0.1,
                'service_fee_based_on': 'post_discount',
            },
        )
        loaded_product_ids = [product['id'] for product in data['product.product']]
        self.assertIn(preset.service_fee_product_id.id, loaded_product_ids)
        self.assertIn(fee_product.id, loaded_product_ids)

    def test_table_merging_with_pos_user(self):
        self.pos_config.with_user(self.pos_user).open_ui()
        ResUsers = self.env['res.users'].with_user(self.pos_user)
        cashier = ResUsers._load_pos_data_read(ResUsers.env.user, self.pos_config)[0]
        self.assertEqual(cashier['_role'], 'cashier')
        table_2, table_4 = [
            self.main_floor.table_ids.filtered(lambda t: t.table_number == number)
            for number in (2, 4)
        ]
        data = table_2.with_user(self.pos_user).set_parent_id(table_4.id, 'top', self.pos_config.id)
        self.assertEqual(table_2.parent_id, table_4)
        self.assertEqual(data['restaurant.table'][0]['parent_id'], table_4.id)
