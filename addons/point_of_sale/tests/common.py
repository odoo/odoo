# Part of Odoo. See LICENSE file for full copyright and licensing details.

import inspect
import logging
import math
from contextlib import contextmanager
from datetime import datetime
from itertools import starmap
from uuid import uuid4

from odoo import Command, fields
from odoo.tests import HttpCase
from odoo.tools import (
    DEFAULT_SERVER_DATE_FORMAT,
    DEFAULT_SERVER_DATETIME_FORMAT,
    float_is_zero,
)

from odoo.addons.account.tests.common import TestTaxCommon
from odoo.addons.point_of_sale.tests.common_fixture import PosTestRecords

_logger = logging.getLogger(__name__)


class CommonPosTest(PosTestRecords):

    def open_new_session(self, opening_cash=0, config=None):
        config = config or self.pos_config_usd
        config.open_ui()
        self.pos_session = config.current_session_id
        self.pos_session.set_opening_control(opening_cash, None)
        return self.pos_session

    def close_pos_session(self, config=None, amount=None, cancel_drafts=False):
        config = config or self.pos_config_usd
        session = config.current_session_id
        if cancel_drafts and (draft_orders := session.order_ids.filtered(lambda o: o.state == 'draft')):
            draft_orders.with_context(active_ids=draft_orders.ids).action_pos_order_cancel()

        closing_data = session.get_closing_control_data()
        cash_details = closing_data['default_cash_details']
        payment_method_closing = {}
        if cash_details.get('id'):
            # Count the expected drawer: opening cash, cash payments and cash moves.
            payment_method_closing[cash_details['id']] = cash_details['amount'] if amount is None else amount
        session.close_session_from_ui(payment_method_closing)
        self.assertEqual(session.state, 'closed')
        return session

    def _create_ui_order_data(self, lines, payments=None, customer=False, config=False, map_taxes=True, **kwargs):
        config = config or self.pos_config_usd
        if not config.current_session_id:
            config.open_ui()
        fiscal_position = (
            self.env['account.fiscal.position'].browse(kwargs['fiscal_position_id'])
            if 'fiscal_position_id' in kwargs
            else customer.property_account_position_id if customer else config.default_fiscal_position_id
        )

        def _create_order_line(product, quantity=1.0, discount=0.0, line_kwargs=None):
            line_kwargs = line_kwargs or {}
            price_unit = line_kwargs.get('price_unit', config.pricelist_id._get_product_price(product, quantity))
            product_taxes = product.taxes_id.filtered_domain(self.env['account.tax']._check_company_domain(self.env.company))
            tax_ids = fiscal_position.map_tax(product_taxes)
            price_unit_after_discount = price_unit * (1 - discount / 100.0)
            tax_values = (
                tax_ids.compute_all(price_unit_after_discount, config.currency_id, quantity)
                if tax_ids
                else {
                    'total_excluded': price_unit_after_discount * quantity,
                    'total_included': price_unit_after_discount * quantity,
                }
            )
            return list(Command.create({
                'price_unit': price_unit,
                'product_id': product.id,
                'full_product_name': product.name,
                'price_subtotal': abs(tax_values['total_excluded']),  # Must never be negative, qty is used to determine the sign of the amounts
                'price_subtotal_incl': abs(tax_values['total_included']),  # Must never be negative, qty is used to determine the sign of the amounts
                'qty': quantity,
                'discount': discount,
                'tax_ids': [Command.set((tax_ids if map_taxes else product_taxes).ids)],
                'uuid': str(uuid4()),
                **line_kwargs,
            }))

        order_lines = [list(command) for command in starmap(_create_order_line, lines)]

        # 2. generate the payments
        if payments is None and kwargs.get('state', 'paid') != 'draft':
            def _get_line_amount_incl(line):
                vals = line[2]
                qty, price_unit = vals.get('qty', 1.0), vals.get('price_unit', 1.0)
                amount = vals.get('price_subtotal_incl', abs(price_unit * qty))
                return amount * (-1 if (price_unit < 0) ^ (qty < 0) else 1)

            total_amount_incl = config.currency_id.round(sum(_get_line_amount_incl(line) for line in order_lines))
            payments = [[config.payment_method_ids[0], total_amount_incl]]

        def _create_payment(payment_method, amount, payment_kwargs=None):
            return list(Command.create({
                'amount': amount,
                'payment_method_id': payment_method.id,
                'uuid': str(uuid4()),
                **(payment_kwargs or {}),
            }))

        # 3. complete the fields of the order_data
        order_uuid = str(uuid4())
        return {
            'amount_paid': 0.0,  # calculation is done via _compute_prices
            'amount_total': 0.0,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': fiscal_position.id,
            'pricelist_id': config.pricelist_id.id,
            'name': 'Order %s' % order_uuid,
            'lines': order_lines,
            'partner_id': customer and customer.id,
            'session_id': config.current_session_id.id,
            'company_id': config.company_id.id,
            'payment_ids': list(starmap(_create_payment, payments or [])),
            'uuid': order_uuid,
            'user_id': self.env.uid,
            **kwargs,
        }

    def create_orders(self, order_data_params):
        """Returns a dict mapping uuid to its created pos.order record."""
        result = {}
        order_data = [self._create_ui_order_data(**params) for params in order_data_params]
        for order in self._sync_orders(order_data):
            order._compute_prices()
            result[order.uuid] = order
        return result

    def create_pos_order(self, lines, payments=None, customer=False, **kwargs):
        order = self._sync_orders([self._create_ui_order_data(lines, payments, customer, **kwargs)])
        order._compute_prices()
        return order

    def _sync_orders(self, order_data):
        """Sync the orders and return them, without the refunded orders that the sync also returns."""
        order_ids = [order['id'] for order in self.env['pos.order'].sync_from_ui(order_data)['pos.order']]
        uuids = {data['uuid'] for data in order_data}
        return self.env['pos.order'].browse(order_ids).exists().filtered(lambda order: order.uuid in uuids)

    def refund_pos_order(self, order, payment_method, amount):
        refund_action = order.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])

        if order.to_invoice:
            refund_order.to_invoice = True

        self.make_payment(refund_order, payment_method, amount)
        return refund_order

    def make_payment(self, order, payment_method, amount=None):
        """Pay the order with the payment wizard; without `amount`, the wizard computes it."""
        payment_context = {'active_id': order.id, 'active_ids': order.ids}
        payment_values = {'payment_method_id': payment_method.id}
        if amount is not None:
            payment_values['amount'] = amount
        return self.env['pos.make.payment'].with_context(**payment_context).create(payment_values).check()

    def compute_tax(self, product, price, qty=1, taxes=None, pos_config=None):
        config = pos_config or self.pos_config_usd
        if not taxes:
            taxes = product.taxes_id.filtered(lambda t: t.company_id.id == self.env.company.id)
        currency = config.currency_id
        res = taxes.compute_all(price, currency, qty, product=product)
        untax = res['total_excluded']
        return untax, sum(tax.get('amount', 0.0) for tax in res['taxes'])

    def _remove_on_payment_taxes(self):
        """ Call this when testing the res.config.settings with Form.
            The `on_payment` taxes need to be removed, otherwise, a warning will show in the log.
        """
        self.env['account.tax'].search([
            ('company_id', '=', self.env.company.id),
            ('tax_exigibility', '=', 'on_payment')
        ]).unlink()

    # TODO task-6603791: Replace this with create_pos_order
    def create_backend_pos_order(self, data):
        pos_config = data.get('pos_config', self.pos_config_usd)
        order_data = data.get('order_data', {})
        # Legacy backend callers supply a pricelist independently of the config:
        # align the config with that pricelist and a sale journal in its currency.
        pricelist = self.env['product.pricelist'].browse(order_data.get('pricelist_id'))
        if pricelist and pricelist.currency_id != pos_config.currency_id:
            sale_journal = self.env['account.journal'].search([
                ('type', '=', 'sale'),
                ('company_id', '=', pos_config.company_id.id),
                ('currency_id', '=', pricelist.currency_id.id),
            ], limit=1) or pos_config.journal_id.copy({'currency_id': pricelist.currency_id.id})
            pos_config.write({
                'journal_id': sale_journal.id,
                'pricelist_id': pricelist.id,
                'available_pricelist_ids': [Command.set(pricelist.ids)],
            })
        line_product_ids = [line_data['product_id'] for line_data in data.get('line_data', [])]
        product_by_id = {p.id: p for p in self.env['product.product'].browse(line_product_ids)}
        refund = False

        if not pos_config.current_session_id:
            pos_config.open_ui()

        order = self.env['pos.order'].create({
            'amount_total': 0,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'company_id': pos_config.company_id.id,
            'session_id': pos_config.current_session_id.id,
            'lines': [
                Command.create({
                    'price_unit': product_by_id[line_data['product_id']].lst_price,
                    'price_subtotal': product_by_id[line_data['product_id']].lst_price,
                    'tax_ids': [(6, 0, product_by_id[line_data['product_id']].taxes_id.ids)],
                    'price_subtotal_incl': 0,
                    **line_data,
                }) for line_data in data.get('line_data', [])
            ],
            **order_data,
        })

        # Re-trigger prices computation
        order.lines._onchange_amount_line_all()
        order._compute_prices()

        if data.get('payment_data'):
            payment_context = {"active_ids": order.ids, "active_id": order.id}
            for payment in data['payment_data']:
                make_payment = {'payment_method_id': payment['payment_method_id']}
                if payment.get('amount'):
                    make_payment['amount'] = payment['amount']
                order_payment = self.env['pos.make.payment'].with_context(**payment_context).create(make_payment)
                order_payment.with_context(**payment_context).check()

        if data.get('refund_data'):
            refund_action = order.refund()
            refund = self.env['pos.order'].browse(refund_action['res_id'])
            payment_context = {"active_ids": refund.ids, "active_id": refund.id}

            if data.get('order_data') and data['order_data'].get('to_invoice', False):
                refund.to_invoice = True

            for refund_data in data['refund_data']:
                make_refund = {'payment_method_id': refund_data['payment_method_id']}
                if refund_data.get('amount'):
                    make_refund['amount'] = refund_data['amount']
                refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create(make_refund)
                refund_payment.with_context(**payment_context).check()

        return order, refund

    def _get_loaded_product_ids(self, session):
        data = session.load_data()
        special_product = session.config_id._get_special_products().ids
        return [p['product_variant_ids'][0] for p in data['product.template']['records']
                if p['active'] and p['product_variant_ids'][0] not in special_product]


