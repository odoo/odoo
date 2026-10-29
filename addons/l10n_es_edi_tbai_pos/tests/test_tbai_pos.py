from unittest.mock import patch

from odoo import Command, fields
from odoo.addons.l10n_es_edi_tbai.tests.common import TestEsEdiTbaiCommonGipuzkoa
from odoo.addons.l10n_es_edi_tbai_pos.tests.common import CommonPosEsEdiTest
from odoo.addons.l10n_es_edi_tbai.models.xml_utils import NS_MAP
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestPosEdi(TestEsEdiTbaiCommonGipuzkoa, CommonPosEsEdiTest):
    @classmethod
    def pay_pos_order(self, pos_order, with_error=False):
        context_make_payment = {
            'active_ids': pos_order.ids,
            'active_id': pos_order.id,
        }
        pos_make_payment = self.env['pos.make.payment'].with_context(context_make_payment).create({
            'amount': pos_order.amount_total,
        })
        with patch(
            'odoo.addons.l10n_es_edi_tbai.models.l10n_es_edi_tbai_document.requests.Session.request',
            return_value=None if with_error else self.mock_response_post_invoice_success,
            side_effect=self.mock_request_error if with_error else None,
        ):
            pos_make_payment.with_context(context_make_payment).check()

    def test_tbai_pos_order(self):
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 100
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        self.pay_pos_order(order)
        self.assertEqual(order.state, 'paid')
        self.assertEqual(order.l10n_es_tbai_state, 'sent')

    def test_tbai_pos_order_to_invoice(self):
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 500
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })

        # The amount is above 400 (default simplified invoice limit) so an error should be raised if it's not invoiced
        with self.assertRaises(UserError):
            self.pay_pos_order(order)

        order.partner_id = self.partner_lowe
        order.to_invoice = True
        self.pay_pos_order(order)

        self.assertTrue(order.account_move)
        # The edi is handled by the invoice
        self.assertFalse(order.l10n_es_tbai_state)

    def test_tbai_pos_order_invoiced_afterwards_substitutes_the_ticket(self):
        """ A ticket declared to TicketBAI as a simplified invoice and invoiced afterwards must
        be declared as substituted by that invoice, not a second time.
        """
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 100
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        if 'is_l10n_es_simplified_invoice' in order._fields:
            order.is_l10n_es_simplified_invoice = True
        self.pay_pos_order(order)
        self.assertEqual(order.l10n_es_tbai_state, 'sent')

        ticket_document = order.l10n_es_tbai_post_document_id
        ticket_serie, ticket_number = ticket_document._get_tbai_sequence_and_number()
        ticket_date = ticket_document._get_tbai_signature_and_date()[1]

        order.partner_id = self.partner_lowe
        with patch(
            'odoo.addons.l10n_es_edi_tbai.models.l10n_es_edi_tbai_document.requests.Session.request',
            return_value=self.mock_response_post_invoice_success,
        ):
            order.action_pos_order_invoice()

        invoice = order.account_move
        self.assertFalse(invoice.l10n_es_is_simplified)

        header = invoice.l10n_es_tbai_post_document_id._get_xml().find('Factura/CabeceraFactura')
        substituted = header.findall('FacturasRectificadasSustituidas/IDFacturaRectificadaSustituida')
        self.assertEqual(len(substituted), 1, "the replaced ticket must be identified")
        self.assertEqual(substituted[0].find('SerieFactura').text, ticket_serie)
        self.assertEqual(substituted[0].find('NumFactura').text, ticket_number)
        self.assertEqual(substituted[0].find('FechaExpedicionFactura').text,
                         ticket_date.strftime('%d-%m-%Y'))

        # the ticket itself stays valid and declared: TicketBAI substitution is not a cancellation
        self.assertEqual(ticket_document.state, 'accepted')

    def test_tbai_pos_order_number_unique_across_devices(self):
        """Every device keeps its own receipt counter in its browser local storage, so
        two devices of the same PoS both start at 000001 and end up with the same order
        name. The number sent to TicketBAI must stay unique (otherwise error 5040)."""
        self.pos_config_usd.open_ui()
        product = self.ten_dollars_with_10_incl.product_variant_id
        product.lst_price = 100

        def sync_device_order(device_identifier, uuid):
            order = {
                "amount_tax": 0.0,
                "amount_total": 100.0,
                "amount_paid": 100.0,
                "amount_return": 0.0,
                "session_id": self.pos_config_usd.current_session_id.id,
                "pos_reference": f"26{device_identifier}-{self.pos_config_usd.id}-000001",
                "lines": [
                    Command.create({
                        "product_id": product.id,
                        "price_unit": 100.0,
                        "qty": 1,
                        "tax_ids": self._get_tax_by_xml_id("s_iva21b").ids,
                        "price_subtotal": 100.0,
                        "price_subtotal_incl": 121.0,
                    }),
                ],
                "payment_ids": [
                    Command.create({
                        "amount": 100.0,
                        "name": fields.Datetime.now(),
                        "payment_method_id": self.pos_config_usd.payment_method_ids[0].id,
                    }),
                ],
                "uuid": uuid,
            }
            results = self.env['pos.order'].sync_from_ui([order])
            return self.env['pos.order'].browse(results['pos.order'][0]['id'])

        order_1 = sync_device_order('1', '11111111-1111-1111-1111-111111111111')
        order_2 = sync_device_order('2', '22222222-2222-2222-2222-222222222222')

        self.assertEqual(order_1.name, order_2.name)

        doc_1 = order_1._l10n_es_tbai_create_edi_document()
        doc_2 = order_2._l10n_es_tbai_create_edi_document()
        self.assertNotEqual(
            doc_1._get_tbai_sequence_and_number(),
            doc_2._get_tbai_sequence_and_number(),
        )

        # SerieFactura and NumFactura are limited to 20 characters, the number is numeric
        for order, doc in ((order_1, doc_1), (order_2, doc_2)):
            doc._generate_xml(order._l10n_es_tbai_get_values())
            header = doc._get_xml().find("Factura/CabeceraFactura")
            serie, number = header.find("SerieFactura").text, header.find("NumFactura").text
            self.assertEqual(serie, f"{order.pos_reference.rsplit('-', 1)[0]}-TEST")
            self.assertEqual(number, '000001')
            self.assertLessEqual(len(serie), 20)
            self.assertLessEqual(len(number), 20)
            self.assertTrue(number.isdigit())

    def test_tbai_refund_pos_order(self):
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 100
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        self.pay_pos_order(order)

        # Create the refund
        refund_action = order.refund()
        pos_refund = self.env['pos.order'].browse(refund_action['res_id'])

        # An error is raised if the refund is invoiced
        pos_refund.to_invoice = True
        with self.assertRaises(UserError):
            self.pay_pos_order(pos_refund)

        # Now works with the refund not invoiced
        pos_refund.to_invoice = False
        self.pay_pos_order(pos_refund)

        self.assertEqual(pos_refund.state, 'paid')
        self.assertEqual(pos_refund.l10n_es_tbai_state, 'sent')

        orig_num = order.l10n_es_tbai_post_document_id._get_tbai_sequence_and_number()[1]
        refund_num = pos_refund.l10n_es_tbai_post_document_id._get_tbai_sequence_and_number()[1]
        self.assertNotEqual(orig_num, refund_num)

    def test_tbai_refund_invoiced_pos_order(self):
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 100
        order, _ = self.create_backend_pos_order({
            'order_data': {
                'partner_id': self.partner_lowe.id,
                'to_invoice': True,
            },
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        self.pay_pos_order(order)
        refund_action = order.refund()
        pos_refund = self.env['pos.order'].browse(refund_action['res_id'])
        self.assertTrue(pos_refund.to_invoice)

        # An error is raised if the refund is not invoiced
        pos_refund.to_invoice = False
        with self.assertRaises(UserError):
            self.pay_pos_order(pos_refund)

        # Now works with the refund invoiced
        pos_refund.to_invoice = True
        self.pay_pos_order(pos_refund)
        self.assertTrue(pos_refund.account_move)
        self.assertFalse(pos_refund.l10n_es_tbai_state)

    def test_tbai_pos_order_with_failed_chain_head(self):
        self.ten_dollars_with_10_incl.product_variant_id.lst_price = 100
        order, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        self.pay_pos_order(order, with_error=True)
        self.assertNotEqual(order.l10n_es_tbai_state, 'sent')

        order2, _ = self.create_backend_pos_order({
            'line_data': [
                {'product_id': self.ten_dollars_with_10_incl.product_variant_id.id}
            ],
        })
        self.pay_pos_order(order2)

        # the second order should retry the unposted chain head
        self.assertEqual(order.l10n_es_tbai_state, 'sent')
        self.assertEqual(order2.l10n_es_tbai_state, 'sent')

    def test_tbai_xml_order_and_refund_amounts_with_discount_and_giftcard(self):
        if self.env['ir.module.module']._get('pos_discount').state != 'installed':
            self.skipTest("pos_discount module is required for this test")
        if self.env['ir.module.module']._get('pos_loyalty').state != 'installed':
            self.skipTest("pos_loyalty module is required for this test")

        def get_edi_doc_in_xml(order):
            edi_document = order._l10n_es_tbai_create_edi_document(cancel=False)
            edi_document._generate_xml(order._l10n_es_tbai_get_values())
            xml_doc = edi_document._get_xml()
            xml_doc.remove(xml_doc.find("Signature", namespaces=NS_MAP))
            return xml_doc

        def assert_order_line(line, cantidad, unitario, total):
            self.assertEqual(line.find("Cantidad").text, cantidad)
            self.assertEqual(line.find("ImporteUnitario").text, unitario)
            self.assertEqual(line.find("ImporteTotal").text, total)

        def assert_tax_line(line, tipo_impositivo, base_imponible, Cuota_impuesto):
            self.assertEqual(line.find("TipoImpositivo").text, tipo_impositivo)
            self.assertEqual(line.find("BaseImponible").text, base_imponible)
            self.assertEqual(line.find("CuotaImpuesto").text, Cuota_impuesto)

        self.pos_config_usd.module_pos_discount = True
        discount_product = self.env.ref("pos_discount.product_product_consumable", raise_if_not_found=False)
        self.pos_config_usd.discount_product_id = discount_product

        product_price, discount, loyalty_price = 100, -10, -20
        LoyaltyProgram = self.env['loyalty.program']  # noqa: OLS03001
        LoyaltyProgram.search([]).write({'active': False})
        loyalty_product = self.env.ref('loyalty.gift_card_product_50')
        loyalty_product.write({'active': True})

        program_id = LoyaltyProgram.create_from_template('gift_card')['res_id']
        program = LoyaltyProgram.browse(program_id)
        program.pos_report_print_id = self.env.ref("loyalty.report_gift_card")
        loyalty_card = self.env['loyalty.card'].create({  # noqa: OLS03001
            'program_id': program_id,
            'points': -loyalty_price,
        })

        self.pos_config_usd.open_ui()
        tax_21_ids = self._get_tax_by_xml_id("s_iva21b").ids
        pos_order = {
            "amount_tax": 0.21 * (product_price + discount + loyalty_price),
            "amount_total": 1.21 * (product_price + discount + loyalty_price),
            "amount_paid": 0.0,
            "amount_return": 0.0,
            "session_id": self.pos_config_usd.current_session_id.id,
            "lines": [
                Command.create({
                        "product_id": self.product_a.id,
                        "price_unit": product_price,
                        "qty": 1,
                        "tax_ids": tax_21_ids,
                        "price_subtotal": product_price,
                        "price_subtotal_incl": product_price * 1.21,
                }),
                Command.create({
                        "product_id": discount_product.id,
                        "price_unit": discount,
                        "qty": 1,
                        "tax_ids": tax_21_ids,
                        "price_subtotal": discount,
                        "price_subtotal_incl": discount * 1.21,
                }),
                Command.create({
                        "product_id": loyalty_product.id,
                        "price_unit": loyalty_price,
                        "qty": 1,
                        "tax_ids": tax_21_ids,
                        "price_subtotal": loyalty_price,
                        "price_subtotal_incl": loyalty_price * 1.21,
                        "is_reward_line": True,
                        "reward_id": program.reward_ids.ids[0],
                        "coupon_id": loyalty_card.id,
                        "points_cost": -loyalty_price,
                }),
            ],
            "payment_ids": [
                Command.create({
                        "amount": 1.21 * (product_price + discount + loyalty_price),
                        "name": fields.Datetime.now(),
                        "payment_method_id": self.pos_config_usd.payment_method_ids[0].id,
                }),
            ],
            "uuid": "00044-003-0014",
        }
        results = self.env['pos.order'].sync_from_ui([pos_order])
        pos_order = self.env['pos.order'].browse(results['pos.order'][0]['id'])

        refund_action = pos_order.refund()
        pos_refund = self.env['pos.order'].browse(refund_action['res_id'])

        xml_doc = get_edi_doc_in_xml(pos_order)
        order_lines = xml_doc.find("Factura/DatosFactura/DetallesFactura")
        assert_order_line(order_lines[0], "1.00000000", "100.00000000", "121.00000000")
        assert_order_line(order_lines[1], "1.00000000", "-10.00000000", "-12.10000000")
        assert_order_line(order_lines[2], "1.00000000", "-20.00000000", "-24.20000000")
        # total amount is 84.70 (70.00 + 21% tax)
        self.assertEqual(xml_doc.find("Factura/DatosFactura/ImporteTotalFactura").text, "84.70")

        tax_lines = xml_doc.find(".//DesgloseIVA")
        self.assertEqual(len(tax_lines), 1)

        # check for applied_tax_amount, base_amount, tax_value
        assert_tax_line(tax_lines[0], "21.00", "70.00", "14.70")

        xml_doc = get_edi_doc_in_xml(pos_refund)
        order_lines = xml_doc.find("Factura/DatosFactura/DetallesFactura")
        assert_order_line(order_lines[0], "1.00000000", "-100.00000000", "-121.00000000")
        assert_order_line(order_lines[1], "1.00000000", "10.00000000", "12.10000000")
        assert_order_line(order_lines[2], "1.00000000", "20.00000000", "24.20000000")

        # total amount is -84.70 (-70.00 + 21% tax)
        self.assertEqual(xml_doc.find("Factura/DatosFactura/ImporteTotalFactura").text, "-84.70")

        tax_lines = xml_doc.find(".//DesgloseIVA")
        self.assertEqual(len(tax_lines), 1)

        # check for applied_tax_amount, base_amount, tax_value
        assert_tax_line(tax_lines[0], "21.00", "-70.00", "-14.70")

    def test_tbai_xml_tax_details_with_negative_line_in_order(self):
        self.pos_config_usd.open_ui()
        tax_21_ids = self._get_tax_by_xml_id("s_iva21b").ids
        line_vals = {
            "product_id": self.product_a.id,
            "price_unit": 20.0,
            "tax_ids": tax_21_ids,
        }
        pos_order = {
            "amount_tax": 0.0,
            "amount_total": 0.0,
            "amount_paid": 0.0,
            "amount_return": 0.0,
            "session_id": self.pos_config_usd.current_session_id.id,
            "lines": [
                Command.create({**line_vals, "qty": -1, "price_subtotal": -20.0, "price_subtotal_incl": -24.2}),
                Command.create({**line_vals, "qty": 1, "price_subtotal": 20.0, "price_subtotal_incl": 24.2}),
            ],
            "uuid": "00044-003-0015",
        }
        results = self.env['pos.order'].sync_from_ui([pos_order])
        pos_order = self.env['pos.order'].browse(results['pos.order'][0]['id'])

        edi_document = pos_order._l10n_es_tbai_create_edi_document(cancel=False)
        edi_document._generate_xml(pos_order._l10n_es_tbai_get_values())
        xml_doc = edi_document._get_xml()

        self.assertEqual(xml_doc.find("Factura/DatosFactura/ImporteTotalFactura").text, "0.00")
        tax_lines = xml_doc.find(".//DesgloseIVA")
        self.assertEqual(len(tax_lines), 1)
        self.assertEqual(tax_lines[0].find("TipoImpositivo").text, "21.00")
        self.assertEqual(tax_lines[0].find("BaseImponible").text, "0.00")
        self.assertEqual(tax_lines[0].find("CuotaImpuesto").text, "0.00")
