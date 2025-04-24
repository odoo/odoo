from datetime import datetime, timedelta

from odoo import Command, fields
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.tests import Form, freeze_time, tagged

from odoo.addons.l10n_pt_sale.tests.common import TestL10nPtSaleCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtSaleOrder(TestL10nPtSaleCommon):
    """
    The life of a PT quotation (OR) and sales order (NE), working documents each numbered in an AT series of
    its own type (Portaria 302/2016 4.3; Portaria 195/2020). One is issued -- numbered, signed and locked in
    one step -- when it first reaches the customer or another document (Despacho 8632/2014 2.1.1, 1.11), in
    date order within its series (Despacho 8632/2014 2.2.1).

    An invoice references the orders it invoices, which are issued with it (Portaria 302/2016 4.1.4.19.3,
    OrderReferences). A down payment is invoiced on receipt (CIVA 36(1)) and deducted from the final
    invoice. A quotation paid online is invoiced at once as an invoice-receipt (FR) (FAQ 0899).
    """

    # -------------------------------------------------------------------------
    # Series
    # -------------------------------------------------------------------------

    def test_sales_order_series_after_confirm_in_place(self):
        """
        An issued quotation confirmed in place by core's `action_confirm` keeps its type, its series and the date it
        was signed with, which core would move; a later sales order still gets a sales order series.
        """
        quotation = self.confirm_in_place(self.issue(self.make_order(date_order=datetime(2026, 6, 10, 9, 0))))
        self.assertRecordValues(quotation, [{
            'state': 'sale',
            'date_order': datetime(2026, 6, 10, 9, 0),
            'l10n_pt_document_type': 'quotation',
            'l10n_pt_at_series_id': self.series_or.id,
            'l10n_pt_document_number': 'OR 2026/00001',
        }])
        self.assertChainVerified(quotation)
        sales_order = self.confirm(self.make_order())
        self.assertEqual(sales_order.l10n_pt_at_series_id, self.series_ne)

    def test_missing_series_offers_prefilled_series(self):
        """
        Without a series of the document's type, the user is sent to a new series prefilled with that type and
        the company.
        """
        (self.series_or + self.series_ne).unlink()
        with self.assertRaises(RedirectWarning) as quotation_warning:
            self.make_order()
        self.assertEqual(quotation_warning.exception.args[1]['context'], {
            'l10n_pt_series_document_types': ['quotation'],
            'default_company_id': self.company_pt.id,
        })
        self.series_factory(document_type='quotation')
        quotation = self.make_order()
        with self.assertRaises(RedirectWarning) as order_warning:
            self.confirm(quotation)
        self.assertEqual(order_warning.exception.args[1]['context'], {
            'l10n_pt_series_document_types': ['sales_order'],
            'default_company_id': self.company_pt.id,
        })

    def test_series_form_offers_sales_order_series(self):
        """
        A series created from a quotation offers to create the sales order series under the same name, when
        the company has none; that one still needs its own AT validation code.
        """
        (self.series_or + self.series_ne).unlink()
        SeriesForm = self.env['l10n_pt.at.series'].with_context(
            l10n_pt_series_document_types=['quotation'],
            default_company_id=self.company_pt.id,
        )
        with Form(SeriesForm) as series_form:
            self.assertEqual(series_form.document_type, 'quotation')
            self.assertEqual(series_form.prefix, 'OR')
            self.assertEqual(series_form.company_id, self.company_pt)
            self.assertTrue(series_form.l10n_pt_create_sales_order_series)
            series_form.name = '2026'
            series_form.at_code = 'ATFORM0001'
        series_ne = self.env['l10n_pt.at.series'].search([
            ('company_id', '=', self.company_pt.id),
            ('document_type', '=', 'sales_order'),
        ])
        self.assertRecordValues(series_ne, [{'name': '2026', 'prefix': 'NE', 'at_code': False}])

        with Form(SeriesForm) as series_form:
            self.assertFalse(series_form.l10n_pt_create_sales_order_series)
            series_form.name = '2026B'
            series_form.at_code = 'ATFORM0002'
        self.assertEqual(self.env['l10n_pt.at.series'].search_count([
            ('company_id', '=', self.company_pt.id),
            ('document_type', '=', 'sales_order'),
        ]), 1)

    def test_series_without_at_code_refused(self):
        """An order cannot be issued in a series the AT has not validated, and consumes no number."""
        self.series_or.at_code = False
        quotation = self.make_order()
        with self.assertRaisesRegex(RedirectWarning, "has no AT validation code"), self.env.cr.savepoint():
            self.issue(quotation)
        self.series_or.at_code = 'ATLATE0001'
        self.issue(quotation)
        self.assertEqual(quotation.l10n_pt_document_number, 'OR 2026/00001')

    def test_issued_order_keeps_ended_series(self):
        """An issued order keeps the series it was issued in once that series ends; new ones need a valid series."""
        quotation = self.issue(self.make_order())
        series_2027 = self.series_factory(name='2027', document_type='quotation', date_start='2027-01-01', date_end='2027-12-31')
        with freeze_time('2027-01-04 10:00:00'):
            quotation.write({'validity_date': '2027-01-31'})
            self.assertEqual(quotation.l10n_pt_at_series_id, self.series_or)
            new_quotation = self.make_order()
            self.assertEqual(new_quotation.l10n_pt_at_series_id, series_2027)
            self.issue(new_quotation)
            self.assertEqual(new_quotation.l10n_pt_document_number, 'OR 2027/00001')

    # -------------------------------------------------------------------------
    # Issuing
    # -------------------------------------------------------------------------

    def test_triggers_issue(self):
        """
        Printing, an HTML render, opening the send wizard or Share and marking the quotation sent each issue it, in
        one signing call; other drafts stay unnumbered and editable. A salesman without accounting rights does so as
        themselves, without leaking a superuser environment.
        """
        def share(quotation):
            quotation.env['portal.share'].with_context(
                active_model='sale.order', active_id=quotation.id,
            ).default_get(['res_model', 'res_id', 'share_link'])

        for trigger_name, trigger in (
            ("print", self.print_pdf),
            ("HTML render", self.preview),
            ("send", self.send),
            ("share", share),
            ("mark as sent", lambda quotation: quotation.action_quotation_sent()),
        ):
            with self.subTest(trigger=trigger_name):
                quotation, other = (self.make_order() + self.make_order()).with_user(self.salesman)
                self.signing.reset()
                trigger(quotation)
                self.assertIssued(quotation)
                self.assertRecordValues(quotation, [{
                    'l10n_pt_document_type': 'quotation',
                    'locked': True,
                    'l10n_pt_issue_user_id': self.salesman.id,
                }])
                self.assertFalse(quotation.env.su)
                self.assertSignatureValid(quotation)
                self.assertEqual(self.signing.calls['sign_records'], 1)
                self.assertNotIssued(other)
                other.order_line.product_uom_qty = 2

    def test_sales_order_issued_at_first_use(self):
        """A sales order is not issued at confirmation but when invoiced, down payments included; the others are not."""
        for method, amount in (('delivered', None), ('percentage', 30)):
            with self.subTest(method=method):
                sales_order = self.confirm(self.make_order())
                other = self.confirm(self.make_order())
                self.assertNotIssued(sales_order + other)
                self.invoice(sales_order, method, amount)
                self.assertIssued(sales_order)
                self.assertSignatureValid(sales_order)
                self.assertNotIssued(other)

    def test_chronology(self):
        """
        No order is issued dated before the last one issued in its series (Despacho 8632/2014 2.2.1): it is
        dated the time it is issued. An order already issued keeps its date. One dated in the future is warned
        about: once issued, no other can be before that date.
        """
        older = self.issue(self.make_order(date_order=datetime(2026, 6, 10, 9, 0)))
        self.issue(self.make_order(date_order=datetime(2026, 6, 12, 9, 0)))
        late = self.make_order(date_order=datetime(2026, 6, 11, 9, 0))
        self.issue(late)
        self.assertIssued(late)
        self.assertEqual(late.date_order, fields.Datetime.now())
        self.issue(older)
        self.assertEqual(older.date_order, datetime(2026, 6, 10, 9, 0))

        future = self.make_order(date_order=fields.Datetime.now() + timedelta(days=1))
        self.assertTrue(future.l10n_pt_show_future_date_warning)
        self.assertFalse(self.make_order().l10n_pt_show_future_date_warning)
        self.issue(future)
        with self.assertRaisesRegex(UserError, "dated earlier than the last document issued"):
            self.issue(self.make_order())

    # -------------------------------------------------------------------------
    # Lines
    # -------------------------------------------------------------------------

    def test_line_rules(self):
        """
        Every priced line carries one VAT tax, withholding aside, and a positive amount: the SAF-T has room for
        one tax per line. An order charging no VAT names its exemption reason, also with a tax stored before that rule.
        """
        withholding = self.env['account.tax'].create({
            'name': 'Retenção IRS 25%', 'amount': -25.0, 'type_tax_use': 'sale', 'company_id': self.company_pt.id,
        })
        for lines, message in (
            ([{'tax_ids': self.env['account.tax']}], "without VAT tax"),
            ([{'tax_ids': self.tax_sale_23 + self.tax_sale_exempt}], "can only carry one tax"),
            ([{'price_unit': 0.0}], "amount of 0 are not allowed"),
            ([{'price_unit': -10.0}], "cannot create a Quotation with negative lines"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValidationError, message), self.env.cr.savepoint():
                self.make_order(lines=lines)
        self.assertTrue(self.make_order(lines=[
            {'display_type': 'line_section', 'name': 'Serviços'},
            {'tax_ids': self.tax_sale_23 + withholding},
            {'display_type': 'line_note', 'name': 'Entrega em 5 dias'},
        ]))

        self.tamper(self.tax_sale_exempt, 'l10n_pt_tax_exemption_reason', None)
        quotation = self.make_order(lines=[{'tax_ids': self.tax_sale_exempt}])
        with self.assertRaisesRegex(ValidationError, "needs a VAT exemption reason"):
            self.issue(quotation)

    def test_pricelist_discount_kept(self):
        """The pricelist's discount is kept as the line discount, and the global discount applies on top of it."""
        self.env.ref('base.user_root').group_ids += self.env.ref('sale.group_discount_per_so_line')
        pricelist = self.env['product.pricelist'].create({
            'name': "Desconto 15%",
            'company_id': False,
            'item_ids': [Command.create({'compute_price': 'percentage', 'percent_price': 15.0, 'applied_on': '3_global'})],
        })
        quotation = self.make_order(pricelist=pricelist)
        self.assertRecordValues(quotation.order_line, [{'l10n_pt_line_discount': 15.0, 'discount': 15.0}])
        quotation.l10n_pt_global_discount = 10.0
        self.assertRecordValues(quotation.order_line, [{'l10n_pt_line_discount': 15.0, 'discount': 23.5}])

    # -------------------------------------------------------------------------
    # Confirmation
    # -------------------------------------------------------------------------

    def test_confirm_unissued_quotation_in_place(self):
        """
        Confirming an unissued quotation makes it the sales order, with the type and series of one, issued as an
        NE at its first print.
        """
        other_series_or = self.series_factory(document_type='quotation', name='2026B')
        quotation = self.make_order(l10n_pt_at_series_id=other_series_or.id)
        self.assertEqual(self.confirm(quotation), quotation)
        self.assertRecordValues(quotation, [{
            'state': 'sale',
            'l10n_pt_document_type': 'sales_order',
            'l10n_pt_at_series_id': self.series_ne.id,
            'l10n_pt_quotation_id': False,
            'l10n_pt_sales_order_count': 0,
        }])
        self.assertNotIssued(quotation)
        self.issue(quotation)
        self.assertEqual(quotation.l10n_pt_document_number, 'NE 2026/00001')
        self.assertSignatureValid(quotation)

    def test_confirm_issued_quotation_keeps_it(self):
        """
        Confirming an issued quotation, as its salesman, leaves it as issued, signed and locked, and confirms a new
        sales order copied from it, not issued yet.
        """
        quotation = self.make_order(lines=[{}, {'price_unit': 50.0}]).with_user(self.salesman)
        self.print_pdf(quotation)
        sales_order = self.confirm(quotation)
        self.assertNotEqual(sales_order, quotation)
        self.assertFalse(sales_order.env.su)
        self.assertRecordValues(quotation, [{
            'state': 'sent',
            'l10n_pt_ordered': True,
            'locked': True,
            'l10n_pt_document_type': 'quotation',
            'l10n_pt_document_number': 'OR 2026/00001',
            'l10n_pt_sales_order_count': 1,
        }])
        self.assertSignatureValid(quotation)
        self.assertRecordValues(sales_order, [{
            'state': 'sale',
            'l10n_pt_quotation_id': quotation.id,
            'l10n_pt_document_type': 'sales_order',
            'l10n_pt_at_series_id': self.series_ne.id,
            'amount_total': quotation.amount_total,
            'partner_id': quotation.partner_id.id,
        }])
        self.assertEqual(sales_order.order_line.mapped('price_unit'), quotation.order_line.mapped('price_unit'))
        self.assertNotIssued(sales_order)
        self.assertEqual(quotation.action_l10n_pt_view_sales_orders()['res_id'], sales_order.id)
        self.assertEqual(sales_order.action_l10n_pt_view_quotation()['res_id'], quotation.id)

    def test_confirm_twice(self):
        """
        Confirming a quotation again opens its sales order rather than creating a second one, unless that sales
        order was cancelled. The quotation is flagged ordered meanwhile; one confirmed in place never is.
        """
        quotation, other = self.issue(self.make_order()), self.make_order()
        orders = quotation + other
        self.assertFalse(any(orders.mapped('l10n_pt_ordered')))
        sales_order = self.confirm(quotation)
        self.assertRecordValues(quotation, [{'state': 'sent', 'l10n_pt_ordered': True}])
        self.assertEqual(orders.filtered_domain([('l10n_pt_ordered', '=', False)]), other)
        self.assertEqual(orders.search([('id', 'in', orders.ids), ('l10n_pt_ordered', '=', False)]), other)
        self.assertEqual(orders.search([('id', 'in', orders.ids), ('l10n_pt_ordered', '=', True)]), quotation)
        self.assertEqual(self.confirm(other), other)
        self.assertFalse(other.l10n_pt_ordered)

        self.assertEqual(self.confirm(quotation), sales_order)
        with self.assertRaisesRegex(UserError, "was already confirmed into the sales order"):
            quotation._l10n_pt_create_sales_order()
        self.assertEqual(quotation.l10n_pt_sales_order_ids, sales_order)

        self.cancel(sales_order)
        self.assertFalse(quotation.l10n_pt_ordered)
        self.assertFalse(orders.search([('id', 'in', orders.ids), ('l10n_pt_ordered', '=', True)]))
        new_sales_order = self.confirm(quotation)
        self.assertNotIn(new_sales_order, quotation + sales_order)
        self.assertEqual(quotation.l10n_pt_sales_order_ids, sales_order + new_sales_order)
        self.assertEqual(quotation.l10n_pt_document_number, 'OR 2026/00001')

    def test_customer_accepts_issued_quotation(self):
        """
        A customer signing an issued quotation confirms a new sales order from it, and gets its confirmation
        mail; the quotation stays as issued, holding the signature. No person issues that sales order: it records
        its quotation's issuer.
        """
        quotation = self.issue(self.make_order(require_signature=True, require_payment=False))
        self.assertEqual(quotation.l10n_pt_issue_user_id, self.env.user)
        sales_order = self.accept(quotation.with_user(self.env.ref('base.public_user')).sudo())
        self.assertNotEqual(sales_order, quotation)
        self.assertRecordValues(quotation, [{
            'state': 'sent',
            'l10n_pt_ordered': True,
            'locked': True,
            'l10n_pt_document_number': 'OR 2026/00001',
            'signed_by': "Cliente PT",
        }])
        self.assertSignatureValid(quotation)
        self.assertRecordValues(sales_order, [{
            'state': 'sale',
            'l10n_pt_quotation_id': quotation.id,
            'l10n_pt_document_type': 'sales_order',
            'l10n_pt_at_series_id': self.series_ne.id,
            'signed_by': "Cliente PT",
            'signed_on': quotation.signed_on,
        }])
        self.assertTrue(sales_order.signature)
        self.assertEqual(sales_order.signature, quotation.signature)
        # The confirmation mail attaches the sales order's first print, which issues it and shows the signature.
        attachment = sales_order.message_ids.attachment_ids
        self.assertEqual(len(attachment), 1)
        self.assertIn('name="signature"', attachment.raw.decode())
        self.assertIssued(sales_order)
        self.assertEqual(sales_order.l10n_pt_print_version, 'original')
        self.assertEqual(sales_order.l10n_pt_issue_user_id, self.env.user)
        self.assertFalse(quotation._has_to_be_signed())

    def test_customer_accepts_unissued_quotation(self):
        """
        A customer who signs an unissued quotation (a shared link) confirms it in place; no person having issued it,
        it records its salesperson as issuer.
        """
        quotation = self.make_order(require_signature=True, require_payment=False)
        self.assertEqual(self.accept(quotation.with_user(self.env.ref('base.public_user')).sudo()), quotation)
        self.assertRecordValues(quotation, [{
            'state': 'sale',
            'l10n_pt_document_type': 'sales_order',
            'l10n_pt_at_series_id': self.series_ne.id,
            'l10n_pt_sales_order_count': 0,
            'l10n_pt_issue_user_id': self.salesman.id,
        }])
        self.assertIssued(quotation)

    # -------------------------------------------------------------------------
    # Cancellation and deletion
    # -------------------------------------------------------------------------

    def test_cancel_issued_asks_reason(self):
        """
        An issued order is cancelled, by its salesman too, only with a reason (Portaria 302/2016 4.3.4.3.3), recorded
        with who cancelled it and when; mass cancel and RPC are refused without one. It then stays in its series:
        neither reset to draft nor deleted (DL 28/2019 art. 7).
        """
        quotation = self.issue(self.make_order())
        as_salesman = quotation.with_user(self.salesman)
        with self.assertRaisesRegex(UserError, "can only be cancelled with a reason"):
            as_salesman._action_cancel()
        self.assertEqual(as_salesman.action_cancel()['res_model'], 'l10n_pt.cancel')
        self.assertEqual(quotation.state, 'draft')
        with freeze_time('2026-06-15 11:30:00'):
            self.cancel(as_salesman, reason="  Cliente desistiu  ")
        self.assertRecordValues(quotation, [{
            'state': 'cancel',
            'locked': True,
            'l10n_pt_cancel_reason': "Cliente desistiu",
            'l10n_pt_cancel_user_id': self.salesman.id,
            'l10n_pt_cancel_date': datetime(2026, 6, 15, 11, 30),
            'l10n_pt_document_number': 'OR 2026/00001',
        }])
        self.assertQrFields(quotation, {'E': 'A'})
        self.assertChainVerified(quotation)
        with self.assertRaisesRegex(UserError, "cannot be reset to draft"):
            quotation.action_draft()
        with self.assertRaisesRegex(UserError, "cannot be deleted"):
            quotation.unlink()

    def test_unissued_order_cancels_directly(self):
        """An unissued quotation is cancelled without a reason and records nothing; it can go back to draft."""
        quotation = self.cancel(self.make_order())
        self.assertRecordValues(quotation, [{
            'state': 'cancel',
            'l10n_pt_document_type': False,
            'l10n_pt_cancel_user_id': False,
            'l10n_pt_cancel_date': False,
        }])
        self.assertNotIssued(quotation)
        cancelled_at_creation = self.make_order(state='cancel')
        self.assertFalse(cancelled_at_creation.l10n_pt_at_series_id)
        quotation.action_draft()
        self.assertEqual(quotation.state, 'draft')

    def test_issued_quotation_freezes_its_master_data(self):
        """
        Once a quotation is issued, its series, its customer's NIF and its products' names no longer change (Despacho
        8632/2014 1.9, 3.3.3, 3.3.5); a draft locks nothing.
        """
        self.make_order()
        self.partner_pt.vat = 'PT502011378'
        self.product_a.name = 'Produto A'
        self.issue(self.make_order())
        with self.assertRaisesRegex(UserError, "already issued"):
            self.series_or.at_code = 'ATOTHER01'
        with self.assertRaisesRegex(UserError, "already issued"):
            self.series_or.unlink()
        with self.assertRaisesRegex(UserError, "cannot change the VAT number"):
            self.partner_pt.vat = 'PT501964843'
        with self.assertRaisesRegex(UserError, "used on Portuguese documents"):
            self.product_a.name = 'Produto A2'

    # -------------------------------------------------------------------------
    # Invoicing
    # -------------------------------------------------------------------------

    def test_invoice_carries_discounts(self):
        """The line and global discounts of an order are combined on each line; its invoice keeps them and the amounts."""
        sales_order = self.confirm(self.make_order(
            lines=[{'price_unit': 1234.568, 'l10n_pt_line_discount': 10.0}, {'price_unit': 756.81}],
            l10n_pt_global_discount=10.0,
        ))
        self.assertRecordValues(sales_order.order_line, [
            {'discount': 19.0, 'price_subtotal': 1000.0},
            {'discount': 10.0, 'price_subtotal': 681.13},
        ])
        amounts = {'amount_untaxed': 1681.13, 'amount_tax': 386.66, 'amount_total': 2067.79}
        self.assertRecordValues(sales_order, [amounts])
        invoice = self.invoice(sales_order)
        self.assertRecordValues(invoice, [{'l10n_pt_global_discount': 10.0, **amounts}])
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'l10n_pt_line_discount': 10.0, 'discount': 19.0, 'price_subtotal': 1000.0},
            {'l10n_pt_line_discount': 0.0, 'discount': 10.0, 'price_subtotal': 681.13},
        ])

    # -------------------------------------------------------------------------
    # Down payments
    # -------------------------------------------------------------------------

    def test_down_payment_product(self):
        """
        Down payment lines carry the company's 'Adiantamento' product, created once when first needed and
        handed back without sudo.
        """
        self.assertFalse(self.company_pt.l10n_pt_down_payment_product_id)
        product = self.company_pt.with_user(self.salesman)._l10n_pt_get_down_payment_product()
        self.assertFalse(product.env.su)
        self.assertEqual(product.env.uid, self.salesman.id)
        self.assertRecordValues(product, [{
            'name': 'Adiantamento',
            'default_code': 'ADIANTAMENTO',
            'company_id': self.company_pt.id,
            'sale_ok': False,
        }])
        self.assertEqual(self.company_pt._l10n_pt_get_down_payment_product(), product)

    def test_final_invoice_deducts_down_payment(self):
        """
        The final invoice deducts the down payment, on the company's down payment product, as a negative line; the
        down payment invoice has to be issued first, or is issued with it when handed out at once
        (`l10n_pt_issue_automatically`).
        """
        def down_payment_lines(invoice):
            return invoice.invoice_line_ids.filtered(lambda line: line.is_downpayment and line.display_type == 'product')

        sales_order = self.confirm(self.make_order())
        down_payment = self.post(self.invoice(sales_order, 'percentage', 30))
        self.assertEqual(down_payment.amount_total, 36.9)
        self.assertEqual(down_payment_lines(down_payment).product_id, self.company_pt.l10n_pt_down_payment_product_id)
        final = self.invoice(sales_order)
        self.assertRecordValues(down_payment_lines(final), [{'quantity': -1.0, 'price_unit': 30.0}])
        self.assertEqual(final.amount_total, 86.1)
        with self.assertRaisesRegex(UserError, "A final invoice needs these invoices to be issued first"), self.env.cr.savepoint():
            self.post(final)
        self.post(final.with_context(l10n_pt_issue_automatically=True))
        self.assertIssued(down_payment + final)

    # -------------------------------------------------------------------------
    # Online payment
    # -------------------------------------------------------------------------

    def _payable_quotation(self, **vals):
        return self.make_order(**{'require_signature': False, 'require_payment': True, 'prepayment_percent': 1.0, **vals})

    def test_quotation_paid_online(self):
        """
        An issued quotation paid online stays as issued: a new sales order is confirmed from it, and gets the
        payment, its automatic invoice (an FR issued at once) and the customer's landing page. No person processes
        the payment: the sales order records its quotation's issuer, and the invoice its salesperson.
        """
        quotation = self.issue(self._payable_quotation())
        transaction = self.pay_online(quotation, automatic_invoice=True, user=self.env.ref('base.public_user'))
        sales_order = quotation.l10n_pt_sales_order_ids
        self.assertEqual(len(sales_order), 1)
        self.assertRecordValues(quotation, [{'state': 'sent', 'locked': True, 'l10n_pt_document_number': 'OR 2026/00001', 'l10n_pt_ordered': True}])
        self.assertRecordValues(sales_order, [{'state': 'sale', 'l10n_pt_document_number': 'NE 2026/00001'}])
        self.assertEqual(transaction.sale_order_ids, sales_order)
        self.assertEqual(transaction.landing_route, sales_order.get_portal_url())
        self.assertFalse(quotation.invoice_ids)
        invoice = sales_order.invoice_ids
        self.assertRecordValues(invoice, [{'state': 'posted', 'l10n_pt_document_type': 'out_invoice_receipt'}])
        self.assertIn(invoice.payment_state, ('in_payment', 'paid'))
        self.assertIssued(invoice)
        self.assertIssued(sales_order)
        self.assertEqual(sales_order.l10n_pt_issue_user_id, self.env.user)
        self.assertEqual(invoice.l10n_pt_issue_user_id, self.salesman)

    def test_payment_of_quotation_confirmed_before(self):
        """An issued quotation confirmed from its form, then paid through a link sent before, pays that sales order."""
        quotation = self.issue(self._payable_quotation())
        sales_order = self.confirm(quotation)
        transaction = self.pay_online(quotation)
        self.assertEqual(quotation.l10n_pt_sales_order_ids, sales_order)
        # Not confirmed again: still a quotation, sent once confirmed into its sales order.
        self.assertEqual(quotation.state, 'sent')
        self.assertEqual(transaction.sale_order_ids, sales_order)
        self.assertEqual(transaction.landing_route, sales_order.get_portal_url())

    def test_partial_payment_confirms_nothing(self):
        """A partial payment of an issued quotation confirms nothing."""
        quotation = self.issue(self._payable_quotation())
        self.pay_online(quotation, amount=50.0)
        self.assertFalse(quotation.l10n_pt_sales_order_ids)
        self.assertEqual(quotation.state, 'draft')

    def test_back_office_invoice_of_order_paid_online(self):
        """
        An unissued quotation (a shared link) paid online is confirmed in place. Invoiced from the back office
        afterwards, it gets an invoice (FT), issued as it is posted, since the payment settles it at once.
        """
        quotation = self._payable_quotation()
        transaction = self.pay_online(quotation)
        self.assertEqual(transaction.sale_order_ids, quotation)
        self.assertRecordValues(quotation, [{
            'state': 'sale',
            'l10n_pt_document_type': 'sales_order',
            'l10n_pt_at_series_id': self.series_ne.id,
            'l10n_pt_sales_order_count': 0,
        }])
        self.assertFalse(self.env['sale.order'].search([('l10n_pt_at_series_id', '=', self.series_or.id)]))
        self.assertFalse(quotation.invoice_ids)
        invoice = self.post(self.invoice(quotation))
        self.assertEqual(quotation.l10n_pt_document_number, 'NE 2026/00001')
        self.assertRecordValues(invoice, [{'state': 'posted', 'l10n_pt_document_type': 'out_invoice', 'amount_residual': 0.0}])
        self.assertIssued(invoice)

    def test_final_invoice_after_online_prepayment(self):
        """
        The final invoice after a prepayment is no invoice-receipt while unpaid: an FR is paid when it is
        issued (AT, 'Guia de utilização Faturas e Recibos').
        """
        quotation = self._payable_quotation(prepayment_percent=0.3)
        sales_order = self.pay_online(quotation, amount=round(quotation.amount_total * 0.3, 2), automatic_invoice=True).sale_order_ids
        down_payment = sales_order.invoice_ids
        self.assertRecordValues(down_payment, [{'state': 'posted', 'l10n_pt_document_type': 'out_invoice_receipt'}])
        final = self.post(self.invoice(sales_order))
        self.assertTrue(final.amount_residual)
        self.assertNotEqual(final.l10n_pt_document_type, 'out_invoice_receipt')

    # -------------------------------------------------------------------------
    # Performance
    # -------------------------------------------------------------------------
    # Measured as independence from the number of orders rather than as an exact budget.

    def _count_queries(self, function):
        """The queries ``function`` runs from a cold record cache, the registry's caches warm."""
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        function()
        self.env.flush_all()
        return self.env.cr.sql_log_count - before

    def test_series_lookup_independent_of_orders(self):
        """Orders looking for their series look it up once per company and type, however many they are."""
        def series_queries(order_count):
            orders = self.env['sale.order'].concat(*(self.make_order() for _i in range(order_count)))
            for order in orders:
                self.tamper(order, 'l10n_pt_at_series_id', None)
            queries = self._count_queries(orders._compute_l10n_pt_at_series_id)
            self.assertGreater(queries, 0)
            self.assertEqual(orders.l10n_pt_at_series_id, self.series_or)
            return queries

        series_queries(1)  # warm-up
        self.assertEqual(series_queries(1), series_queries(5))