class PosHttpCommon(CommonPosTest, HttpCase):

    @classmethod
    def _get_main_company(cls):
        return cls.company_data['company']

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_users()
        main_company = cls._get_main_company()
        cls.http_pricelists.currency_id = main_company.currency_id

        cls.account_receivable = cls.pos_receivable_account
        cls.bank_pm.write({
            'receivable_account_id': False,
            'outstanding_account_id': cls.inbound_payment_method_line.payment_account_id.id,
        })
        cls.cash_pm.receivable_account_id = cls.account_receivable

        # The pen's surcharge is only used by HTTP product tours.
        cls.whiteboard_pen.attribute_line_ids.product_template_value_ids[0].price_extra = 2

        for product, price in [
            (cls.whiteboard_pen, 1.20), (cls.wall_shelf, 1.98), (cls.small_shelf, 2.83),
            (cls.magnetic_board, 1.98), (cls.monitor_stand, 3.19), (cls.desk_pad, 1.98),
            (cls.letter_tray, 4.80), (cls.desk_organizer, 5.10),
        ]:
            product.write({
                'list_price': price,
                'taxes_id': [Command.clear()],
            })

        # Dedicated taxes for the fiscal position tours: `cls.taxes` keeps its meaning.
        cls.tax_src = cls.env['account.tax'].create({
            'name': 'SRC',
            'amount': 10,
            'price_include_override': 'tax_excluded',
            'fiscal_position_ids': [Command.set(main_company.domestic_fiscal_position_id.ids)],
        })
        cls.tax_dst, cls.tax_dst2 = cls.env['account.tax'].create([{
            'name': name,
            'amount': amount,
            'price_include_override': 'tax_excluded',
            'fiscal_position_ids': [Command.set(cls.fiscal_position_pos.ids)],
            'original_tax_ids': [Command.set(cls.tax_src.ids)],
        } for name, amount in [('DST', 5), ('DST2', 10)]])
        cls.letter_tray.taxes_id = cls.tax_src

    def start_pos_tour(self, tour_name, login='pos_user', **kwargs):
        pos_config = kwargs.get('pos_config') or self.main_pos_config
        url = f'/pos/ui/{pos_config.id}'
        self.start_tour(url, tour_name, login=login, **kwargs)

    def get_method_additional_tags(self, test_method):
        additional_tags = super().get_method_additional_tags(test_method)
        method_source = inspect.getsource(test_method)
        if "self.start_pos_tour" in method_source:
            additional_tags.append("is_tour")
        return additional_tags

    # TODO task-6603791: Replace it with open_new_session & close_pos_session
    @contextmanager
    def with_new_session(self, config=None, user=None):
        config = config or self.main_pos_config
        # Open as the PoS user, but close as admin: closing may create the PoS journal.
        config.with_user(user or self.pos_user).open_ui()
        yield config.current_session_id
        self.close_pos_session(config=config)


