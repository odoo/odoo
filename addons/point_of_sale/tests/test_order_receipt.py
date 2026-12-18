# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import logging
from datetime import datetime
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tools import (
    DEFAULT_SERVER_DATE_FORMAT,
    DEFAULT_SERVER_DATETIME_FORMAT,
    BinaryBytes,
)
from odoo.addons.point_of_sale.tests.common import CommonPosTest
from odoo.addons.point_of_sale.tests.common_setup_methods import setup_product_combo_items
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon

_logger = logging.getLogger(__name__)


@tagged('post_install', '-at_install')
class TestPosOrderReceipt(TestPointOfSaleHttpCommon, CommonPosTest):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(self):
        super().setUpClass()

        self.tax = self.env['account.tax'].create({
            'name': 'Tax 15%',
            'amount': 25,
            'price_include_override': 'tax_included',
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })

        self.category = self.env['pos.category'].create({
            'name': 'Misc test',
        })

        self.example_simple_product = self.env['product.template'].create({
            'name': 'Example Simple Product',
            'available_in_pos': True,
            'list_price': 5.80,
            'taxes_id': [(6, 0, [self.tax.id])],
            'weight': 0.01,
            'to_weight': True,
            'pos_categ_ids': [(4, self.category.id)],
            'company_id': self.env.company.id,
        })

        self.example_partner = self.env['res.partner'].create({
            'name': 'Example Partner',
            'street': '123 Example St',
            'street2': 'Apt 4B',
            'city': 'Example City',
            'zip': '12345',
            'country_id': self.env.ref('base.us').id,
            'email': 'example.partner@example.com',
        })

        self.main_pos_config.write({
            'iface_available_categ_ids': [(6, 0, [self.category.id])],
            'limit_categories': True,
        })

        self.key_to_skip = {
            'pos.order': ['lines', 'payment_ids', 'message_ids', 'write_date'],
            'pos.order.line': ['write_date'],
            'pos.payment': ['write_date'],
            'res.partner': ['write_date'],
            'pos.preset': ['write_date'],
            'res.company': ['write_date'],
            'extra_data': ['formated_date_order'],
            'image': [],
            'prices': [],
        }

    def compare_string(self, str1, str2):
        if not str1 and not str2:
            return True
        if (not str1 and str2) or (str1 and not str2):
            return False
        return str1.replace("\xa0", " ") == str2.replace("\xa0", " ")

    def compare_numbers(self, num1, num2):
        try:
            return float(num1) == float(num2)
        except (ValueError, TypeError):
            return False

    def compare_date(self, date_str1, backend_dt, field_type):
        type = DEFAULT_SERVER_DATETIME_FORMAT if field_type == 'datetime' else DEFAULT_SERVER_DATE_FORMAT
        date_str2 = backend_dt.strftime(type)
        if not date_str1 and not date_str2:
            return True
        if (not date_str1 and date_str2) or (date_str1 and not date_str2):
            return False

        date_obj1 = datetime.strptime(date_str1, type)
        date_obj2 = datetime.strptime(date_str2, type)

        if field_type == 'datetime':
            return abs((date_obj1 - date_obj2).total_seconds()) < 10  # 10 seconds tolerance for datetime fields
        return date_obj1 == date_obj2

    def get_field_type(self, model_name, field_name):
        try:
            return self.env[model_name]._fields[field_name].type
        except KeyError:
            return None
        except AttributeError:
            return None

    def compare_list(self, list1, list2):
        for i1, i2 in zip(list1, list2):
            if isinstance(i1, dict) and isinstance(i2, dict):
                self.comparator(i1, i2)
                continue
            if isinstance(i1, str) and isinstance(i2, str):
                return self.compare_string(i1, i2)
            if isinstance(i1, (int, float)) and isinstance(i2, (int, float)):
                return self.compare_numbers(i1, i2)
        return True

    def comparator(self, obj1, obj2, model_name=False):
        if not obj1 and not obj2:
            return  # Not setting anything, both are empty

        if (not obj1 and obj2) or (obj1 and not obj2):
            log = f"Mismatch on object '{model_name}': frontend='{obj1}' vs backend='{obj2}'"
            _logger.warning(log)
            return  # One is empty, the other is not

        for key in obj1:
            f_val = obj2.get(key)
            b_val = obj1.get(key)
            field_type = self.get_field_type(model_name, key)

            if key in self.key_to_skip.get(model_name, []):
                continue

            if len(str(b_val)) > 500 and len(str(f_val)) > 500:
                continue  # Probably an encoded image, skip comparison

            if not bool(b_val) and not bool(f_val):
                continue  # Both are falsy, consider equal

            if field_type in ['date', 'datetime'] and self.compare_date(f_val, b_val, field_type):
                continue

            if isinstance(b_val, dict) and isinstance(f_val, dict):
                self.comparator(b_val, f_val)
                continue

            if isinstance(b_val, list) and isinstance(f_val, list) and self.compare_list(b_val, f_val):
                continue

            if isinstance(b_val, str) and isinstance(f_val, str) and self.compare_string(b_val, f_val):
                continue

            if isinstance(b_val, (int, float)) and isinstance(f_val, (int, float)) and self.compare_numbers(b_val, f_val):
                continue

            log = f"Mismatch on field '{key}': frontend='{f_val}' vs backend='{b_val}'"
            _logger.warning(log)

    def compare_receipt_data(self, frontend, backend):
        backend_prices = backend['extra_data'].pop('prices', {})
        frontend_prices = frontend['extra_data'].pop('prices', {})
        backend_taxes = backend_prices.pop('taxes', {})
        frontend_taxes = frontend_prices.pop('taxes', {})

        self.comparator(backend_prices, frontend_prices, 'prices')
        self.comparator(backend['extra_data'], frontend['extra_data'], 'extra_data')
        self.comparator(backend['order'], frontend['order'], 'pos.order')
        self.comparator(backend['partner'], frontend['partner'], 'res.partner')
        self.comparator(backend['company'], frontend['company'], 'res.company')
        self.comparator(backend['preset'], frontend['preset'], 'pos.preset')
        self.comparator(backend['conditions'], frontend['conditions'], 'conditions')
        self.comparator(backend['image'], frontend['image'], 'image')
        self.assertEqual(backend['extra_data']['total_item_count'], frontend['extra_data']['total_item_count'])

        for taxes in zip(backend_taxes, frontend_taxes):
            self.comparator(taxes[0], taxes[1])

        for lines in zip(backend['lines'], frontend['lines']):
            product_data_1 = lines[0].pop('product_data')
            product_data_2 = lines[1].pop('product_data')
            self.comparator(product_data_1, product_data_2)
            self.comparator(lines[0], lines[1], 'pos.order.line')

        for payments in zip(backend['payments'], frontend['payments']):
            pm_data1 = payments[0].pop('payment_method_data')
            pm_data2 = payments[1].pop('payment_method_data')
            self.comparator(pm_data1, pm_data2)
            self.comparator(payments[0], payments[1], 'pos.payment')

    def test_receipt_data(self):
        image = """<?xml version='1.0' encoding='UTF-8' ?>
        <svg height='180' width='180' xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink'>
            <rect width="180" height="180" style="fill: #FF5F1F;" />
            <text fill='#EEE' font-size='96' text-anchor='middle' x='90' y='125'>P</text>
        </svg>"""
        self.main_pos_config.write({
            'receipt_header': 'This is a test header for receipt',
            'receipt_footer': 'This is a test footer for receipt',
            'logo': BinaryBytes(image.encode()),
            'iface_tax_included': "total",
        })
        data = {
            'frontend_data': None,
            'backend_data': None,
        }

        def get_order_frontend_receipt_data(self, frontend_data):
            backend_data = self.order_receipt_generate_data()
            data['frontend_data'] = frontend_data
            data['backend_data'] = backend_data

        def run_tour_and_compare():
            with patch.object(self.env.registry['pos.order'], 'get_order_frontend_receipt_data', get_order_frontend_receipt_data, create=True):
                self.start_pos_tour("test_receipt_data")
                self.compare_receipt_data(data['frontend_data'], data['backend_data'])

        self.main_pos_config.with_user(self.pos_user).open_ui()
        session = self.main_pos_config.current_session_id
        run_tour_and_compare()
        session.close_session_from_ui()

        self.main_pos_config.iface_tax_included = "subtotal"
        self.main_pos_config.with_user(self.pos_user).open_ui()
        run_tour_and_compare()

        logo_image = data['backend_data']['image']['logo']
        self.assertTrue(logo_image.startswith('data:image/svg+xml;base64,'))

    def compare_change_receipt_data(self, frontend, backend):
        for key, value in frontend.items():
            self.assertIn(key, backend, f"Key '{key}' not found in backend data")
            if isinstance(value, dict):
                self.compare_change_receipt_data(value, backend[key])
            else:
                self.assertEqual(value, backend[key], f"Mismatch on field '{key}': frontend='{value}' vs backend='{backend[key]}'")

    def test_change_receipt_data(self):
        printer = self.env['pos.printer'].create({
            'name': 'Printer',
            'printer_type': 'epson_epos',
            'printer_ip': '0.0.0.0',
            'use_type': 'preparation',
            'product_categories_ids': [Command.set(self.env['pos.category'].search([]).ids)],
        })
        self.main_pos_config.write({
            'preparation_printer_ids': [(4, printer.id)],
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        data = {
            'frontend_data': None,
            'backend_data': None,
        }

        def get_order_frontend_receipt_data(self, frontend_data):
            prep_set = set(self.env['pos.category'].search([]).ids)
            prep_data = self._generate_preparation_change_for_categories(prep_set)
            backend_data = self._generate_preparation_receipt_data(prep_data)
            data['frontend_data'] = frontend_data[0]['changes']['data'][0]
            data['backend_data'] = backend_data[0]['changes']['data'][0]
            self.env['ir.qweb']._render(
                'point_of_sale.pos_order_change_receipt',
                backend_data[0],
            )

        with patch.object(self.env.registry['pos.order'], 'get_order_frontend_receipt_data', get_order_frontend_receipt_data, create=True):
            self.start_pos_tour("test_change_receipt_data")
            self.compare_change_receipt_data(data['frontend_data'], data['backend_data'])

    def _get_service_fee_receipt_info(self, service_fee_type):
        preset = self.env['pos.preset'].create({
            'name': 'Service fee preset',
            'service_fee': True,
            'service_fee_type': service_fee_type,
            'service_fee_amount': 0.1 if service_fee_type == 'percent' else 2,
            'service_fee_based_on': 'pre_discount',
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        product = self.example_simple_product.product_variant_id
        fee_product = preset.service_fee_product_id
        fee_amount = 0.58 if service_fee_type == 'percent' else 2
        order = self.env['pos.order'].create({
            'session_id': self.main_pos_config.current_session_id.id,
            'company_id': self.env.company.id,
            'preset_id': preset.id,
            'amount_total': product.lst_price + fee_amount,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'lines': [
                Command.create({
                    'product_id': product.id,
                    'qty': 1,
                    'price_unit': product.lst_price,
                    'price_subtotal': product.lst_price,
                    'price_subtotal_incl': product.lst_price,
                }),
                Command.create({
                    'product_id': fee_product.id,
                    'qty': 1,
                    'price_unit': fee_amount,
                    'price_subtotal': fee_amount,
                    'price_subtotal_incl': fee_amount,
                }),
            ],
        })
        fee_line = next(
            line for line in order._order_receipt_generate_line_data()
            if line['is_service_fee_line']
        )
        return fee_line['service_fee_display_info']

    def test_service_fee_receipt_description_percent(self):
        """
        A percentage fee is taken from an order total, so the receipt says which.
        """
        self.assertEqual(
            self._get_service_fee_receipt_info('percent')['description'],
            " (before discount)",
        )

    def test_service_fee_receipt_description_fixed(self):
        """
        `based on` has nothing to qualify on a flat amount.
        """
        self.assertEqual(self._get_service_fee_receipt_info('fixed')['description'], "")

    def test_receipt_combo_unit_price(self):
        """ A combo's unit price is the total of its items for one combo. """
        product_b, product_c = self.env['product.product'].create([{
            'name': name,
            'available_in_pos': True,
            'list_price': price,
            'taxes_id': [Command.clear()],
        } for name, price in [('Product B', 5.0), ('Product C', 3.0)]])
        combo = self.env['product.combo'].create({
            'name': 'Test Combo',
            'combo_item_ids': [
                Command.create({'product_id': product_b.id}),
                Command.create({'product_id': product_c.id}),
            ],
        })
        combo_product = self.env['product.product'].create({
            'name': 'Combo Product',
            'type': 'combo',
            'combo_ids': [Command.link(combo.id)],
            'taxes_id': [Command.clear()],
        })
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': combo_product.id, 'qty': 2, 'price_unit': 0},
                {'product_id': product_b.id, 'qty': 2},
                {'product_id': product_c.id, 'qty': 2},
            ],
        })
        order.lines[1:].combo_parent_id = order.lines[0]
        parent_data = order._order_receipt_generate_line_data()[0]
        self.assertEqual(parent_data['unit_price'], order._order_receipt_format_currency(8))  # (2 * 5 + 2 * 3) / 2

    def test_split_per_product_preserves_combo_children(self):
        """Test that split_per_product keeps combo parent + children on the same ticket."""
        category_a = self.env['pos.category'].create({'name': 'Category A'})
        category_b = self.env['pos.category'].create({'name': 'Category B'})

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'list_price': 10.0,
            'pos_categ_ids': [(4, category_a.id)],
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'list_price': 5.0,
            'pos_categ_ids': [(4, category_b.id)],
        })
        product_c = self.env['product.product'].create({
            'name': 'Product C',
            'available_in_pos': True,
            'list_price': 3.0,
            'pos_categ_ids': [(4, category_b.id)],
        })

        combo = self.env['product.combo'].create({'name': 'Test Combo'})
        self.env['product.combo.item'].create({
            'product_id': product_b.id,
            'combo_id': combo.id,
        })
        self.env['product.combo.item'].create({
            'product_id': product_c.id,
            'combo_id': combo.id,
        })

        combo_template = self.env['product.template'].create({
            'name': 'Combo Product',
            'type': 'combo',
            'combo_ids': [(4, combo.id)],
            'list_price': 15.0,
        })
        combo_product = combo_template.product_variant_id

        printer = self.env['pos.printer'].create({
            'name': 'Split Printer',
            'printer_type': 'epson_epos',
            'printer_ip': '0.0.0.0',
            'use_type': 'preparation',
            'product_categories_ids': [Command.set(self.env['pos.category'].search([]).ids)],
            'is_split_per_product': True,
        })
        self.main_pos_config.write({
            'preparation_printer_ids': [(4, printer.id)],
        })

        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': combo_product.id, 'qty': 2},
                {'product_id': product_b.id, 'qty': 2},
                {'product_id': product_c.id, 'qty': 2},
                {'product_id': product_a.id, 'qty': 2},
            ],
        })

        parent_line = order.lines.filtered(lambda l: l.product_id == combo_product)[:1]
        order.lines.filtered(lambda l: l.product_id == product_b).write({'combo_parent_id': parent_line.id})
        order.lines.filtered(lambda l: l.product_id == product_c).write({'combo_parent_id': parent_line.id})

        prep_set = set(self.env['pos.category'].search([]).ids)
        prep_data = order._generate_preparation_change_for_categories(prep_set)
        receipts = order._generate_preparation_receipt_data(prep_data, is_split_per_product=True)

        self.assertTrue(len(receipts) > 0, "Should have at least one receipt")

        combo_tickets = [
            r for r in receipts
            if r['changes'].get('data') and any(
                d.get('product_id') == combo_product.id
                for d in r['changes']['data']
            )
        ]
        self.assertEqual(len(combo_tickets), 2, "Combo product (qty=2) should produce 2 tickets")

        for ticket in combo_tickets:
            product_ids = [d['product_id'] for d in ticket['changes']['data']]
            self.assertIn(combo_product.id, product_ids, "Combo parent should be on ticket")
            self.assertIn(product_b.id, product_ids, "Combo child B should be on same ticket as parent")
            self.assertIn(product_c.id, product_ids, "Combo child C should be on same ticket as parent")
            self.assertEqual(len(ticket['changes']['data']), 3, "Combo ticket should have parent + 2 children")

        standalone_tickets = [
            r for r in receipts
            if r['changes'].get('data') and any(
                d.get('product_id') == product_a.id
                for d in r['changes']['data']
            )
        ]
        self.assertEqual(len(standalone_tickets), 2, "Standalone product A (qty=2) should produce 2 tickets")
        for ticket in standalone_tickets:
            product_ids = [d['product_id'] for d in ticket['changes']['data']]
            self.assertEqual(product_ids, [product_a.id], "Standalone ticket should only have product A")

    def test_group_by_categ_receipts(self):
        """Customer receipt lines and preparation ticket groups follow the PoS category sequence."""
        food, drinks = self.env['pos.category'].create([
            {'name': 'Food', 'sequence': 2},
            {'name': 'Drinks', 'sequence': 1},
        ])
        lemonade, napkins, cheeseburger, cola, fries = self.env['product.product'].create([
            {'name': name, 'available_in_pos': True, 'pos_categ_ids': categ.ids}
            for name, categ in [
                ('Lemonade', drinks),
                ('Napkins', self.env['pos.category']),
                ('Cheeseburger', food),
                ('Cola', drinks),
                ('Fries', food),
            ]
        ])
        burger_menu = self.env['product.product'].create({
            'name': 'Burger Menu',
            'type': 'combo',
            'available_in_pos': True,
            'combo_ids': [Command.create({
                'name': 'Menu Combo',
                'combo_item_ids': [Command.create({'product_id': p.id}) for p in cheeseburger | cola],
            })],
            'pos_categ_ids': food.ids,
        })
        self.main_pos_config.iface_group_by_categ = True

        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': product.id, 'qty': 1}
                for product in [lemonade, napkins, burger_menu, cheeseburger, cola, fries]
            ],
        })
        menu_line = order.lines.filtered(lambda l: l.product_id == burger_menu)
        order.lines.filtered(lambda l: l.product_id in cheeseburger | cola).combo_parent_id = menu_line

        receipt_lines = order.order_receipt_generate_data()['lines']
        self.assertEqual(
            [line['product_data']['display_name'] for line in receipt_lines],
            ['Lemonade', 'Burger Menu', 'Cheeseburger', 'Cola', 'Fries', 'Napkins'],
        )

        changes = order._generate_preparation_change_for_categories(set((food | drinks).ids))
        groups = order._generate_preparation_receipt_data(changes)[0]['changes']['groupedData']
        self.assertEqual(
            [(group['name'], [line['basic_name'] for line in group['data']]) for group in groups],
            [('Drinks', ['Lemonade', 'Burger Menu', 'Cola']), ('Food', ['Burger Menu', 'Cheeseburger', 'Fries'])],
        )

    def test_total_item_count(self):
        setup_product_combo_items(self)
        self.weighted_product = self.env['product.template'].create({
            'name': 'Weighted Product',
            'available_in_pos': True,
            'list_price': 4.20,
            'taxes_id': [(6, 0, [self.tax.id])],
            'uom_id': self.env.ref('uom.product_uom_kgm').id,
            'pos_categ_ids': [(4, self.category.id)],
            'company_id': self.env.company.id,
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': self.example_simple_product.product_variant_id.id, 'qty': 2, 'price_subtotal': 0.0, 'price_subtotal_incl': 0.0},
                {'product_id': self.weighted_product.product_variant_id.id, 'qty': 2.5, 'price_subtotal': 0.0, 'price_subtotal_incl': 0.0},
                {'product_id': self.office_combo.id, 'qty': 1, 'price_subtotal': 0.0, 'price_subtotal_incl': 0.0},
            ],
        })
        order.lines.filtered(lambda line: line.product_id == self.office_combo).write({
            "combo_line_ids": [
                Command.create({
                    "order_id": order.id,
                    "product_id": item.product_id.id,
                    "qty": 1,
                    "price_subtotal": 0.0,
                    "price_subtotal_incl": 0.0,
                })
                for item in self.desks_combo.combo_item_ids
            ],
        })
        self.assertEqual(order.order_receipt_generate_data()['extra_data']['total_item_count'], 5)

    def test_bill_order_qr_code(self):
        self.main_pos_config.iface_printbill = False
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1, 'price_subtotal': 0.0, 'price_subtotal_incl': 0.0},
            ],
        })
        self.assertEqual(order.state, 'draft')
        self.assertFalse(order.order_receipt_generate_data()['image']['order_qr_code'])

        self.main_pos_config.iface_printbill = True
        self.assertTrue(order.order_receipt_generate_data()['image']['order_qr_code'].startswith('data:image/png;base64,'))
        self.assertIn('order-qr-code', str(order.order_receipt_generate_html()))

        order.state = 'paid'
        self.assertFalse(order.order_receipt_generate_data()['image']['order_qr_code'])

    def _create_receipt_test_order(self, date_order, preset_time=False):
        preset = self.env['pos.preset'].create({
            'name': 'Online Order',
            'use_timing': True,
        })
        return self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'date_order': date_order,
            'preset_id': preset.id,
            'preset_time': preset_time,
            'amount_total': 0,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'lines': [Command.create({
                'product_id': self.example_simple_product.product_variant_id.id,
                'qty': 1,
                'price_unit': 5.80,
                'price_subtotal': 5.80,
                'price_subtotal_incl': 5.80,
            })],
        })

    def _get_preparation_extra_data(self, order):
        changes = order._generate_preparation_change_for_categories(set(self.category.ids))
        data = order._generate_preparation_receipt_data(changes)
        self.assertTrue(data, "the order has one new line, it must produce a ticket")
        return data[0]['extra_data']

    def test_change_receipt_times_use_shop_timezone(self):
        """
        Preparation ticket times must use the shop timezone, not the acting user's,
        since backend users (public user, OdooBot, self ordering user) may have no tz.
        """
        self.env.company.tz = 'Europe/Brussels'  # UTC+2
        public_user = self.env.ref('base.public_user')
        self.assertFalse(public_user.tz, "the public user carries no timezone")

        self.main_pos_config.with_user(self.pos_user).open_ui()
        with freeze_time('2026-08-27 11:16:53'):
            order = self._create_receipt_test_order('2026-08-27 11:16:53', '2026-08-27 16:15:00')
            extra_data = self._get_preparation_extra_data(order.with_user(public_user).sudo())

        self.assertEqual(extra_data['time'], '13:16', "13:16 in Brussels, not 11:16 in UTC")
        self.assertEqual(extra_data['preset_time'], '06:15 PM', "18:15 in Brussels, not 16:15 in UTC")

    def test_change_receipt_prints_order_notes(self):
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order = self._create_receipt_test_order('2026-08-27 11:16:53')
        order.write({
            'general_customer_note': 'No onions please',
            'internal_note': 'VIP table',
        })

        changes = order._generate_preparation_change_for_categories(set(self.category.ids))
        receipts = order._generate_preparation_receipt_data(changes)

        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]['extra_data']['general_customer_note'], 'No onions please')
        self.assertEqual(receipts[0]['extra_data']['internal_note'], 'VIP table')

        # Once sent, the notes are not printed again until they change (like the JS)
        self.env['pos.prep.order'].update_last_order_change(order)
        changes = order._generate_preparation_change_for_categories(set(self.category.ids))
        self.assertFalse(order._generate_preparation_receipt_data(changes))

        order.internal_note = 'VIP table, birthday'
        changes = order._generate_preparation_change_for_categories(set(self.category.ids))
        receipts = order._generate_preparation_receipt_data(changes)
        self.assertEqual(len(receipts), 1)
        self.assertFalse(receipts[0]['extra_data']['general_customer_note'])
        self.assertEqual(receipts[0]['extra_data']['internal_note'], 'VIP table, birthday')

    def test_change_receipt_preset_time_dates_the_pickup_only_when_needed(self):
        """
        Mirror of the JS presetDateTime getter: a pickup on the order's own day prints its
        hour alone, one on another day prints its date too. Both days are the shop's, which
        is what makes the first order below same-day despite spanning two UTC days.
        """
        self.env.company.tz = 'Europe/Brussels'  # UTC+2
        self.main_pos_config.with_user(self.pos_user).open_ui()

        # 08-27 23:30 UTC is already 08-28 01:30 in Brussels, the pickup's own day
        same_day = self._create_receipt_test_order('2026-08-27 23:30:00', '2026-08-28 09:00:00')
        other_day = self._create_receipt_test_order('2026-08-27 11:16:53', '2026-08-28 16:15:00')

        self.assertEqual(
            self._get_preparation_extra_data(same_day)['preset_time'],
            '11:00 AM',
            "same day in Brussels, even though the order was placed on the previous UTC day",
        )
        self.assertEqual(
            self._get_preparation_extra_data(other_day)['preset_time'],
            '08/28/2026 06:15:00 PM',
            "a pickup on another day needs its date spelled out",
        )

    def _create_receipt_printer(self, **vals):
        return self.env['pos.printer'].create({
            'name': 'Receipt Printer',
            'printer_type': 'epson_epos',
            'printer_ip': '0.0.0.0',
            'use_type': 'receipt',
            **vals,
        })

    def test_receipt_print_data_without_printer(self):
        """
        Without a receipt printer, the backend can only use the browser printing flow.
        """
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1}],
        })

        data = order.get_receipt_print_data()
        self.assertFalse(data['printers'])
        self.assertIn('pos-receipt', data['receipt_html'])

    def test_receipt_print_data_with_printers(self):
        """
        Each usable printer gets a receipt, ready to be sent to it by the client.
        """
        printer = self._create_receipt_printer(paper_size='58')
        label_printer = self._create_receipt_printer(name='Label Printer', paper_size='label')
        self.main_pos_config.write({
            'receipt_printer_ids': [Command.set((printer + label_printer).ids)],
        })

        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1}],
        })
        data = order.get_receipt_print_data()

        self.assertEqual(
            [p['id'] for p in data['printers']], printer.ids,
            "Label printers expect ZPL, they can't print the receipt template",
        )
        self.assertEqual(data['printers'][0]['printer_ip'], '0.0.0.0')
        self.assertIn('<epos-print', data['printers'][0]['receipt'])
        self.assertIn('pos-receipt', data['receipt_html'])

    def test_receipt_print_format(self):
        """
        Printers behind an IoT box are given an image, the ePOS ones a document.
        """
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1}],
        })
        self.assertIn('<epos-print', order._order_receipt_generate_for_format('epos', '80'))
        self.assertTrue(
            base64.b64decode(order._order_receipt_generate_for_format('image', '80')),
            "An IoT box expects the receipt as a base64 image",
        )

    def test_receipt_paper_style(self):
        """
        The receipt is rendered for the paper size of the printer it is sent to.
        """
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1}],
        })
        self.assertIn('width: 360px', order._order_receipt_paper_style_css('58'))
        self.assertIn('width: 512px', order._order_receipt_paper_style_css('80'))
        self.assertIn('width: 240px', order._order_receipt_paper_style_css('tm_l100_40'))
        self.assertIn(
            'width: 512px', order._order_receipt_paper_style_css(False),
            "An unknown paper size falls back on the size the receipt is designed for",
        )

    def test_receipt_line_name_uses_full_product_name(self):
        """
        Orders printed from the server (e.g. self-order) must show the line's
        attribute values, like the receipts generated by the POS frontend.
        """
        self.main_pos_config.with_user(self.pos_user).open_ui()
        product = self.example_simple_product.product_variant_id
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': product.id, 'qty': 1, 'full_product_name': f"{product.name} (40)"},
                {'product_id': product.id, 'qty': 1},
            ],
        })
        names = [line['product_data']['display_name'] for line in order._order_receipt_generate_line_data()]
        self.assertEqual(names, [f"{product.name} (40)", product.display_name])

    def test_change_receipt_customer_info_with_preset_and_partner(self):
        """
        A delivery/takeout preset order's preparation ticket carries the customer's
        address, phone and email so kitchen/delivery staff have what they need.
        """
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order = self._create_receipt_test_order('2026-08-27 11:16:53')
        order.partner_id = self.example_partner
        order.mobile = '+1 202-555-0143'
        self.assertTrue(order.mobile)

        customer = self._get_preparation_extra_data(order)['customer']

        self.assertEqual(customer, {
            'email': self.example_partner.email,
            'phone': order.mobile,
            'address': '123 Example St, Apt 4B, Example City 12345, United States',
        })

    def test_change_receipt_no_customer_info_without_preset(self):
        """
        Regular counter orders (no preset) never show a customer section on the prep ticket,
        even when a partner is set on the order.
        """
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [{'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1}],
        })
        order.partner_id = self.example_partner

        self.assertFalse(self._get_preparation_extra_data(order)['customer'])

    def test_change_receipt_no_customer_info_when_preset_partner_has_no_details(self):
        """
        A preset order without any contact details on file must not show an empty
        customer section on the prep ticket.
        """
        self.main_pos_config.with_user(self.pos_user).open_ui()
        order = self._create_receipt_test_order('2026-08-27 11:16:53')

        self.assertFalse(self._get_preparation_extra_data(order)['customer'])

    def _create_receipt_combo_order(self):
        product_b = self.env['product.product'].create({
            'name': 'Combo Child B',
            'available_in_pos': True,
            'list_price': 6.0,
            'taxes_id': False,
        })
        product_c = self.env['product.product'].create({
            'name': 'Combo Child C',
            'available_in_pos': True,
            'list_price': 4.0,
            'taxes_id': False,
        })
        combo = self.env['product.combo'].create({
            'name': 'Receipt Combo',
            'combo_item_ids': [
                Command.create({'product_id': product_b.id}),
                Command.create({'product_id': product_c.id}),
            ],
        })
        combo_product = self.env['product.template'].create({
            'name': 'Receipt Combo Product',
            'type': 'combo',
            'combo_ids': [Command.link(combo.id)],
            'list_price': 10.0,
            'taxes_id': False,
        }).product_variant_id

        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'line_data': [
                {'product_id': combo_product.id, 'qty': 1, 'price_unit': 0},
                {'product_id': product_b.id, 'qty': 1},
                {'product_id': product_c.id, 'qty': 1},
            ],
        })
        parent_line = order.lines.filtered(lambda l: l.product_id == combo_product)
        (order.lines - parent_line).write({'combo_parent_id': parent_line.id})
        return order, parent_line

    def test_receipt_combo_parent_line_shows_combo_total(self):
        """
        The combo price is spread over the child lines, the parent line is at 0.
        The receipt must show the combo total on the parent line.
        """
        order, parent_line = self._create_receipt_combo_order()

        lines = {line['id']: line for line in order._order_receipt_generate_line_data()}
        self.assertEqual(lines[parent_line.id]['price_subtotal_incl'], order._order_receipt_format_currency(10.0))

    def test_receipt_combo_refund_parent_line_shows_combo_total(self):
        """
        A backend refund must link the refunded combo child lines to the refunded
        parent line, so the refund receipt shows the combo total on the parent line.
        """
        order, parent_line = self._create_receipt_combo_order()

        refund = order._refund()
        refund_parent_line = refund.lines.filtered(lambda l: l.refunded_orderline_id == parent_line)
        self.assertEqual(refund_parent_line.combo_line_ids, refund.lines - refund_parent_line)

        lines = {line['id']: line for line in refund._order_receipt_generate_line_data()}
        self.assertEqual(lines[refund_parent_line.id]['price_subtotal_incl'], refund._order_receipt_format_currency(10.0))

    def test_receipt_partner_address_with_preset(self):
        preset = self.env['pos.preset'].create({
            'name': 'Delivery',
            'identification': 'address',
        })
        order, _ = self.create_backend_pos_order({
            'pos_config': self.main_pos_config,
            'order_data': {
                'partner_id': self.example_partner.id,
                'preset_id': preset.id,
            },
            'line_data': [
                {'product_id': self.example_simple_product.product_variant_id.id, 'qty': 1},
            ],
        })
        receipt_html = order.order_receipt_generate_html()
        self.assertIn('123 Example St', receipt_html)
        self.assertIn('Apt 4B', receipt_html)

    def test_receipt_change_shown_once_and_formatted(self):
        self.main_pos_config.with_user(self.pos_user).open_ui()
        session = self.main_pos_config.current_session_id
        product = self.env['product.product'].create({
            'name': 'Change Product',
            'available_in_pos': True,
            'list_price': 450.0,
            'taxes_id': False,
        })
        order_data = {
            'amount_paid': 500,
            'amount_return': -50,
            'amount_tax': 0,
            'amount_total': 450,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'pricelist_id': self.main_pos_config.pricelist_id.id,
            'lines': [Command.create({
                'price_unit': 450.0,
                'product_id': product.id,
                'price_subtotal': 450.0,
                'price_subtotal_incl': 450.0,
                'tax_ids': [Command.set([])],
                'qty': 1,
            })],
            'session_id': session.id,
            'payment_ids': [Command.create({
                'amount': 500,
                'payment_method_id': self.main_pos_config._get_cash_payment_method().id,
            })],
            'uuid': '12346-123-9999',
            'user_id': self.env.uid,
            'state': 'paid',
        }
        order_id = self.env['pos.order'].sync_from_ui([order_data])['pos.order'][0]['id']
        order = self.env['pos.order'].browse(order_id)
        self.assertTrue(order.payment_ids.filtered('is_change'))

        data = order.order_receipt_generate_data()
        self.assertEqual([p['amount'] for p in data['payments']], [order._order_receipt_format_currency(500)])
        self.assertEqual(data['extra_data']['change_amount'], order._order_receipt_format_currency(50))

        order_data.update({
            'amount_paid': -450,
            'amount_return': 0,
            'amount_total': -450,
            'lines': [Command.create({**order_data['lines'][0][2], 'qty': -1, 'price_subtotal': -450.0, 'price_subtotal_incl': -450.0})],
            'payment_ids': [Command.create({**order_data['payment_ids'][0][2], 'amount': -450})],
            'uuid': '12346-123-9998',
        })
        refund_id = self.env['pos.order'].sync_from_ui([order_data])['pos.order'][0]['id']
        refund = self.env['pos.order'].browse(refund_id)
        self.assertTrue(refund.amount_return, "amount_return is recomputed from the refund payments")
        self.assertFalse(refund.order_receipt_generate_data()['extra_data']['change_amount'])

    def test_receipt_tax_group_labels(self):
        fiscal_position = self.env['account.fiscal.position'].create({'name': 'Fiscal Position Test'})
        tax_labelled = self.env['account.tax'].create({
            'name': 'Labelled Tax 15%',
            'amount': 15,
            'tax_group_id': self.env['account.tax.group'].create({
                'name': 'Tax Group 15%',
                'pos_receipt_label': 'Label 15',
            }).id,
        })
        self.env['account.tax'].create({
            'name': 'Labelled Tax 5%',
            'amount': 5,
            'tax_group_id': self.env['account.tax.group'].create({
                'name': 'Tax Group 5%',
                'pos_receipt_label': 'Label 5',
            }).id,
            'fiscal_position_ids': [Command.link(fiscal_position.id)],
            'original_tax_ids': [Command.link(tax_labelled.id)],
        })
        tax_unlabelled = self.env['account.tax'].create({
            'name': 'Unlabelled Tax 10%',
            'amount': 10,
            'tax_group_id': self.env['account.tax.group'].create({'name': 'Tax Group 10%'}).id,
        })
        product_labelled = self.env['product.product'].create({
            'name': 'Labelled Product',
            'list_price': 100,
            'taxes_id': [Command.set(tax_labelled.ids)],
            'available_in_pos': True,
        })
        product_unlabelled = self.env['product.product'].create({
            'name': 'Unlabelled Product',
            'list_price': 100,
            'taxes_id': [Command.set(tax_unlabelled.ids)],
            'available_in_pos': True,
        })
        self.main_pos_config.with_user(self.pos_user).open_ui()

        def get_receipt(order_data):
            order, _ = self.create_backend_pos_order({
                'pos_config': self.main_pos_config,
                'order_data': order_data,
                'line_data': [
                    {'product_id': product_labelled.id},
                    {'product_id': product_unlabelled.id},
                ],
            })
            data = order.order_receipt_generate_data()
            html = self.env['ir.qweb']._render('point_of_sale.pos_order_receipt', data)
            return data, html

        data, html = get_receipt({})
        self.assertIn('Label 15', html)
        self.assertEqual([line['tax_group_labels'] for line in data['lines']], ['Label 15', ''])
        self.assertEqual(
            {tax['name']: tax['label'] for tax in data['extra_data']['prices']['taxes']},
            {'Tax Group 10%': False, 'Tax Group 15%': 'Label 15'},
        )
        self.assertNotIn('()', html)

        # The label of the tax mapped by the fiscal position is printed, not the original one
        data, html = get_receipt({'fiscal_position_id': fiscal_position.id})
        self.assertIn('Label 5', html)
        self.assertEqual([line['tax_group_labels'] for line in data['lines']], ['Label 5', ''])
        self.assertNotIn('Label 15', html)
