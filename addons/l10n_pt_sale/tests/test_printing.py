import re
from datetime import datetime
from unittest.mock import patch

from odoo.tests import HttpCase, tagged

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER
from odoo.addons.l10n_pt_certification.tests.common import (
    CANCELLED,
    ORIGINAL,
    REPRINT,
)
from odoo.addons.l10n_pt_sale.tests.common import SIGNATURE, TestL10nPtSaleCommon

SALES_ORDER_NOTICE = 'id="l10n_pt_sales_order_notice"'
REPORT_BUTTON = 'id="print_invoice_report"'
ACCEPT_BUTTON = 'data-bs-target="#modalaccept"'


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtSalePrinting(TestL10nPtSaleCommon, HttpCase):
    """
    The first print of an order is its Original, every later one a "2ª Via" keeping the original's content,
    asked a reason, and marked once the order is cancelled (Despacho 8632/2014 2.2.15, 2.2.16). It prints
    its number, ATCUD and AT designation, dates as DD-MM-AAAA, and never the generic NIF 999999990 (Despacho
    8632/2014 2.2.4; Portaria 195/2020). Signatures being deterministic, values are literal.

    Only an internal user issues a quotation, by sending, sharing or printing it: the customer's page never
    does, and hands out no report of an unissued one (Despacho 8632/2014 2.2.1).
    """

    # -------------------------------------------------------------------------
    # Printing
    # -------------------------------------------------------------------------

    def test_original_then_reprint(self):
        """
        The first print of an order is its Original, stored; every later one a 2ª Via with the same content, even
        after the customer changed, marked "Documento Cancelado" once the order is cancelled.
        """
        quotation = self.make_order()
        original = self.print_pdf(quotation)
        self.assertIn(ORIGINAL, original)
        self.assertIn('Cliente PT', original)
        self.assertNotIn(CANCELLED, original)
        self.assertEqual(quotation.l10n_pt_print_version, 'original')

        self.partner_pt.name = 'Novo Nome Lda'
        reprint = self.print_pdf(quotation)
        self.assertIn(REPRINT, reprint)
        self.assertNotIn(ORIGINAL, reprint)
        self.assertIn('Cliente PT', reprint)
        self.assertNotIn('Novo Nome Lda', reprint)
        self.assertEqual(quotation.l10n_pt_print_version, 'reprint')
        self.assertEqual(len(self.stored_prints(quotation)), 1)

        self.cancel(quotation)
        cancelled = self.print_pdf(quotation)
        self.assertIn(REPRINT, cancelled)
        self.assertIn(CANCELLED, cancelled)

    def test_printed_content(self):
        """
        The order prints its number, AT designation, dates as DD-MM-AAAA, ATCUD as ATCUD:code-n, and the
        exemption reason of each exempt line.
        """
        quotation = self.make_order(
            date_order=datetime(2026, 6, 10, 9, 0),
            validity_date='2026-07-10',
            lines=[{}, {'tax_ids': self.tax_sale_exempt}],
        )
        html = self.print_pdf(quotation)
        self.assertIn('OR 2026/00001', html)
        self.assertIn('Orçamento', html)
        self.assertIn('10-06-2026', html)
        self.assertIn('10-07-2026', html)
        self.assertIn(f'ATCUD:{self.series_or.at_code}-00001', html)
        exempt_line = quotation.order_line[1]
        self.assertTrue(exempt_line._l10n_pt_get_line_vat_exemptions_reasons())
        self.assertIn(exempt_line._l10n_pt_get_line_vat_exemptions_reasons(), html)
        sales_order = self.confirm(quotation)
        self.assertEqual(sales_order._l10n_pt_get_document_type_designation(), 'Nota de encomenda')

    def test_customer_without_nif(self):
        """A customer with the generic NIF is printed "Consumidor final", never as 999999990."""
        customer = self.env['res.partner'].create({'name': 'Cliente Anónimo', 'vat': '999999990', 'country_id': self.env.ref('base.pt').id})
        html = self.print_pdf(self.make_order(partner=customer))
        self.assertIn('Consumidor final', html)
        # The QR code itself carries 999999990 (spec v1.1, field B): only the printed text is checked.
        html = re.sub(r'src="/report/barcode/[^"]*"', '', html)
        self.assertNotIn('999999990', html)

    def test_reprint_reason(self):
        """Sending an order already printed asks for a reason, logged in the chatter (Despacho 8632/2014 2.2.16)."""
        self.company_pt.external_report_layout_id = self.env.ref('web.external_layout_standard')
        quotation = self.make_order()
        first_send = quotation.with_context(check_document_layout=True).action_quotation_send()
        self.assertEqual(first_send['res_model'], 'mail.compose.message')
        self.print_pdf(quotation)
        action = quotation.with_context(check_document_layout=True).action_quotation_send()
        self.assertEqual(action['res_model'], 'l10n_pt.reprint.reason')
        result = self.env['l10n_pt.reprint.reason'].with_context(
            active_model='sale.order', active_ids=quotation.ids,
        ).create({'reason': 'Cliente perdeu o original'}).action_log_and_print()
        self.assertEqual(result['res_model'], 'mail.compose.message')
        self.assertIn('Cliente perdeu o original', quotation.message_ids[:1].body)

    def test_pro_forma_issues_nothing(self):
        """A pro-forma is not the quotation: printing one issues nothing."""
        quotation = self.make_order()
        self.print_pdf(quotation, 'sale.action_report_pro_forma_invoice')
        self.assertNotIssued(quotation)

    # -------------------------------------------------------------------------
    # QR code
    # -------------------------------------------------------------------------

    def test_quotation_qr(self):
        """A mainland quotation: every field, in order (spec v1.1 section 4); D is its SAF-T WorkType."""
        quotation = self.issue(self.make_order())
        self.assertEqual(
            quotation.l10n_pt_qr_code_str,
            f"A:123456789*B:501964843*C:PT*D:OR*E:N*F:20260615*G:OR 2026/00001*H:{self.series_or.at_code}-00001*"
            f"I1:PT*I7:100.00*I8:23.00*N:23.00*O:123.00*Q:I87w*R:{PT_CERTIFICATION_NUMBER}",
        )

    # -------------------------------------------------------------------------
    # Portal
    # -------------------------------------------------------------------------

    def _portal_url(self, order, **params):
        query = '&'.join(f'{key}={value}' for key, value in {'access_token': order._portal_ensure_token(), **params}.items())
        return f'/my/orders/{order.id}?{query}'

    def test_report_from_portal(self):
        """
        Neither the form's Preview nor the customer's page issues a quotation. Unissued, its page offers no report,
        and asking for one leads back to the page; once issued, the customer gets it.
        """
        quotation = self.make_order()
        quotation.action_preview_sale_order()
        response = self.url_open(self._portal_url(quotation))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(REPORT_BUTTON, response.text)
        self.assertNotIssued(quotation)
        for report_type in ('html', 'pdf'):
            with self.subTest(report_type=report_type):
                response = self.url_open(self._portal_url(quotation, report_type=report_type), allow_redirects=False)
                self.assertIn(response.status_code, (302, 303))
                self.assertIn(f'/my/orders/{quotation.id}', response.headers['Location'])
                self.assertNotIn('report_type', response.headers['Location'])
                self.assertNotIssued(quotation)

        self.issue(quotation)
        self.assertIn(REPORT_BUTTON, self.url_open(self._portal_url(quotation)).text)
        response = self.url_open(self._portal_url(quotation, report_type='pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(quotation.l10n_pt_document_number, response.text)

    def test_confirmed_quotation_not_offered(self):
        """
        A quotation confirmed into a sales order is accepted: it is not to be signed or paid again, and its page
        links to the sales order instead of offering it.
        """
        quotation = self.issue(self.make_order(require_signature=True, require_payment=True))
        self.assertTrue(quotation._has_to_be_signed())
        self.assertTrue(quotation._has_to_be_paid())
        page = self.url_open(self._portal_url(quotation)).text
        self.assertIn(ACCEPT_BUTTON, page)
        self.assertNotIn(SALES_ORDER_NOTICE, page)

        sales_order = self.confirm(quotation)
        self.assertFalse(quotation._has_to_be_signed())
        self.assertFalse(quotation._has_to_be_paid())
        page = self.url_open(self._portal_url(quotation)).text
        self.assertNotIn(ACCEPT_BUTTON, page)
        self.assertIn(SALES_ORDER_NOTICE, page)
        self.assertIn(f'/my/orders/{sales_order.id}?access_token=', page)

    def test_accept_lands_on_sales_order(self):
        """The customer who signs an issued quotation lands on the sales order confirmed from it."""
        quotation = self.issue(self.make_order(require_signature=True, require_payment=False))
        # Its confirmation mail fails to render as the public user over HTTP in this class; the in-process
        # acceptance tests send it.
        with patch.object(self.registry['sale.order'], '_send_order_confirmation_mail', lambda orders: None):
            result = self.make_jsonrpc_request(f'/my/orders/{quotation.id}/accept', {
                'access_token': quotation._portal_ensure_token(),
                'name': "Cliente PT",
                'signature': SIGNATURE,
            })
        sales_order = quotation.l10n_pt_sales_order_ids
        self.assertEqual(len(sales_order), 1)
        self.assertTrue(result['redirect_url'].startswith(f'/my/orders/{sales_order.id}?'), result['redirect_url'])
        self.assertIn('message=sign_ok', result['redirect_url'])
        self.assertIn("Your order has been confirmed.", self.url_open(result['redirect_url']).text)

    def test_customer_declines_issued_quotation(self):
        """
        A customer declining an issued quotation cancels it with their message as its reason (Portaria
        302/2016 4.3.4.3.3), recorded under its salesperson.
        """
        quotation = self.issue(self.make_order(require_signature=True, require_payment=False))
        page = self.url_open(self._portal_url(quotation)).text
        csrf_token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        response = self.url_open(f'/my/orders/{quotation.id}/decline', data={
            'access_token': quotation._portal_ensure_token(),
            'decline_message': "  Preço acima do previsto  ",
            'csrf_token': csrf_token,
        })
        self.assertEqual(response.status_code, 200)
        quotation.invalidate_recordset()
        self.assertRecordValues(quotation, [{
            'state': 'cancel',
            'l10n_pt_cancel_reason': "Preço acima do previsto",
            'l10n_pt_cancel_user_id': self.salesman.id,
            'l10n_pt_document_number': 'OR 2026/00001',
        }])
        self.assertTrue(quotation.l10n_pt_cancel_date)