class TestTaxCommonPOS(PosHttpCommon, TestTaxCommon):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Accounting tax scenarios expect cent rounding for the shared EUR currency.
        cls.other_currency.rounding = 0.01
        cls.partner_a.name = "AAAAAA"  # The POS only load the first 100 partners

    def create_base_line_product(self, base_line, **kwargs):
        return self.env['product.product'].create({
            **kwargs,
            'available_in_pos': True,
            'list_price': base_line['price_unit'],
            'taxes_id': [Command.set(base_line['tax_ids'].ids)],
            'pos_categ_ids': [Command.set(self.pos_desk_misc_test.ids)],
            'company_id': self.env.company.id,
        })

    def ensure_products_on_document(self, document, product_prefix):
        for i, base_line in enumerate(document['lines'], start=1):
            base_line['product_id'] = self.create_base_line_product(base_line, name=f'{product_prefix}_{i}')

    def assert_pos_order_totals(self, order, expected_values):
        expected_amounts = {}
        if 'tax_amount_currency' in expected_values:
            expected_amounts['amount_tax'] = expected_values['tax_amount_currency']
        if 'total_amount_currency' in expected_values:
            expected_amounts['amount_total'] = expected_values['total_amount_currency']
        self.assertRecordValues(order, [expected_amounts])

    def assert_pos_orders_and_invoices(self, tour, tests_with_orders):
        if self.main_pos_config.current_session_id:
            self.close_pos_session()

        self.start_pos_tour(tour)
        orders = self.env['pos.order'].search([('session_id', '=', self.main_pos_config.current_session_id.id)], limit=len(tests_with_orders))
        for index, (order, (test_code, _document, _soft_checking, _amount_type, _amount, expected_values)) in enumerate(zip(orders, tests_with_orders)):
            with self.subTest(test_code=test_code, index=index):
                self.assert_pos_order_totals(order, expected_values)
                if order.account_move:
                    self.assert_invoice_totals(order.account_move, expected_values)

        self.close_pos_session(cancel_drafts=True)


