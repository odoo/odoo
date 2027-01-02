# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests import tagged
from odoo.tools import BinaryBytes

from odoo.addons.point_of_sale.tests.common import PosHttpCommon, PosReceiptCommon


@tagged('post_install', '-at_install')
class TestPosReceiptHttp(PosReceiptCommon, PosHttpCommon):
    """Compare receipt data produced by the frontend and backend."""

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
        run_tour_and_compare()
        self.close_pos_session()

        self.main_pos_config.iface_tax_included = "subtotal"
        self.main_pos_config.with_user(self.pos_user).open_ui()
        run_tour_and_compare()

        logo_image = data['backend_data']['image']['logo']
        self.assertTrue(logo_image.startswith('data:image/svg+xml;base64,'))

    def test_change_receipt_data(self):
        printer = self._create_receipt_printer(
            name='Printer',
            use_type='preparation',
            product_categories_ids=[Command.set(self.env['pos.category'].search([]).ids)],
        )
        self.main_pos_config.write({
            'preparation_printer_ids': [Command.link(printer.id)],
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


@tagged('post_install', '-at_install')
class TestPosReceipt(PosReceiptCommon):
    """Receipt generation and preparation ticket tests without a browser."""

    def _get_service_fee_receipt_info(self, service_fee_type):
        preset = self.env['pos.preset'].create({
            'name': 'Service fee preset',
            'service_fee': True,
            'service_fee_type': service_fee_type,
            'service_fee_amount': 0.1 if service_fee_type == 'percent' else 2,
            'service_fee_based_on': 'pre_discount',
        })
        product = self.example_simple_product.product_variant_id
        fee_product = preset.service_fee_product_id
        fee_amount = 0.58 if service_fee_type == 'percent' else 2
        order = self.create_pos_order(
            [[product], [fee_product, 1, 0, {'price_unit': fee_amount}]],
            state='draft',
            preset_id=preset.id,
        )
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
        order = self.create_pos_order(
            [[combo_product, 2, 0, {'price_unit': 0}], [product_b, 2], [product_c, 2]],
            state='draft',
        )
        order.lines.filtered(lambda l: l.product_id != combo_product).combo_parent_id = (
            order.lines.filtered(lambda l: l.product_id == combo_product)
        )
        parent_data = order._order_receipt_generate_line_data()[0]
        self.assertEqual(parent_data['unit_price'], order._order_receipt_format_currency(8))  # (2 * 5 + 2 * 3) / 2
        self.assertEqual(parent_data['child_combo_lines'], ['2 Product B', '2 Product C'])

    def test_split_per_product_preserves_combo_children(self):
        """Test that split_per_product keeps combo parent + children on the same ticket."""
        category_a = self.env['pos.category'].create({'name': 'Category A'})
        category_b = self.env['pos.category'].create({'name': 'Category B'})

        product_a = self.create_pos_product(
            'Product A', 10.0, is_storable=False,
            pos_categ_ids=[Command.set(category_a.ids)],
        )
        product_b = self.create_pos_product(
            'Product B', 5.0, is_storable=False,
            pos_categ_ids=[Command.set(category_b.ids)],
        )
        product_c = self.create_pos_product(
            'Product C', 3.0, is_storable=False,
            pos_categ_ids=[Command.set(category_b.ids)],
        )
        combo = self.env['product.combo'].create({
            'name': 'Test Combo',
            'company_id': self.env.company.id,
            'combo_item_ids': [
                Command.create({'product_id': product.id})
                for product in (product_b, product_c)
            ],
        })
        combo_product = self.create_pos_product(
            'Combo Product', 15.0, type='combo', is_storable=False,
            combo_ids=[Command.set(combo.ids)],
        )

        printer = self._create_receipt_printer(
            name='Split Printer',
            use_type='preparation',
            product_categories_ids=[Command.set(self.env['pos.category'].search([]).ids)],
            is_split_per_product=True,
        )
        self.main_pos_config.write({
            'preparation_printer_ids': [Command.link(printer.id)],
        })

        order = self.create_pos_order(
            [[product, 2] for product in (combo_product, product_b, product_c, product_a)],
            state='draft',
        )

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

        order = self.create_pos_order(
            [(product, 1) for product in [lemonade, napkins, burger_menu, cheeseburger, cola, fries]],
            state='draft',
        )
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
        self._setup_combo_product()
        self.weighted_product = self.create_product_template(
            'Weighted Product', 4.20,
            pos_categ_ids=self.category.ids,
            tax_ids=self.tax.ids,
            is_storable=False,
            uom_id=self.env.ref('uom.product_uom_kgm').id,
            company_id=self.env.company.id,
        )
        order = self.create_pos_order(
            [
                [self.example_simple_product.product_variant_id, 2],
                [self.weighted_product.product_variant_id, 2.5],
                [self.office_combo],
            ],
            state='draft',
        )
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
        self.pos_config_usd.iface_printbill = False
        order = self.create_pos_order([[self.example_simple_product.product_variant_id]], state='draft')
        self.assertEqual(order.state, 'draft')
        self.assertFalse(order.order_receipt_generate_data()['image']['order_qr_code'])

        self.pos_config_usd.iface_printbill = True
        self.assertTrue(order.order_receipt_generate_data()['image']['order_qr_code'].startswith('data:image/png;base64,'))
        self.assertIn('order-qr-code', str(order.order_receipt_generate_html()))

        order.state = 'paid'
        self.assertFalse(order.order_receipt_generate_data()['image']['order_qr_code'])

    def test_change_receipt_times_use_shop_timezone(self):
        """
        Preparation ticket times must use the shop timezone, not the acting user's,
        since backend users (public user, OdooBot, self ordering user) may have no tz.
        """
        self.env.company.tz = 'Europe/Brussels'  # UTC+2
        public_user = self.env.ref('base.public_user')
        self.assertFalse(public_user.tz, "the public user carries no timezone")

        self.open_new_session()
        with freeze_time('2026-08-27 11:16:53'):
            order = self._create_receipt_test_order('2026-08-27 11:16:53', '2026-08-27 16:15:00')
            extra_data = self._get_preparation_extra_data(order.with_user(public_user).sudo())

        self.assertEqual(extra_data['time'], '13:16', "13:16 in Brussels, not 11:16 in UTC")
        self.assertEqual(extra_data['preset_time'], '06:15 PM', "18:15 in Brussels, not 16:15 in UTC")

    def test_change_receipt_prints_order_notes(self):
        self.open_new_session()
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
        self.open_new_session()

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

    def test_receipt_print_data_without_printer(self):
        """
        Without a receipt printer, the backend can only use the browser printing flow.
        """
        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]], state='draft',
        )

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

        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]], state='draft',
        )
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
        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]], state='draft',
        )
        self.assertIn('<epos-print', order._order_receipt_generate_for_format('epos', 576, 22))
        self.assertTrue(
            base64.b64decode(order._order_receipt_generate_for_format('image', 576, 22)),
            "An IoT box expects the receipt as a base64 image",
        )

    def test_receipt_paper_style(self):
        """
        The receipt is rendered for the paper size and the DPI of the printer it is sent to.
        """
        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]], state='draft',
        )
        printers = self._create_receipt_printer(name='58mm', paper_size='58')
        printers += self._create_receipt_printer(name='80mm', printer_dpi='180')
        printers += self._create_receipt_printer(name='80mm bis', printer_dpi='180')
        printers += self._create_receipt_printer(name='40mm', paper_size='40')
        printers += self._create_receipt_printer(name='Impact', paper_size='76')
        self.main_pos_config.receipt_printer_ids = [Command.set(printers.ids)]

        rendered = {}

        def generate_image(order, basic_receipt=False, width=500, height=0, printer_style=False):
            self.assertNotIn(width, rendered, "Printers with the same paper size and DPI share their receipt")
            rendered[width] = str(printer_style)
            return False

        with patch.object(self.env.registry['pos.order'], 'order_receipt_generate_image', generate_image):
            order.get_receipt_print_data()

        font_sizes = {512: 22, 384: 22, 280: 14, 200: 12}
        self.assertEqual(rendered.keys(), font_sizes.keys())
        for width, font_size in font_sizes.items():
            self.assertIn(f'width: {width}px !important; font-size: {font_size}px', rendered[width])

        # Changing the paper size resets the DPI
        printer = printers[1]
        for paper_size, printer_dpi in (('58', '203'), ('76', '80')):
            printer.paper_size = paper_size
            self.assertEqual(printer.printer_dpi, printer_dpi, f"Wrong DPI after switching to {paper_size}mm")

    def test_receipt_line_name_uses_full_product_name(self):
        """
        Orders printed from the server (e.g. self-order) must show the line's
        attribute values, like the receipts generated by the POS frontend.
        """
        product = self.example_simple_product.product_variant_id
        order = self.create_pos_order(
            [
                (product, 1, 0, {'full_product_name': f"{product.name} (40)", 'extra_tax_data': {'discount_value': 40}}),
                (product, 1),
            ],
            state='draft',
        )
        names = [line['product_data']['display_name'] for line in order._order_receipt_generate_line_data()]
        self.assertEqual(names, [f"{product.name} (40)", product.display_name])

    def test_change_receipt_customer_info_with_preset_and_partner(self):
        """
        A delivery/takeout preset order's preparation ticket carries the customer's
        address, phone and email so kitchen/delivery staff have what they need.
        """
        self.open_new_session()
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
        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]],
            customer=self.example_partner,
            state='draft',
        )

        self.assertFalse(self._get_preparation_extra_data(order)['customer'])

    def test_change_receipt_no_customer_info_when_preset_partner_has_no_details(self):
        """
        A preset order without any contact details on file must not show an empty
        customer section on the prep ticket.
        """
        self.open_new_session()
        order = self._create_receipt_test_order('2026-08-27 11:16:53')

        self.assertFalse(self._get_preparation_extra_data(order)['customer'])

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
        order = self.create_pos_order(
            [[self.example_simple_product.product_variant_id]],
            customer=self.example_partner,
            state='draft',
            preset_id=preset.id,
        )
        receipt_html = order.order_receipt_generate_html()
        self.assertIn('123 Example St', receipt_html)
        self.assertIn('Apt 4B', receipt_html)

    def test_receipt_change_shown_once_and_formatted(self):
        session = self.open_new_session(config=self.main_pos_config)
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
        product_labelled = self.create_pos_product('Labelled Product', 100, tax_labelled.ids)
        product_unlabelled = self.create_pos_product('Unlabelled Product', 100, tax_unlabelled.ids)

        def get_receipt(**order_values):
            order = self.create_pos_order([(product_labelled,), (product_unlabelled,)], map_taxes=False, **order_values)
            data = order.order_receipt_generate_data()
            html = self.env['ir.qweb']._render('point_of_sale.pos_order_receipt', data)
            return data, html

        data, html = get_receipt()
        self.assertIn('Label 15', html)
        self.assertEqual([line['tax_group_labels'] for line in data['lines']], ['Label 15', ''])
        self.assertEqual(
            {tax['name']: tax['label'] for tax in data['extra_data']['prices']['taxes']},
            {'Tax Group 10%': False, 'Tax Group 15%': 'Label 15'},
        )
        self.assertNotIn('()', html)

        # The label of the tax mapped by the fiscal position is printed, not the original one
        data, html = get_receipt(fiscal_position_id=fiscal_position.id)
        self.assertIn('Label 5', html)
        self.assertEqual([line['tax_group_labels'] for line in data['lines']], ['Label 5', ''])
        self.assertNotIn('Label 15', html)


# Deprecated alias: build on `PosReceiptCommon` of `common.py`, with `PosHttpCommon` for the tours.
# TODO task-6603791: Remove once all modules have migrated.
class TestPosOrderReceipt(TestPosReceiptHttp):
    pass
