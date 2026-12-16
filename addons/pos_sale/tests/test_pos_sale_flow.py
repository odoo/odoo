# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import format_date
from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon
import uuid


class TestPoSSale(TestPointOfSaleHttpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pos_user.write({
            'group_ids': [
                (4, cls.env.ref('sales_team.group_sale_salesman_all_leads').id),
            ]
        })

    @classmethod
    def get_default_groups(cls):
        groups = super().get_default_groups()
        return groups | cls.quick_ref('sales_team.group_sale_salesman_all_leads')

    def test_settle_order_with_incompatible_partner(self):
        """ If the partner of the sale order is not compatible with the current pos order,
            then a new pos order should be to settle the newly selected sale order.
        """

        product1 = self.env['product.product'].create({
            'name': 'product1',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10,
            'taxes_id': [Command.clear()],
        })
        product2 = self.env['product.product'].create({
            'name': 'product2',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 11,
            'taxes_id': [Command.clear()],
        })
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner 1'})
        partner_2 = self.env['res.partner'].create({'name': 'Test Partner 2'})
        self.env['sale.order'].sudo().create({
            'partner_id': partner_1.id,
            'partner_shipping_id': partner_2.id,
            'order_line': [(0, 0, {'product_id': product1.id})],
        })
        self.env['sale.order'].sudo().create({
            'partner_id': partner_1.id,
            'partner_shipping_id': partner_1.id,
            'order_line': [(0, 0, {'product_id': product2.id})],
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderIncompatiblePartner', login="accountman")

    def test_downpayment_refund(self):
        #create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })
        sale_order.action_confirm()
        #set downpayment product in pos config
        self.downpayment_product = self.env['product.product'].create({
            'name': 'Down Payment',
            'available_in_pos': True,
            'type': 'service',
        })
        self.main_pos_config.write({
            'down_payment_product_id': self.downpayment_product.id,
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosRefundDownpayment', login="accountman")
        self.assertEqual(len(sale_order.order_line), 3)
        self.assertEqual(sale_order.order_line[2].qty_invoiced, 0)
        self.assertEqual(sale_order.order_line[2].price_unit, 0)
        self.assertEqual(sale_order.amount_invoiced, 0)
        payment = self.env['sale.advance.payment.inv'].with_context(
            active_model='sale.order',
            active_ids=sale_order.ids,
            active_id=sale_order.id,
        ).create({
            'advance_payment_method': 'delivered',
        })
        payment.create_invoices()
        self.assertEqual(sale_order.invoice_ids.amount_untaxed, 100)

    def test_pos_not_groupable_product(self):
        #Create a UoM Category that is not pos_groupable
        uom = self.env['uom.uom'].create({
            'name': 'Test',
        })
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'uom_id': uom.id,
        })
        #create a sale order with product_a
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 3.5,
                'price_unit': 8,  # manually set a different price than the lst_price
                'discount': 10,
            })],
        })
        self.assertEqual(sale_order.amount_total, 28.98)  # 3.5 * 8 * 1.15 * 90%
        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderNotGroupable', login="accountman")

    def test_customer_notes(self):
        """This test create an order and settle it in the PoS. It also uses multistep delivery
            and we need to make sure that all the picking are cancelled if the order is fully delivered.
        """

        #create a sale order with 2 customer notes
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'note': 'Customer note 1',
            'order_line': [(0, 0, {
                'product_id': self.whiteboard_pen.product_variant_id.id,
                'name': self.whiteboard_pen.name,
                'product_uom_qty': 1,
                'price_unit': self.whiteboard_pen.product_variant_id.lst_price,
            }), (0, 0, {
                'name': 'Customer note 2',
                'display_type': 'line_note',
            }), (0, 0, {
                'name': 'Customer note 3',
                'display_type': 'line_note',
            })],
        })

        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('PosSettleOrderWithNote', login="accountman")

    def test_order_sales_count(self):
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner'})
        order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner_1.id,
            'pricelist_id': partner_1.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.desk_pad.product_variant_id.id,
                'price_unit': self.desk_pad.product_variant_id.lst_price,
                'discount': 0.0,
                'qty': 1.0,
                'tax_ids': [],
                'price_subtotal': self.desk_pad.product_variant_id.lst_price,
                'price_subtotal_incl': self.desk_pad.product_variant_id.lst_price,
            })],
            'amount_total': self.desk_pad.product_variant_id.lst_price,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })
        payment_context = {"active_ids": order.ids, "active_id": order.id}
        order_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': order.amount_total,
            'payment_method_id': current_session.payment_method_ids[0].id,
        })
        order_payment.with_context(**payment_context).check()

        current_session.close_session_from_ui()
        self.env.flush_all()
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        self.assertEqual(self.desk_pad.sales_count, 1)

    def test_untaxed_invoiced_amount(self):
        """Make sure that orders invoiced in the pos gets their untaxed invoiced
           amount updated accordingly"""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'session_id': current_session.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
            }

        self.env['pos.order'].sync_from_ui([pos_order])
        self.assertEqual(sale_order.order_line[0].untaxed_amount_invoiced, 10, "Untaxed invoiced amount should be 10")
        self.assertEqual(sale_order.order_line[1].untaxed_amount_invoiced, 0, "Untaxed invoiced amount should be 0")

    def test_order_does_not_remain_in_list(self):
        """Verify that a paid order doesn't remain in the orders list"""

        # Create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.whiteboard_pen.product_variant_id.id,
                'name': self.whiteboard_pen.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })

        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosOrderDoesNotRemainInList', login="accountman")

    def test_settle_draft_order_service_product(self):
        """
        Checks that, when settling a draft order (quotation), the quantity set on the corresponding
        PoS order, for service products, is set correctly.
        """

        product_a = self.env['product.product'].create({
            'name': 'Test service product',
            'available_in_pos': True,
            'type': 'service',
            'invoice_policy': 'order',
            'lst_price': 50.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })

        self.assertEqual(sale_order.state, 'draft')

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleDraftOrder', login="accountman")
        self.assertEqual(sale_order.state, 'sale')

    def test_settle_order_change_customer(self):
        """
        When settling an order, the price set on the sol shouldn't reset to
        the sale price of the product when changing customer.
        """
        self.product_a.lst_price = 150
        self.product_a.taxes_id = None
        self.product_a.available_in_pos = True
        self.product_a.name = 'Product A'
        self.env['res.partner'].create({'name': 'A Test Partner AAA'})
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleCustomPrice', login="accountman")

    def test_so_with_downpayment(self):
        self.product_a.available_in_pos = True
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 10.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.env['sale.advance.payment.inv'].sudo().create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 20,
            'sale_order_ids': so.ids,
        }).create_invoices()
        # Invoice the delivered part from the down payment
        down_payment_invoices = so.invoice_ids
        down_payment_invoices.action_post()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.down_payment_product_id.write({'active': True})
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSSaleOrderWithDownpayment', login="accountman")

    def test_downpayment_with_taxed_product(self):
        tax_1 = self.env['account.tax'].create({
            'name': '10',
            'amount': 10,
        })

        tax_2 = self.env['account.tax'].create({
            'name': '5 incl',
            'amount': 5,
            'price_include_override': 'tax_included',
        })

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [tax_1.id],
        })

        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
            'taxes_id': [tax_2.id],
        })

        product_c = self.env['product.product'].create({
            'name': 'Product C',
            'available_in_pos': True,
            'lst_price': 15.0,
            'taxes_id': [],
        })
        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            }), (0, 0, {
                'product_id': product_b.id,
                'name': product_b.name,
                'product_uom_qty': 1,
                'price_unit': product_b.lst_price,
            }), (0, 0, {
                'product_id': product_c.id,
                'name': product_c.name,
                'product_uom_qty': 1,
                'price_unit': product_c.lst_price,
            })],
        })
        sale_order.action_confirm()

        self.downpayment_product = self.env['product.product'].create({
            'name': 'Down Payment',
            'available_in_pos': True,
            'type': 'service',
            'taxes_id': [],
        })
        self.main_pos_config.write({
            'down_payment_product_id': self.downpayment_product.id,
        })
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSDownPaymentLinesPerTax', login="accountman")

        # We check the content of the invoice to make sure Product A/B/C only appears only once
        legal_documents = self.env['pos.order'].search([]).account_move._get_invoice_legal_documents('pdf', allow_fallback=True)
        self.assertEqual(len(legal_documents), 1)
        invoice_pdf_content = legal_documents[0]['content'].decode()
        self.assertEqual(invoice_pdf_content.count('Down Payment of 20%'), 3)

        downpayment_lines = sale_order.order_line.filtered(lambda l: l.product_id == self.downpayment_product)
        self.assertEqual(len(downpayment_lines), 3)
        for order_line in downpayment_lines:
            order_line = order_line.with_context(lang=partner_test.lang)
            self.assertIn(format_date(order_line.env, order_line.order_id.date_order), order_line.name)

    def test_settle_so_with_non_pos_groupable_uom(self):
        """
        For products with a non-groupable PoS UoM (e.g., Kg), ensure that when a SO
        uses another UoM (e.g., g), the PoS correctly displays the quantity converted
        back to the original UoM.
        """
        self.component_kg = self.env['product.product'].create({
            'name': 'Pomme de Terre',
            'is_storable': True,
            'available_in_pos': True,
            'taxes_id': False,
            'lst_price': 10.0,
            'uom_id': self.env.ref('uom.product_uom_kgm').id,
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': self.component_kg.id,
                'name': self.component_kg.name,
                'product_uom_qty': 500,
                'product_uom_id': self.env.ref('uom.product_uom_gram').id,
                'price_unit': 0.01,
            })],
        })
        sale_order.action_confirm()

        self.start_pos_tour('test_settle_so_with_non_pos_groupable_uom')

    def test_settle_so_price_unit_not_rounded(self):
        lang = self.env['res.lang'].search([('code', '=', self.pos_user.lang)])
        lang.write({'thousands_sep': '.', 'decimal_point': ','})
        product = self.env['product.product'].create({
            'name': 'Cable',
            'available_in_pos': True,
            'taxes_id': False,
            'lst_price': 0.1838,
        })
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 100,
                'price_unit': 0.1838,
                'discount': 10,
            })],
        })
        self.assertEqual(sale_order.amount_total, 16.54)
        self.start_pos_tour('test_settle_so_price_unit_not_rounded')

    def test_settle_so_with_pos_downpayment(self):
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        # Apply 10% down payment
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSApplyDownpayment', login="accountman")

        invoice = so._create_invoices(final=True)
        invoice.action_post()
        self.assertEqual(invoice.amount_total, 90)

    def test_downpayment_invoice_line_name(self):
        """When a down payment is invoiced straight from the POS, the invoice is
        generated inside super().sync_from_ui, before the down-payment POS line
        gets linked to a sale order line. At that point sale_order_line_id is
        empty, so the invoice line name must not fall back to False (a False name
        breaks the UBL/e-invoice export)."""
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()

        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_pos_tour('PoSApplyDownpaymentInvoice')

        pos_order = so.pos_order_line_ids.order_id
        invoice_line = pos_order.account_move.invoice_line_ids.filtered(
            lambda l: l.product_id == self.main_pos_config.down_payment_product_id)
        self.assertTrue(invoice_line, "The down payment should have been invoiced")
        self.assertTrue(invoice_line.name, "The down-payment invoice line must have a name")

    def test_order_sale_team(self):
        self.env['product.product'].create({
            'name': 'Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': False,
        })
        sale_team = self.env['crm.team'].create({'name': 'Test team'})
        self.main_pos_config.write({'crm_team_id': sale_team})
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSaleTeam', login="accountman")
        order = self.env['pos.order'].search([])
        self.assertEqual(len(order), 1)
        self.assertEqual(order.crm_team_id, sale_team)

    def test_show_orders_for_pos_currency_only(self):
        currency = self.env['res.currency'].create({
            'name': 'C',
            'symbol': 'C',
            'rounding': 0.01,
            'currency_unit_label': 'Curr',
            'rate': 1,
        })
        pricelist = self.env['product.pricelist'].create({
            'name': 'Pricelist Different Currency',
            'currency_id': currency.id,
        })
        product = self.env['product.product'].create({
            'name': 'Product',
            'available_in_pos': True,
            'lst_price': 10,
            'taxes_id': False,
        })
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.name,
                'product_uom_qty': 4,
                'price_unit': product.lst_price,
            })],
            'pricelist_id': pricelist.id
        })
        sale_order.action_confirm()
        self.main_pos_config.with_user(self.pos_admin).open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosOrdersListDifferentCurrency', login="pos_admin")

    def test_downpayment_amount_to_invoice(self):
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': [],
        })
        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PoSDownPaymentAmount', login="accountman")
        self.assertEqual(sale_order.amount_to_invoice, 80.0, "Downpayment amount not considered!")
        self.assertEqual(sale_order.amount_invoiced, 20.0, "Downpayment amount not considered!")

        self.assertEqual(sale_order.order_line[2].price_unit, 20)

        # Update delivered quantity of SO line
        sale_order.order_line[0].write({'qty_delivered': 1.0})

        # Let's do the invoice for the remaining amount
        self.env['sale.advance.payment.inv'].sudo().with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({}).create_invoices()

        # Confirm all invoices
        sale_order.invoice_ids.action_post()
        self.assertEqual(sale_order.order_line[2].price_unit, 20)

    def test_pos_sale_warnings(self):
        self.env['res.partner'].create([
            {'name': 'A Test Customer 1', 'sale_warn_msg': 'Highly infectious disease'},
            {'name': 'A Test Customer 2', 'sale_warn_msg': 'Cannot afford our services'}
        ])
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSaleWarning', login="accountman")

    def test_downpayment_invoice(self):
        """This test check that users that don't have the pos user group can invoice downpayments"""
        self.env['res.partner'].create({'name': 'Test Partner AAA'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        self.env['sale.advance.payment.inv'].sudo().with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 100,
        }).create_invoices()

        selected_groups = self.user.group_ids
        self.user.group_ids = self.env.ref('account.group_account_manager') + self.env.ref('sales_team.group_sale_salesman_all_leads')

        downpayment_line = sale_order.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        downpayment_invoice = downpayment_line.order_id.order_line.invoice_lines.move_id
        downpayment_invoice.action_post()
        self.user.group_ids = selected_groups
        self.assertEqual(downpayment_line.price_unit, 100)

    def test_downpayment_invoice_link(self):
        # Test to check if the final invoice generated from an SO is correctly linked to the downpayment invoice.

        tax = self.env['account.tax'].create({
            'name': 'Base Tax',
            'amount': 15,
        })
        customer = self.env['res.partner'].create({'name': 'Test Partner A'})
        sale_orders = self.env['sale.order'].create([{
            'partner_id': customer.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 100,
                'tax_ids': [tax.id],
            })],
        } for _ in range(2)])

        sale_orders.action_confirm()

        # CASE 1: downpayment generated in POS, invoice settled in backend
        sale_order = sale_orders[1]
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_pos_tour('PoSApplyDownpaymentInvoice')

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        self.env['sale.advance.payment.inv'].with_context({
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }).create({}).create_invoices()

        final_invoice_downpayment_line = sale_order.invoice_ids.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )

        final_invoice_downpayment_line.move_id.action_post()
        self.assertEqual(sale_order.amount_to_invoice, 0.0)

        # CASE 2: downpayment generated in POS, invoice settled in POS
        sale_order = sale_orders[0]
        self.start_pos_tour('PoSApplyDownpaymentInvoice2')

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        self.start_pos_tour('PosSettleAndInvoiceOrder2')

        final_invoice_downpayment_line = sale_order.pos_order_line_ids[-1].order_id.account_move.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )
        for line in downpayment_invoice.invoice_line_ids.filtered(self.main_pos_config.down_payment_product_id.id == "product_id"):
            self.assertTrue(line.is_downpayment)

    def test_draft_pos_order_linked_sale_order(self):
        """This test create an order and settle it in the PoS. It will let the PoS order in draft state.
           As the order is still in draft state it shouldn't have impact on invoiced qty of the linked sale order.
        """

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner BBB'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'PosSettleOrder5', login="accountman")
        self.assertEqual(sale_order.order_line.qty_invoiced, 0)
        self.assertEqual(sale_order.order_line.qty_delivered, 0)

    def test_edit_invoice_with_pos_order(self):
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        partner_1 = self.env['res.partner'].create({'name': 'Test Partner'})

        pos_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': current_session.id,
            'partner_id': partner_1.id,
            'pricelist_id': partner_1.property_product_pricelist.id,
            'lines': [(0, 0, {
                'name': "OL/0001",
                'product_id': self.desk_pad.product_variant_id.id,
                'price_unit': self.desk_pad.product_variant_id.lst_price,
                'discount': 0.0,
                'qty': 1.0,
                'tax_ids': [],
                'price_subtotal': self.desk_pad.product_variant_id.lst_price,
                'price_subtotal_incl': self.desk_pad.product_variant_id.lst_price,
            })],
            'amount_total': self.desk_pad.product_variant_id.lst_price,
            'amount_tax': 0.0,
            'amount_paid': 0.0,
            'amount_return': 0.0,
        })

        # generate an invoice for pos order
        res = pos_order.action_pos_order_invoice()
        self.assertIn('res_id', res, "Invoice should be created")
        self.assertEqual(res['res_id'], pos_order.account_move.id)

        invoice = pos_order.account_move
        self.assertEqual(invoice.state, 'posted')

        # when clicking on draft button, it must keep posted because if the pos is open
        # we cannot cancel the invoice.
        invoice.button_draft()
        self.assertEqual(invoice.state, 'posted')

    def test_pos_order_and_invoice_amounts(self):
        payment_term = self.env['account.payment.term'].create({
            'name': "early_payment_term",
            'discount_percentage': 10,
            'discount_days': 10,
            'early_discount': True,
            'early_pay_discount_computation': 'mixed',
            'line_ids': [Command.create({
                'value': 'percent',
                'nb_days': 0,
                'value_amount': 100,
            })]
        })
        partner_test = self.env['res.partner'].create({
            'name': 'AAA - Test Partner invoice',
            'property_payment_term_id': payment_term.id,
        })

        tax = self.env['account.tax'].create({
            'name': 'Tax 10%',
            'amount': 10,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
        })
        test_product = self.env['product.product'].create({
            'name': 'Product Test',
            'available_in_pos': True,
            'list_price': 1000,
            'taxes_id': [(6, 0, [tax.id])],
        })

        self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [
                Command.create({
                    'product_id': test_product.id,
                    'price_unit': test_product.lst_price,
                }),
            ],
        })

        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui/%d" % self.main_pos_config.id, 'POSSalePaymentScreenInvoiceOrder', login="accountman")

        order = self.env['pos.order'].search([('partner_id', '=', partner_test.id)], limit=1)
        self.assertTrue(order)
        self.assertEqual(order.partner_id, partner_test)

        invoice = self.env['account.move'].search([('invoice_origin', '=', order.pos_reference)], limit=1)
        self.assertTrue(invoice)
        self.assertFalse(invoice.invoice_payment_term_id)

        self.assertAlmostEqual(order.amount_total, invoice.amount_total, places=2, msg="Order and Invoice amounts do not match.")

    def test_down_payment_displayed(self):
        """
        Tests that a down payment for a Sale Order will be displayed and applied when settling the order
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        so.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_down_payment_displayed', login="accountman")

    def test_full_down_payment_so_still_listed(self):
        """
        Tests that a Sale Order fully paid by a down payment in the PoS is still listed, so it can be settled
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        so = self.env['sale.order'].sudo().create({
            'name': 'Full Down Payment SO',
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        so.action_confirm()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_full_down_payment_so_still_listed', login="accountman")

    def test_zero_and_negative_so_listed(self):
        """
        Tests that Sale Orders with a zero or negative total are listed in the PoS, so they can be settled
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
            'taxes_id': False,
        })
        partner = self.env['res.partner'].create({'name': 'Test Partner'})
        zero_so, negative_so, return_so = self.env['sale.order'].sudo().create([{
            'name': name,
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': qty,
                'price_unit': price_unit,
                'tax_ids': False,
            })],
        } for name, qty, price_unit in [('Zero SO', 1, 0.0), ('Negative SO', 1, -10.0), ('Return SO', -1, 10.0)]])
        (zero_so | negative_so | return_so).action_confirm()
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_zero_and_negative_so_listed', login="accountman")

        for sale_order, amount in [(zero_so, 0.0), (negative_so, -10.0), (return_so, -10.0)]:
            pos_order = sale_order.order_line.pos_order_line_ids.order_id
            self.assertEqual(pos_order.state, 'paid')
            self.assertEqual(pos_order.amount_total, amount)
            self.assertEqual(sum(pos_order.payment_ids.mapped('amount')), amount)
            self.assertEqual(sale_order.invoice_status, 'invoiced')

        session = self.main_pos_config.current_session_id
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')

    def test_down_payment_deducted_only_by_settled_order(self):
        """
        Tests that the down payment of a Sale Order stays to deduct until a non-draft
        PoS order deducts it, so a settled Sale Order is no longer listed in the PoS
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'type': 'service',
            'lst_price': 10.0,
            'taxes_id': False,
        })
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': 10.0,
                'tax_ids': False,
            })],
        })
        so.action_confirm()
        down_payment_product = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.down_payment_product_id = down_payment_product
        self.main_pos_config.open_ui()
        session = self.main_pos_config.current_session_id

        def order_data(uuid, lines, paid):
            total = sum(line['price_subtotal_incl'] for line in lines)
            return {
                'amount_paid': total if paid else 0.0,
                'amount_return': 0,
                'amount_tax': 0,
                'amount_total': total,
                'date_order': fields.Datetime.to_string(fields.Datetime.now()),
                'partner_id': self.partner_a.id,
                'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
                'lines': [(0, 0, {'discount': 0, 'tax_ids': [], 'sale_order_origin_id': so.id, **line}) for line in lines],
                'name': f'Order {uuid}',
                'session_id': session.id,
                'sequence_number': 1,
                'payment_ids': [(0, 0, {
                    'amount': total,
                    'name': fields.Datetime.now(),
                    'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
                })] if paid and total else [],
                'state': 'paid' if paid else 'draft',
                'uuid': uuid,
                'user_id': self.env.uid,
            }

        to_deduct_domain = [('id', '=', so.id), ('order_line', 'any', [('is_downpayment', '=', True), ('qty_to_invoice', '<', 0)])]
        self.env['pos.order'].sync_from_ui([order_data('00001-001-0001', [{
            'product_id': down_payment_product.id, 'qty': 1, 'price_unit': 10.0, 'price_subtotal': 10.0, 'price_subtotal_incl': 10.0,
        }], paid=True)])
        self.assertEqual(so.amount_unpaid, 0)
        self.assertTrue(self.env['sale.order'].search(to_deduct_domain))

        down_payment_line = so.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        settle_lines = [{
            'product_id': product_a.id, 'qty': 1, 'price_unit': 10.0, 'price_subtotal': 10.0, 'price_subtotal_incl': 10.0,
            'sale_order_line_id': so.order_line.filtered(lambda l: l.product_id == product_a).id,
        }, {
            'product_id': down_payment_product.id, 'qty': -1, 'price_unit': 10.0, 'price_subtotal': -10.0, 'price_subtotal_incl': -10.0,
            'sale_order_line_id': down_payment_line.id,
        }]
        self.env['pos.order'].sync_from_ui([order_data('00001-001-0002', settle_lines, paid=False)])
        self.assertTrue(self.env['sale.order'].search(to_deduct_domain), "A draft order must not deduct the down payment")

        self.env['pos.order'].sync_from_ui([order_data('00001-001-0003', settle_lines, paid=True)])
        self.assertFalse(self.env['sale.order'].search(to_deduct_domain))

    def test_amount_to_invoice(self):
        """
        Checks that the amount to invoice is updated correctly when paying an order in the PoS
        """

        product_a = self.env["product.product"].create(
            {
                "name": "Test service product",
                "available_in_pos": True,
                "type": "service",
                "invoice_policy": "order",
                "lst_price": 100.0,
                "taxes_id": [],
            }
        )

        partner_test = self.env["res.partner"].create({"name": "Test Partner"})

        sale_order = self.env["sale.order"].sudo().create(
            {
                "partner_id": partner_test.id,
                "order_line": [Command.create(
                        {
                            "product_id": product_a.id,
                            "name": product_a.name,
                            "product_uom_qty": 1,
                            "price_unit": product_a.lst_price,
                        },
                    )
                ],
            }
        )
        self.main_pos_config.open_ui()
        order_data = {
            "amount_paid": 100,
            "amount_tax": 0,
            "amount_return": 0,
            "amount_total": 100,
            "session_id": self.main_pos_config.current_session_id.id,
            "date_order": fields.Datetime.to_string(fields.Datetime.now()),
            "fiscal_position_id": False,
            "lines": [
                Command.create({
                    "discount": 0,
                    "price_unit": 100.0,
                    "product_id": self.product_a.id,
                    "price_subtotal": 100.0,
                    "price_subtotal_incl": 100.0,
                    "tax_ids": [],
                    "sale_order_line_id": sale_order.order_line[0].id,
                    "sale_order_origin_id": sale_order.id,
                    "qty": 1,
                }),
            ],
            "name": "Order 12345-123-1234",
            "partner_id": self.partner_a.id,
            "sequence_number": 2,
            "payment_ids": [
                    Command.create({
                        "amount": 100,
                        "name": fields.Datetime.now(),
                        "payment_method_id": self.main_pos_config.payment_method_ids[0].id,
                    }),
            ],
            "uuid": "12345-123-1234",
            "user_id": self.env.uid,
            "to_invoice": True,
        }
        self.assertEqual(sale_order.amount_to_invoice, 100.0, "Amount to invoice should be 100.0")
        self.env['pos.order'].sync_from_ui([order_data])
        self.assertEqual(sale_order.amount_to_invoice, 0.0, "Amount to invoice should be 0.0")

    def test_payment_terms_with_early_discount(self):
        """Make sure that orders invoiced in the pos do not use payment terms with early discount"""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        payment_terms = self.env['account.payment.term'].create({
            'name': "Test Payment Term",
            'early_discount': True,
            'line_ids': [(0, 0, {
                'value': 'percent',
                'value_amount': 100,
                'nb_days': 45,
            })]
        })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'payment_term_id': payment_terms.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'uuid': '00044-003-0014',
           'user_id': self.env.uid}

        pos_order_id = self.env['pos.order'].sync_from_ui([pos_order])['pos.order'][0]['id']
        pos_order = self.env['pos.order'].browse(pos_order_id)
        self.assertFalse(pos_order.account_move.invoice_payment_term_id)

    def test_sale_order_fp_different_from_partner_one(self):
        """
        Tests that the fiscal position of the sale order is not the same as the partner's fiscal position.
        The PoS should always use the fiscal position of the sale order when settling it.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        tax = self.env['account.tax'].create({
            'name': 'Base Tax',
            'amount': 15,
        })
        fp_1 = self.env['account.fiscal.position'].create({
            'name': "Partner FP",
        })
        fp_2 = self.env['account.fiscal.position'].create({
            'name': "Sale Order FP",
        })
        tax_override_1 = self.env['account.tax'].create({
            'name': 'Tax Override 1',
            'amount': 100,
            'amount_type': 'percent',
            'fiscal_position_ids': [fp_1.id],
            'original_tax_ids': [tax.id],
        })
        tax_override_2 = self.env['account.tax'].create({
            'name': 'Tax Override 2',
            'amount': 0,
            'amount_type': 'percent',
            'fiscal_position_ids': [fp_2.id],
            'original_tax_ids': [tax.id],
        })
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [tax.id],
        })
        partner_test = self.env['res.partner'].create({
            'name': 'Test Partner',
            'property_account_position_id': fp_1.id,
        })
        sale_a = self.env['sale.order'].create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        sale_b = self.env['sale.order'].create({
            'partner_id': partner_test.id,
            'fiscal_position_id': fp_2.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        self.main_pos_config.write({
            'tax_regime_selection': True,
            'default_fiscal_position_id': False,
        })
        self.assertEqual(sale_a.fiscal_position_id, fp_1, "Sale order should have the fiscal position of the partner")
        self.assertEqual(sale_a.amount_total, 20, "Sale order amount should be 20 with the tax override 1")
        self.assertEqual(sale_a.amount_untaxed, 10, "Sale order untaxed amount should be 10 with the tax override 1")
        self.assertEqual(sale_b.fiscal_position_id, fp_2, "Sale order should have the fiscal position set on the sale order")
        self.assertEqual(sale_b.amount_total, 10, "Sale order amount should be 10 with the tax override 2")
        self.assertEqual(sale_b.amount_untaxed, 10, "Sale order untaxed amount should be 10 with the tax override 2")
        self.start_pos_tour("test_sale_order_fp_different_from_partner_one", login="accountman")

        pos_order_a = self.env['pos.order'].search([('fiscal_position_id', '=', fp_1.id)], limit=1, order='id desc')
        pos_order_b = self.env['pos.order'].search([('fiscal_position_id', '=', fp_2.id)], limit=1, order='id desc')
        self.assertEqual(pos_order_a.amount_total, 20, "PoS order amount should be 20 with the tax override 1")
        self.assertEqual(pos_order_a.amount_tax, 10, "PoS order untaxed amount should be 10 with the tax override 1")
        self.assertEqual(pos_order_a.lines[0].tax_ids, tax_override_1, "PoS order should have the tax override 1")
        self.assertEqual(pos_order_b.amount_total, 10, "PoS order amount should be 10 with the tax override 2")
        self.assertEqual(pos_order_b.amount_tax, 0, "PoS order untaxed amount should be 10 with the tax override 2")
        self.assertEqual(pos_order_b.lines[0].tax_ids, tax_override_2, "PoS order should have the tax override 2")

    def test_quantity_updated_settle(self):
        """
        Tests that the quantity is updated when partially settling an order, so that the
        settle displays the right amount that still needs to be settled.
        """
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'lst_price': 10.0,
        })
        self.env['sale.order'].sudo().create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 5,
                'price_unit': product_a.lst_price,
            })]
        })
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_quantity_updated_settle', login="accountman")

    def test_settle_order_with_different_uom(self):
        """Verify that a qty has changed according to UOM"""
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'is_storable': True,
            'lst_price': 10.0,
        })
        test_partner = self.env['res.partner'].create({'name': 'Test Partner'})
        # Create a sale order
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': test_partner.id,
            'order_line': [Command.create({
                    'product_id': product_a.id,
                    'name': product_a.name,
                    'product_uom_qty': 1,
                    'product_uom_id':  self.env.ref('uom.product_uom_dozen').id,
                    'price_unit': product_a.lst_price,
                })]
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('PoSSettleQuotation', login="accountman")
        pos_order = self.env['pos.order'].search([('partner_id', '=', test_partner.id)], limit=1)

        self.assertEqual(pos_order.lines[0].qty, 12.0, "quantity should be 12.0")
        self.assertEqual(pos_order.lines[0].price_unit, sale_order.order_line.price_unit / 12)
        self.assertEqual(pos_order.amount_total, sale_order.amount_total)

        session = self.main_pos_config.current_session_id
        session.close_session_from_ui()
        self.assertEqual(session.state, 'closed')

    def test_selected_partner_quotation_loading(self):
        """
        Tests that when a partner is selected in the PoS, then a quotation for this partner is loaded
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        product_b = self.env['product.product'].create({
            'name': 'Product B',
            'available_in_pos': True,
            'lst_price': 5.0,
        })
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        partner_2 = self.env['res.partner'].create({'name': 'A Test Partner 2'})
        self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })]
        })
        self.env['sale.order'].create({
            'partner_id': partner_2.id,
            'order_line': [(0, 0, {
                'product_id': product_b.id,
                'product_uom_qty': 2,
                'price_unit': product_b.lst_price,
            })]
        })
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_selected_partner_quotation_loading', login="accountman")

    def test_ecommerce_paid_order_is_hidden_in_pos(self):
        """
        Tests that a Sale Order fully paid via a payment.transaction (eCommerce)
        does not appear in the list of orders fetched by the Point of Sale.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 2,
                'price_unit': product_a.lst_price
            })]
        })
        provider = self.env['payment.provider'].create({
            'name': 'Test',
            'code': 'none',
        })
        payment_method = self.env["payment.method"].create({
            "name": "Payment method",
            "code": "unknown",
            "provider_id": provider.id,
        })
        self.env['payment.transaction'].create({
            'provider_id': provider.id,
            'payment_method_id': payment_method.id,
            'amount': sale_order.amount_total,
            'currency_id': sale_order.currency_id.id,
            'partner_id': sale_order.partner_id.id,
            'state': 'done',
            'sale_order_ids': [(6, 0, [sale_order.id])],
        })
        sale_order.invalidate_recordset(['transaction_ids'])

        self.assertEqual(
            sale_order.amount_unpaid, 0.0,
            "The amount_unpaid for the SO should be 0 after a successful transaction."
        )
        self.main_pos_config.open_ui()
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_ecommerce_paid_order_is_hidden_in_pos', login="accountman")

    def test_ecommerce_unpaid_order_is_shown_in_pos(self):
        """
        Tests that a Sale Order fully paid via a payment.transaction (eCommerce)
        does not appear in the list of orders fetched by the Point of Sale.
        """
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'product_uom_qty': 2,
                'price_unit': product_a.lst_price
            })]
        })
        self.assertEqual(
            sale_order.amount_unpaid, sale_order.amount_total,
            "The amount_unpaid for the SO should not be 0 if there are no transactions."
        )
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_ecommerce_unpaid_order_is_shown_in_pos', login="accountman")

    def test_backend_settle_refund(self):
        """Make sure that sale orders settled in PoS and refunded in the backend get their invoiced quantity updated correctly."""

        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
            'taxes_id': [],
        })

        partner_test = self.env['res.partner'].create({'name': 'Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner_test.id,
            'order_line': [(0, 0, {
                'product_id': product_a.id,
                'name': product_a.name,
                'product_uom_qty': 1,
                'price_unit': product_a.lst_price,
            })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order = {
           'amount_paid': 10,
           'amount_return': 0,
           'amount_tax': 0,
           'amount_total': 10,
           'date_order': fields.Datetime.to_string(fields.Datetime.now()),
           'fiscal_position_id': False,
           'to_invoice': True,
           'partner_id': partner_test.id,
           'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
           'lines': [[0,
             0,
             {'discount': 0,
              'price_unit': 10,
              'product_id': product_a.id,
              'price_subtotal': 10,
              'price_subtotal_incl': 10,
              'sale_order_line_id': sale_order.order_line[0].id,
              'sale_order_origin_id': sale_order.id,
              'qty': 1,
              'tax_ids': []}]],
           'name': 'Order 00044-003-0014',
           'session_id': current_session.id,
           'sequence_number': self.main_pos_config.journal_id.id,
           'payment_ids': [[0,
             0,
             {'amount': 10,
              'name': fields.Datetime.now(),
              'payment_method_id': self.main_pos_config.payment_method_ids[0].id}]],
           'user_id': self.env.uid,
           'uuid': str(uuid.uuid4()),
            }

        data = self.env['pos.order'].sync_from_ui([pos_order])
        self.assertEqual(sale_order.order_line.qty_invoiced, 1)
        pos_order_id = data['pos.order'][0]['id']
        pos_order_record = self.env['pos.order'].browse(pos_order_id)
        refund_action = pos_order_record.refund()
        refund = self.env['pos.order'].browse(refund_action['res_id'])
        payment_context = {"active_ids": refund.ids, "active_id": refund.id}
        refund_payment = self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund.amount_total,
            'payment_method_id': self.bank_payment_method.id,
        })

        self.env.flush_all()
        refund_payment.with_context(**payment_context).check()
        self.assertEqual(sale_order.order_line.qty_invoiced, 0)
        self.assertEqual(sale_order.order_line.qty_delivered, 0)

    def test_settle_order_with_multiple_uom(self):
        """ Verify that a sale order with multiple UoM can be settled from the PoS."""
        uom_a, uom_b = self.env['uom.uom'].create([{
            "name": "UoM A"
        }, {
            "name": "UoM B"
        }])

        product_a, product_b = self.env['product.product'].create([{
            "name": "Product A",
            "available_in_pos": True,
            "is_storable": True,
            "lst_price": 10.0,
            "uom_id": uom_a.id,
            "taxes_id": [],
        }, {
            "name": "Product B",
            "available_in_pos": True,
            "is_storable": True,
            "lst_price": 20.0,
            "uom_id": uom_b.id,
            "taxes_id": [],
        }])

        sale_order = self.env["sale.order"].sudo().create({
            "partner_id": self.env['res.partner'].create({'name': 'Test Partner'}).id,
            "order_line": [
                (0, 0, {
                    "product_id": product_a.id,
                    "name": product_a.name,
                    "product_uom_qty": 2,
                    "product_uom_id": uom_a.id,
                    "price_unit": product_a.lst_price,
                }),
                (0, 0, {
                    "product_id": product_b.id,
                    "name": product_b.name,
                    "product_uom_qty": 3,
                    "product_uom_id": uom_b.id,
                    "price_unit": product_b.lst_price,
                }),
            ],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.start_pos_tour('PoSSettleQuotation', login="accountman")

    def test_amount_unpaid_with_downpayment_and_credit_note(self):
        """ Test that amount_unpaid is well calculated when a downpayment is not made in the PoS """
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'name': self.product_a.name,
                'product_uom_qty': 1,
                'price_unit': 500,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        context = {
            'active_model': 'sale.order',
            'active_ids': [sale_order.id],
            'active_id': sale_order.id,
            'default_journal_id': self.company_data['default_journal_sale'].id,
        }

        payment = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 300,
        })
        res = payment.create_invoices()
        invoice = self.env['account.move'].browse(res['res_id'])
        invoice.action_post()

        self.assertEqual(sale_order.amount_unpaid, 200.0)

        credit_note = invoice._reverse_moves()
        credit_note.action_post()

        self.assertEqual(sale_order.amount_unpaid, 500.0)

        payment = self.env['sale.advance.payment.inv'].with_context(context).create({
            'advance_payment_method': 'delivered',
        })
        res = payment.create_invoices()
        invoice = self.env['account.move'].browse(res['res_id'])
        invoice.action_post()

        self.assertEqual(sale_order.amount_unpaid, 0.0)

    def test_settled_line_price_is_not_crossed_out(self):
        """
        The french module crosses out the price when the cashier changed it. The
        price of a settled line comes from the sale order, so it must not be
        crossed out.
        """
        if not self.env["ir.module.module"].search([("name", "=", "l10n_fr_pos_cert"), ("state", "=", "installed")]):
            self.skipTest("l10n_fr_pos_cert module is required for this test")
        self.main_pos_config.company_id.sudo().country_id = self.env.ref('base.fr')
        product = self.env['product.product'].create({
            'name': 'Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': False,
        })
        self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'product_uom_qty': 1,
                'price_unit': product.lst_price,
            })],
        })
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'test_settled_line_price_is_not_crossed_out', login="accountman")

    def test_settle_so_custom_attribute_value(self):
        """When settling a sale order (e.g. from the website) in POS, free-text custom
        attribute values must appear in the orderline's product name via
        constructFullProductName, not just the placeholder (e.g. 'Custom').
        Also verifies that no-variant attribute values are preserved on the POS order line.
        """
        attr = self.env['product.attribute'].create({
            'name': 'Inscription',
            'create_variant': 'no_variant',
        })
        attr_value = self.env['product.attribute.value'].create({
            'name': 'Custom',
            'attribute_id': attr.id,
            'is_custom': True,
        })
        attr_addon = self.env['product.attribute'].create({'name': 'Addon', 'create_variant': 'no_variant'})
        attr_addon_val = self.env['product.attribute.value'].create({'name': 'Gift Wrap', 'attribute_id': attr_addon.id})
        product_tmpl = self.env['product.template'].create({
            'name': 'Custom Product',
            'available_in_pos': True,
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [],
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': attr.id,
                    'value_ids': [Command.link(attr_value.id)],
                }),
                Command.create({
                    'attribute_id': attr_addon.id,
                    'value_ids': [Command.set([attr_addon_val.id])]
                }),
            ],
        })
        ptav = product_tmpl.attribute_line_ids.filtered(
            lambda l: l.attribute_id == attr
        ).product_template_value_ids
        addon_ptav = product_tmpl.attribute_line_ids.filtered(
            lambda l: l.attribute_id == attr_addon
        ).product_template_value_ids
        product = product_tmpl.product_variant_ids[0]

        sale_order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Website Customer'}).id,
            'order_line': [Command.create({
                'product_id': product.id,
                'product_uom_qty': 1,
                'price_unit': 10.0,
                'product_no_variant_attribute_value_ids': [Command.set(addon_ptav.ids)],
                'product_custom_attribute_value_ids': [Command.create({
                    'custom_product_template_attribute_value_id': ptav.id,
                    'custom_value': 'Value',
                })],
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settle_so_custom_attribute_value', login="accountman")

    def test_advance_payment_with_extra_lines(self):
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        so.action_confirm()
        self.product_a.write({'available_in_pos': True})

        # Apply 10% down payment and add a product to the PoS order
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.start_tour("/pos/ui?config_id=%d" % self.main_pos_config.id, 'PoSApplyDownpaymentWithExtraLine', login="accountman")
        self.assertEqual(so.amount_unpaid, 90)

    def test_ensure_downpayment_product_in_multiple_company(self):
        if self.env['ir.module.module']._get('pos_hr').state != 'installed':
            self.skipTest("pos_hr module is required for this test")

        branch = self.env['res.company'].create({
            'name': 'Branch 1',
            'parent_id': self.env.company.id,
            'chart_template': self.env.company.chart_template,
        })
        self.env["pos.config"].with_company(branch).create({
            "name": "Branch Point of Sale"
        })
        self.env['pos.config']._ensure_default_products()

    def test_settle_so_archived_attribute(self):
        attr = self.env['product.attribute'].create({
            'name': 'Archived Size',
            'create_variant': 'no_variant',
        })
        attr_values = self.env['product.attribute.value'].create([
            {'name': 'S', 'attribute_id': attr.id},
            {'name': 'M', 'attribute_id': attr.id},
        ])
        product_tmpl = self.env['product.template'].create({
            'name': 'Archived Attr Product',
            'available_in_pos': True,
            'type': 'service',
            'list_price': 10.0,
            'taxes_id': [],
            'attribute_line_ids': [Command.create({
                'attribute_id': attr.id,
                'value_ids': [Command.set(attr_values.ids)],
            })],
        })

        sale_order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Test Partner'}).id,
            'order_line': [Command.create({
                'product_id': product_tmpl.product_variant_ids[0].id,
                'product_uom_qty': 1,
                'price_unit': 10.0,
            })],
        })
        sale_order.action_confirm()

        # Simulate what Odoo does when you delete an attribute line that is already
        # referenced by a sale order: it archives the line instead of deleting it.
        attr_line = product_tmpl.with_context(active_test=False).attribute_line_ids
        attr_line.write({'active': False})

        # Also archive the product.attribute itself (worst case: triggers the crash
        # because the archived attribute won't be loaded at PoS startup).
        attr.write({'active': False})

        self.main_pos_config.open_ui()
        self.start_pos_tour('test_settle_so_archived_attribute', login="accountman")

    def test_amount_unpaid_with_refund_pos_order(self):
        product = self.env['product.product'].create({
            'name': 'Refund Test Product',
            'available_in_pos': True,
            'lst_price': 100.0,
            'taxes_id': [],
        })
        partner = self.env['res.partner'].create({'name': 'Refund Test Partner'})

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': partner.id,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': product.name,
                'product_uom_qty': 1,
                'price_unit': product.lst_price,
                'tax_ids': [],
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id

        pos_order_data = {
            'amount_paid': 100.0,
            'amount_return': 0.0,
            'amount_tax': 0.0,
            'amount_total': 100.0,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'to_invoice': False,
            'partner_id': partner.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [[0, 0, {
                'discount': 0,
                'price_unit': 100.0,
                'product_id': product.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'sale_order_line_id': sale_order.order_line[0].id,
                'sale_order_origin_id': sale_order.id,
                'qty': 1,
                'tax_ids': [],
            }]],
            'name': 'Order Refund-Test-0001',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [[0, 0, {
                'amount': 100.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            }]],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }

        data = self.env['pos.order'].sync_from_ui([pos_order_data])
        pos_order_record = self.env['pos.order'].browse(data['pos.order'][0]['id'])

        self.assertEqual(
            sale_order.amount_unpaid, 0.0,
            "amount_unpaid should be 0 after the sale order is fully paid through POS",
        )

        # Backend refund: _prepare_refund_values sets is_refund=True and
        # _compute_amount_line_all produces a positive price_subtotal_incl.
        refund_action = pos_order_record.refund()
        refund_order = self.env['pos.order'].browse(refund_action['res_id'])

        self.assertTrue(
            refund_order.is_refund,
            "Refund order created via refund() must have is_refund=True",
        )
        self.assertAlmostEqual(
            refund_order.lines[0].price_subtotal_incl, 100.0,
            msg="Refund line price_subtotal_incl is positive (sign is absorbed into qty by is_refund logic)",
        )

        payment_context = {'active_ids': refund_order.ids, 'active_id': refund_order.id}
        self.env['pos.make.payment'].with_context(**payment_context).create({
            'amount': refund_order.amount_total,
            'payment_method_id': self.bank_payment_method.id,
        }).with_context(**payment_context).check()

        self.assertEqual(
            sale_order.amount_unpaid, 100.0,
            "amount_unpaid must equal amount_total after a full POS refund; "
            "a positive refund line must be treated as negative in the computation",
        )

    def test_for_ecommerce_postpaid_order_amount_unpaid_equals_amount_paid(self):
        if self.env['ir.module.module']._get('website_sale_collect').state != 'installed':
            self.skipTest("This test requires 'Click & Collect' module to be installed.")
        partner_1 = self.env['res.partner'].create({'name': 'A Test Partner 1'})
        self.env.user.group_ids += self.quick_ref('sales_team.group_sale_salesman')
        product_a = self.env['product.product'].create({
            'name': 'Product A',
            'available_in_pos': True,
            'lst_price': 10.0,
        })
        sale_order = self.env['sale.order'].create({
            'partner_id': partner_1.id,
            'order_line': [Command.create({
                'product_id': product_a.id,
                'product_uom_qty': 2,
                'price_unit': product_a.lst_price
            })]
        })
        provider = self.env['payment.provider'].create({
            'name': 'Test',
            'code': 'custom',
            'custom_mode': 'on_site',
        })
        payment_method = self.env["payment.method"].create({
            "name": "Payment method",
            "code": "pay_on_site",
            "provider_id": provider.id,
        })
        self.assertTrue(payment_method._is_postpaid())
        self.env['payment.transaction'].create({
            'provider_id': provider.id,
            'payment_method_id': payment_method.id,
            'amount': sale_order.amount_total,
            'currency_id': sale_order.currency_id.id,
            'partner_id': sale_order.partner_id.id,
            'state': 'done',
            'sale_order_ids': [Command.set(sale_order.ids)],
        })
        self.assertEqual(
            sale_order.amount_unpaid, sale_order.amount_paid,
            "The amount_unpaid for the SO should be equal to amount_paid after a postpaid transaction."
        )

    def test_invoice_settled_so_with_combo_product(self):
        self.main_pos_config.open_ui()
        product = self.desk_pad.product_variant_id
        combo = self.env['product.combo'].create({
            'name': 'Desk Combo',
            'combo_item_ids': [Command.create({'product_id': product.id, 'extra_price': 0})],
        })
        combo_product = self.env['product.product'].create({
            'name': 'Combo Product',
            'type': 'combo',
            'list_price': product.lst_price,
            'taxes_id': [],
            'combo_ids': [Command.set(combo.ids)],
        })
        so = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({'product_id': combo_product.id, 'product_uom_qty': 1})],
        })
        so.order_line = [Command.create({
            'product_id': product.id,
            'product_uom_qty': 1,
            'linked_line_id': so.order_line.id,
            'combo_item_id': combo.combo_item_ids.id,
        })]
        so.action_confirm()
        combo_so_line, item_so_line = so.order_line.sorted('id')
        pos_order = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': self.partner_a.id,
            'lines': [Command.create({
                'product_id': combo_product.id, 'price_unit': 0.0, 'qty': 1.0,
                'tax_ids': [], 'price_subtotal': 0.0, 'price_subtotal_incl': 0.0,
                'sale_order_line_id': combo_so_line.id,
                'sale_order_origin_id': so.id,
            })],
            'amount_total': product.lst_price, 'amount_tax': 0.0,
            'amount_paid': 0.0, 'amount_return': 0.0,
        })
        pos_order.lines = [Command.create({
            'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
            'tax_ids': [], 'price_subtotal': product.lst_price,
            'price_subtotal_incl': product.lst_price,
            'sale_order_line_id': item_so_line.id,
            'sale_order_origin_id': so.id,
            'combo_parent_id': pos_order.lines.id,
            'combo_item_id': combo.combo_item_ids.id,
        })]
        pos_order.action_pos_order_invoice()
        invoice_lines = pos_order.account_move.invoice_line_ids
        self.assertEqual(invoice_lines.mapped('display_type'), ['line_section', 'product'])
        self.assertEqual(invoice_lines.filtered(lambda l: l.display_type == 'product').price_subtotal, product.lst_price)

    def test_pos_downpayment_deducted_once_by_final_invoice(self):
        """ A PoS down payment must be deducted by the first final invoice only. """
        self.main_pos_config.down_payment_product_id = self.env.ref('pos_sale.default_downpayment_product')
        self.product_a.invoice_policy = 'delivery'
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1.0,
                'price_unit': 100.0,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()

        self.main_pos_config.open_ui()
        current_session = self.main_pos_config.current_session_id
        self.env['pos.order'].sync_from_ui([{
            'amount_paid': 100.0,
            'amount_return': 0,
            'amount_tax': 0,
            'amount_total': 100.0,
            'company_id': self.env.company.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'fiscal_position_id': False,
            'partner_id': self.partner_a.id,
            'pricelist_id': self.main_pos_config.available_pricelist_ids[0].id,
            'lines': [Command.create({
                'discount': 0,
                'price_unit': 100.0,
                'product_id': self.main_pos_config.down_payment_product_id.id,
                'price_subtotal': 100.0,
                'price_subtotal_incl': 100.0,
                'sale_order_origin_id': sale_order.id,
                'qty': 1.0,
                'tax_ids': [],
            })],
            'name': 'Order 00044-003-0017',
            'session_id': current_session.id,
            'sequence_number': 1,
            'payment_ids': [Command.create({
                'amount': 100.0,
                'name': fields.Datetime.now(),
                'payment_method_id': self.main_pos_config.payment_method_ids[0].id,
            })],
            'user_id': self.env.uid,
            'uuid': str(uuid.uuid4()),
        }])
        product_line = sale_order.order_line.filtered(lambda l: l.product_id == self.product_a)
        downpayment_line = sale_order.order_line.filtered(lambda l: l.is_downpayment and not l.display_type)
        self.assertEqual(downpayment_line.qty_invoiced, 1.0)
        self.assertEqual(downpayment_line.qty_to_invoice, -1.0)

        product_line.qty_delivered = 1.0
        invoice = sale_order._create_invoices(final=True)
        self.assertEqual(invoice.amount_total, 0.0)
        # Draft final invoice already deducts it
        self.assertEqual(downpayment_line.qty_invoiced, 0.0)
        self.assertEqual(downpayment_line.qty_to_invoice, 0.0)
        invoice.action_post()
        self.assertEqual(downpayment_line.qty_invoiced, 0.0)
        self.assertEqual(downpayment_line.qty_to_invoice, 0.0)
        with self.assertRaises(UserError):
            sale_order._create_invoices(final=True)

        product_line.qty_delivered = 0.0
        credit_note = sale_order._create_invoices(final=True)
        self.assertEqual(credit_note.move_type, 'out_refund')
        self.assertEqual(credit_note.amount_total, 100.0)
        self.assertFalse(credit_note.invoice_line_ids.filtered('is_downpayment'))

        # Cancelled final invoice gives the down payment back
        credit_note.button_cancel()
        invoice.button_draft()
        invoice.button_cancel()
        self.assertEqual(downpayment_line.qty_invoiced, 1.0)
        self.assertEqual(downpayment_line.qty_to_invoice, -1.0)


@tagged('post_install', '-at_install')
class TestPoSSalePayment(TestPointOfSaleHttpCommon, PaymentCommon):

    def test_pos_settle_so_with_downpayment(self):
        """Ensure that the POS correctly handles Sale Orders where a down payment was processed
        via a payment transaction with the automatic invoicing setting enabled.
        """
        self.product_a.available_in_pos = True
        self.env.company.sale_automatic_invoice = True
        self.partner_a.email = "test.customer@example.com"
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': self.product_a.lst_price,
            })],
            'require_payment': True,
            'prepayment_percent': 0.3,
        })
        # Manual downpayment invoice
        down_payment = self.env['sale.advance.payment.inv'].sudo().create({
            'advance_payment_method': 'fixed',
            'fixed_amount': 50,
            'sale_order_ids': sale_order.ids,
        })
        down_payment.create_invoices()
        down_payment_invoices = sale_order.invoice_ids
        down_payment_invoices.action_post()
        # Online payment transaction for 30% downpayment
        tx = self._create_transaction(
                flow='direct',
                amount=sale_order.amount_total * sale_order.prepayment_percent,
                sale_order_ids=[sale_order.id],
                state='done',
                reference='Test Transaction',
            )
        self._run_post_processing(tx)
        self.main_pos_config.down_payment_product_id = self.env.ref("pos_sale.default_downpayment_product")
        self.main_pos_config.open_ui()
        self.start_pos_tour('test_pos_settle_so_with_downpayment', login="accountman")

    def test_pos_downpayment_sale_invoice_creation(self):
        account = self.env['account.account'].create({'name': 'Test Downpayment Income Account',
                                                      'code': '12345',
                                                      'account_type': "income"})
        downpayment_product = self.env['product.product'].create({'name': 'Test Down Payment (POS)',
                                                                  "available_in_pos": False,
                                                                  'standard_price': 0.00,
                                                                  'list_price': 0.00,
                                                                  'weight': 0.00,
                                                                  'type': 'service',
                                                                  'purchase_ok': False,
                                                                  'property_account_income_id': account.id
                                                                  })

        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [
                (0, 0, {
                    'name': self.product_a.name,
                    'product_id': self.product_a.id,
                    'product_uom_qty': 1.0,
                    'price_unit': 100,
                    'tax_ids': False,
                })],
        })
        sale_order.action_confirm()
        self.main_pos_config.open_ui()
        self.main_pos_config.down_payment_product_id = downpayment_product
        self.start_pos_tour('PoSApplyDownpaymentInvoice', login="accountman")
        invoice = sale_order._create_invoices(final=True)
        invoice.action_post()

        downpayment_invoice = sale_order.pos_order_line_ids.order_id.account_move
        self.assertTrue(downpayment_invoice._is_downpayment())

        final_invoice_downpayment_line = sale_order.invoice_ids.invoice_line_ids.filtered(lambda r: r.quantity < 0)

        self.assertEqual(
            final_invoice_downpayment_line._get_downpayment_lines(),
            downpayment_invoice.invoice_line_ids,
        )

        downpayment_invoice_lines = downpayment_invoice.invoice_line_ids.filtered(self.main_pos_config.down_payment_product_id.id == "product_id")
        self.assertTrue(downpayment_invoice_lines.is_downpayment)
        self.assertEqual(downpayment_invoice_lines.account_id.id, account.id)

        so_downpayment_lines = invoice.invoice_line_ids.filtered('is_downpayment')
        self.assertTrue(so_downpayment_lines.is_downpayment)
        self.assertEqual(so_downpayment_lines.account_id.id, account.id)

    def test_amount_unpaid_invoice_linked_to_online_deposit(self):
        sale_order = self.env['sale.order'].sudo().create({
            'partner_id': self.partner_a.id,
            'order_line': [Command.create({
                'product_id': self.product_a.id,
                'product_uom_qty': 1,
                'price_unit': 1000,
                'tax_ids': False,
            })],
        })
        sale_order.action_confirm()
        tx = self._create_transaction(flow='direct', amount=300, sale_order_ids=[sale_order.id], state='done')
        tx._post_process()
        self.assertEqual(sale_order.amount_unpaid, 700)

        invoice = sale_order._create_invoices()
        invoice.action_post()
        invoice.transaction_ids = tx
        self.assertEqual(sale_order.amount_unpaid, 0)

    def test_settled_so_invoice_keeps_so_customer_reference(self):
        self.main_pos_config.open_ui()
        product = self.desk_pad.product_variant_id
        partner = self.env['res.partner'].create({'name': 'Test Partner Ref'})

        def _settled_invoice(client_order_ref):
            so = self.env['sale.order'].sudo().create({
                'partner_id': partner.id,
                'client_order_ref': client_order_ref,
                'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
            })
            so.action_confirm()
            pos_order = self.env['pos.order'].create({
                'company_id': self.env.company.id,
                'session_id': self.main_pos_config.current_session_id.id,
                'partner_id': partner.id,
                'lines': [Command.create({
                    'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                    'tax_ids': [], 'price_subtotal': product.lst_price,
                    'price_subtotal_incl': product.lst_price,
                    'sale_order_line_id': so.order_line[0].id,
                    'sale_order_origin_id': so.id,
                })],
                'amount_total': product.lst_price, 'amount_tax': 0.0,
                'amount_paid': 0.0, 'amount_return': 0.0,
            })
            pos_order.action_pos_order_invoice()
            return so, pos_order, pos_order.account_move

        so, pos_order, invoice = _settled_invoice('CUSTOMER-PO-12345')
        self.assertEqual(invoice.ref, 'CUSTOMER-PO-12345')
        self.assertEqual(invoice.invoice_origin, so.name)
        self.assertIn(pos_order, invoice.pos_order_ids)

        so, _, invoice = _settled_invoice(client_order_ref=False)
        self.assertEqual(invoice.ref, so.name)

    def test_consolidated_invoice_mixed_pos_and_so_orders(self):
        self.main_pos_config.open_ui()
        product = self.desk_pad.product_variant_id
        partner = self.env['res.partner'].create({'name': 'Test Partner Mixed Consolidated'})

        so = self.env['sale.order'].sudo().create({
            'partner_id': partner.id,
            'client_order_ref': 'PO-MIXED-999',
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 1})],
        })
        so.action_confirm()

        pos_order_so = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': partner.id,
            'pos_reference': 'Order 00099-001-0001',
            'lines': [Command.create({
                'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                'tax_ids': [], 'price_subtotal': product.lst_price,
                'price_subtotal_incl': product.lst_price,
                'sale_order_line_id': so.order_line[0].id,
                'sale_order_origin_id': so.id,
            })],
            'amount_total': product.lst_price, 'amount_tax': 0.0,
            'amount_paid': 0.0, 'amount_return': 0.0,
        })

        pos_order_pos_only = self.env['pos.order'].create({
            'company_id': self.env.company.id,
            'session_id': self.main_pos_config.current_session_id.id,
            'partner_id': partner.id,
            'pos_reference': 'Order 00099-001-0002',
            'lines': [Command.create({
                'product_id': product.id, 'price_unit': product.lst_price, 'qty': 1.0,
                'tax_ids': [], 'price_subtotal': product.lst_price,
                'price_subtotal_incl': product.lst_price,
            })],
            'amount_total': product.lst_price, 'amount_tax': 0.0,
            'amount_paid': 0.0, 'amount_return': 0.0,
        })

        invoice = (pos_order_so | pos_order_pos_only)._generate_pos_order_invoice()
        self.assertEqual(invoice.ref, 'PO-MIXED-999')
        self.assertIn(so.name, invoice.invoice_origin)
        self.assertIn('Order 00099-001-0002', invoice.invoice_origin)
        self.assertEqual(set(invoice.pos_order_ids.ids), {pos_order_so.id, pos_order_pos_only.id})