class PosReceiptCommon(CommonPosTest):
    """Shared receipt fixtures and comparison helpers."""

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.tax = cls.env['account.tax'].create({
            'name': 'Tax 25%',
            'amount': 25,
            'price_include_override': 'tax_included',
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })

        cls.category = cls.env['pos.category'].create({
            'name': 'Misc test',
        })

        cls.example_simple_product = cls.create_product_template(
            'Example Simple Product', 5.80,
            pos_categ_ids=cls.category.ids,
            tax_ids=cls.tax.ids,
            is_storable=False,
            weight=0.01,
            to_weight=True,
            company_id=cls.env.company.id,
        )

        cls.example_partner = cls.env['res.partner'].create({
            'name': 'Example Partner',
            'street': '123 Example St',
            'street2': 'Apt 4B',
            'city': 'Example City',
            'zip': '12345',
            'country_id': cls.env.ref('base.us').id,
            'email': 'example.partner@example.com',
        })

        cls.main_pos_config.write({
            'iface_available_categ_ids': [Command.set(cls.category.ids)],
            'limit_categories': True,
        })

        cls.key_to_skip = {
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
            return math.isclose(float(num1), float(num2))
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

    def compare_change_receipt_data(self, frontend, backend):
        for key, value in frontend.items():
            self.assertIn(key, backend, f"Key '{key}' not found in backend data")
            if isinstance(value, dict):
                self.compare_change_receipt_data(value, backend[key])
            else:
                self.assertEqual(value, backend[key], f"Mismatch on field '{key}': frontend='{value}' vs backend='{backend[key]}'")

    def _create_receipt_test_order(self, date_order, preset_time=False):
        preset = self.env['pos.preset'].create({
            'name': 'Online Order',
            'use_timing': True,
        })
        return self.create_pos_order(
            [[self.example_simple_product.product_variant_id]],
            state='draft',
            date_order=date_order,
            preset_id=preset.id,
            preset_time=preset_time,
        )

    def _get_preparation_extra_data(self, order):
        changes = order._generate_preparation_change_for_categories(set(self.category.ids))
        data = order._generate_preparation_receipt_data(changes)
        self.assertTrue(data, "the order has one new line, it must produce a ticket")
        return data[0]['extra_data']

    def _create_receipt_printer(self, **vals):
        return self.env['pos.printer'].create({
            'name': 'Receipt Printer',
            'printer_type': 'epson_epos',
            'printer_ip': '0.0.0.0',
            'use_type': 'receipt',
            **vals,
        })

    def _create_receipt_combo_order(self):
        product_b = self.create_pos_product('Combo Child B', 6.0, is_storable=False)
        product_c = self.create_pos_product('Combo Child C', 4.0, is_storable=False)
        combo = self.env['product.combo'].create({
            'name': 'Receipt Combo',
            'company_id': self.env.company.id,
            'combo_item_ids': [
                Command.create({'product_id': product.id})
                for product in (product_b, product_c)
            ],
        })
        combo_product = self.create_pos_product(
            'Receipt Combo Product', 10.0, type='combo', is_storable=False,
            combo_ids=[Command.link(combo.id)],
        )

        order = self.create_pos_order(
            [[combo_product, 1, 0, {'price_unit': 0}], [product_b], [product_c]],
            state='draft',
        )
        parent_line = order.lines.filtered(lambda l: l.product_id == combo_product)
        (order.lines - parent_line).write({'combo_parent_id': parent_line.id})
        return order, parent_line


# TODO task-6603791: Remove once all modules use `CommonPosTest` / `PosHttpCommon`.
class TestPoSCommon(CommonPosTest):
    """Deprecated: use `CommonPosTest`, or `PosHttpCommon` for tours.

    Compatibility layer that keeps the PoS tests of other modules running
    until they are migrated. `TestPointOfSaleHttpCommon` builds on it.

    To migrate a test:
    - replace `create_ui_order_data()` + `sync_from_ui()` by `create_orders()`
      or `create_pos_order()`
    - replace `create_backend_pos_order()` by `create_pos_order()`, then
      `refund_pos_order()` when the test refunds
    - replace `create_product()` by `create_pos_product()`
    """
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.basic_config = cls.pos_config_usd
        cls.other_currency_config = cls._create_other_currency_config()
        # TODO task-6603791: Remove this alias after all modules are migrated.
        cls.account_tax_return_journal = cls.company_data['default_journal_misc']
        cls.tax_received_account = cls.company_data['default_account_tax_sale']
        cls.sales_account = cls.company_data['default_account_revenue']
        cls.sale_account = cls.company.income_account_id

        # Legacy PoS users close sessions: prepare the session journal beforehand.
        cls.env['account.journal']._ensure_company_account_journal()

        cls.group_user._apply_group(cls.group_product_pricelist)

        cls.taxes = {**cls.taxes, **cls._create_taxes()}

    @classmethod
    def _create_other_currency_config(cls):
        other_pricelist = cls.env['product.pricelist'].create({
            'name': 'Public Pricelist Other',
            'currency_id': cls.other_currency.id,
        })
        return cls.env['pos.config'].create({
            'name': 'Shop Other',
            'journal_id': cls.other_sales_journal.id,
            'use_pricelist': True,
            'available_pricelist_ids': other_pricelist.ids,
            'pricelist_id': other_pricelist.id,
            'payment_method_ids': [Command.set((cls.cash_pm2 | cls.bank_pm2).ids)],
        })

    @classmethod
    def _create_taxes(cls):
        """Create the taxes the legacy tests were written for.

        tax7: 7%, excluded in product price
        tax8: 8%, excluded, affects the base of the subsequent taxes
        tax9: 9%, excluded
        tax10: 10%, included in product price
        tax21: 21%, included in product price
        tax_fixed006, tax_fixed012: fixed amounts, included, affecting the base of the subsequent taxes
        tax_group_7_10: group of tax7 and tax10
        """
        def create_tag(name):
            return cls.env['account.account.tag'].create({
                'name': name,
                'applicability': 'taxes',
                'country_id': cls.env.company.account_fiscal_country_id.id,
            })

        cls.tax_tag_invoice_base = create_tag('Invoice Base tag')
        cls.tax_tag_invoice_tax = create_tag('Invoice Tax tag')
        cls.tax_tag_refund_base = create_tag('Refund Base tag')
        cls.tax_tag_refund_tax = create_tag('Refund Tax tag')

        def repartition_lines(base_tag, tax_tag):
            return [
                Command.create({'repartition_type': 'base', 'tag_ids': [Command.set(base_tag.ids)]}),
                Command.create({
                    'repartition_type': 'tax',
                    'account_id': cls.tax_received_account.id,
                    'tag_ids': [Command.set(tax_tag.ids)],
                }),
            ]

        def create_tax(name, amount, amount_type='percent', price_include_override='tax_excluded', include_base_amount=False):
            return cls.env['account.tax'].create({
                'name': name,
                'amount': amount,
                'amount_type': amount_type,
                'price_include_override': price_include_override,
                'include_base_amount': include_base_amount,
                'invoice_repartition_line_ids': repartition_lines(cls.tax_tag_invoice_base, cls.tax_tag_invoice_tax),
                'refund_repartition_line_ids': repartition_lines(cls.tax_tag_refund_base, cls.tax_tag_refund_tax),
            })

        taxes = {
            'tax_fixed006': create_tax('Legacy Tax fixed amount 0.06', 0.06, 'fixed', 'tax_included', include_base_amount=True),
            'tax_fixed012': create_tax('Legacy Tax fixed amount 0.12', 0.12, 'fixed', 'tax_included', include_base_amount=True),
            'tax7': create_tax('Legacy Tax 7%', 7),
            'tax8': create_tax('Legacy Tax 8%', 8, include_base_amount=True),
            'tax9': create_tax('Legacy Tax 9%', 9),
            'tax10': create_tax('Legacy Tax 10%', 10, price_include_override='tax_included'),
            'tax21': create_tax('Legacy Tax 21%', 21, price_include_override='tax_included'),
        }
        taxes['tax_group_7_10'] = cls.env['account.tax'].create({
            'name': 'Legacy Tax 7+10%',
            'amount_type': 'group',
            'children_tax_ids': [Command.set((taxes['tax7'] | taxes['tax10']).ids)],
        })
        return taxes

    # TODO task-6603791: Remove after all modules pass the config explicitly.
    def open_new_session(self, opening_cash=0, config=None):
        session = super().open_new_session(opening_cash, config=config or self.config)
        self.currency = session.currency_id
        self.pricelist = session.config_id.pricelist_id
        return session

    # TODO task-6603791: Move these accounting helpers to CommonPosTest after all modules are migrated.
    def _run_test(self, args):
        pos_session = self._start_pos_session(args['payment_methods'], args.get('opening_cash', 0))
        orders_map = self._create_orders(args['orders'])
        if before_closing_cb := args.get('before_closing_cb'):
            before_closing_cb()
        self._check_invoice_journal_entries(pos_session, orders_map, expected_values=args['journal_entries_before_closing'])
        cash_payment_method = pos_session.payment_method_ids.filtered(lambda pm: pm.type == 'cash')[:1]
        total_cash_payment = sum(pos_session.order_ids.payment_ids.filtered(lambda payment: payment.payment_method_id == cash_payment_method).mapped('amount'))
        pos_session.close_session_from_ui({cash_payment_method.id: total_cash_payment})
        if after_closing_cb := args.get('after_closing_cb'):
            after_closing_cb()
        self._check_session_journal_entries(pos_session, expected_values=args['journal_entries_after_closing'])

    def _start_pos_session(self, payment_methods, opening_cash):
        self.config.write({'payment_method_ids': [Command.set(payment_methods.ids)]})
        pos_session = self.open_new_session(opening_cash, config=self.config)
        self.assertEqual(self.config.payment_method_ids.ids, pos_session.payment_method_ids.ids, msg='Payment methods in the config should be the same as the session.')
        return pos_session

    def _check_invoice_journal_entries(self, pos_session, orders_map, expected_values):
        """Checks the invoice, together with the payments, from each invoiced order."""
        currency_rounding = pos_session.currency_id.rounding

        for uid, order in orders_map.items():
            if not order.is_singly_invoiced:
                continue
            # allow not checking the invoice since pos is not creating the invoices
            if expected_values[uid].get('invoice'):
                self._assert_account_move(order.account_move, expected_values[uid]['invoice'])

            for pos_payment in order.payment_ids:
                if pos_payment.payment_method_id == self.pay_later_pm:
                    # Skip the pay later payments since there are no journal entries
                    # for them when invoicing.
                    continue

                # Match the pos_payment's journal entry to the list of payments
                # specified in the 'payments' field of the `_run_test` args.
                def predicate(args):
                    payment_method, amount = args
                    return payment_method == pos_payment.payment_method_id and float_is_zero(pos_payment.amount - amount, precision_rounding=currency_rounding)

                self._find_then_assert_values(pos_payment.account_move_id, expected_values[uid]['payments'], predicate)

    def _check_session_journal_entries(self, pos_session, expected_values):
        """Checks the journal entries after closing the session excluding entries checked in `_check_invoice_journal_entries`."""
        currency_rounding = pos_session.currency_id.rounding
        self._assert_account_move(pos_session.sale_move_ids, expected_values['session_journal_entry'])
        for statement_line in pos_session.bank_statement_line_ids:
            def statement_line_predicate(args):
                return float_is_zero(statement_line.amount - args[0], precision_rounding=currency_rounding)
            self._find_then_assert_values(statement_line.move_id, expected_values['cash_statement'], statement_line_predicate)

    def _find_then_assert_values(self, account_move, source_of_expected_vals, predicate):
        expected_move_vals = next(move_vals for args, move_vals in source_of_expected_vals if predicate(args))
        self._assert_account_move(account_move, expected_move_vals)

    def _assert_account_move(self, account_move, expected_account_move_vals):
        if not expected_account_move_vals:
            # if the expected_account_move_vals is falsy, the account_move should be falsy.
            self.assertFalse(account_move)
            return

        # We allow partial checks of the lines of the account move if `line_ids_predicate` is specified.
        # This means that only those that satisfy the predicate are compared to the expected account move line_ids.
        line_ids_predicate = expected_account_move_vals.pop('line_ids_predicate', lambda _: True)
        line_ids = expected_account_move_vals.pop('line_ids')
        reconciliation_statuses = []
        for line in line_ids:
            if line.pop('partially_reconciled', False) is True:
                reconciliation_statuses.append('partially_reconciled')
            else:
                reconciliation_statuses.append('fully_reconciled' if line.get('reconciled') else 'not_reconciled')
        account_move_line_ids = account_move.line_ids.filtered(line_ids_predicate)
        self.assertRecordValues(account_move_line_ids, line_ids)
        self.assertRecordValues(account_move, [expected_account_move_vals])

        # See 'account_move_line._compute_amount_residual' for more explanation
        for line, reconciliation_status in zip(account_move_line_ids, reconciliation_statuses):
            if reconciliation_status == 'fully_reconciled':
                if line.matching_number:
                    self.assertTrue(line.full_reconcile_id)
                self.assertAlmostEqual(line.amount_residual, 0)
            elif reconciliation_status == 'partially_reconciled':
                self.assertFalse(line.full_reconcile_id)
                if line.reconciled:
                    self.assertAlmostEqual(line.amount_residual, 0)
                else:
                    self.assertGreater(abs(line.amount_residual), 0)
            else:
                self.assertFalse(line.full_reconcile_id)
                self.assertFalse(line.reconciled)

    # TODO task-6603791: Remove this compatibility helper after all modules are migrated.
    def create_ui_order_data(self, pos_order_lines_ui_args, pos_order_ui_args=None, customer=False, is_invoiced=False, payments=None, uuid=None):
        order_args = {'to_invoice': is_invoiced, **(pos_order_ui_args or {})}
        if uuid:
            order_args['uuid'] = uuid

        lines = []
        for line in pos_order_lines_ui_args:
            if isinstance(line, dict):
                line_args = dict(line)
                lines.append((
                    line_args.pop('product'), line_args.pop('quantity'),
                    line_args.pop('discount', 0.0), line_args,
                ))
            else:
                lines.append(line)

        order_data = self._create_ui_order_data(lines, payments, customer, self.config, **order_args)
        total_included = total_excluded = 0.0
        for line in order_data['lines']:
            values = line[2]
            sign = -1 if (values['price_unit'] < 0) ^ (values['qty'] < 0) else 1
            total_included += sign * values['price_subtotal_incl']
            total_excluded += sign * values['price_subtotal']

        for payment in order_data['payment_ids']:
            payment[2].setdefault('name', fields.Datetime.now())

        if payments is None and order_data['payment_ids']:
            cash_pm = self.config._get_cash_payment_method()
            if not cash_pm:
                raise Exception('There should be a cash payment method set in the pos.config.')
            order_data['payment_ids'][0][2].update({
                'payment_method_id': cash_pm.id,
                'amount': total_included,
            })

        order_data.update({
            'amount_paid': sum(payment[2]['amount'] for payment in order_data['payment_ids']),
            'amount_total': total_included,
            'amount_tax': total_included - total_excluded,
            **order_args,
        })
        return order_data

    def _create_orders(self, order_data_params):
        '''Returns a dict mapping uuid to its created pos.order record.'''
        result = {}
        order_data = [self.create_ui_order_data(**params) for params in order_data_params]
        order_ids = [order['id'] for order in self.env['pos.order'].sync_from_ui(order_data)['pos.order']]
        for order_id in self.env["pos.order"].browse(order_ids):
            result[order_id.uuid] = order_id
        return result

    @classmethod
    def create_product(cls, name, category, lst_price, standard_price=None, tax_ids=(), sale_account=None):
        product = cls.create_pos_product(
            name,
            lst_price,
            tax_ids,
            categ_id=category.id,
            standard_price=standard_price or 0.0
        )
        if sale_account:
            product.property_account_income_id = sale_account
        return product


# TODO task-6603791: Remove usage of `archive_products` from other `setUpClass` (use the existing products)
def archive_products(env):
    # Archive all existing product to avoid noise during the tours
    all_pos_product = env['product.template'].search([('available_in_pos', '=', True)])
    all_pos_product._write({'active': False})
