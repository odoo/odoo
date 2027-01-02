# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import re
from datetime import datetime
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, tagged

from .common import L10nCnEdiTestCommon
from odoo.addons.l10n_cn_edi_yunshui.tools import L10nCnEdiProviderUnreachable

RED_FORM_ISSUED_AT_ONCE = {'uuid': 'a' * 32, 'number': '67045685257273632319', 'bureau_state': '01', 'red_fapiao_no': 'red-fapiao-789'}


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nCnEdiFlow(L10nCnEdiTestCommon):

    def setUp(self):
        super().setUp()
        # The cron polls every pending form it knows, inbound ones included.
        self.responses['query_red_form'] = {'bureau_state': '02'}

    # ------------------------------------------------------------------
    # Blue fapiao
    # ------------------------------------------------------------------

    def test_reversal_preserves_manual_tax_category(self):
        invoice = self._create_posted_invoice()
        line = invoice.invoice_line_ids
        category = line.l10n_cn_tax_category_id
        line.product_id = False
        line.l10n_cn_tax_category_id = category

        credit_note = self._reverse(invoice)

        self.assertEqual(credit_note.invoice_line_ids.l10n_cn_tax_category_id, category)

    def test_offline_issue_does_not_mark_failed(self):
        invoice = self._create_posted_invoice()
        self.responses['ensure_ready'] = UserError("Offline: DNS failure")

        error = self._issue(invoice)

        self.assertEqual(error, "Offline: DNS failure")
        self.assertEqual(invoice.l10n_cn_edi_state, 'not_sent')
        self.assertFalse(invoice.l10n_cn_edi_document_ids)
        self.assertNotIn('issue', [method for method, _args in self.client.calls])

    def test_issue_records_the_fapiao(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {
            'state': 'issued',
            'fapiao_no': '24442000000071309399',
            'fapiao_date': datetime(2026, 9, 23, 2, 0),
        }

        self.assertIsNone(self._issue(invoice))

        self.assertRecordValues(invoice, [{
            'l10n_cn_edi_state': 'issued',
            'l10n_cn_edi_fapiao_no': '24442000000071309399',
            'l10n_cn_edi_fapiao_date': datetime(2026, 9, 23, 2, 0),
        }])
        doc = self._fapiao(invoice)
        self.assertRecordValues(doc, [{
            'state': 'issued',
            'fapiao_no': '24442000000071309399',
            'fapiao_date': datetime(2026, 9, 23, 2, 0),
        }])
        payload = self.client.calls[-1][1][0]
        self.assertEqual(payload['fpqqlsh'], doc.serial_no)
        self.assertEqual(payload['payerName'], self.partner_a.name)

    def test_issue_keeps_what_was_sent_on_the_invoice(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'sent'}

        self._issue(invoice)

        doc = self._fapiao(invoice)
        self.assertRecordValues(doc.sent_data_id, [{
            'name': f"{doc.serial_no}.json",
            'res_model': 'account.move',
            'res_id': invoice.id,
        }])
        sent = json.loads(doc.sent_data_id.raw.content)
        self.assertEqual(sent['fpqqlsh'], doc.serial_no)
        self.assertEqual(sent['invoiceAmount'], f"{invoice.amount_total:.2f}")

    def test_issue_sends_the_terms_as_plain_text(self):
        invoice = self._create_posted_invoice()
        invoice.narration = '<p>Pay within 30 days</p>'

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual(payload['bz'], "Pay within 30 days")

    def test_foreign_currency_invoice_is_issued_in_cny(self):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2019-01-01',
            'currency_id': self.setup_other_currency('USD').id,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 1000.0, 'tax_ids': self.tax_sale_a.ids})],
        })
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual(invoice.amount_total, 1130.0)
        self.assertEqual(payload['invoiceAmount'], "565.00")
        self.assertEqual([item['amount'] for item in payload['invoiceItems']], ["565.00"])

    def test_foreign_currency_lines_add_up_to_the_cny_total(self):
        usd = self.setup_other_currency('USD', rates=[('2019-01-01', 0.1404)])
        tax = self._sale_tax(13)
        for rounding in ('round_per_line', 'round_globally'):
            self.company_data['company'].tax_calculation_rounding_method = rounding
            invoice = self._invoice_of([
                {'price_unit': 33.33, 'quantity': 3, 'discount': 7.0, 'tax_ids': tax.ids},
                {'price_unit': 19.99, 'quantity': 7, 'tax_ids': tax.ids},
                {'price_unit': 0.07, 'quantity': 11, 'tax_ids': tax.ids},
                {'price_unit': -12.34, 'tax_ids': tax.ids},
            ])
            invoice.currency_id = usd
            invoice.action_post()

            payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

            with self.subTest(rounding=rounding):
                self.assertEqual(payload['invoiceAmount'], f"{invoice.amount_total_signed:.2f}")
                self.assertAlmostEqual(sum(float(item['amount']) for item in payload['invoiceItems']), invoice.amount_total_signed, 2)

    def test_foreign_currency_price_matches_the_cny_amount(self):
        # 3022: the bureau refuses a row whose price x quantity is more than 0.01 off its amount.
        usd = self.setup_other_currency('USD', rates=[('2019-01-01', 0.3)])
        tax = self._sale_tax(13, price_include_override='tax_included')
        invoice = self._invoice_of([{'price_unit': 600.0, 'tax_ids': tax.ids}, {'price_unit': 1800.0, 'tax_ids': tax.ids}])
        invoice.currency_id = usd
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual(
            [(item['price'], item['sumPrice']) for item in payload['invoiceItems']],
            [("1769.9", "1769.90"), ("5309.73", "5309.73")],
        )

    def test_values_too_long_for_the_bureau_are_not_issued(self):
        invoice = self._create_posted_invoice()
        invoice.partner_id.write({'name': "名" * 101, 'street': "路" * 141})
        invoice.narration = "备" * 200

        self.assertEqual(
            self._issue(invoice),
            "Some texts are too long for the fapiao: Customer name (at most 100 characters), Customer address (at most 140 characters).",
        )
        self.assertNotIn('issue', [method for method, _args in self.client.calls])

    def test_issue_retry_reuses_the_serial_number(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = UserError("Timeout")
        self._issue(invoice)
        first_serial = self._fapiao(invoice).serial_no

        self.responses['issue'] = {'state': 'sent'}
        self._issue(invoice)

        self.assertEqual(invoice.l10n_cn_edi_state, 'sent')
        self.assertEqual(self.client.calls[-1][1][0]['fpqqlsh'], first_serial)

    def test_issue_serial_is_stored_before_network_submission(self):
        invoice = self._create_posted_invoice()
        stored_serials = []
        self.responses['issue'] = lambda: stored_serials.append(self._fapiao(invoice).serial_no) or {'state': 'sent'}

        self._issue(invoice)

        serial = [args[0] for method, args in self.client.calls if method == 'issue'][-1]['fpqqlsh']
        self.assertTrue(serial)
        self.assertEqual(stored_serials, [serial])
        self.assertLessEqual(len(serial), 20)

    def test_serial_is_deterministic(self):
        invoice = self._create_posted_invoice()
        serial = invoice._l10n_cn_edi_make_serial(attempt=0)

        self.assertEqual(invoice._l10n_cn_edi_make_serial(attempt=0), serial)
        self.assertTrue(serial.startswith(f'B{invoice.id}_0_'))
        self.assertNotEqual(invoice._l10n_cn_edi_make_serial(attempt=1), serial)

    def test_batch_goes_on_after_an_invoice_that_cannot_be_prepared(self):
        broken = self.init_invoice('out_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a)
        broken.invoice_line_ids.l10n_cn_tax_category_id = False
        broken.action_post()
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}

        errors = self.env['account.move.send']._l10n_cn_edi_issue_invoices(broken + invoice)

        self.assertEqual(errors, {broken: f"Line {broken.invoice_line_ids.product_id.name} has no Tax Category Code. Set it on the product (General Information tab) or on the invoice line, then send again."})
        self.assertEqual((broken + invoice).mapped('l10n_cn_edi_state'), ['not_sent', 'issued'])

    def test_invoice_errors_come_before_the_login(self):
        invoice = self._create_posted_invoice()
        invoice.invoice_line_ids.l10n_cn_tax_category_id = False
        self.responses['get_session_state'] = 'login'

        self.assertEqual(self._issue(invoice), f"Line {invoice.invoice_line_ids.product_id.name} has no Tax Category Code. Set it on the product (General Information tab) or on the invoice line, then send again.")
        self.assertFalse(self.client.calls)

    def test_special_fapiao_needs_the_customer_tax_id(self):
        invoice = self._create_posted_invoice()
        invoice.l10n_cn_edi_invoice_type_code = '01'
        self.assertEqual(
            invoice._l10n_cn_edi_check_invoice(),
            [f"A special fapiao (专票) needs the customer's Tax ID. Add it on the contact {self.partner_a.name}, then send again."],
        )

        self.partner_a.vat = '91310115MA1K39423D'
        self.assertEqual(invoice._l10n_cn_edi_check_invoice(), [])

    def test_send_dialog_shows_the_invoice_errors(self):
        invoice = self._create_posted_invoice()
        invoice.invoice_line_ids.l10n_cn_tax_category_id = False

        wizard = self.create_send_and_print(invoice)

        self.assertEqual(
            wizard.alerts['l10n_cn_edi_invalid_invoices']['message'],
            f"Line {invoice.invoice_line_ids.product_id.name} has no Tax Category Code. Set it on the product (General Information tab) or on the invoice line, then send again.",
        )

    def test_send_dialog_lists_the_invoices_that_cannot_be_issued(self):
        broken = self._create_posted_invoice()
        broken.invoice_line_ids.l10n_cn_tax_category_id = False
        invoices = broken + self._create_posted_invoice()

        wizard = self.create_send_and_print(invoices)

        alert = wizard.alerts['l10n_cn_edi_invalid_invoices']
        self.assertEqual(alert['message'], f"These invoices can't be issued as they are: {broken.name}. Open them to see what to fix.")
        self.assertEqual(alert['action']['res_id'], broken.id)

    def test_issue_failure_is_recorded(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'failed', 'error': "Buyer tax number is invalid"}

        self.assertEqual(self._issue(invoice), "Buyer tax number is invalid")
        self.assertEqual(invoice.l10n_cn_edi_state, 'failed')

    def test_batch_is_submitted_before_waiting_once(self):
        invoices = self._create_posted_invoice() + self._create_posted_invoice()
        self.client.result_delays = (3, 5)
        self.responses['issue'] = {'state': 'sent'}
        self.responses['query_invoice'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}

        with patch.object(self.env.registry['ir.cron'], '_trigger') as trigger:
            errors = self.env['account.move.send']._l10n_cn_edi_issue_invoices(invoices)

        self.assertFalse(errors)
        trigger.assert_not_called()
        self.assertEqual(
            [method for method, _args in self.client.calls],
            ['ensure_ready', 'get_session_state', 'issue', 'issue', 'wait', 'query_invoice', 'query_invoice'],
        )
        self.assertEqual(invoices.mapped('l10n_cn_edi_state'), ['issued', 'issued'])

    def test_still_pending_fapiao_is_left_to_the_cron(self):
        invoice = self._create_posted_invoice()
        self.client.result_delays = (3, 5)
        self.responses['issue'] = {'state': 'sent'}
        self.responses['query_invoice'] = {'state': 'sent'}

        self.assertIsNone(self._issue(invoice))

        self.assertEqual(invoice.l10n_cn_edi_state, 'sent')
        self.assertEqual([args for method, args in self.client.calls if method == 'wait'], [(3,), (5,)])
        self.assertTrue(all(args[1] for method, args in self.client.calls if method == 'query_invoice'))

    def test_only_a_dead_order_gets_a_new_serial(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'failed', 'error': "Unknown order"}
        self._issue(invoice)
        first = self._fapiao(invoice)
        self.assertEqual(first.state, 'failed')

        self.responses['issue'] = {'state': 'failed', 'error': "Buyer tax number is invalid", 'new_serial': True}
        self._issue(invoice)
        self.assertEqual(self._fapiao(invoice), first)
        self.assertEqual(first.state, 'closed')

        self.responses['issue'] = UserError("offline")
        self._issue(invoice)
        self.assertNotEqual(self._fapiao(invoice), first)
        self.assertNotEqual(self._fapiao(invoice).serial_no, first.serial_no)

    def test_unanswered_submission_is_locked_and_polled_with_the_same_serial(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = L10nCnEdiProviderUnreachable("Read timed out")

        self.assertIsNone(self._issue(invoice))

        doc = self._fapiao(invoice)
        self.assertEqual(invoice.l10n_cn_edi_state, 'sent')
        self.assertTrue(doc.sent_date)
        with self.assertRaisesRegex(UserError, "can't be reset to draft"):
            invoice.button_draft()

        self.responses['query_invoice'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
        self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        self.assertEqual(self._fapiao(invoice), doc)
        self.assertEqual(invoice.l10n_cn_edi_state, 'issued')

    def test_refused_submission_leaves_the_invoice_retryable(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = UserError("Invalid credentials")

        self.assertEqual(self._issue(invoice), "Invalid credentials")
        self.assertEqual(invoice.l10n_cn_edi_state, 'not_sent')
        self.assertFalse(self._fapiao(invoice).sent_date)
        self.assertIn("Invalid credentials", invoice.message_ids[0].body)

    def test_cron_gives_a_fresh_submission_time_to_show_up(self):
        invoice = self._create_posted_invoice()
        self.client.result_delays = (3, 5)
        self.responses['issue'] = {'state': 'sent'}
        self.responses['query_invoice'] = {'state': 'sent'}

        with freeze_time('2026-10-02 10:00:00'):
            with patch.object(self.env.registry['ir.cron'], '_trigger') as trigger:
                self._issue(invoice)
            trigger.assert_called_once()
            self.client.calls.clear()
            self.env['account.move']._cron_l10n_cn_edi_poll_invoices()
        self.assertEqual(self.client.calls, [('query_invoice', (self._fapiao(invoice), True))])

        with freeze_time('2026-10-02 10:10:01'):
            self.client.calls.clear()
            self.env['account.move']._cron_l10n_cn_edi_poll_invoices()
        self.assertEqual(self.client.calls, [('query_invoice', (self._fapiao(invoice), False))])

    def test_poll_cron_goes_on_after_a_company_without_client(self):
        other_company = self.env['res.company'].create({'name': "Other CN Company"})
        other_journal = self.env['account.journal'].create({'name': "Misc", 'code': 'MISC', 'type': 'general', 'company_id': other_company.id})
        other_invoice = self.env['account.move'].create({'journal_id': other_journal.id})
        invoice = self._create_posted_invoice()
        self._set_sent(invoice + other_invoice)
        self.responses['query_invoice'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}

        def get_client(company, username=None):
            if company == invoice.company_id:
                error = "Credentials expired"
                raise UserError(error)
            return self.client

        with (
            patch.object(self.env.registry['res.company'], '_l10n_cn_edi_get_client', get_client),
            self.assertLogs('odoo.addons.l10n_cn_edi_yunshui.models.account_move', 'WARNING'),
        ):
            self.env['account.move'].sudo()._cron_l10n_cn_edi_poll_invoices()

        self.assertEqual((invoice + other_invoice).mapped('l10n_cn_edi_state'), ['sent', 'issued'])

    def test_poll_cron_stops_when_its_time_is_up(self):
        invoices = self._create_posted_invoice() + self._create_posted_invoice()
        self._set_sent(invoices)
        self.responses['query_invoice'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
        self.commit_progress.return_value = 0

        self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        self.assertEqual(sorted(invoices.mapped('l10n_cn_edi_state')), ['issued', 'sent'])

    def test_poll_cron_reaches_every_fapiao(self):
        invoices = self._create_posted_invoice() + self._create_posted_invoice() + self._create_posted_invoice()
        self._set_sent(invoices)
        waiting, *without_files = invoices.l10n_cn_edi_document_ids.sorted('id')
        (without_files[0] + without_files[1]).state = 'issued'
        self.responses['query_invoice'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
        # Each run only has the time for one.
        self.commit_progress.return_value = 0

        for minute in range(4):
            with freeze_time(f'2026-10-02 10:0{minute}:00'):
                self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        self.assertEqual([args[0] for _method, args in self.client.calls], [waiting, *without_files, waiting])

    def test_poll_cron_skips_a_fapiao_its_send_follows_up_on(self):
        invoice = self._create_posted_invoice()
        self._set_sent(invoice)

        with patch.object(self.env.registry['account.move'], 'try_lock_for_update', lambda moves, **kwargs: moves.browse()):
            self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        self.assertFalse(self.client.calls)
        self.commit_progress.assert_called_with(1)

    def test_lapsed_session_holds_the_batch_for_login(self):
        invoices = self._create_posted_invoice() + self._create_posted_invoice()
        self.responses['get_session_state'] = 'verify'

        errors = self.env['account.move.send']._l10n_cn_edi_issue_invoices(invoices)

        self.assertEqual(set(errors), set(invoices))
        self.assertIn("实名认证", errors[invoices[0]])
        self.assertEqual(invoices.mapped('l10n_cn_edi_state'), ['waiting_login', 'waiting_login'])
        self.assertEqual([method for method, _args in self.client.calls], ['ensure_ready', 'get_session_state'])
        self.assertTrue(self.env['account.move.send']._is_cn_edi_applicable(invoices[0]))

    def test_login_is_the_provider_s(self):
        invoice = self._create_posted_invoice()
        invoice.l10n_cn_edi_state = 'waiting_login'
        with patch.object(self.env.registry['res.company'], '_l10n_cn_edi_action_login', return_value={'type': 'login'}) as login:
            self.assertEqual(invoice.action_l10n_cn_edi_login(), {'type': 'login'})
        self.assertEqual(login.call_args.args, (invoice,))

    def test_send_print_uses_the_e_fapiao_extra_edi(self):
        invoice = self._create_posted_invoice()
        send_model = self.env['account.move.send']
        all_extra_edis = send_model._get_all_extra_edis()
        self.assertIn('cn_edi', all_extra_edis)
        self.assertTrue(all_extra_edis['cn_edi']['is_applicable'](invoice))

        invoices_data = {invoice: send_model._get_default_sending_settings(invoice, extra_edis=['cn_edi'])}
        with patch.object(invoice.__class__, '_l10n_cn_edi_submit_invoice', return_value="Provider error"):
            send_model._call_web_service_before_invoice_pdf_render(invoices_data)

        self.assertEqual(invoices_data[invoice]['error'], {
            'error_title': "Error when issuing the e-Fapiao:",
            'errors': ["Provider error"],
        })

    def test_send_print_emails_only_when_the_customer_asks(self):
        invoice = self._create_posted_invoice()
        invoice.partner_id.invoice_sending_method = False
        send_model = self.env['account.move.send']
        self.assertEqual(send_model._get_default_sending_methods(invoice), [])

        invoice.partner_id.invoice_sending_method = 'email'
        self.assertEqual(send_model._get_default_sending_methods(invoice), ['email'])

    def test_fapiao_type_and_fiscal_position_follow_each_other(self):
        fp_special = self.env['account.chart.template'].ref('l10n_cn_fp_special')
        fp_other = self.env['account.chart.template'].ref('l10n_cn_fp_other')
        move_form = Form(self.env['account.move'].with_context(default_move_type='out_invoice'))
        move_form.partner_id = self.partner_a
        with move_form.invoice_line_ids.new() as line:
            line.product_id = self.product_a
        move_form.l10n_cn_edi_invoice_type_code = '01'
        self.assertEqual(move_form.fiscal_position_id, fp_special)

        move_form.l10n_cn_edi_invoice_type_code = '02'
        self.assertEqual(move_form.fiscal_position_id, fp_other)

        move_form.fiscal_position_id = fp_special
        self.assertEqual(move_form.l10n_cn_edi_invoice_type_code, '01')

    def test_send_print_stops_on_pending_fapiao(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'sent'}
        self.responses['query_invoice'] = {'state': 'sent'}

        send_model = self.env['account.move.send']
        invoices_data = {invoice: send_model._get_default_sending_settings(invoice, extra_edis=['cn_edi'])}
        send_model._call_web_service_before_invoice_pdf_render(invoices_data)

        self.assertEqual(invoices_data[invoice]['error'], {
            'error_title': "Error when issuing the e-Fapiao:",
            'errors': ['The fapiao is still being issued by the tax bureau. Wait a few minutes, then try again.'],
            'retry': True,
        })

    def test_send_print_holds_any_pending_fapiao(self):
        invoice = self._create_posted_invoice()
        invoice.l10n_cn_edi_state = 'sent'
        send_model = self.env['account.move.send']
        self.assertFalse(send_model._get_all_extra_edis()['cn_edi']['is_applicable'](invoice))

        invoices_data = {invoice: send_model._get_default_sending_settings(invoice, extra_edis=[])}
        send_model._call_web_service_before_invoice_pdf_render(invoices_data)

        self.assertTrue(invoices_data[invoice]['error']['retry'])
        self.assertNotIn('issue', [method for method, _args in self.client.calls])

    def test_lapsed_session_does_not_hold_an_invoice_sent_meanwhile(self):
        invoices = self._create_posted_invoice() + self._create_posted_invoice()
        self.responses['get_session_state'] = 'login'
        self.env.flush_all()
        # Sent by another transaction meanwhile.
        self.env.cr.execute("UPDATE account_move SET l10n_cn_edi_state = 'sent' WHERE id = %s", [invoices[0].id])

        errors = self.env['account.move.send']._l10n_cn_edi_issue_invoices(invoices)

        self.assertEqual(invoices.mapped('l10n_cn_edi_state'), ['sent', 'waiting_login'])
        self.assertEqual(set(errors), {invoices[1]})

    def test_proportional_global_discount(self):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [
                (0, 0, {'product_id': self.product_a.id, 'price_unit': 600.0, 'quantity': 1.0}),
                (0, 0, {'product_id': self.product_b.id, 'price_unit': 900.0, 'quantity': 2.0}),
                (0, 0, {'name': 'Global Discount', 'price_unit': -240.0, 'quantity': 1.0}),
            ],
        })
        lines = invoice._l10n_cn_edi_prepare_lines()

        self.assertEqual([line['rowType'] for line in lines], ['2', '1', '2', '1'])
        self.assertEqual([line['amount'] for line in lines], ['600.00', '-60.00', '1800.00', '-180.00'])

    def _sale_tax(self, amount, **vals):
        return self.env['account.tax'].create({
            'name': f"VAT {amount}%", 'amount': amount, 'type_tax_use': 'sale', 'company_id': self.company_data['company'].id, **vals,
        })

    def _invoice_of(self, lines):
        return self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, **line}) for line in lines],
        })

    def _reduced_tax_group(self, reduction, **vals):
        # As l10n_cn's "3% R 2%", on a tax-included price.
        return self._sale_tax(0, name=f"VAT 3% reduced by {reduction}%", amount_type='group', children_tax_ids=[
            Command.set((
                self._sale_tax(3, type_tax_use='none', price_include_override='tax_included')
                + self._sale_tax(-reduction, type_tax_use='none', price_include_override='tax_included')
            ).ids),
        ], **vals)

    def test_reduced_tax_group_is_one_line_at_its_rate(self):
        tax = self._reduced_tax_group(1, l10n_cn_reduced_tax_code='03')
        invoice = self._invoice_of([{'price_unit': 103.0, 'tax_ids': tax.ids}])
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertFalse(invoice._l10n_cn_edi_check_invoice())
        self.assertEqual(payload['jazslxdm'], '03')
        self.assertEqual(
            [(item['taxRate'], item['sumPrice'], item['tax'], item['price']) for item in payload['invoiceItems']],
            [('0.02', '100.98', '2.02', '100.980392156863')],
        )
        # Discounted, the full-price row keeps the group's tax, and the discount row takes the rest.
        invoice = self._invoice_of([{'price_unit': 103.0, 'discount': 10.0, 'tax_ids': tax.ids}])
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual([(item['sumPrice'], item['tax']) for item in payload['invoiceItems']], [('100.98', '2.02'), ('-10.10', '-0.20')])
        self.assertEqual((payload['sumPrice'], payload['sumTax']), (f"{invoice.amount_untaxed:.2f}", f"{invoice.amount_tax:.2f}"))

    def test_default_reduced_taxes_are_ready_to_issue(self):
        ref = self.env['account.chart.template'].ref
        for xmlid, row in (
            ('l10n_cn_tax_sales_3_R_2', ('0.02', '7625.26', '152.51', 'Y', '按2%简易征收')),
            ('l10n_cn_tax_sales_3_R_1_5', ('0.015', '7662.83', '114.94', 'Y', '按3%简易征收减按1.5%计征')),
            ('l10n_cn_tax_sales_3_R_1', ('0.01', '7700.77', '77.00', None, None)),
            ('l10n_cn_tax_sales_3_R_1_S', ('0.01', '7700.77', '77.00', None, None)),
        ):
            with self.subTest(tax=xmlid):
                tax = ref(xmlid)
                tax.children_tax_ids.price_include_override = 'tax_included'
                invoice = self._invoice_of([{'price_unit': 7777.77, 'tax_ids': tax.ids}])
                invoice.action_post()

                payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

                self.assertFalse(invoice._l10n_cn_edi_check_invoice())
                self.assertNotIn('jazslxdm', payload)
                self.assertEqual(
                    [tuple(item.get(key) for key in ('taxRate', 'sumPrice', 'tax', 'yhzcbs', 'zzstsgl')) for item in payload['invoiceItems']],
                    [row],
                )

    def test_global_discount_over_different_reduced_rates_is_refused(self):
        reduced = self._reduced_tax_group(1)
        exempt = self._sale_tax(0)
        invoice = self._invoice_of([
            {'price_unit': 100.0, 'tax_ids': reduced.ids},
            {'price_unit': -10.0, 'tax_ids': exempt.ids},
        ])

        self.assertIn('can only be sent when all lines have the same tax', "\n".join(invoice._l10n_cn_edi_check_invoice()))

    def test_lines_with_different_reduced_tax_codes_are_refused(self):
        invoice = self._invoice_of([
            {'price_unit': 100.0, 'tax_ids': self._sale_tax(5, l10n_cn_reduced_tax_code='05').ids},
            {'price_unit': 100.0, 'tax_ids': self._sale_tax(3).ids},
        ])

        self.assertEqual(invoice._l10n_cn_edi_check_invoice(), ["All lines must have the same reduced rate (减按), or none. Put the lines with a different reduced rate, or with a normal rate, on a separate invoice."])

    def test_line_discount_is_sent_as_a_discount_row(self):
        tax = self._sale_tax(13, price_include_override='tax_included')
        invoice = self._invoice_of([
            {'price_unit': 600.0, 'discount': 10.0, 'tax_ids': tax.ids},
            {'price_unit': 900.0, 'quantity': 2.0, 'discount': 10.0, 'tax_ids': tax.ids},
        ])
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        # The full-price rows keep the exact tax; the discount rows take the 0.01 the posted lines leave.
        self.assertEqual([(row['rowType'], row['sumPrice'], row['tax'], row['amount']) for row in payload['invoiceItems']], [
            ('2', '530.97', '69.03', '600.00'), ('1', '-53.09', '-6.91', '-60.00'),
            ('2', '1592.92', '207.08', '1800.00'), ('1', '-159.29', '-20.71', '-180.00'),
        ])
        self.assertEqual([(row.get('price'), row.get('quantity')) for row in payload['invoiceItems']], [
            ('530.973451327434', '1'), (None, None), ('796.46017699115', '2'), (None, None),
        ])
        self.assertEqual(
            (payload['sumPrice'], payload['sumTax'], payload['invoiceAmount']),
            ('1911.51', '248.49', '2160.00'),
        )

    def test_global_discount_rows_keep_the_tax_of_their_amount(self):
        tax = self._sale_tax(13)
        invoice = self._invoice_of([{'price_unit': 99.0, 'tax_ids': tax.ids}] * 3 + [{'price_unit': -14.85, 'tax_ids': tax.ids}])
        invoice.action_post()

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual([(row['rowType'], row['sumPrice'], row['tax']) for row in payload['invoiceItems']], [
            ('2', '99.00', '12.87'), ('1', '-4.95', '-0.65'),
            ('2', '99.00', '12.87'), ('1', '-4.95', '-0.64'),
            ('2', '99.00', '12.87'), ('1', '-4.95', '-0.64'),
        ])
        self.assertEqual(
            (payload['sumPrice'], payload['sumTax'], payload['invoiceAmount']),
            ('282.15', '36.68', '318.83'),
        )

    def test_round_per_tax_is_refused(self):
        invoice = self._invoice_of([{'price_unit': 10.02, 'quantity': 2.0}])
        self.company_data['company'].tax_calculation_rounding_method = 'round_globally'

        self.assertEqual(invoice._l10n_cn_edi_check_invoice(), [
            "E-Fapiao needs taxes rounded per line. Set Rounding Method to Round per Line in Settings → Accounting → Taxes, then send again.",
        ])

    def test_each_line_carries_its_rate_and_zero_rate_flag(self):
        invoice = self._invoice_of([
            {'price_unit': 100.0, 'tax_ids': self._sale_tax(amount, **vals).ids}
            for amount, vals in [(13, {}), (9, {}), (6, {}), (0, {'l10n_cn_free_tax_mark': '1'})]
        ])

        lines = invoice._l10n_cn_edi_prepare_lines()

        self.assertEqual([(line['taxRate'], line.get('zeroRateFlag')) for line in lines], [
            ('0.13', None), ('0.09', None), ('0.06', None), ('0', '1'),
        ])

    def test_tax_included_lines_add_up_to_the_invoice_total(self):
        tax = self._sale_tax(13, price_include_override='tax_included')
        invoice = self._invoice_of([
            {'price_unit': price_unit, 'quantity': quantity, 'tax_ids': tax.ids}
            for price_unit, quantity in [(33.3333, 1.333), (12.3456, 2.777), (7.0001, 3.141)]
        ])

        payload = invoice._l10n_cn_edi_prepare_issue_payload(invoice._l10n_cn_edi_get_document('fapiao'))

        self.assertEqual(f"{sum(float(line['amount']) for line in payload['invoiceItems']):.2f}", payload['invoiceAmount'])
        self.assertEqual(payload['invoiceAmount'], f"{invoice.amount_total:.2f}")

    def test_global_discount_over_categories_of_the_same_rate(self):
        other_category = self.env['l10n_cn_edi.tax.category'].sudo().create({'name': 'Other', 'code': '1010101020000000000'})
        self.product_b.product_tmpl_id.l10n_cn_tax_category_id = other_category
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [
                Command.create({'product_id': self.product_a.id, 'price_unit': 100.0, 'tax_ids': [Command.set(self.tax_sale_a.ids)]}),
                Command.create({'product_id': self.product_b.id, 'price_unit': 300.0, 'tax_ids': [Command.set(self.tax_sale_a.ids)]}),
                Command.create({'name': 'Global Discount', 'price_unit': -40.0, 'tax_ids': [Command.set(self.tax_sale_a.ids)]}),
            ],
        })

        lines = invoice._l10n_cn_edi_prepare_lines()

        self.assertEqual([line['amount'] for line in lines], ['113.00', '-11.30', '339.00', '-33.90'])
        self.assertEqual(lines[2]['itemNo'], '1010101020000000000')

    def test_global_discount_of_another_tax_is_rejected(self):
        extra_tax = self.env['account.tax'].create({
            'name': 'VAT 6%',
            'amount_type': 'percent',
            'amount': 6.0,
            'type_tax_use': 'sale',
            'company_id': self.company_data['company'].id,
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [
                Command.create({'product_id': self.product_a.id, 'price_unit': 100.0, 'tax_ids': [Command.set(self.tax_sale_a.ids)]}),
                Command.create({'name': 'Global Discount', 'price_unit': -10.0, 'tax_ids': [Command.set(extra_tax.ids)]}),
            ],
        })

        self.assertRegex('\n'.join(invoice._l10n_cn_edi_check_invoice()), 'can only be sent when all lines have the same tax')

    def test_prepare_lines_rejects_multiple_taxes(self):
        extra_tax = self.env['account.tax'].create({
            'name': 'Extra VAT 3%',
            'amount_type': 'percent',
            'amount': 3.0,
            'type_tax_use': 'sale',
            'company_id': self.company_data['company'].id,
        })
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a + extra_tax)

        self.assertRegex('\n'.join(invoice._l10n_cn_edi_check_invoice()), 'has more than one tax')

    def test_prepare_lines_rejects_non_percent_tax(self):
        fixed_tax = self.env['account.tax'].create({
            'name': 'Fixed VAT',
            'amount_type': 'fixed',
            'amount': 1.0,
            'type_tax_use': 'sale',
            'company_id': self.company_data['company'].id,
        })
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, products=self.product_a, taxes=fixed_tax)

        self.assertRegex('\n'.join(invoice._l10n_cn_edi_check_invoice()), 'has more than one tax')

    def test_prepare_lines_rejects_cross_tax_group_global_discount(self):
        extra_tax = self.env['account.tax'].create({
            'name': 'VAT 6%',
            'amount_type': 'percent',
            'amount': 6.0,
            'type_tax_use': 'sale',
            'company_id': self.company_data['company'].id,
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [
                (0, 0, {'product_id': self.product_a.id, 'price_unit': 100.0, 'quantity': 1.0, 'tax_ids': [(6, 0, self.tax_sale_a.ids)]}),
                (0, 0, {'product_id': self.product_b.id, 'price_unit': 100.0, 'quantity': 1.0, 'tax_ids': [(6, 0, extra_tax.ids)]}),
                (0, 0, {'name': 'Global Discount', 'price_unit': -10.0, 'quantity': 1.0, 'tax_ids': [(6, 0, self.tax_sale_a.ids)]}),
            ],
        })

        self.assertRegex('\n'.join(invoice._l10n_cn_edi_check_invoice()), 'can only be sent when all lines have the same tax')

    def test_free_gift_is_a_full_discount_row(self):
        tax = self._sale_tax(13, price_include_override='tax_included')
        invoice = self._invoice_of([
            {'price_unit': 580.0, 'tax_ids': tax.ids},
            {'price_unit': 50.0, 'discount': 100.0, 'tax_ids': tax.ids},
        ])
        invoice.action_post()

        lines = invoice._l10n_cn_edi_prepare_lines()

        self.assertFalse(invoice._l10n_cn_edi_check_invoice())
        self.assertEqual([(line['rowType'], line['sumPrice'], line['tax']) for line in lines], [
            ('0', '513.27', '66.73'), ('2', '44.25', '5.75'), ('1', '-44.25', '-5.75'),
        ])

    def test_what_a_fapiao_cannot_show_is_refused(self):
        invoice = self._invoice_of([{'price_unit': 100.4}, {'price_unit': 0.0, 'name': 'Gift'}])
        invoice.invoice_cash_rounding_id = self.env['account.cash.rounding'].create({
            'name': '1.00', 'rounding': 1.0, 'strategy': 'add_invoice_line', 'rounding_method': 'DOWN',
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })
        invoice.invoice_payment_term_id = self.env['account.payment.term'].create({
            'name': '2/10', 'early_discount': True, 'discount_percentage': 2, 'discount_days': 10,
            'early_pay_discount_computation': 'included', 'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 30})],
        })
        invoice.action_post()
        invoice._reverse_moves().action_post()

        errors = '\n'.join(invoice._l10n_cn_edi_check_invoice())

        for error in [
            "Line Gift: the unit price can't be 0",
            'reversed by RINV',
            "Cash rounding can't be shown on a fapiao",
            "a cash discount doesn't reduce VAT",
        ]:
            self.assertIn(error, errors)

    # ------------------------------------------------------------------
    # Red forms, seller side
    # ------------------------------------------------------------------

    def test_invoice_dated_another_day_warns_until_issued(self):
        invoice = self.init_invoice('out_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a, invoice_date='2026-10-01')
        invoice.action_post()

        with freeze_time('2026-10-02'):
            invoice.invalidate_recordset(['l10n_cn_edi_date_warning'])
            self.assertIn("The Invoice Date isn't today", invoice.l10n_cn_edi_date_warning)

            self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
            self._issue(invoice)

            self.assertFalse(invoice.l10n_cn_edi_date_warning)

    def test_reversal_wizard_propagates_red_form_reason(self):
        credit_note = self._reverse(self._create_posted_invoice())

        self.assertEqual(credit_note.move_type, 'out_refund')
        self.assertEqual(credit_note.l10n_cn_edi_red_form_reason, '02')

    def test_red_form_reason_is_asked_only_for_a_fapiao(self):
        def wizard(invoice):
            return self.env['account.move.reversal'].with_context(active_ids=invoice.ids, active_model='account.move').create({
                'journal_id': invoice.journal_id.id,
            })

        self.assertFalse(wizard(self._create_posted_invoice()).l10n_cn_edi_use_red_form_reason)
        self.assertTrue(wizard(self._create_posted_invoice(fapiao_no='24442000000071309399')).l10n_cn_edi_use_red_form_reason)
        self.assertFalse(wizard(self._create_vendor_bill('31000000000000000001')).l10n_cn_edi_use_red_form_reason)

    def test_reverse_and_create_invoice_leaves_the_credit_note_waiting_for_its_red_fapiao(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        wizard = self.env['account.move.reversal'].with_context(active_ids=invoice.ids, active_model='account.move').create({
            'journal_id': invoice.journal_id.id,
            'l10n_cn_edi_red_form_reason': '01',
        })

        wizard.modify_moves()

        credit_note = wizard.new_move_ids.filtered(lambda move: move.move_type == 'out_refund')
        new_invoice = wizard.new_move_ids - credit_note
        self.assertRecordValues(credit_note, [{'state': 'draft', 'l10n_cn_edi_red_form_required': True, 'l10n_cn_edi_red_form_reason': '01'}])
        self.assertRecordValues(new_invoice, [{'move_type': 'out_invoice', 'state': 'draft', 'amount_total': invoice.amount_total}])

    def test_credit_note_without_a_fapiao_warns(self):
        standalone = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({'product_id': self.product_a.id, 'price_unit': 100.0})],
        })
        reversal = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))

        self.assertIn('l10n_cn_edi_credit_note_without_fapiao', standalone._get_alerts())
        self.assertNotIn('l10n_cn_edi_credit_note_without_fapiao', reversal._get_alerts())

    def test_red_form_required_only_for_draft_refund_of_issued_invoice(self):
        self.assertFalse(self._reverse(self._create_posted_invoice()).l10n_cn_edi_red_form_required)
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))

        self.assertEqual(credit_note.state, 'draft')
        self.assertTrue(credit_note.l10n_cn_edi_red_form_required)

    def test_red_fapiao_sends_the_chosen_reason(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'), reason='02')
        self.responses['request_red_form'] = RED_FORM_ISSUED_AT_ONCE

        credit_note.action_l10n_cn_edi_request_red_form()

        doc = credit_note.l10n_cn_edi_document_ids
        self.assertEqual(self.client.calls[-1], ('request_red_form', (doc,)))
        self.assertEqual(doc.red_form_reason, '02')
        self.assertEqual(credit_note.l10n_cn_edi_red_form_reason, '02')

    def test_second_credit_note_names_the_first(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        credit_note = self._reverse(invoice)
        self.responses['request_red_form'] = RED_FORM_ISSUED_AT_ONCE
        credit_note.action_l10n_cn_edi_request_red_form()

        with self.assertRaisesRegex(UserError, f"Fapiao 24442000000071309399 is already reversed by {credit_note.name}"):
            self._reverse(invoice).action_l10n_cn_edi_request_red_form()

    def test_red_form_credits_part_of_a_fapiao(self):
        tax = self._sale_tax(13)
        invoice = self._invoice_of([
            {'price_unit': 100.0, 'quantity': 4.0, 'tax_ids': tax.ids},
            {'product_id': self.product_b.id, 'price_unit': 50.0, 'tax_ids': tax.ids},
        ])
        invoice.action_post()
        invoice.l10n_cn_edi_fapiao_no = '24442000000071309399'
        # As the bureau prefills them: what is left to credit on each line.
        blue_lines = [
            {'xh': 1, 'lzmxxh': 1, 'fpspdj': '100', 'fpspsl': '-4', 'je': '-400.00', 'se': '-52.00', 'sl': '0.13'},
            {'xh': 2, 'lzmxxh': 2, 'fpspdj': '50', 'fpspsl': '-1', 'je': '-50.00', 'se': '-6.50', 'sl': '0.13'},
        ]
        credit_note = self._reverse(invoice)
        self.assertEqual(credit_note._l10n_cn_edi_prepare_red_lines(blue_lines), blue_lines)

        credit_note.invoice_line_ids[0].quantity = 1.0
        credit_note.invoice_line_ids[1].price_unit = 10.0

        self.assertEqual(credit_note._l10n_cn_edi_prepare_red_lines(blue_lines), [
            {**blue_lines[0], 'fpspsl': '-1', 'fpspdj': '100', 'je': '-100.00', 'se': '-13.00'},
            {**blue_lines[1], 'fpspsl': '', 'fpspdj': '', 'je': '-10.00', 'se': '-1.30'},
        ])
        credit_note.invoice_line_ids[0].quantity = 5.0
        with self.assertRaisesRegex(UserError, "credits 500.00, but only 400.00 is left to credit"):
            credit_note._l10n_cn_edi_prepare_red_lines(blue_lines)

    def test_red_form_finds_the_line_among_alike_ones(self):
        tax = self._sale_tax(13)
        invoice = self._invoice_of([{'price_unit': 600.0, 'tax_ids': tax.ids}, {'price_unit': 1800.0, 'tax_ids': tax.ids}])
        invoice.action_post()
        invoice.l10n_cn_edi_fapiao_no = '24442000000071309399'
        blue_lines = [
            {'xh': 1, 'lzmxxh': 1, 'je': '-600.00', 'se': '-78.00', 'sl': '0.13'},
            {'xh': 2, 'lzmxxh': 2, 'je': '-1800.00', 'se': '-234.00', 'sl': '0.13'},
        ]
        credit_note = self._reverse(invoice)
        credit_note.invoice_line_ids[0].unlink()

        self.assertEqual(credit_note._l10n_cn_edi_prepare_red_lines(blue_lines), [blue_lines[1]])
        self.assertEqual(credit_note._l10n_cn_edi_prepare_red_lines(blue_lines[1:]), [blue_lines[1]])
        # Line 2 credited in full is no longer on the bureau's form: not a price cut on line 1.
        with self.assertRaisesRegex(UserError, 'nothing is left to credit on fapiao 24442000000071309399'):
            credit_note._l10n_cn_edi_prepare_red_lines(blue_lines[:1])
        # A price cut goes to the first alike line that still has something left.
        credit_note.invoice_line_ids.price_unit = 100.0
        self.assertEqual(
            [line['lzmxxh'] for line in credit_note._l10n_cn_edi_prepare_red_lines(blue_lines[1:])],
            [2],
        )

    def test_red_form_credits_the_alike_line_with_enough_left(self):
        tax = self._sale_tax(13, price_include_override='tax_included')
        invoice = self._invoice_of([{'price_unit': 100.0, 'tax_ids': tax.ids}] * 3 + [{'price_unit': -15.0, 'tax_ids': tax.ids}])
        invoice.action_post()
        invoice.l10n_cn_edi_fapiao_no = '24442000000071309399'
        # As the bureau prefills them: each line with its discount row, by the line's row number.
        blue_lines = []
        for row, item in enumerate(invoice._l10n_cn_edi_prepare_lines(), start=1):
            if item['rowType'] == '1':
                blue_lines[-1]['je'] = f"{float(blue_lines[-1]['je']) - float(item['sumPrice']):.2f}"
                blue_lines[-1]['se'] = f"{float(blue_lines[-1]['se']) - float(item['tax']):.2f}"
            else:
                blue_lines.append({'xh': len(blue_lines) + 1, 'lzmxxh': row, 'je': f"-{item['sumPrice']}", 'se': f"-{item['tax']}", 'sl': '0.13'})
        self.assertEqual([line['je'] for line in blue_lines], ['-84.07', '-84.08', '-84.08'])
        credit_note = self._reverse(invoice)
        credit_note.invoice_line_ids[1:3].unlink()
        credit_note.invoice_line_ids[-1].price_unit = -5.0

        self.assertEqual(
            [(line['lzmxxh'], line['je'], line['se']) for line in credit_note._l10n_cn_edi_prepare_red_lines(blue_lines)],
            [(3, '-84.08', '-10.92')],
        )

    def test_red_form_reads_the_rows_that_were_sent(self):
        tax = self._sale_tax(13)
        invoice = self._invoice_of([{'price_unit': 100.0, 'tax_ids': tax.ids}, {'product_id': self.product_b.id, 'price_unit': 50.0, 'tax_ids': tax.ids}])
        invoice.action_post()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
        self._issue(invoice)
        # Sent by a version that gave the first line a discount row: the second line is row 3.
        self._fapiao(invoice)._l10n_cn_edi_attach_sent_data({'invoiceItems': [{'rowType': '2'}, {'rowType': '1'}, {'rowType': '0'}]})
        blue_lines = [
            {'xh': 1, 'lzmxxh': 1, 'je': '-100.00', 'se': '-13.00', 'sl': '0.13'},
            {'xh': 2, 'lzmxxh': 3, 'je': '-50.00', 'se': '-6.50', 'sl': '0.13'},
        ]
        credit_note = self._reverse(invoice)
        credit_note.invoice_line_ids[0].unlink()

        self.assertEqual(credit_note._l10n_cn_edi_prepare_red_lines(blue_lines), [blue_lines[1]])

    def test_second_partial_credit_note_is_allowed(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        first = self._reverse(invoice)
        first.invoice_line_ids.price_unit /= 2
        self.responses['request_red_form'] = RED_FORM_ISSUED_AT_ONCE
        first.action_l10n_cn_edi_request_red_form()
        second = self._reverse(invoice)
        second.invoice_line_ids.price_unit /= 2

        second.action_l10n_cn_edi_request_red_form()

        self.assertEqual(second.l10n_cn_edi_state, 'issued')

    def test_credit_note_opens_without_a_provider(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        credit_note.invalidate_recordset()

        with patch.object(self.env.registry['res.company'], '_l10n_cn_edi_get_client', side_effect=UserError("No provider")):
            self.assertTrue(credit_note.hide_post_button)
            with self.assertRaisesRegex(UserError, 'can only be confirmed once its red fapiao is issued'):
                credit_note.action_post()

    def test_red_form_status_cron_handles_empty_queue(self):
        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

    def test_refused_red_form_fails_the_credit_note(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self.responses['request_red_form'] = UserError("The tax bureau doesn't allow a red form for fapiao 24442000000071309399")

        credit_note.action_l10n_cn_edi_request_red_form()

        self.assertRecordValues(credit_note.l10n_cn_edi_document_ids, [{'kind': 'red_form', 'state': 'failed'}])
        self.assertEqual(credit_note.l10n_cn_edi_state, 'failed')
        self.assertIn("doesn't allow a red form for fapiao", credit_note.message_ids[0].body)

    def test_red_fapiao_posts_the_credit_note(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        credit_note._compute_hide_post_button()
        self.assertTrue(credit_note.hide_post_button)
        credit_note.invoice_date = '2026-10-01'
        self.responses['request_red_form'] = {**RED_FORM_ISSUED_AT_ONCE, 'red_fapiao_date': '2026-10-02 10:00:00'}

        credit_note.action_l10n_cn_edi_request_red_form()

        self.assertRecordValues(credit_note, [{'state': 'posted', 'l10n_cn_edi_fapiao_no': 'red-fapiao-789'}])
        self.assertIn("The Invoice Date is different from the Fapiao Date", credit_note.l10n_cn_edi_date_warning)
        # 00:30 on 1 October in China.
        credit_note.l10n_cn_edi_fapiao_date = '2026-09-30 16:30:00'
        self.assertFalse(credit_note.with_context(tz='Asia/Shanghai').l10n_cn_edi_date_warning)

    def test_red_fapiao_confirmed_later_posts_the_credit_note(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)
        self.assertEqual(credit_note.state, 'draft')

        credit_note.l10n_cn_edi_document_ids._l10n_cn_edi_apply_red_form_result(RED_FORM_ISSUED_AT_ONCE)

        self.assertEqual(credit_note.state, 'posted')

    def test_credit_note_that_cannot_be_posted_keeps_its_red_fapiao(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)

        with patch.object(self.env.registry['account.move'], '_post', side_effect=UserError("The period is locked.")):
            credit_note.l10n_cn_edi_document_ids._l10n_cn_edi_apply_red_form_result(RED_FORM_ISSUED_AT_ONCE)

        self.assertRecordValues(credit_note, [{'state': 'draft', 'l10n_cn_edi_state': 'issued', 'l10n_cn_edi_fapiao_no': 'red-fapiao-789'}])
        self.assertIn("couldn't be confirmed", credit_note.message_ids[0].body)

    def _request_pending_red_form(self, credit_note):
        self.responses['request_red_form'] = {**RED_FORM_ISSUED_AT_ONCE, 'bureau_state': '02', 'red_fapiao_no': False}
        credit_note.action_l10n_cn_edi_request_red_form()

    def test_pending_red_form_credit_note_cannot_be_deleted(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)

        with self.assertRaisesRegex(UserError, "its red fapiao is being issued or already issued"):
            credit_note.unlink()

    def test_pending_red_form_credit_note_cannot_edit_invoice_lines(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)

        with self.assertRaisesRegex(UserError, "its red fapiao is being issued or already issued"):
            credit_note.write({'invoice_line_ids': [(1, credit_note.invoice_line_ids[0].id, {'name': 'Edited'})]})

    def test_pending_red_form_credit_note_cannot_edit_lines_via_line_model(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)

        with self.assertRaisesRegex(UserError, "its red fapiao is being issued or already issued"):
            credit_note.invoice_line_ids[0].write({'name': 'Edited'})

    def test_pending_red_form_credit_note_cannot_reassign_lines(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        credit_note = self._reverse(invoice)
        self._request_pending_red_form(credit_note)

        with self.assertRaisesRegex(UserError, "its red fapiao is being issued or already issued"):
            credit_note.invoice_line_ids[0].write({'move_id': invoice.id})

    def test_pending_red_form_credit_note_cannot_delete_lines(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self._request_pending_red_form(credit_note)

        with self.assertRaisesRegex(UserError, "its red fapiao is being issued or already issued"):
            credit_note.invoice_line_ids.unlink()

    def test_post_credit_note_requires_red_prerequisite_server_side(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))

        with self.assertRaisesRegex(UserError, 'can only be confirmed once its red fapiao is issued'):
            credit_note.action_post()

    # ------------------------------------------------------------------
    # Outside China
    # ------------------------------------------------------------------

    def test_nothing_shows_outside_china(self):
        def shown(company):
            env = self.env(context={'allowed_company_ids': company.ids})
            arch = env['account.move'].get_view(self.env.ref('account.view_out_invoice_tree').id, 'list')['arch']
            return 'column_invisible="1"' not in re.search(r'<field name="l10n_cn_edi_state"[^>]*>', arch)[0]

        belgian_company = self.env['res.company'].create({'name': "Belgian Company", 'country_id': self.env.ref('base.be').id})
        self.env.user.company_ids += belgian_company
        self.assertTrue(shown(self.company_data['company']))
        self.assertTrue(shown(belgian_company + self.company_data['company']))
        self.assertFalse(shown(belgian_company))

        menu = self.env.ref('l10n_cn_edi_yunshui.l10n_cn_edi_document_menu')
        belgian_user = self._create_user('account.group_account_manager')
        belgian_user.write({'company_id': belgian_company.id, 'company_ids': belgian_company.ids})
        self.assertNotIn(menu.id, self.env['ir.ui.menu']._load_menus_blacklist())
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(belgian_user)._load_menus_blacklist())

    # ------------------------------------------------------------------
    # Red forms, buyer side
    # ------------------------------------------------------------------

    def _create_vendor_bill(self, fapiao_no):
        bill = self.init_invoice('in_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_purchase_a)
        bill.action_post()
        bill.l10n_cn_edi_fapiao_no = fapiao_no
        return bill

    def test_inbound_red_form_is_imported_and_approved(self):
        bill = self._create_vendor_bill('31000000000000000001')
        self.responses['list_inbound_red_forms'] = [
            {'uuid': 'in-1', 'number': 'rf-1', 'bureau_state': '02', 'original_fapiao_no': '31000000000000000001',
             'amount_untaxed': -100.0, 'amount_tax': -13.0, 'reason': '02'},
            {'uuid': 'in-2', 'number': 'rf-2', 'bureau_state': '02', 'original_fapiao_no': 'unknown'},
            {'uuid': 'in-3', 'number': 'rf-3', 'bureau_state': '05', 'original_fapiao_no': '31000000000000000001'},
        ]

        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

        doc = bill.l10n_cn_edi_document_ids
        self.assertRecordValues(doc, [{'red_form_uuid': 'in-1', 'state': 'red_form_pending', 'amount_tax': -13.0}])
        self.assertIn("Supplier red form rf-1", bill.activity_ids.summary)

        bill.action_l10n_cn_edi_approve_inbound_red_form()

        self.assertEqual(self.client.calls[-1][1][1], 'confirm')
        # Confirmed at the bureau, which now issues the red fapiao: no credit note to draft yet.
        self.assertRecordValues(doc, [{'state': 'red_form_pending', 'bureau_state': '04'}])

        self.responses['list_inbound_red_forms'] = []
        self.responses['query_red_form'] = {'bureau_state': '04', 'red_fapiao_no': '31000000000000000009'}
        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

        self.assertEqual(doc.state, 'red_form_confirmed')
        credit_note = self._reverse(bill)
        self.assertRecordValues(credit_note, [{'l10n_cn_edi_fapiao_no': '31000000000000000009', 'l10n_cn_edi_state': 'issued'}])

    def test_customer_raised_red_form_lands_on_the_invoice(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        salesperson = self._create_user('account.group_account_invoice')
        invoice.invoice_user_id = salesperson
        self.responses['list_inbound_red_forms'] = [
            {'uuid': 'in-9', 'number': 'rf-9', 'bureau_state': '03', 'original_fapiao_no': '24442000000071309399',
             'amount_untaxed': -50.0, 'amount_tax': -6.5, 'reason': '04'},
        ]
        self.responses['query_red_form'] = {'bureau_state': '03'}

        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

        doc = invoice.l10n_cn_edi_document_ids
        self.assertRecordValues(doc, [{'red_form_uuid': 'in-9', 'state': 'red_form_pending', 'bureau_state': '03'}])
        self.assertEqual(invoice.l10n_cn_edi_red_form_bureau_state, '03')
        self.assertEqual(invoice.activity_ids.user_id, salesperson)
        self.assertIn("Customer red form rf-9", invoice.activity_ids.summary)

        invoice.action_l10n_cn_edi_reject_inbound_red_form()

        self.assertEqual(self.client.calls[-1][1][1:], ('reject',))
        self.assertRecordValues(doc, [{'state': 'cancelled', 'bureau_state': '06'}])

    def test_red_fapiao_of_a_customer_raised_form_keeps_its_files(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        self.responses['list_inbound_red_forms'] = [
            {'uuid': 'in-9', 'number': 'rf-9', 'bureau_state': '01', 'red_fapiao_no': '24442000000071309400',
             'original_fapiao_no': '24442000000071309399'},
        ]
        self.responses['query_red_form'] = {
            'bureau_state': '01', 'red_fapiao_no': '24442000000071309400', 'red_fapiao_date': datetime(2026, 12, 24, 1),
            'pdf_url': 'https://digi.51fapiao.cn/v/red', 'xml': b'<EInvoice/>',
        }

        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

        doc = invoice.l10n_cn_edi_document_ids
        self.assertRecordValues(doc, [{'state': 'red_form_confirmed', 'pdf_url': 'https://digi.51fapiao.cn/v/red'}])
        self.assertEqual(doc.xml_id.raw.content, b'<EInvoice/>')
        # The XML is the red fapiao's: it goes with the credit note that carries it.
        credit_note = self._reverse(invoice)
        self.assertEqual(doc.xml_id.res_id, credit_note.id)
        self.assertRecordValues(credit_note, [{
            'l10n_cn_edi_fapiao_date': datetime(2026, 12, 24, 1),
            'l10n_cn_edi_xml_id': doc.xml_id.id,
            'l10n_cn_edi_pdf_url': 'https://digi.51fapiao.cn/v/red',
        }])

    def _create_user(self, group):
        company = self.company_data['company']
        return self.env['res.users'].create({
            'name': group,
            'login': group,
            'group_ids': [Command.set(self.env.ref(group).ids)],
            'company_id': company.id,
            'company_ids': [Command.set(company.ids)],
        })

    def test_inbound_red_form_actions_require_accounting_role(self):
        bill = self._create_vendor_bill('31000000000000000001')
        doc = self.env['l10n_cn_edi.document'].create({
            'move_id': bill.id,
            'kind': 'red_form',
            'state': 'red_form_pending',
            'bureau_state': '02',
            'red_form_uuid': 'in-11',
        })
        auditor = self._create_user('account.group_account_readonly')
        self.assertEqual(doc.with_user(auditor).state, 'red_form_pending')

        with self.assertRaises(AccessError):
            bill.with_user(auditor).action_l10n_cn_edi_approve_inbound_red_form()
        with self.assertRaises(AccessError):
            bill.with_user(auditor).action_l10n_cn_edi_reject_inbound_red_form()
        self.assertNotIn('operate_red_form', [method for method, _args in self.client.calls])

        bill.with_user(self._create_user('account.group_account_invoice')).action_l10n_cn_edi_approve_inbound_red_form()

        self.assertEqual(self.client.calls[-1][1][1], 'confirm')

    def test_red_fapiao_request_requires_accounting_role(self):
        credit_note = self._reverse(self._create_posted_invoice(fapiao_no='24442000000071309399'))
        self.responses['request_red_form'] = RED_FORM_ISSUED_AT_ONCE

        with self.assertRaises(AccessError):
            credit_note.with_user(self._create_user('account.group_account_readonly')).action_l10n_cn_edi_request_red_form()
        self.assertNotIn('issue', [method for method, _args in self.client.calls])

    def test_billing_user_can_issue_and_reverse_a_fapiao(self):
        user = self._create_user('account.group_account_invoice')
        user.group_ids += self.env.ref('base.group_partner_manager')
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}

        self.create_send_and_print(invoice, as_user=user).action_send_and_print()

        self.assertEqual(invoice.l10n_cn_edi_state, 'issued')

        credit_note = self._reverse(invoice.with_user(user))
        self.responses['request_red_form'] = RED_FORM_ISSUED_AT_ONCE

        credit_note.action_l10n_cn_edi_request_red_form()

        self.assertEqual(credit_note.l10n_cn_edi_state, 'issued')

    def test_inbound_red_form_actions_require_pending_state(self):
        bill = self._create_vendor_bill('31000000000000000001')
        doc = self.env['l10n_cn_edi.document'].create({
            'move_id': bill.id,
            'kind': 'red_form',
            'state': 'red_form_confirmed',
            'bureau_state': '04',
            'red_form_uuid': 'in-12',
        })

        with self.assertRaisesRegex(UserError, 'no longer pending'):
            doc._l10n_cn_edi_check_action_role('confirm')

    def test_credit_note_of_a_customer_raised_red_form_needs_no_red_form(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        self.env['l10n_cn_edi.document'].create({
            'move_id': invoice.id,
            'kind': 'red_form',
            'state': 'red_form_confirmed',
            'bureau_state': '04',
            'red_form_uuid': 'in-9',
            'fapiao_no': '24442000000071309400',
        })

        credit_note = self._reverse(invoice)

        self.assertRecordValues(credit_note, [{
            'l10n_cn_edi_fapiao_no': '24442000000071309400',
            'l10n_cn_edi_state': 'issued',
            'l10n_cn_edi_red_form_required': False,
            'hide_post_button': False,
        }])

    def test_partial_inbound_red_form_does_not_auto_inherit_number_on_full_reversal(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        self.env['l10n_cn_edi.document'].create({
            'move_id': invoice.id,
            'kind': 'red_form',
            'state': 'red_form_confirmed',
            'bureau_state': '04',
            'red_form_uuid': 'in-9',
            'red_form_number': 'rf-9',
            'fapiao_no': '24442000000071309400',
            'amount_untaxed': -invoice.amount_untaxed / 2,
            'amount_tax': -invoice.amount_tax / 2,
        })

        credit_note = self._reverse(invoice)

        self.assertRecordValues(credit_note, [{
            'l10n_cn_edi_fapiao_no': False,
            'l10n_cn_edi_state': 'not_sent',
            'l10n_cn_edi_red_form_required': True,
        }])
        self.assertIn('rf-9', ''.join(credit_note.message_ids.mapped('body')))

        credit_note.invoice_line_ids.price_unit /= 2
        self.assertFalse(credit_note.l10n_cn_edi_red_form_required)
        credit_note.action_post()

        self.assertRecordValues(credit_note, [{
            'state': 'posted',
            'l10n_cn_edi_fapiao_no': '24442000000071309400',
            'l10n_cn_edi_state': 'issued',
        }])

    def test_customer_red_form_matches_a_credit_note_at_another_rate(self):
        usd = self.setup_other_currency('USD', rates=[('2019-01-01', 2.0), ('2020-01-01', 4.0)])
        invoice = self.init_invoice(
            'out_invoice', partner=self.partner_a, products=self.product_a, taxes=self.tax_sale_a, currency=usd, post=True,
        )
        invoice.l10n_cn_edi_fapiao_no = '24442000000071309399'
        credit_note = self._reverse(invoice)
        credit_note.invoice_date = '2021-01-01'
        red_form = self.env['l10n_cn_edi.document'].create({
            'move_id': invoice.id,
            'kind': 'red_form',
            'state': 'red_form_confirmed',
            'red_form_uuid': 'in-9',
            'fapiao_no': '24442000000071309400',
            'amount_untaxed': -invoice.amount_untaxed_signed,
            'amount_tax': -invoice.amount_tax_signed,
        })

        self.assertEqual(credit_note.amount_total_signed, -invoice.amount_total_signed / 2)
        self.assertTrue(credit_note._l10n_cn_edi_matches_red_form(red_form))

    def test_red_fapiao_of_a_customer_red_form_goes_to_one_credit_note(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        self.env['l10n_cn_edi.document'].create({
            'move_id': invoice.id,
            'kind': 'red_form',
            'state': 'red_form_confirmed',
            'bureau_state': '04',
            'red_form_uuid': 'in-9',
            'red_form_number': 'rf-9',
            'fapiao_no': '24442000000071309400',
        })

        first = self._reverse(invoice)
        second = self._reverse(invoice)

        self.assertEqual(first.l10n_cn_edi_fapiao_no, '24442000000071309400')
        self.assertRecordValues(second, [{'l10n_cn_edi_fapiao_no': False, 'l10n_cn_edi_red_form_required': True}])
        with self.assertRaisesRegex(UserError, 'customer already raised red form rf-9'):
            second.action_l10n_cn_edi_request_red_form()
        self.assertNotIn('issue', [method for method, _args in self.client.calls])

    def test_no_red_form_while_the_customer_s_is_pending(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        self.env['l10n_cn_edi.document'].create({
            'move_id': invoice.id,
            'kind': 'red_form',
            'state': 'red_form_pending',
            'bureau_state': '03',
            'red_form_uuid': 'in-9',
            'red_form_number': 'rf-9',
        })
        credit_note = self._reverse(invoice)

        with self.assertRaisesRegex(UserError, 'customer already raised red form rf-9'):
            credit_note.action_l10n_cn_edi_request_red_form()

    def test_issued_credit_note_must_keep_the_red_amount(self):
        invoice = self._create_posted_invoice(fapiao_no='24442000000071309399')
        credit_note = self._reverse(invoice)
        self.responses['request_red_form'] = {
            **RED_FORM_ISSUED_AT_ONCE, 'bureau_state': '02', 'red_fapiao_no': False,
            'amount_untaxed': -credit_note.amount_untaxed, 'amount_tax': -credit_note.amount_tax,
        }
        credit_note.action_l10n_cn_edi_request_red_form()
        # Changed behind the edit guard's back.
        self.env.flush_all()
        self.env.cr.execute("UPDATE account_move SET amount_untaxed_signed = 1 WHERE id = %s", [credit_note.id])
        credit_note.invalidate_recordset(['amount_untaxed_signed'])

        credit_note.l10n_cn_edi_document_ids._l10n_cn_edi_apply_red_form_result(RED_FORM_ISSUED_AT_ONCE)

        self.assertEqual(credit_note.state, 'draft')
        self.assertIn('no longer matches its red fapiao red-fapiao-789', credit_note.message_ids[0].body)

    def test_inbound_poll_window_uses_progress_watermark(self):
        company = self.company_data['company']
        self.responses['list_inbound_red_forms'] = []

        self.env['l10n_cn_edi.document']._l10n_cn_edi_pull_inbound_red_forms()
        first_window = [args for method, args in self.client.calls if method == 'list_inbound_red_forms'][-1]
        first_end = first_window[1]
        self.client.calls = []

        self.env['l10n_cn_edi.document']._l10n_cn_edi_pull_inbound_red_forms()
        second_window = [args for method, args in self.client.calls if method == 'list_inbound_red_forms'][-1]
        self.assertEqual(second_window[0], first_end)
        self.assertEqual(company.l10n_cn_edi_inbound_red_form_last_date, second_window[1])

    def test_inbound_red_form_is_not_imported_twice(self):
        bill = self._create_vendor_bill('31000000000000000001')
        self.responses['list_inbound_red_forms'] = [
            {'uuid': 'in-1', 'number': 'rf-1', 'bureau_state': '02', 'original_fapiao_no': '31000000000000000001'},
        ]
        self.env['l10n_cn_edi.document']._cron_check_red_form_status()
        self.env['l10n_cn_edi.document']._cron_check_red_form_status()

        self.assertEqual(len(bill.l10n_cn_edi_document_ids), 1)

    def test_fapiao_xml_cannot_be_deleted(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399', 'xml': b'<EInvoice/>'}
        self._issue(invoice)
        xml = self._fapiao(invoice).xml_id

        with self.assertRaisesRegex(UserError, "so it can't be deleted"):
            xml.with_user(self._create_user('account.group_account_invoice')).unlink()

    def test_cron_fetches_a_missing_ofd(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399', 'pdf_url': 'https://digi.51fapiao.cn/v/pdf', 'xml': b'<EInvoice/>'}
        self._issue(invoice)
        self.responses['query_invoice'] = {**self.responses['issue'], 'ofd_url': 'https://digi.51fapiao.cn/v/ofd'}

        self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        self.assertEqual(self._fapiao(invoice).ofd_url, 'https://digi.51fapiao.cn/v/ofd')

    def test_cron_fills_in_the_files_the_provider_did_not_have_yet(self):
        invoice = self._create_posted_invoice()
        self.responses['issue'] = {'state': 'issued', 'fapiao_no': '24442000000071309399'}
        self._issue(invoice)
        self.responses['query_invoice'] = {
            'state': 'issued',
            'fapiao_no': '24442000000071309399',
            'pdf_url': 'https://digi.51fapiao.cn/v/pdf',
            'ofd_url': 'https://digi.51fapiao.cn/v/ofd',
            'xml': b'<EInvoice/>',
        }

        self.env['account.move']._cron_l10n_cn_edi_poll_invoices()
        self.env['account.move']._cron_l10n_cn_edi_poll_invoices()

        doc = self._fapiao(invoice)
        self.assertEqual([method for method, _args in self.client.calls].count('query_invoice'), 1)
        self.assertEqual((doc.pdf_url, doc.ofd_url), ('https://digi.51fapiao.cn/v/pdf', 'https://digi.51fapiao.cn/v/ofd'))
        self.assertEqual(
            [invoice.with_context(l10n_cn_edi_file=file).action_l10n_cn_edi_open_file()['url'] for file in ('xml', 'pdf', 'ofd')],
            [f'/web/content/{doc.xml_id.id}', 'https://digi.51fapiao.cn/v/pdf', 'https://digi.51fapiao.cn/v/ofd'],
        )
        self.assertEqual(doc.xml_id.raw.content, b'<EInvoice/>')
        self.assertEqual(invoice.message_ids.mapped('body').count(invoice.message_ids[0].body), 1)
        issued = invoice.message_ids.filtered(lambda message: 'issued successfully' in message.body)
        self.assertEqual(len(issued), 1)
        self.assertFalse(issued.attachment_ids)
