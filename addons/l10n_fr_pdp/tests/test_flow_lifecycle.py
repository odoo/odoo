from collections import Counter
from unittest.mock import patch

from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import file_open, float_compare

from odoo.addons.l10n_fr_pdp.tests.common import TestL10nFrPdpCommon


@tagged('post_install_l10n', 'post_install', '-at_install', 'test_flow_lifecycle')
class TestPdpReportsFlowLifecycle(TestL10nFrPdpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.company = cls.company_data['company']

        cls.proxy_user.company_id = cls.company
        cls.company.write({
            'account_fiscal_country_id': cls.env.ref('base.fr').id,
            'country_id': cls.env.ref('base.fr').id,
            'currency_id': cls.env.ref('base.EUR').id,
            'email': 'info@company.frexample.com',
            'l10n_fr_pdp_annuaire_start_date': '2025-01-01',
            'l10n_fr_pdp_periodicity': 'normal_monthly',
            'l10n_fr_pdp_send_to_ppf': True,
            'name': 'NOM MATELAS',
            'siret': '34057796400024',
            'vat': 'FR23334175221',
        })
        cls.company.invalidate_recordset([
            'account_peppol_edi_user',
            'l10n_fr_f10_enable_reporting',
        ])
        cls.company._compute_account_peppol_edi_user()
        cls.company._compute_l10n_fr_f10_enable_reporting()
        cls.env.flush_all()

        cls.b2c_customer = cls.env['res.partner'].create({
            'name': 'PDP B2C Customer',
            'street': '1 rue du Client',
            'zip': '75001',
            'city': 'Paris',
            'country_id': cls.env.ref('base.fr').id,
        })
        cls.domestic_b2b_partner = cls.env['res.partner'].with_context(no_vat_validation=True).create({
            'name': 'PDP Domestic B2B Partner',
            'street': '5 rue du Fournisseur',
            'zip': '75002',
            'city': 'Paris',
            'country_id': cls.env.ref('base.fr').id,
            'vat': 'FR40303265045',
        })
        cls.b2bi_customer = cls.env['res.partner'].create({
            'name': 'PDP B2BI Customer',
            'street': 'Rue du Paradis, 10',
            'zip': '6870',
            'city': 'Eghezee',
            'country_id': cls.env.ref('base.be').id,
            'vat': 'BE0477472701',
        })
        cls.b2bi_invalid_customer = cls.env['res.partner'].create({
            'name': 'PDP B2BI Customer',
            'zip': '6870',
            'city': 'Eghezee',
            'country_id': cls.env.ref('base.be').id,
            'vat': 'BE0477472701',
        })
        cls.b2bi_italian_customer = cls.env['res.partner'].with_context(no_vat_validation=True).create({
            'name': 'PDP Italian B2BI Customer',
            'street': 'Via Francesco Crispi 226',
            'zip': '90139',
            'city': 'Palermo',
            'country_id': cls.env.ref('base.it').id,
            'vat': 'IT04119190371',
        })

    def _get_tax_on_payment(self):
        return self.env['account.chart.template'].ref('tva_sale_service_0')

    def _get_tax_on_payment_20(self):
        return self.env['account.chart.template'].ref('tva_normale_encaissement')

    def _get_tax_sale_good_intra_0(self):
        return self.env['account.chart.template'].ref('tva_sale_good_intra_0')

    def _get_tax_sale_service_intra_0(self):
        return self.env['account.chart.template'].ref('tva_sale_service_intra_0')

    def _get_tax_sale_good_20_tax_included(self):
        return self.env['account.chart.template'].ref('tva_normale_ttc')

    def _get_tax_on_payment_20_tax_included(self):
        return self.env['account.chart.template'].ref('tva_normale_encaissement_ttc')

    def _get_purchase_tax_on_payment(self):
        return self.env['account.chart.template'].ref('tva_acq_encaissement')

    def _create_reporting_move(
        self,
        move_type,
        partner,
        amount=100.0,
        invoice_date='2025-02-05',
        name=None,
        sent=True,
        tax_ids=None,
        currency=None,
        invoice_date_due=None,
        quantity=1.0,
    ):
        invoice_date = fields.Date.to_date(invoice_date)
        move = self._create_invoice_one_line(
            move_type=move_type,
            partner_id=partner,
            product_id=self.product_a,
            price_unit=amount,
            quantity=quantity,
            tax_ids=tax_ids,
            currency_id=currency,
            invoice_date=invoice_date,
            invoice_date_due=fields.Date.to_date(invoice_date_due) if invoice_date_due else None,
            post=False,
        )
        if name:
            move.name = name
        move.action_post()
        if move.is_sale_document(include_receipts=True):
            move.is_move_sent = sent
        self._refresh_pdp_fields(move)
        return move

    def _create_reporting_invoice_with_lines(
        self,
        partner,
        lines,
        invoice_date='2025-02-05',
        invoice_date_due=None,
        sent=True,
    ):
        invoice_date = fields.Date.to_date(invoice_date)
        invoice = self._create_invoice(
            move_type='out_invoice',
            partner_id=partner,
            invoice_date=invoice_date,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    product_id=line.get('product_id', self.product_a),
                    price_unit=line['price_unit'],
                    quantity=line.get('quantity', 1.0),
                    tax_ids=line.get('tax_ids'),
                    discount=line.get('discount', 0.0),
                )
                for line in lines
            ],
            post=False,
            invoice_date_due=fields.Date.to_date(invoice_date_due) if invoice_date_due else None,
        )
        invoice.action_post()
        invoice.is_move_sent = sent
        self._refresh_pdp_fields(invoice)
        return invoice

    def _create_reporting_invoice(
        self,
        partner,
        amount=100.0,
        invoice_date='2025-02-05',
        name=None,
        sent=True,
        tax_ids=None,
        currency=None,
        invoice_date_due=None,
        quantity=1.0
    ):
        return self._create_reporting_move(
            'out_invoice',
            partner,
            amount=amount,
            invoice_date=invoice_date,
            name=name,
            sent=sent,
            tax_ids=self._get_tax_on_payment() if tax_ids is None else tax_ids,
            currency=currency,
            invoice_date_due=invoice_date_due,
            quantity=quantity,
        )

    def _create_reporting_vendor_bill(
        self,
        partner=None,
        amount=100.0,
        invoice_date='2025-02-05',
        currency=None,
    ):
        return self._create_reporting_move(
            'in_invoice',
            partner or self.b2bi_customer,
            amount=amount,
            invoice_date=invoice_date,
            tax_ids=self._get_purchase_tax_on_payment(),
            currency=currency,
        )

    def _create_reporting_credit_note(self, invoice, invoice_date, sent=True):
        invoice_date = fields.Date.to_date(invoice_date)
        refund = invoice._reverse_moves([{
            'date': invoice_date,
            'invoice_date': invoice_date,
        }])
        refund.action_post()
        refund.is_move_sent = sent
        self._refresh_pdp_fields(refund)
        return refund

    def _refresh_pdp_fields(self, move):
        self.env.flush_all()
        move.company_id._compute_account_peppol_edi_user()
        move.company_id._compute_l10n_fr_f10_enable_reporting()
        move._compute_l10n_fr_pdp_has_error()
        move._compute_l10n_fr_pdp_status()

    def _correct_partner(self, invoice):
        invoice.partner_id.street = 'Mainstreet'
        self._refresh_pdp_fields(invoice)

    def _register_payment(self, invoices, payment_date, amount=None, group_payment=True, currency=None):
        payment_vals = {
            'group_payment': group_payment,
            'journal_id': self.company_data['default_journal_bank'].id,
            'payment_date': fields.Date.to_date(payment_date),
        }
        if amount is not None:
            payment_vals['amount'] = amount
        if currency:
            payment_vals['currency_id'] = currency.id
        payment = self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=invoices.ids,
        ).create(payment_vals)._create_payments()
        self._refresh_pdp_fields(payment.move_id)
        return payment

    def _create_unreconciled_customer_payment(self, invoice, payment_date, amount=None):
        journal = self.company_data['default_journal_bank']
        method_line = (
            journal.inbound_payment_method_line_ids.filtered(lambda line: line.code == 'manual')[:1]
            or journal.inbound_payment_method_line_ids[:1]
        )
        self.assertTrue(method_line)
        if not method_line.payment_account_id:
            method_line.payment_account_id = journal.default_account_id or self.company_data['default_account_assets']
        payment = self.env['account.payment'].create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': invoice.partner_id.id,
            'amount': amount or invoice.amount_total,
            'date': fields.Date.to_date(payment_date),
            'journal_id': journal.id,
            'payment_method_line_id': method_line.id,
        })
        payment.action_post()
        self._refresh_pdp_fields(payment.move_id)
        return payment

    def _proxy_success_response(self, identifier='FLOW-TEST-001'):
        return {
            'uuid': identifier,
            'flow_id': identifier,
        }

    def _import_flow_10_response(self, flow, status_code, status_infos=None):
        proxy_model = self.env.registry[self.proxy_user._name]
        response_info = {
            'process_condition_code': status_code,
            'status_infos': status_infos or [],
        }
        with (
            patch.object(proxy_model, '_peppol_get_decoded_document', return_value=b'<CDAR/>'),
            patch.object(proxy_model, '_pdp_extract_response_info', return_value=response_info),
        ):
            self.proxy_user._pdp_import_flow_10_response(
                f'RESPONSE-{status_code}-{flow.id}',
                {'flow_id': f'PPF_{flow.pdp_flow_id}'},
            )

    def _create_rejected_flow(self):
        """Create an initial reporting flow and simulate its rejection by the PPF."""
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id
        flow._build_payload()
        original_payload = flow.payload_id
        flow.write({
            'pdp_flow_id': 'FLOW-REJECTED',
            'sent_move_ids': [Command.set(invoice.ids)],
            'state': 'sent',
        })
        self._import_flow_10_response(flow, '301')
        flow.invalidate_recordset(['error_moves_count', 'move_ids', 'payload_id'])
        return invoice, flow, original_payload

    def _correct_rejected_invoice(self, invoice):
        """Correct a rejected invoice through the regular draft and post workflow."""
        invoice.button_draft()
        invoice.invoice_line_ids.name = 'Corrected invoice line'
        invoice.action_post()
        self._refresh_pdp_fields(invoice)

    def _run_send_cron(self, date, identifier='FLOW-TEST-001'):
        with patch('odoo.fields.Date.today', return_value=fields.Date.to_date(date)):
            with patch(
                'odoo.addons.l10n_fr_pdp.models.pdp_flow.PdpFlow._send_to_proxy',
                return_value=self._proxy_success_response(identifier),
            ):
                self.env['l10n.fr.pdp.reports.flow']._cron_update_and_send_flows()

    def _create_sent_flow_for_scope(self, report_type, operation_type, date, name):
        period_data = self.env['l10n.fr.pdp.reports.flow']._get_period_flow_properties(
            self.company,
            fields.Date.to_date(date),
            report_type,
        )
        return self.env['l10n.fr.pdp.reports.flow'].create({
            **period_data,
            'company_id': self.company.id,
            'name': name,
            'operation_type': operation_type,
            'report_type': report_type,
            'state': 'sent',
        })

    def _build_flow_xml(self, flow):
        flow._build_payload()
        self.assertTrue(flow.payload_id)
        return etree.fromstring(flow.payload_id.raw)

    def _load_expected_report_xml(self, filename):
        with file_open(f'l10n_fr_pdp/tests/data/{filename}', 'rb', filter_ext=('.xml',)) as report_file:
            return etree.fromstring(report_file.read())

    def _ignore_runtime_report_values(self, xml):
        for xpath in (
            './ReportDocument/Id',
            './ReportDocument/IssueDateTime/DateTimeString',
            './TransactionsReport/Invoice/Seller/TaxRegistrationId',
            './TransactionsReport/Invoice/TaxSubTotal/TaxCategory/TaxExemptionReason',
        ):
            for node in xml.findall(xpath):
                node.text = '___ignore___'
        return xml

    def _assert_identification_nodes(self, actual_xml, expected_xml):
        for xpath in (
            './ReportDocument/Sender/Id',
            './ReportDocument/Issuer/Id',
            './TransactionsReport/Invoice/Seller/CompanyId',
            './TransactionsReport/Invoice/Buyer/CompanyId',
        ):
            actual_nodes = actual_xml.findall(xpath)
            expected_nodes = expected_xml.findall(xpath)
            if not actual_nodes and not expected_nodes:
                continue

            self.assertEqual(
                len(actual_nodes),
                len(expected_nodes),
                f'Unexpected number of identification nodes for {xpath}',
            )
            for index, (actual_node, expected_node) in enumerate(zip(actual_nodes, expected_nodes)):
                self.assertEqual(
                    actual_node.get('schemeId'),
                    expected_node.get('schemeId'),
                    f'Wrong schemeId for {xpath}[{index}]',
                )
                self.assertEqual(
                    actual_node.text,
                    expected_node.text,
                    f'Wrong identifier value for {xpath}[{index}]',
                )

    def _create_form_invoice(self, partner, invoice_date, lines, sent=True, move_type='out_invoice'):
        with Form(self.env['account.move'].with_context(default_move_type=move_type)) as move_form:
            move_form.partner_id = partner
            move_form.invoice_date = fields.Date.to_date(invoice_date)
            for line_vals in lines:
                with move_form.invoice_line_ids.new() as line_form:
                    line_form.product_id = line_vals.get('product_id', self.product_a)
                    line_form.quantity = line_vals.get('quantity', 1.0)
                    line_form.price_unit = line_vals['price_unit']
                    line_form.tax_ids.clear()
                    for tax in line_vals.get('tax_ids', self._get_tax_on_payment()):
                        line_form.tax_ids.add(tax)
        move = move_form.save()
        move.action_post()
        self._refresh_pdp_fields(move)
        if move.is_sale_document(include_receipts=True):
            move.is_move_sent = sent
        return move

    def _register_form_payment(self, invoices, payment_date, amount=None):
        with Form(self.env['account.payment.register'].with_context(
            active_model='account.move',
            active_ids=invoices.ids,
        )) as payment_form:
            payment_form.journal_id = self.company_data['default_journal_bank']
            payment_form.payment_date = fields.Date.to_date(payment_date)
            if amount is not None:
                payment_form.amount = amount
        return payment_form.save()._create_payments()

    def test_no_activity_does_not_create_flow(self):
        period_data = self.env['l10n.fr.pdp.reports.flow']._get_period_flow_properties(
            self.company,
            fields.Date.to_date('2035-01-15'),
            'transaction',
        )
        flows = self.env['l10n.fr.pdp.reports.flow'].search([
            ('company_id', '=', self.company.id),
            ('period_start', '=', period_data['period_start']),
            ('period_end', '=', period_data['period_end']),
            ('report_type', '=', 'transaction'),
        ])

        self.assertFalse(flows)

    def test_transaction_flow_matches_reserve_fixture_0290(self):
        self.company.l10n_fr_pdp_periodicity = 'normal_quarterly'
        tax_151 = self._get_tax_sale_service_intra_0().copy({
            'ubl_cii_tax_category_code': 'E',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-151',
        })
        b2bi_invoice_1 = self._create_reporting_invoice(
            partner=self.b2bi_italian_customer,
            amount=1000.0,
            quantity=10.0,
            invoice_date='2025-09-01',
            invoice_date_due='2025-09-30',
            name='S1F1_REPORT2025',
            tax_ids=tax_151,
        )
        b2bi_invoice_2 = self._create_reporting_invoice(
            partner=self.b2bi_italian_customer,
            amount=200000.0,
            invoice_date='2025-09-01',
            invoice_date_due='2025-09-30',
            name='S1F2_REPORT2025',
            tax_ids=tax_151,
        )
        b2c_invoice_1 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=12000.0,
            invoice_date='2025-09-16',
            name='B2C_TRANSACTION_1',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        b2c_invoice_2 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=12000.0,
            invoice_date='2025-09-22',
            name='B2C_TRANSACTION_2',
            tax_ids=self._get_tax_sale_good_20_tax_included(),
        )
        moves = b2bi_invoice_1 | b2bi_invoice_2 | b2c_invoice_1 | b2c_invoice_2
        flow = moves.mapped('l10n_fr_pdp_last_flow_id')

        self.assertEqual(len(flow), 1)
        actual_xml = self._build_flow_xml(flow)
        # Adapted reserve report for invoices without deferred billing dates.
        expected_xml = self._load_expected_report_xml(
            'transaction_report_without_billing_period.xml',
        )
        self._assert_identification_nodes(actual_xml, expected_xml)
        self.assertXmlTreeEqual(
            self._ignore_runtime_report_values(actual_xml),
            self._ignore_runtime_report_values(expected_xml),
        )

    def test_b2c_invoice_creates_transaction_flow_payload(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
        )

        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_flow_10_report_type': 'transaction',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = invoice.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
        }])
        self.assertIn(invoice, flow._get_moves())

        xml = self._build_flow_xml(flow)
        self.assertEqual(xml.tag, 'Report')
        self.assertEqual(xml.findtext('./ReportDocument/TypeCode'), 'IN')

        transactions = xml.findall('./TransactionsReport/Transactions')
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].findtext('CategoryCode'), 'TNT1')
        self.assertEqual(transactions[0].findtext('TransactionsCurrency'), invoice.currency_id.name)

    def test_b2c_service_on_debits_reports_tax_due_date_type_code(self):
        service_tax_on_debits = self._get_tax_on_payment_20_tax_included().copy({
            'name': '20% Service on debits',
            'tax_exigibility': 'on_invoice',
        })
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            tax_ids=service_tax_on_debits,
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        transaction = xml.find('./TransactionsReport/Transactions')
        self.assertEqual(transaction.findtext('CategoryCode'), 'TPS1')
        self.assertEqual(transaction.findtext('TaxDueDateTypeCode'), '5')

    def test_invoice_exempt_under_cgi_261_is_not_reported(self):
        exempt_tax = self._get_tax_on_payment_20().copy({
            'name': 'Exempt letting',
            'amount': 0,
            'ubl_cii_tax_category_code': 'E',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-135-1',
        })
        invoice = self._create_reporting_invoice(partner=self.b2c_customer, tax_ids=exempt_tax)
        self.assertFalse(invoice.l10n_fr_pdp_flow_10_report_type)
        self.assertFalse(invoice.l10n_fr_pdp_last_flow_id)

        export_tax = exempt_tax.copy({'ubl_cii_tax_category_code': 'G', 'ubl_cii_tax_exemption_reason_code': False})
        invoice = self._create_reporting_invoice(partner=self.b2c_customer, tax_ids=export_tax)
        self.assertEqual(invoice.l10n_fr_pdp_flow_10_report_type, 'transaction')

        belgium = self.env.ref('base.be')
        foreign_exempt_tax = exempt_tax.copy({
            'country_id': belgium.id,
            'tax_group_id': self.env['account.tax.group'].create({'name': 'BE', 'country_id': belgium.id}).id,
        })
        invoice = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'invoice_line_ids': [Command.create({'name': 'Letting', 'tax_ids': foreign_exempt_tax.ids})],
        })
        self.assertFalse(invoice._l10n_fr_pdp_is_exempt_from_reporting())

    def test_b2c_invoice_without_taxes_creates_transaction_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            tax_ids=self.env['account.tax'],
        )

        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_flow_10_report_type': 'transaction',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        transaction = xml.find('./TransactionsReport/Transactions')

        self.assertEqual(float(transaction.findtext('TaxExclusiveAmount')), invoice.amount_untaxed)
        self.assertEqual(float(transaction.findtext('TaxSubtotal/TaxableAmount')), invoice.amount_untaxed)

    def test_b2bi_invoice_without_taxes_reports_taxable_amount(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            tax_ids=self.env['account.tax'],
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')

        self.assertEqual(
            float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')),
            invoice.amount_untaxed,
        )
        self.assertEqual(
            float(invoice_node.findtext('TaxSubTotal/TaxableAmount')),
            invoice.amount_untaxed,
        )

    def test_exempt_tax_without_reason_reports_default_reason(self):
        builder = self.env['pdp.flow.10.xml.builder']
        exempt_tax = self._get_tax_on_payment().copy({
            'ubl_cii_tax_category_code': 'E',
            'ubl_cii_tax_exemption_reason_code': False,
        })

        tax_code, exemption_code, exemption_reason = builder._get_tax_codes_and_exemption(
            self.domestic_b2b_partner,
            self.company.partner_id,
            exempt_tax,
        )

        self.assertEqual(tax_code, 'E')
        self.assertFalse(exemption_code)
        self.assertEqual(exemption_reason, 'Exempt from tax')

    def test_unsupported_tax_rate_is_rejected_for_flow_reporting(self):
        unsupported_tax = self._get_tax_on_payment().copy({
            'name': 'Unsupported 21% tax',
            'amount': 21,
        })
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            tax_ids=unsupported_tax,
        )

        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_has_error': True,
            'l10n_fr_pdp_status': 'error',
        }])
        self.assertIn(
            'Tax Unsupported 21% tax is not supported by French e-reporting.',
            invoice._get_l10n_fr_pdp_errors(),
        )

    def test_b2bi_french_vat_is_reported(self):
        """A foreign customer alone must not turn French VAT into foreign VAT."""
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            tax_ids=self._get_tax_on_payment_20(),
        )

        self.assertFalse(invoice._l10n_fr_pdp_uses_foreign_vat())
        invoice_node = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice'
        )
        tax_subtotal = invoice_node.find('TaxSubTotal')
        self.assertEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), 20.0)
        self.assertEqual(float(tax_subtotal.findtext('TaxAmount')), 20.0)
        self.assertEqual(tax_subtotal.findtext('TaxCategory/Code'), 'S')
        self.assertEqual(float(tax_subtotal.findtext('TaxCategory/Percent')), 20.0)

    def test_b2bi_foreign_vat_is_reported_as_zero(self):
        """Foreign VAT stays on the invoice but is excluded from French e-reporting."""
        belgium = self.env.ref('base.be')
        foreign_vat_fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'Belgian VAT registration',
            'company_id': self.company.id,
            'country_id': belgium.id,
            'foreign_vat': 'BE0477472701',
        })
        belgian_tax_group = self.env['account.tax.group'].create({
            'name': 'Belgian VAT',
            'country_id': belgium.id,
        })
        belgian_tax = self.env['account.tax'].create({
            'name': '21% Belgian VAT',
            'amount': 21,
            'amount_type': 'percent',
            'company_id': self.company.id,
            'country_id': belgium.id,
            'tax_group_id': belgian_tax_group.id,
            'type_tax_use': 'sale',
        })

        # The commercial invoice is issued under the company's Belgian VAT registration.
        invoice = self._create_invoice_one_line(
            move_type='out_invoice',
            partner_id=self.b2bi_customer,
            product_id=self.product_a,
            price_unit=100,
            discount=10,
            tax_ids=belgian_tax,
            fiscal_position_id=foreign_vat_fiscal_position,
            invoice_date=fields.Date.to_date('2025-02-05'),
            post=False,
        )
        invoice.action_post()
        invoice.is_move_sent = True
        self._refresh_pdp_fields(invoice)

        # Accounting and the commercial invoice keep the Belgian 21% VAT.
        self.assertTrue(invoice._l10n_fr_pdp_uses_foreign_vat())
        self.assertEqual(invoice.tax_country_id, belgium)
        self.assertEqual(invoice.amount_untaxed, 90.0)
        self.assertAlmostEqual(invoice.amount_tax, 18.9)
        self.assertFalse(invoice._get_l10n_fr_pdp_errors())

        # Flow 10 keeps a detailed B2B invoice but reports no French VAT.
        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_nodes = xml.findall('./TransactionsReport/Invoice')
        self.assertEqual(len(invoice_nodes), 1)
        self.assertFalse(xml.findall('./TransactionsReport/Transactions'))
        tax_subtotal = invoice_nodes[0].find('TaxSubTotal')
        allowance_charge = invoice_nodes[0].find('AllowanceCharge')
        self.assertEqual(float(invoice_nodes[0].findtext('MonetaryTotal/TaxAmount')), 0.0)
        self.assertEqual(float(tax_subtotal.findtext('TaxableAmount')), 90.0)
        self.assertEqual(float(tax_subtotal.findtext('TaxAmount')), 0.0)
        self.assertEqual(tax_subtotal.findtext('TaxCategory/Code'), 'S')
        self.assertEqual(float(tax_subtotal.findtext('TaxCategory/Percent')), 0.0)
        self.assertEqual(allowance_charge.findtext('TaxCategoryCode'), 'S')
        self.assertEqual(float(allowance_charge.findtext('TaxPercent')), 0.0)
        self.assertAlmostEqual(invoice.amount_tax, 18.9)

        # A fixed charge remains reportable alongside the excluded foreign VAT.
        invoice.button_draft()
        eco_tax = belgian_tax.copy({
            'name': 'Eco-participation 12.85',
            'amount_type': 'fixed',
            'amount': 12.85,
        })
        invoice.invoice_line_ids.tax_ids |= eco_tax
        invoice.action_post()
        invoice.is_move_sent = True
        self._refresh_pdp_fields(invoice)
        self.assertFalse(invoice._get_l10n_fr_pdp_errors())
        self.assertAlmostEqual(invoice.amount_tax, 31.75)

        invoice_node = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice'
        )
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')), 102.85)
        self.assertEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), 0.0)
        tax_subtotals = {
            node.findtext('TaxCategory/Code'): node
            for node in invoice_node.findall('TaxSubTotal')
        }
        self.assertEqual(set(tax_subtotals), {'S', 'O'})
        self.assertAlmostEqual(float(tax_subtotals['O'].findtext('TaxableAmount')), 12.85)
        self.assertEqual(float(tax_subtotals['S'].findtext('TaxableAmount')), 90.0)
        for node in tax_subtotals.values():
            self.assertEqual(float(node.findtext('TaxAmount')), 0.0)
            self.assertEqual(float(node.findtext('TaxCategory/Percent')), 0.0)

        # A foreign exemption also uses S/0 in Flow 10, without an exemption reason.
        invoice.button_draft()
        exempt_tax = belgian_tax.copy({
            'amount': 0,
            'ubl_cii_tax_category_code': 'E',
            'ubl_cii_tax_exemption_reason_code': 'VATEX-EU-132',
        })
        invoice.invoice_line_ids.tax_ids = exempt_tax | eco_tax
        invoice.action_post()
        invoice.is_move_sent = True
        self._refresh_pdp_fields(invoice)
        self.assertFalse(invoice._get_l10n_fr_pdp_errors())
        self.assertAlmostEqual(invoice.amount_tax, 12.85)
        invoice_node = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice'
        )
        self.assertEqual(invoice_node.findtext('AllowanceCharge/TaxCategoryCode'), 'S')
        self.assertEqual(
            {node.findtext('TaxCategory/Code') for node in invoice_node.findall('TaxSubTotal')},
            {'S', 'O'},
        )
        self.assertFalse(invoice_node.findall('TaxSubTotal/TaxCategory/TaxExemptionReason'))
        self.assertFalse(invoice_node.findall('TaxSubTotal/TaxCategory/TaxExemptionReasonCode'))

    def test_oss_b2c_transaction_excludes_foreign_vat(self):
        """OSS VAT remains on the invoice but is not reported as French VAT."""
        oss_tag = self.env.ref('l10n_eu_oss.tag_oss', raise_if_not_found=False)
        if not oss_tag:
            oss_tag = self.env['account.account.tag'].create({'name': 'OSS'})
            self.env['ir.model.data'].create({
                'module': 'l10n_eu_oss',
                'name': 'tag_oss',
                'model': 'account.account.tag',
                'res_id': oss_tag.id,
            })
        # Reuse a fully configured cash-basis tax and only customize its OSS rate and tag.
        oss_tax = self._get_tax_on_payment_20().copy({
            'name': '21% BE VAT',
            'amount': 21,
        })
        (oss_tax.invoice_repartition_line_ids | oss_tax.refund_repartition_line_ids).write({
            'tag_ids': [Command.link(oss_tag.id)],
        })
        self.assertTrue(oss_tax._l10n_fr_pdp_is_oss())
        oss_partner = self.env['res.partner'].create({
            'name': 'OSS B2C Belgium',
            'country_id': self.env.ref('base.be').id,
        })

        invoice = self._create_reporting_invoice(partner=oss_partner, tax_ids=oss_tax)

        self.assertRecordValues(invoice, [{
            'amount_untaxed': 100.0,
            'amount_tax': 21.0,
            'l10n_fr_pdp_has_error': False,
            'l10n_fr_pdp_status': 'pending',
        }])
        transaction = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Transactions'
        )
        self.assertEqual(transaction.findtext('CategoryCode'), 'TNT1')
        self.assertEqual(float(transaction.findtext('TaxExclusiveAmount')), 100.0)
        self.assertEqual(float(transaction.findtext('TaxTotal')), 0.0)
        self.assertEqual(float(transaction.findtext('TaxSubtotal/TaxPercent')), 0.0)
        self.assertEqual(float(transaction.findtext('TaxSubtotal/TaxableAmount')), 100.0)
        self.assertEqual(float(transaction.findtext('TaxSubtotal/TaxTotal')), 0.0)

        invalid_oss_tax = oss_tax.copy({'name': 'Invalid OSS tax', 'amount': 150})
        self.assertTrue(invalid_oss_tax._l10n_fr_pdp_is_oss())
        invalid_invoice = self._create_reporting_invoice(partner=oss_partner, tax_ids=invalid_oss_tax)
        self.assertRecordValues(invalid_invoice, [{
            'l10n_fr_pdp_has_error': True,
            'l10n_fr_pdp_status': 'error',
        }])

    def test_b2bi_invoice_creates_transaction_flow_payload(self):
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer)

        self.assertTrue(invoice.is_move_sent)
        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_flow_10_report_type': 'transaction',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = invoice.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
        }])
        self.assertIn(invoice, flow._get_moves())

        xml = self._build_flow_xml(flow)
        invoices = xml.findall('./TransactionsReport/Invoice')
        transactions = xml.findall('./TransactionsReport/Transactions')
        self.assertEqual(len(invoices), 1)
        self.assertEqual(len(transactions), 0)
        self.assertEqual(invoices[0].findtext('ID'), invoice.name)
        self.assertEqual(invoices[0].findtext('CurrencyCode'), invoice.currency_id.name)

    def test_b2bi_invoice_without_billing_period(self):
        """Do not use the reporting period or payment deadline as a billing period."""
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-02-05',
            invoice_date_due='2025-04-30',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id
        xml = self._build_flow_xml(flow)
        self.assertEqual(xml.findtext('./TransactionsReport/ReportPeriod/StartDate'), '20250201')
        self.assertEqual(xml.findtext('./TransactionsReport/ReportPeriod/EndDate'), '20250210')
        self.assertFalse(xml.findall('./TransactionsReport/Invoice/InvoicePeriod'))
        self.assertFalse(xml.findall('./TransactionsReport/Invoice/Line/InvoicePeriod'))

    def test_b2bi_invoice_billing_periods(self):
        """Export valid line periods and infer the header only when every product line is dated."""
        if 'deferred_start_date' not in self.env['account.move.line']._fields:
            self.skipTest('Deferred dates require account_accountant to be installed.')

        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2bi_customer,
            lines=[{'price_unit': 100.0}, {'price_unit': 200.0}],
        )
        cases = [
            (
                'different_periods',
                [('2025-01-01', '2025-03-31'), ('2025-02-01', '2025-04-30')],
                [('20250101', '20250331'), ('20250201', '20250430')],
                ('20250101', '20250430'),
            ),
            (
                'no_dates',
                [(False, False), (False, False)],
                [],
                None,
            ),
            (
                'one_undated_line',
                [('2025-01-01', '2025-03-31'), (False, False)],
                [('20250101', '20250331')],
                None,
            ),
            (
                'same_day',
                [('2025-02-05', '2025-02-05'), ('2025-02-05', '2025-02-05')],
                [('20250205', '20250205'), ('20250205', '20250205')],
                ('20250205', '20250205'),
            ),
        ]
        for name, periods, expected_lines, expected_header in cases:
            with self.subTest(name=name):
                for line, (start_date, end_date) in zip(invoice.invoice_line_ids, periods):
                    line.write({
                        'deferred_start_date': start_date,
                        'deferred_end_date': end_date,
                    })
                xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
                invoice_node = xml.find('./TransactionsReport/Invoice')
                self.assertEqual([
                    (period.findtext('StartDate'), period.findtext('EndDate'))
                    for period in invoice_node.findall('./Line/InvoicePeriod')
                ], expected_lines)
                header = invoice_node.find('InvoicePeriod')
                if expected_header:
                    self.assertIsNotNone(header)
                    self.assertEqual(
                        (header.findtext('StartDate'), header.findtext('EndDate')), expected_header,
                    )
                else:
                    self.assertIsNone(header)

    def test_non_eu_vendor_without_vat_uses_country_and_name_identifier(self):
        us_vendor = self.env['res.partner'].create({
            'name': 'CREATORS COUTURE COMPANY',
            'street': '1 Main Street',
            'zip': '10001',
            'city': 'New York',
            'country_id': self.env.ref('base.us').id,
        })
        bill = self._create_reporting_vendor_bill(partner=us_vendor)

        self.assertFalse(bill._get_l10n_fr_pdp_errors())
        seller = self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice/Seller'
        )

        self.assertEqual(seller.find('CompanyId').get('schemeId'), '0227')
        self.assertEqual(seller.findtext('CompanyId'), 'USCREATORS COUTURE')
        self.assertIsNone(seller.find('TaxRegistrationId'))

    def test_non_eu_vendor_vat_is_not_used_as_company_identifier(self):
        us_vendor = self.env['res.partner'].with_context(no_vat_validation=True).create({
            'name': 'CREATORS COUTURE COMPANY',
            'street': '1 Main Street',
            'zip': '10001',
            'city': 'New York',
            'country_id': self.env.ref('base.us').id,
            'vat': 'US123456789',
        })
        bill = self._create_reporting_vendor_bill(partner=us_vendor)

        seller = self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice/Seller'
        )

        self.assertEqual(seller.find('CompanyId').get('schemeId'), '0227')
        self.assertEqual(seller.findtext('CompanyId'), 'USCREATORS COUTURE')
        self.assertEqual(seller.findtext('TaxRegistrationId'), us_vendor.vat)

    def test_wallis_and_futuna_vendor_without_vat_uses_0227_identifier(self):
        wf_vendor = self.env['res.partner'].create({
            'name': 'WALLIS VENDOR COMPANY',
            'street': '1 Main Street',
            'zip': '98600',
            'city': 'Mata Utu',
            'country_id': self.env.ref('base.wf').id,
        })
        bill = self._create_reporting_vendor_bill(partner=wf_vendor)

        self.assertFalse(bill._get_l10n_fr_pdp_errors())
        seller = self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id).find(
            './TransactionsReport/Invoice/Seller'
        )

        self.assertEqual(seller.find('CompanyId').get('schemeId'), '0227')
        self.assertEqual(seller.findtext('CompanyId'), 'WFWALLIS VENDOR CO')

    def test_french_partner_without_siren_has_no_0227_identifier(self):
        french_partner = self.env['res.partner'].create({
            'name': 'French Partner Without SIREN',
            'country_id': self.env.ref('base.fr').id,
        })

        self.assertEqual(
            french_partner._l10n_fr_pdp_get_flow_10_identifier(),
            (False, False),
        )

    def test_eu_vendor_without_vat_is_excluded_on_send(self):
        valid_vendor = self.env['res.partner'].create({
            'name': 'CREATORS COUTURE COMPANY',
            'street': '1 Main Street',
            'zip': '10001',
            'city': 'New York',
            'country_id': self.env.ref('base.us').id,
        })
        eu_vendor = self.env['res.partner'].create({
            'name': 'EU Vendor',
            'street': '1 Main Street',
            'zip': '1000',
            'city': 'Brussels',
            'country_id': self.env.ref('base.be').id,
            'vat': 'BE0477472701',
        })
        valid_bill = self._create_reporting_vendor_bill(
            partner=valid_vendor,
            invoice_date='2025-09-03',
        )
        invalid_bill = self._create_reporting_vendor_bill(
            partner=eu_vendor,
            invoice_date='2025-09-03',
        )
        second_invalid_bill = self._create_reporting_vendor_bill(
            partner=eu_vendor,
            invoice_date='2025-09-03',
        )
        flow = valid_bill.l10n_fr_pdp_last_flow_id
        self.assertEqual(flow, invalid_bill.l10n_fr_pdp_last_flow_id)
        self.assertEqual(flow, second_invalid_bill.l10n_fr_pdp_last_flow_id)
        self.assertFalse(invalid_bill.l10n_fr_pdp_has_error)
        self.assertFalse(second_invalid_bill.l10n_fr_pdp_has_error)

        # Partner subfields deliberately do not invalidate the stored error field.
        eu_vendor.vat = False
        self.assertFalse(invalid_bill.l10n_fr_pdp_has_error)
        self.assertFalse(second_invalid_bill.l10n_fr_pdp_has_error)
        self.assertIn(
            'The partner VAT number is required for EU e-reporting.',
            invalid_bill._get_l10n_fr_pdp_errors(),
        )

        self._run_send_cron('2025-09-20', identifier='FLOW-PURCHASE-WITHOUT-EU-VAT')
        flow.invalidate_recordset(['state', 'payload_id'])
        valid_bill.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])
        (invalid_bill + second_invalid_bill).invalidate_recordset([
            'l10n_fr_pdp_has_error',
            'l10n_fr_pdp_sent_in_flow_ids',
        ])
        reported_invoice_ids = [
            invoice_node.findtext('ID')
            for invoice_node in etree.fromstring(flow.payload_id.raw).findall(
                './TransactionsReport/Invoice'
            )
        ]

        self.assertEqual(flow.state, 'sent')
        self.assertIn(valid_bill.name, reported_invoice_ids)
        self.assertNotIn(invalid_bill.name, reported_invoice_ids)
        self.assertNotIn(second_invalid_bill.name, reported_invoice_ids)
        self.assertIn(flow, valid_bill.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotIn(flow, invalid_bill.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotIn(flow, second_invalid_bill.l10n_fr_pdp_sent_in_flow_ids)
        self.assertTrue(invalid_bill.l10n_fr_pdp_has_error)
        self.assertTrue(second_invalid_bill.l10n_fr_pdp_has_error)
        self.assertTrue(any(
            'Payload built with 1 valid invoice(s) and 2 error(s).' in message.body
            for message in flow.message_ids
        ))

    def test_b2bi_invoice_limits_free_text_values(self):
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer)
        invoice.invoice_line_ids.name = 'P' * 300
        invoice.narration = 'N' * 1100

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')

        self.assertEqual(
            invoice_node.findtext('Line/Product/Name'),
            invoice.invoice_line_ids.display_name[:255],
        )
        self.assertEqual(invoice_node.findtext('IncludedNote/Content'), 'N' * 1024)

    def test_b2bi_invoice_normalizes_country_codes(self):
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer)
        self.b2bi_customer.country_id.code = 'be'

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')

        self.assertEqual(invoice_node.findtext('Buyer/PostalAddress/CountryId'), 'BE')
        self.assertEqual(invoice_node.findtext('Delivery/Location/CountryId'), 'BE')

    def test_b2bi_invoice_rejects_invalid_report_values(self):
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer)
        self.company.partner_id.siret = 'invalid'
        self.company.partner_id.company_registry = False
        self.company.partner_id.vat = False
        self.b2bi_customer.with_context(no_vat_validation=True).write({
            'vat': 'BE12345678901234567',
            'country_id': False,
            'zip': '12345678901',
        })

        errors = invoice._get_l10n_fr_pdp_errors()

        self.assertIn('The company SIREN is missing or invalid.', errors)
        self.assertIn(
            'VAT number for PDP B2BI Customer must not exceed 18 characters.',
            errors,
        )
        self.assertIn('Partner country code must contain two letters.', errors)
        self.assertIn('Address zip code must not exceed 10 characters.', errors)
        self.assertIn('Missing address country.', errors)

    def test_b2bi_invoice_ignores_vat_formatting_characters_for_length_check(self):
        swiss_customer = self.env['res.partner'].create({
            'name': 'PDP Swiss Customer',
            'street': 'Bahnhofstrasse 1',
            'zip': '8001',
            'city': 'Zurich',
            'country_id': self.env.ref('base.ch').id,
            'vat': 'CHE-123.456.788 TVA',
        })
        invoice = self._create_reporting_invoice(partner=swiss_customer)

        errors = invoice._get_l10n_fr_pdp_errors()

        self.assertFalse(errors)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')
        self.assertEqual(invoice_node.findtext('Buyer/CompanyId'), 'CHPDP Swiss Custom')
        self.assertEqual(invoice_node.find('Buyer/CompanyId').get('schemeId'), '0227')
        self.assertEqual(invoice_node.findtext('Buyer/TaxRegistrationId'), 'CHE123456788TVA')

    def test_b2bi_invoice_ignores_vat_formatting_characters_for_eu_identifier(self):
        self.b2bi_customer.with_context(no_vat_validation=True).vat = 'BE 0477.472.701'
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer)

        errors = invoice._get_l10n_fr_pdp_errors()

        self.assertFalse(errors)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')
        self.assertEqual(invoice_node.findtext('Buyer/CompanyId'), 'BE0477472701')
        self.assertEqual(invoice_node.find('Buyer/CompanyId').get('schemeId'), '0223')
        self.assertEqual(invoice_node.findtext('Buyer/TaxRegistrationId'), 'BE0477472701')

    def test_b2bi_service_on_debits_reports_tax_due_date_type_code(self):
        service_tax_on_debits = self._get_tax_on_payment_20_tax_included().copy({
            'name': '20% Service on debits',
            'tax_exigibility': 'on_invoice',
        })
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            tax_ids=service_tax_on_debits,
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')
        self.assertEqual(invoice_node.findtext('TaxDueDateTypeCode'), '5')

    def test_domestic_b2b_invoice_stays_out_of_scope(self):
        invoice = self._create_reporting_invoice(
            partner=self.domestic_b2b_partner,
        )

        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_flow_10_report_type': False,
            'l10n_fr_pdp_status': 'out_of_scope',
        }])
        self.assertFalse(invoice.l10n_fr_pdp_last_flow_id)

    def test_domestic_vendor_bill_stays_out_of_scope(self):
        bill = self._create_reporting_vendor_bill(
            partner=self.domestic_b2b_partner,
        )

        self.assertRecordValues(bill, [{
            'l10n_fr_pdp_flow_10_report_type': False,
            'l10n_fr_pdp_status': 'out_of_scope',
        }])
        self.assertFalse(bill.l10n_fr_pdp_last_flow_id)

    def test_international_vendor_bill_creates_purchase_transaction_flow(self):
        bill = self._create_reporting_vendor_bill(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )

        self.assertRecordValues(bill, [{
            'l10n_fr_pdp_flow_10_report_type': 'transaction',
            'l10n_fr_pdp_flow_10_operation_type': 'purchase',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = bill.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'transaction',
            'operation_type': 'purchase',
            'state': 'ready',
        }])

        self.assertIn(bill, flow._get_moves())

        xml = self._build_flow_xml(flow)
        self.assertEqual(xml.findtext('./ReportDocument/Issuer/RoleCode'), 'BY')
        invoices = xml.findall('./TransactionsReport/Invoice')
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0].findtext('ID'), bill.name)
        self.assertEqual(invoices[0].findtext('TypeCode'), '380')

    def test_invoice_type_codes(self):
        builder = self.env['pdp.flow.10.xml.builder']
        purchase_journal = self.company_data['default_journal_purchase']
        sale_journal = self.company_data['default_journal_sale']

        customer_invoice = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'journal_id': sale_journal.id,
        })
        customer_credit_note = self.env['account.move'].new({
            'move_type': 'out_refund',
            'journal_id': sale_journal.id,
        })
        vendor_bill = self.env['account.move'].new({
            'move_type': 'in_invoice',
            'journal_id': purchase_journal.id,
        })
        vendor_credit_note = self.env['account.move'].new({
            'move_type': 'in_refund',
            'journal_id': purchase_journal.id,
        })

        self.assertEqual(builder._get_move_typecode(customer_invoice), '380')
        self.assertEqual(builder._get_move_typecode(customer_credit_note), '381')
        self.assertEqual(builder._get_move_typecode(vendor_bill), '380')
        self.assertEqual(builder._get_move_typecode(vendor_credit_note), '381')

        purchase_journal.is_self_billing = True
        self.assertEqual(builder._get_move_typecode(vendor_bill), '389')
        self.assertEqual(builder._get_move_typecode(vendor_credit_note), '261')

    def test_mixed_b2c_b2bi_invoices_create_transaction_flow_payload(self):
        b2c_invoice = self._create_reporting_invoice(partner=self.b2c_customer)
        b2bi_invoice = self._create_reporting_invoice(partner=self.b2bi_customer)

        self.assertEqual(b2c_invoice.l10n_fr_pdp_last_flow_id, b2bi_invoice.l10n_fr_pdp_last_flow_id)
        flow = b2c_invoice.l10n_fr_pdp_last_flow_id

        self.assertIn(b2c_invoice, flow._get_moves())
        self.assertIn(b2bi_invoice, flow._get_moves())

        xml = self._build_flow_xml(flow)
        invoices = xml.findall('./TransactionsReport/Invoice')
        transactions = xml.findall('./TransactionsReport/Transactions')
        self.assertEqual(len(invoices), 1)
        self.assertEqual(len(transactions), 1)
        self.assertEqual(invoices[0].findtext('ID'), b2bi_invoice.name)
        self.assertEqual(transactions[0].findtext('CategoryCode'), 'TNT1')

    def test_payment_reconciliation_creates_payment_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )

        payment = self._register_payment(invoice, '2025-09-03')
        payment_move = payment.move_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': 'payment',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = payment_move.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'state': 'ready',
        }])

    def test_unreconciled_payment_is_excluded_from_payment_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )

        payment = self._create_unreconciled_customer_payment(invoice, '2025-09-03')
        payment_move = payment.move_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': False,
            'l10n_fr_pdp_flow_10_operation_type': False,
            'l10n_fr_pdp_status': 'out_of_scope',
        }])
        self.assertFalse(payment_move.l10n_fr_pdp_last_flow_id)

    def test_partial_payment_reports_only_reconciled_amount(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )

        payment = self._register_payment(invoice, '2025-09-09', amount=40.0)
        payment_move = payment.move_id
        flow = payment_move.l10n_fr_pdp_last_flow_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': 'payment',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        xml = self._build_flow_xml(flow)
        payment_subtotal = xml.find('./PaymentsReport/Invoice/Payment/SubTotals')
        self.assertIsNotNone(payment_subtotal)
        self.assertAlmostEqual(float(payment_subtotal.findtext('Amount')), payment.amount, places=2)

    def test_credit_note_compensation_is_not_reported_as_payment(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )
        refund = self._create_reporting_move(
            'out_refund',
            self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment(),
        )

        (invoice.line_ids + refund.line_ids).filtered(
            lambda line: line.account_id.reconcile and line.account_id.account_type == 'asset_receivable',
        ).reconcile()
        self._refresh_pdp_fields(invoice | refund)

        reconciled_moves = invoice._get_reconciled_amls().move_id
        self.assertFalse(reconciled_moves.filtered(
            lambda move: move.l10n_fr_pdp_flow_10_report_type == 'payment',
        ))
        self.assertEqual(invoice.l10n_fr_pdp_flow_10_report_type, 'transaction')
        self.assertEqual(refund.l10n_fr_pdp_flow_10_report_type, 'transaction')

    def test_b2c_goods_only_payment_is_excluded_from_payment_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_sale_good_20_tax_included(),
        )

        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': False,
            'l10n_fr_pdp_flow_10_operation_type': False,
            'l10n_fr_pdp_status': 'out_of_scope',
        }])
        self.assertFalse(payment_move.l10n_fr_pdp_last_flow_id)

    def test_b2c_mixed_goods_services_payment_reports_service_part_only(self):
        service_tax = self._get_tax_on_payment_20_tax_included()
        goods_tax = self._get_tax_sale_good_20_tax_included()
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[
                {'price_unit': 120.0, 'tax_ids': goods_tax},
                {'price_unit': 60.0, 'tax_ids': service_tax},
            ],
        )

        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id
        flow = payment_move.l10n_fr_pdp_last_flow_id
        service_line = invoice.invoice_line_ids.filtered(lambda line: service_tax in line.tax_ids)

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': 'payment',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        xml = self._build_flow_xml(flow)
        payment_amount = sum(
            float(subtotal.findtext('Amount'))
            for subtotal in xml.findall('./PaymentsReport/Transactions/Payment/SubTotals')
        )
        self.assertAlmostEqual(payment_amount, service_line.price_total, places=2)

    def test_b2bi_goods_only_payment_is_excluded_from_payment_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_sale_good_intra_0(),
        )

        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': False,
            'l10n_fr_pdp_flow_10_operation_type': False,
            'l10n_fr_pdp_status': 'out_of_scope',
        }])
        self.assertFalse(payment_move.l10n_fr_pdp_last_flow_id)

    def test_b2bi_mixed_goods_services_payment_reports_service_part_only(self):
        service_tax = self._get_tax_on_payment_20()
        goods_tax = self._get_tax_sale_good_intra_0()
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[
                {'price_unit': 100.0, 'tax_ids': goods_tax},
                {'price_unit': 50.0, 'tax_ids': service_tax},
            ],
        )

        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id
        flow = payment_move.l10n_fr_pdp_last_flow_id
        service_line = invoice.invoice_line_ids.filtered(lambda line: service_tax in line.tax_ids)

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': 'payment',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        xml = self._build_flow_xml(flow)
        payment_amount = sum(
            float(subtotal.findtext('Amount'))
            for subtotal in xml.findall('./PaymentsReport/Invoice/Payment/SubTotals')
        )
        self.assertAlmostEqual(payment_amount, service_line.price_total, places=2)

    def test_payment_after_invoice_period_creates_flow_in_payment_period(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )

        payment = self._register_payment(invoice, '2025-10-03')
        payment_move = payment.move_id
        payment_flow = payment_move.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(invoice.l10n_fr_pdp_last_flow_id, payment_flow)
        self.assertRecordValues(payment_flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'period_start': fields.Date.to_date('2025-10-01'),
            'period_end': fields.Date.to_date('2025-10-31'),
        }])
        september_payment_flow = self.env['l10n.fr.pdp.reports.flow'].search([
            ('company_id', '=', self.company.id),
            ('report_type', '=', 'payment'),
            ('operation_type', '=', 'sale'),
            ('period_start', '=', fields.Date.to_date('2025-09-01')),
            ('period_end', '=', fields.Date.to_date('2025-09-30')),
        ])
        self.assertFalse(september_payment_flow)

    def test_payment_before_invoice_period_creates_flow_in_payment_period(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-10-03',
        )

        payment = self._register_payment(invoice, '2025-09-29')
        payment_move = payment.move_id
        payment_flow = payment_move.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(invoice.l10n_fr_pdp_last_flow_id, payment_flow)
        self.assertRecordValues(payment_flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'period_start': fields.Date.to_date('2025-09-01'),
            'period_end': fields.Date.to_date('2025-09-30'),
        }])

    def test_credit_note_creates_transaction_flow_payload(self):
        refund = self._create_reporting_move(
            'out_refund',
            self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment(),
        )

        self.assertRecordValues(refund, [{
            'l10n_fr_pdp_flow_10_report_type': 'transaction',
            'l10n_fr_pdp_flow_10_operation_type': 'sale',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = refund.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
        }])

        xml = self._build_flow_xml(flow)
        invoices = xml.findall('./TransactionsReport/Invoice')
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0].findtext('ID'), refund.name)
        self.assertEqual(invoices[0].findtext('TypeCode'), '381')

    def test_foreign_currency_invoice_reports_invoice_currency_amounts(self):
        invoice_currency = self.setup_other_currency('USD', rates=[('2025-09-01', 2.0)])
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            currency=invoice_currency,
            tax_ids=self._get_tax_on_payment_20(),
        )
        transaction_flow = invoice.l10n_fr_pdp_last_flow_id
        expected_tax_amount_eur = invoice.currency_id._convert(
            invoice.amount_tax,
            self.company.currency_id,
            self.company,
            invoice.date,
        )

        transaction_xml = self._build_flow_xml(transaction_flow)
        invoice_node = transaction_xml.find('./TransactionsReport/Invoice')
        self.assertIsNotNone(invoice_node)
        self.assertNotEqual(invoice.currency_id, self.company.currency_id)
        self.assertEqual(invoice.currency_id, invoice_currency)
        self.assertEqual(invoice_node.findtext('CurrencyCode'), invoice_currency.name)
        self.assertAlmostEqual(
            float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')),
            invoice.amount_untaxed,
            places=2,
            msg='TT-51 TaxExclusiveAmount must be expressed in the invoice currency',
        )
        self.assertAlmostEqual(
            float(invoice_node.findtext('MonetaryTotal/TaxAmount')),
            expected_tax_amount_eur,
            places=2,
            msg='TT-52 TaxAmount must be converted to EUR',
        )
        self.assertEqual(
            invoice_node.find('MonetaryTotal/TaxAmount').get('CurrencyCode'),
            self.company.currency_id.name,
        )
        tax_subtotal_node = invoice_node.find('TaxSubTotal')
        self.assertIsNotNone(tax_subtotal_node)
        self.assertAlmostEqual(
            float(tax_subtotal_node.findtext('TaxableAmount')),
            invoice.amount_untaxed,
            places=2,
            msg='TaxSubTotal TaxableAmount must be expressed in the invoice currency',
        )
        self.assertAlmostEqual(
            float(tax_subtotal_node.findtext('TaxAmount')),
            invoice.amount_tax,
            places=2,
            msg='TaxSubTotal TaxAmount must be expressed in the invoice currency',
        )
        line_node = invoice_node.find('Line')
        self.assertIsNotNone(line_node)
        self.assertAlmostEqual(
            float(line_node.findtext('Price/PriceAmount')),
            invoice.invoice_line_ids.filtered(lambda line: line.display_type == 'product').price_unit,
            places=2,
            msg='Line PriceAmount must be expressed in the invoice currency',
        )

    def test_foreign_currency_invoice_paid_in_third_currency_reports_payment_currency_amounts(self):
        invoice_currency = self.setup_other_currency('USD', rates=[('2025-09-01', 2.0)])
        payment_currency = self.setup_other_currency('CAD', rates=[('2025-09-01', 3.0)])
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            currency=invoice_currency,
            tax_ids=self._get_tax_on_payment_20(),
        )
        payment = self._register_payment(invoice, '2025-09-09', currency=payment_currency)
        payment_move = payment.move_id
        payment_flow = payment_move.l10n_fr_pdp_last_flow_id
        expected_payment_amount_eur = payment.currency_id._convert(
            payment.amount,
            self.company.currency_id,
            self.company,
            payment.date,
        )

        payment_xml = self._build_flow_xml(payment_flow)
        payment_subtotal = payment_xml.find('./PaymentsReport/Invoice/Payment/SubTotals')
        self.assertIsNotNone(payment_subtotal)
        self.assertNotEqual(invoice.currency_id, self.company.currency_id)
        self.assertNotEqual(payment.currency_id, self.company.currency_id)
        self.assertNotEqual(invoice.currency_id, payment.currency_id)
        self.assertEqual(invoice.currency_id, invoice_currency)
        self.assertEqual(payment.currency_id, payment_currency)
        # G6.27: the collected amount must be expressed in euros.
        self.assertEqual(payment_subtotal.findtext('CurrencyCode'), 'EUR')
        self.assertAlmostEqual(
            float(payment_subtotal.findtext('Amount')),
            expected_payment_amount_eur,
            places=2,
            msg='TT-95 payment Amount must be converted to EUR',
        )

    def test_payment_on_vendor_bill_creates_purchase_payment_flow(self):
        bill = self._create_reporting_vendor_bill(
            amount=100.0,
            invoice_date='2025-09-03',
        )

        payment = self._register_payment(bill, '2025-09-03')
        payment_move = payment.move_id

        self.assertRecordValues(payment_move, [{
            'l10n_fr_pdp_flow_10_report_type': 'payment',
            'l10n_fr_pdp_flow_10_operation_type': 'purchase',
            'l10n_fr_pdp_status': 'pending',
        }])
        flow = payment_move.l10n_fr_pdp_last_flow_id
        self.assertRecordValues(flow, [{
            'report_type': 'payment',
            'operation_type': 'purchase',
            'state': 'ready',
        }])

    def test_transaction_flow_is_not_auto_sent_before_due_date(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-19')
        flow.invalidate_recordset(['state', 'payload_id'])

        self.assertRecordValues(flow, [{
            'state': 'ready',
        }])
        self.assertFalse(flow.payload_id)

    def test_transaction_flow_is_auto_sent_on_due_date(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FLOW-CRON-DUE-DATE')
        flow.invalidate_recordset(['state', 'payload_id'])
        invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])

        self.assertRecordValues(flow, [{
            'state': 'sent',
        }])
        self.assertTrue(flow.payload_id)
        self.assertIn(flow, invoice.l10n_fr_pdp_sent_in_flow_ids)

    def test_transaction_flow_with_errors_is_not_sent_before_due_date(self):
        valid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        invalid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
        )
        flow = valid_invoice.l10n_fr_pdp_last_flow_id
        self.assertEqual(flow, invalid_invoice.l10n_fr_pdp_last_flow_id)
        self.assertEqual(flow.error_moves_count, 1)

        self._run_send_cron('2025-09-19')
        flow.invalidate_recordset(['state', 'payload_id'])

        self.assertRecordValues(flow, [{
            'state': 'ready',
        }])
        self.assertFalse(flow.payload_id)

    def test_transaction_flow_with_errors_sends_valid_moves_on_due_date(self):
        valid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        invalid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
        )
        flow = valid_invoice.l10n_fr_pdp_last_flow_id
        self.assertEqual(flow.error_moves_count, 1)
        self._run_send_cron('2025-09-20', identifier='FLOW-CRON-DUE-DAY')
        flow.invalidate_recordset(['state', 'payload_id'])
        valid_invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])
        invalid_invoice.invalidate_recordset(['l10n_fr_pdp_status', 'l10n_fr_pdp_sent_in_flow_ids'])

        xml = etree.fromstring(flow.payload_id.raw)
        reported_invoice_ids = [
            invoice_node.findtext('ID')
            for invoice_node in xml.findall('./TransactionsReport/Invoice')
        ]

        self.assertRecordValues(flow, [{
            'state': 'sent',
        }])
        self.assertIn(valid_invoice.name, reported_invoice_ids)
        self.assertNotIn(invalid_invoice.name, reported_invoice_ids)
        self.assertIn(flow, valid_invoice.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotIn(flow, invalid_invoice.l10n_fr_pdp_sent_in_flow_ids)
        self.assertEqual(invalid_invoice.l10n_fr_pdp_status, 'error')

    def test_flow_10_ppf_responses_update_flow(self):
        """PPF responses must update the flow without replacing its outgoing payload."""
        statuses = {
            '300': ('completed', 'Deposited'),
            '301': ('error', 'Rejected'),
            '500': ('sent', 'Admissible'),
            '501': ('error', 'Inadmissible'),
            None: ('error', 'Unknown'),
        }
        for status_code, (expected_state, status_label) in statuses.items():
            with self.subTest(status_code=status_code):
                expected_status_code = status_code or False
                displayed_status_code = status_code or 'unknown'
                flow = self._create_sent_flow_for_scope(
                    'transaction',
                    'sale',
                    '2025-09-03',
                    f'Flow {status_code}',
                )
                flow.pdp_flow_id = f'FLOW-{status_code}'
                payload = self.env['ir.attachment'].create({
                    'name': flow._get_tracking_id() + '.xml',
                    'raw': b'<Report/>',
                    'res_model': flow._name,
                    'res_id': flow.id,
                    'type': 'binary',
                    'mimetype': 'application/xml',
                })
                status_infos = [{
                    'reason_code': 'G2.19',
                    'reason': 'Invalid VAT identifier',
                    'note': 'Additional information returned by the PPF',
                }] if status_code == '301' else []

                self._import_flow_10_response(flow, status_code, status_infos)
                flow.invalidate_recordset(['payload_id'])

                self.assertRecordValues(flow, [{
                    'state': expected_state,
                    'transport_status': expected_status_code,
                    'transport_message': (
                        '[G2.19] Invalid VAT identifier\nAdditional information returned by the PPF'
                        if status_code == '301' else False
                    ),
                }])
                self.assertEqual(flow.payload_id, payload)
                self.assertTrue(self.env['ir.attachment'].search([
                    ('res_model', '=', flow._name),
                    ('res_id', '=', flow.id),
                    ('name', '=', f'message.RESPONSE-{status_code}-{flow.id}.xml'),
                ]))
                self.assertIn(f'{status_label} ({displayed_status_code})', flow.message_ids[0].body)
                if status_code == '301':
                    self.assertIn('[G2.19] Invalid VAT identifier', flow.message_ids[0].body)
                    self.assertIn('Additional information returned by the PPF', flow.message_ids[0].body)

    def test_rejected_flow_cannot_be_rebuilt_manually(self):
        """A rejected flow must preserve its outgoing payload until it is resent."""
        _invoice, flow, original_payload = self._create_rejected_flow()

        with self.assertRaisesRegex(UserError, "Rejected flows are rebuilt when resent"):
            flow.action_build_payload_manual()
        self.assertTrue(original_payload.exists())

    def test_rejected_flow_keeps_moves_when_invoice_is_corrected(self):
        """Correcting a rejected invoice must not create a rectificative flow."""
        invoice, flow, _payload = self._create_rejected_flow()

        self.assertEqual(flow.state, 'error')
        self.assertEqual(flow._get_moves(), invoice)
        self.assertEqual(flow.error_moves_count, 0)
        self._correct_rejected_invoice(invoice)
        flow.invalidate_recordset(['rectificative_flow_ids', 'sent_move_ids'])

        self.assertEqual(invoice.l10n_fr_pdp_last_flow_id, flow)
        self.assertEqual(flow.sent_move_ids, invoice)
        self.assertFalse(flow.rectificative_flow_ids)

    def test_rejected_flow_is_not_sent_by_cron(self):
        """A rejected flow must wait for an explicit manual resend after correction."""
        invoice, flow, _payload = self._create_rejected_flow()
        self._correct_rejected_invoice(invoice)

        with (
            patch('odoo.fields.Date.today', return_value=fields.Date.to_date('2025-09-20')),
            patch('odoo.addons.l10n_fr_pdp.models.pdp_flow.PdpFlow._send_to_proxy') as send_mock,
        ):
            self.env['l10n.fr.pdp.reports.flow']._cron_process_company(self.company)

        send_mock.assert_not_called()
        self.assertEqual(flow.state, 'error')
        self.assertFalse(flow.rectificative_flow_ids)

    def test_rejected_initial_flow_can_be_resent(self):
        """Manual retries must remain initial reports with unique transmission IDs."""
        invoice, flow, original_payload = self._create_rejected_flow()
        original_tracking_id = original_payload.name.removesuffix('.xml')
        self._correct_rejected_invoice(invoice)

        with patch(
            'odoo.addons.l10n_fr_pdp.models.pdp_flow.PdpFlow._send_to_proxy',
            return_value=self._proxy_success_response('FLOW-RETRY'),
        ):
            flow.action_send_from_ui()

        flow.invalidate_recordset(['payload_id'])
        resent_payload = flow.payload_id
        resent_xml = etree.fromstring(flow.payload_id.raw)
        self.assertRecordValues(flow, [{
            'state': 'sent',
            'transport_status': False,
            'transport_message': False,
        }])
        resent_tracking_id = resent_xml.findtext('./ReportDocument/Id')
        self.assertNotEqual(resent_tracking_id, original_tracking_id)
        self.assertIn('_1', resent_tracking_id)
        self.assertNotEqual(flow.payload_id, original_payload)
        self.assertTrue(original_payload.exists())
        self.assertEqual(resent_xml.findtext('./ReportDocument/TypeCode'), 'IN')
        self.assertEqual(resent_payload.name, resent_tracking_id + '.xml')

        self._import_flow_10_response(flow, '301')
        with patch(
            'odoo.addons.l10n_fr_pdp.models.pdp_flow.PdpFlow._send_to_proxy',
            return_value=self._proxy_success_response('FLOW-RETRY-2'),
        ):
            flow.action_send_from_ui()

        flow.invalidate_recordset(['payload_id'])
        second_resent_xml = etree.fromstring(flow.payload_id.raw)
        second_resent_tracking_id = second_resent_xml.findtext('./ReportDocument/Id')
        self.assertIn('_2', second_resent_tracking_id)
        self.assertNotIn(second_resent_tracking_id, (original_tracking_id, resent_tracking_id))
        self.assertTrue(original_payload.exists())
        self.assertTrue(resent_payload.exists())
        self.assertEqual(second_resent_xml.findtext('./ReportDocument/TypeCode'), 'IN')
        self.assertEqual(flow.payload_id.name, second_resent_tracking_id + '.xml')

    def test_sent_flow_creates_rectificative_flow_when_new_invoice_added(self):
        first_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = first_invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FLOW-INITIAL-SENT')
        initial_flow.invalidate_recordset(['state'])
        self.assertRecordValues(initial_flow, [{'state': 'sent'}])

        second_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-10',
        )
        rectificative_flow = second_invoice.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(initial_flow, rectificative_flow)
        self.assertRecordValues(rectificative_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])
        xml = self._build_flow_xml(rectificative_flow)
        self.assertEqual(xml.findtext('./ReportDocument/TypeCode'), 'RE')

    def test_invoice_sent_by_pdp_is_removed_from_open_e_reporting_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id

        # A failed PDP attempt is not proof of e-invoicing, so the existing Flow 10 scope must stay.
        invoice.peppol_move_state = 'error'
        self.env.flush_all()
        self.assertFalse(invoice.pdp_is_sent)
        self.assertEqual(invoice.l10n_fr_pdp_flow_10_report_type, 'transaction')
        self.assertIn(invoice, initial_flow._get_moves())

        # A successful PDP send proves that this is an e-invoice, even though the missing VAT
        # initially made it look B2C. The still-open report can simply forget the invoice.
        invoice.peppol_move_state = 'done'
        self.env.flush_all()
        initial_flow.invalidate_recordset(['rectificative_flow_ids'])

        self.assertTrue(invoice.pdp_is_sent)
        self.assertFalse(invoice.l10n_fr_pdp_flow_10_report_type)
        self.assertEqual(invoice.l10n_fr_pdp_status, 'out_of_scope')
        self.assertNotIn(invoice, initial_flow._get_moves())
        # Nothing reached the administration yet, so creating a corrective report would be wrong.
        self.assertFalse(initial_flow.rectificative_flow_ids)

    def test_invoice_sent_by_pdp_rectifies_sent_transaction_and_payment_flows(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id
        transaction_flow = invoice.l10n_fr_pdp_last_flow_id
        payment_flow = payment_move.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='TRANSACTION-BEFORE-PDP-SEND')
        self._run_send_cron('2025-10-10', identifier='PAYMENT-BEFORE-PDP-SEND')
        (transaction_flow | payment_flow).invalidate_recordset(['state'])
        self.assertEqual(transaction_flow.state, 'sent')
        self.assertEqual(payment_flow.state, 'sent')

        # The initial reports already reached the administration. Create their RE while the old
        # scopes are still known, then remove both the e-invoice and its cash-accounting payment.
        # Invalidate the cache to ensure the non-stored pdp_is_sent dependency also triggers the
        # payment recomputation when it has not been read beforehand.
        self.env.invalidate_all()
        invoice.peppol_move_state = 'done'
        self.env.flush_all()
        (transaction_flow | payment_flow).invalidate_recordset(['rectificative_flow_ids'])
        transaction_rectificative = transaction_flow.rectificative_flow_ids
        payment_rectificative = payment_flow.rectificative_flow_ids

        self.assertFalse(invoice.l10n_fr_pdp_flow_10_report_type)
        self.assertFalse(payment_move.l10n_fr_pdp_flow_10_report_type)
        self.assertRecordValues(transaction_rectificative | payment_rectificative, [
            {
                'report_type': 'transaction',
                'operation_type': 'sale',
                'state': 'ready',
                'transmission_type': 'rectificative',
                'initial_flow_id': transaction_flow.id,
            },
            {
                'report_type': 'payment',
                'operation_type': 'sale',
                'state': 'ready',
                'transmission_type': 'rectificative',
                'initial_flow_id': payment_flow.id,
            },
        ])
        # RE flows are full replacements: neither the e-invoice nor its payment remains in scope.
        self.assertNotIn(invoice, transaction_rectificative._get_moves())
        self.assertNotIn(payment_move, payment_rectificative._get_moves())

        # Reconciliation can recompute these moves after their report types have been cleared.
        # A second pass must keep the existing RE flows instead of creating flows without a type.
        invoice._compute_l10n_fr_pdp_flow_10_report_type()
        payment_move._compute_l10n_fr_pdp_flow_10_report_type()
        self.env.flush_all()
        (transaction_flow | payment_flow).invalidate_recordset(['rectificative_flow_ids'])
        self.assertFalse(invoice.l10n_fr_pdp_flow_10_report_type)
        self.assertFalse(payment_move.l10n_fr_pdp_flow_10_report_type)
        self.assertEqual(transaction_flow.rectificative_flow_ids, transaction_rectificative)
        self.assertEqual(payment_flow.rectificative_flow_ids, payment_rectificative)

        # Rectificative flows have no deadline window: the cron must transmit both removals now.
        self._run_send_cron('2025-10-10', identifier='REMOVE-E-INVOICE-FROM-FLOW-10')
        (transaction_rectificative | payment_rectificative).invalidate_recordset(['state', 'payload_id'])
        self.assertEqual(transaction_rectificative.state, 'sent')
        self.assertEqual(payment_rectificative.state, 'sent')
        self.assertEqual(
            etree.fromstring(transaction_rectificative.payload_id.raw).findtext('./ReportDocument/TypeCode'),
            'RE',
        )
        self.assertEqual(
            etree.fromstring(payment_rectificative.payload_id.raw).findtext('./ReportDocument/TypeCode'),
            'RE',
        )

    def test_payment_on_sent_invoice_does_not_create_rectificative_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FLOW-INITIAL-SENT')
        initial_flow.invalidate_recordset(['state'])
        self.assertRecordValues(initial_flow, [{'state': 'sent'}])
        payment = self._register_payment(invoice, '2025-09-25')
        (invoice + payment.move_id)._compute_l10n_fr_pdp_last_flow_id()
        flows = self.env['l10n.fr.pdp.reports.flow'].search([
            ('company_id', '=', self.company.id),
            ('report_type', '=', 'transaction'),
            ('operation_type', '=', 'sale'),
            ('period_start', '=', fields.Date.to_date('2025-09-01')),
            ('period_end', '=', fields.Date.to_date('2025-09-10')),
        ])

        self.assertEqual(flows, initial_flow)
        self.assertEqual(invoice.l10n_fr_pdp_last_flow_id, initial_flow)

    def test_portal_user_e_reporting_status_logged_as_odoobot(self):
        portal_user = new_test_user(self.env, login='pdp_portal_user', groups='base.group_portal')
        invoice = self._create_invoice_one_line(
            partner_id=self.b2c_customer,
            product_id=self.product_a,
            price_unit=100.0,
            tax_ids=self._get_tax_on_payment(),
            invoice_date=fields.Date.to_date('2025-09-03'),
            post=False,
        )

        # A portal user can post an invoice, e.g. when paying a quotation online.
        invoice.with_user(portal_user).sudo().action_post()

        ereporting_messages = invoice.message_ids.filtered(lambda message: 'E-reporting Status:' in message.body)
        self.assertRecordValues(ereporting_messages, [{'author_id': self.env.ref('base.partner_root').id}])

    def test_reset_reported_invoice_that_left_flow_10_scope(self):
        """Resetting or cancelling a reported invoice that left the Flow 10 scope rectifies its report."""
        invoices = (
            self._create_reporting_invoice(partner=self.b2c_customer, invoice_date='2025-09-03')
            | self._create_reporting_invoice(partner=self.b2c_customer, invoice_date='2025-09-04')
        )
        initial_flow = invoices[0].l10n_fr_pdp_last_flow_id
        self._run_send_cron('2025-09-20', identifier='B2C-BEFORE-CUSTOMER-VAT')
        initial_flow.invalidate_recordset(['state'])
        self.assertEqual(initial_flow.state, 'sent')

        # The customer gets a French VAT number after the B2C report was sent: the invoices are now
        # domestic B2B and leave the Flow 10 scope, while they stay linked to the sent flow.
        self.b2c_customer.with_context(no_vat_validation=True).vat = 'FR40303265045'
        invoices._compute_l10n_fr_pdp_flow_10_report_type()
        self.env.flush_all()
        self.assertRecordValues(invoices, [
            {'l10n_fr_pdp_flow_10_report_type': False, 'l10n_fr_pdp_sent_in_flow_ids': initial_flow.ids},
            {'l10n_fr_pdp_flow_10_report_type': False, 'l10n_fr_pdp_sent_in_flow_ids': initial_flow.ids},
        ])

        # Both used to crash: the RE scope could not be computed for a move out of the Flow 10 scope
        # (button_cancel resets posted moves to draft too).
        invoices[0].button_draft()
        invoices[1].button_cancel()

        initial_flow.invalidate_recordset(['rectificative_flow_ids'])
        rectificative_flow = initial_flow.rectificative_flow_ids
        # Out of scope, the invoices stay in the sent moves of the initial flow.
        self.assertRecordValues(invoices, [
            {'state': 'draft', 'l10n_fr_pdp_sent_in_flow_ids': initial_flow.ids},
            {'state': 'cancel', 'l10n_fr_pdp_sent_in_flow_ids': initial_flow.ids},
        ])
        # A single RE flow is created for the reported scope, then reused.
        self.assertRecordValues(rectificative_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
            'transmission_type': 'rectificative',
        }])
        self.assertFalse(rectificative_flow._get_moves() & invoices)

        # The RE differs from the initial flow, so the removal is transmitted.
        self._run_send_cron('2025-09-21', identifier='RE-AFTER-RESET')
        rectificative_flow.invalidate_recordset(['state'])
        self.assertEqual(rectificative_flow.state, 'sent')

    def test_error_moves_are_moved_to_rectificative_flow_when_initial_is_sent(self):
        valid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        invalid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = valid_invoice.l10n_fr_pdp_last_flow_id
        self.assertEqual(initial_flow, invalid_invoice.l10n_fr_pdp_last_flow_id)
        self.assertEqual(initial_flow.error_moves_count, 1)

        self._run_send_cron('2025-09-20', identifier='FLOW-ERRORS-INITIAL-SENT')
        initial_flow.invalidate_recordset(['state'])
        valid_invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])
        invalid_invoice.invalidate_recordset([
            'l10n_fr_pdp_last_flow_id',
            'l10n_fr_pdp_sent_in_flow_ids',
            'l10n_fr_pdp_status',
        ])
        rectificative_flow = invalid_invoice.l10n_fr_pdp_last_flow_id

        self._correct_partner(invalid_invoice)

        self.assertRecordValues(initial_flow, [{
            'state': 'sent',
        }])
        self.assertIn(initial_flow, valid_invoice.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotIn(initial_flow, invalid_invoice.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotEqual(initial_flow, rectificative_flow)
        self.assertRecordValues(rectificative_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'state': 'ready',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])
        self.assertIn(invalid_invoice, rectificative_flow._get_moves())

    def test_rectificative_flow_is_sent_when_error_moves_become_ready(self):
        valid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        invalid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = valid_invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FLOW-ERRORS-BEFORE-RE')
        invalid_invoice.invalidate_recordset(['l10n_fr_pdp_last_flow_id'])
        rectificative_flow = invalid_invoice.l10n_fr_pdp_last_flow_id
        self.assertNotEqual(initial_flow, rectificative_flow)

        self._correct_partner(invalid_invoice)
        self._refresh_pdp_fields(invalid_invoice)
        invalid_invoice._compute_l10n_fr_pdp_status()
        self.assertEqual(invalid_invoice.l10n_fr_pdp_status, 'pending')
        self.assertEqual(rectificative_flow.error_moves_count, 0)

        self._run_send_cron('2025-09-21', identifier='FLOW-RE-ERROR-FIXED')
        rectificative_flow.invalidate_recordset(['state'])
        invalid_invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])

        self.assertRecordValues(rectificative_flow, [{
            'state': 'sent',
        }])
        self.assertIn(rectificative_flow, invalid_invoice.l10n_fr_pdp_sent_in_flow_ids)

    def test_payment_added_to_already_sent_period_creates_rectificative_payment_flow(self):
        initial_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-16',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        initial_payment = self._register_payment(initial_invoice, '2025-09-16')
        initial_flow = initial_payment.move_id.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-10-10', identifier='FLOW-PAYMENT-INITIAL-SENT')
        initial_flow.invalidate_recordset(['state'])
        self.assertRecordValues(initial_flow, [{'state': 'sent'}])

        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-22',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        payment = self._register_payment(invoice, '2025-09-22')
        payment_move = payment.move_id
        rectificative_flow = payment_move.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(initial_flow, rectificative_flow)
        self.assertRecordValues(rectificative_flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'state': 'ready',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])
        self.assertIn(payment_move, rectificative_flow._get_moves())

    def test_invoice_corrected_before_initial_flow_is_sent_stays_in_initial_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id

        invoice.button_draft()
        invoice.invoice_line_ids.price_unit = 150.0
        invoice.action_post()
        invoice.is_move_sent = True
        self._refresh_pdp_fields(invoice)
        initial_flow.invalidate_recordset(['rectificative_flow_ids'])

        self.assertEqual(invoice.l10n_fr_pdp_last_flow_id, initial_flow)
        self.assertEqual(initial_flow.transmission_type, 'initial')
        self.assertFalse(initial_flow.rectificative_flow_ids)
        self.assertIn(invoice, initial_flow._get_moves())

    def test_payment_corrected_before_payment_flow_is_sent_stays_in_initial_payment_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-16',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        first_payment = self._register_payment(invoice, '2025-09-16', amount=40.0)
        initial_flow = first_payment.move_id.l10n_fr_pdp_last_flow_id

        second_payment = self._register_payment(invoice, '2025-09-18', amount=80.0)
        second_payment_move = second_payment.move_id
        initial_flow.invalidate_recordset(['rectificative_flow_ids'])

        self.assertEqual(second_payment_move.l10n_fr_pdp_last_flow_id, initial_flow)
        self.assertEqual(initial_flow.transmission_type, 'initial')
        self.assertFalse(initial_flow.rectificative_flow_ids)
        self.assertIn(first_payment.move_id, initial_flow._get_moves())
        self.assertIn(second_payment_move, initial_flow._get_moves())

    def test_payment_flow_matches_reserve_fixture_0292(self):
        invoice_1 = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=30000.0,
            invoice_date='2025-09-03',
            name='S2F3_REPORT2025',
        )
        invoice_2 = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=400000.0,
            invoice_date='2025-09-10',
            name='S2F4_REPORT2025',
        )
        payment_1 = self._register_payment(invoice_1, '2025-09-03')
        payment_2 = self._register_payment(invoice_2, '2025-09-09')
        b2c_invoice_1 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=20000.0,
            invoice_date='2025-09-16',
            name='B2C_PAYMENT_1',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        b2c_invoice_2 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=20000.0,
            invoice_date='2025-09-22',
            name='B2C_PAYMENT_2',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        b2c_payment_1 = self._register_payment(b2c_invoice_1, '2025-09-16')
        b2c_payment_2 = self._register_payment(b2c_invoice_2, '2025-09-22')
        payment_moves = (
            payment_1.move_id
            | payment_2.move_id
            | b2c_payment_1.move_id
            | b2c_payment_2.move_id
        )
        flows = payment_moves.mapped('l10n_fr_pdp_last_flow_id')

        self.assertEqual(len(flows), 1)

    def test_payment_flow_matches_reserve_fixture_0294(self):
        initial_flow = self._create_sent_flow_for_scope(
            'payment',
            'sale',
            '2025-09-01',
            'INITIAL-SENT-PAYMENT-FLOW-0294',
        )
        invoice_1 = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=30000.0,
            invoice_date='2025-09-03',
            name='S2F3_REPORT2025',
        )
        invoice_2 = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=400000.0,
            invoice_date='2025-09-10',
            name='S2F4_REPORT2025',
        )
        payment_1 = self._register_payment(invoice_1, '2025-09-03')
        payment_2 = self._register_payment(invoice_2, '2025-09-09')
        b2c_invoice_1 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=30000.0,
            invoice_date='2025-09-16',
            name='B2C_PAYMENT_1',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        b2c_invoice_2 = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=30000.0,
            invoice_date='2025-09-22',
            name='B2C_PAYMENT_2',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        b2c_payment_1 = self._register_payment(b2c_invoice_1, '2025-09-16')
        b2c_payment_2 = self._register_payment(b2c_invoice_2, '2025-09-22')
        payment_moves = (
            payment_1.move_id
            | payment_2.move_id
            | b2c_payment_1.move_id
            | b2c_payment_2.move_id
        )
        flows = payment_moves.mapped('l10n_fr_pdp_last_flow_id')

        self.assertEqual(len(flows), 1)
        self.assertRecordValues(flows, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])

    def test_single_payment_reconciled_with_two_invoices_reports_both_invoice_payments(self):
        invoices = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=30.0,
            invoice_date='2025-09-03',
        ) | self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=70.0,
            invoice_date='2025-09-03',
        )

        payment = self._register_payment(invoices, '2025-09-09')
        payment_move = payment.move_id
        flow = payment_move.l10n_fr_pdp_last_flow_id
        xml = self._build_flow_xml(flow)
        reported_invoice_ids = [
            invoice_node.findtext('InvoiceId') or invoice_node.findtext('InvoiceID')
            for invoice_node in xml.findall('./PaymentsReport/Invoice')
        ]

        self.assertEqual(payment.amount, sum(invoices.mapped('amount_total')))
        self.assertEqual(Counter(reported_invoice_ids), Counter(invoices.mapped('name')))

    def test_transaction_moves_from_different_periods_create_distinct_flows(self):
        first_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        second_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-13',
        )
        first_flow = first_invoice.l10n_fr_pdp_last_flow_id
        second_flow = second_invoice.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(first_flow, second_flow)
        self.assertRecordValues(first_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'period_start': fields.Date.to_date('2025-09-01'),
            'period_end': fields.Date.to_date('2025-09-10'),
        }])
        self.assertRecordValues(second_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'period_start': fields.Date.to_date('2025-09-11'),
            'period_end': fields.Date.to_date('2025-09-20'),
        }])

        first_xml = self._build_flow_xml(first_flow)
        second_xml = self._build_flow_xml(second_flow)
        self.assertEqual(
            [node.findtext('ID') for node in first_xml.findall('./TransactionsReport/Invoice')],
            [first_invoice.name],
        )
        self.assertEqual(
            [node.findtext('ID') for node in second_xml.findall('./TransactionsReport/Invoice')],
            [second_invoice.name],
        )

    def test_payment_flow_is_not_auto_sent_before_due_date(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20(),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        flow = payment.move_id.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-10-09')
        flow.invalidate_recordset(['state', 'payload_id'])

        self.assertRecordValues(flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'state': 'ready',
        }])
        self.assertFalse(flow.payload_id)

    def test_payment_flow_is_auto_sent_on_due_date(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20(),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        payment_move = payment.move_id
        flow = payment_move.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-10-10', identifier='FLOW-PAYMENT-CRON-DUE')
        flow.invalidate_recordset(['state', 'payload_id'])
        payment_move.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])

        self.assertRecordValues(flow, [{
            'report_type': 'payment',
            'operation_type': 'sale',
            'state': 'sent',
        }])
        self.assertTrue(flow.payload_id)
        self.assertIn(flow, payment_move.l10n_fr_pdp_sent_in_flow_ids)

    def test_b2c_service_invoice_then_payment_creates_transaction_and_payment_flows(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20_tax_included(),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        transaction_flow = invoice.l10n_fr_pdp_last_flow_id
        payment_flow = payment.move_id.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(transaction_flow, payment_flow)
        self.assertRecordValues(transaction_flow | payment_flow, [
            {'report_type': 'transaction', 'operation_type': 'sale'},
            {'report_type': 'payment', 'operation_type': 'sale'},
        ])
        transaction_xml = self._build_flow_xml(transaction_flow)
        payment_xml = self._build_flow_xml(payment_flow)
        transaction = transaction_xml.find('./TransactionsReport/Transactions')
        payment_subtotal = payment_xml.find('./PaymentsReport/Transactions/Payment/SubTotals')

        self.assertEqual(transaction.findtext('CategoryCode'), 'TPS1')
        self.assertIsNotNone(payment_subtotal)
        self.assertAlmostEqual(float(payment_subtotal.findtext('Amount')), payment.amount, places=2)

    def test_b2bi_service_invoice_then_payment_creates_transaction_and_payment_flows(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20(),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        transaction_flow = invoice.l10n_fr_pdp_last_flow_id
        payment_flow = payment.move_id.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(transaction_flow, payment_flow)
        transaction_xml = self._build_flow_xml(transaction_flow)
        payment_xml = self._build_flow_xml(payment_flow)
        invoice_node = transaction_xml.find('./TransactionsReport/Invoice')
        payment_invoice_node = payment_xml.find('./PaymentsReport/Invoice')

        self.assertEqual(invoice_node.findtext('ID'), invoice.name)
        self.assertEqual(payment_invoice_node.findtext('InvoiceID'), invoice.name)
        self.assertAlmostEqual(
            float(payment_invoice_node.findtext('Payment/SubTotals/Amount')),
            payment.amount,
            places=2,
        )

    def test_vendor_bill_then_payment_creates_purchase_transaction_and_payment_flows(self):
        bill = self._create_reporting_vendor_bill(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )
        payment = self._register_payment(bill, '2025-09-09')
        transaction_flow = bill.l10n_fr_pdp_last_flow_id
        payment_flow = payment.move_id.l10n_fr_pdp_last_flow_id

        self.assertNotEqual(transaction_flow, payment_flow)
        self.assertRecordValues(transaction_flow | payment_flow, [
            {'report_type': 'transaction', 'operation_type': 'purchase'},
            {'report_type': 'payment', 'operation_type': 'purchase'},
        ])
        transaction_xml = self._build_flow_xml(transaction_flow)
        payment_xml = self._build_flow_xml(payment_flow)

        self.assertEqual(transaction_xml.findtext('./ReportDocument/Issuer/RoleCode'), 'BY')
        self.assertEqual(payment_xml.findtext('./ReportDocument/Issuer/RoleCode'), 'BY')
        self.assertEqual(transaction_xml.findtext('./TransactionsReport/Invoice/ID'), bill.name)
        self.assertEqual(payment_xml.findtext('./PaymentsReport/Invoice/InvoiceID'), bill.name)

    def test_b2c_mixed_goods_services_invoice_reports_distinct_transaction_categories(self):
        goods_tax = self._get_tax_sale_good_20_tax_included()
        service_tax = self._get_tax_on_payment_20_tax_included()
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[
                {'price_unit': 120.0, 'tax_ids': goods_tax},
                {'price_unit': 60.0, 'tax_ids': service_tax},
            ],
        )
        goods_line = invoice.invoice_line_ids.filtered(lambda line: goods_tax in line.tax_ids)
        service_line = invoice.invoice_line_ids.filtered(lambda line: service_tax in line.tax_ids)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        transactions = {
            node.findtext('CategoryCode'): node
            for node in xml.findall('./TransactionsReport/Transactions')
        }

        self.assertEqual(set(transactions), {'TLB1', 'TPS1'})
        self.assertAlmostEqual(
            float(transactions['TLB1'].findtext('TaxExclusiveAmount')),
            goods_line.price_subtotal,
            places=2,
        )
        self.assertAlmostEqual(
            float(transactions['TLB1'].findtext('TaxTotal')),
            goods_line.price_total - goods_line.price_subtotal,
            places=2,
        )
        self.assertAlmostEqual(
            float(transactions['TPS1'].findtext('TaxExclusiveAmount')),
            service_line.price_subtotal,
            places=2,
        )
        self.assertAlmostEqual(
            float(transactions['TPS1'].findtext('TaxTotal')),
            service_line.price_total - service_line.price_subtotal,
            places=2,
        )

    def test_credit_note_after_sent_invoice_creates_rectificative_transaction_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FLOW-CREDIT-ORIGIN-SENT')
        invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])
        refund = self._create_reporting_credit_note(
            invoice,
            invoice_date='2025-09-04',
        )
        rectificative_flow = refund.l10n_fr_pdp_last_flow_id

        self.assertIn(initial_flow, invoice.l10n_fr_pdp_sent_in_flow_ids)
        self.assertNotEqual(initial_flow, rectificative_flow)
        self.assertRecordValues(rectificative_flow, [{
            'report_type': 'transaction',
            'operation_type': 'sale',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])
        xml = self._build_flow_xml(rectificative_flow)
        reported_invoices = {
            node.findtext('ID'): node
            for node in xml.findall('./TransactionsReport/Invoice')
        }
        refund_node = reported_invoices[refund.name]
        self.assertEqual(xml.findtext('./ReportDocument/TypeCode'), 'RE')
        self.assertEqual(refund_node.findtext('TypeCode'), '381')
        self.assertEqual(refund_node.findtext('ReferencedDocument/ID'), invoice.name)

    def test_credit_note_before_flow_send_stays_in_initial_transaction_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id
        refund = self._create_reporting_credit_note(
            invoice,
            invoice_date='2025-09-04',
        )
        self.assertEqual(refund.l10n_fr_pdp_last_flow_id, initial_flow)
        self.assertEqual(initial_flow.transmission_type, 'initial')
        xml = self._build_flow_xml(initial_flow)
        reported_invoices = {
            node.findtext('ID'): node
            for node in xml.findall('./TransactionsReport/Invoice')
        }
        refund_node = reported_invoices[refund.name]

        self.assertEqual(set(reported_invoices), {invoice.name, refund.name})
        self.assertEqual(refund_node.findtext('TypeCode'), '381')
        self.assertEqual(refund_node.findtext('ReferencedDocument/ID'), invoice.name)

    def test_repeated_recompute_does_not_create_duplicate_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        initial_flow = invoice.l10n_fr_pdp_last_flow_id

        self._refresh_pdp_fields(invoice)
        flows = self.env['l10n.fr.pdp.reports.flow'].search([
            ('company_id', '=', self.company.id),
            ('report_type', '=', 'transaction'),
            ('operation_type', '=', 'sale'),
            ('period_start', '=', fields.Date.to_date('2025-09-01')),
            ('period_end', '=', fields.Date.to_date('2025-09-10')),
        ])

        self.assertEqual(invoice.l10n_fr_pdp_last_flow_id, initial_flow)
        self.assertEqual(len(flows), 1)

    def test_repeated_cron_does_not_resend_sent_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        with patch('odoo.fields.Date.today', return_value=fields.Date.to_date('2025-09-20')):
            with patch(
                'odoo.addons.l10n_fr_pdp.models.pdp_flow.PdpFlow._send_to_proxy',
                return_value=self._proxy_success_response('FLOW-CRON-IDEMPOTENT'),
            ) as send_mock:
                self.env['l10n.fr.pdp.reports.flow']._cron_process_company(self.company)
                self.env['l10n.fr.pdp.reports.flow']._cron_process_company(self.company)

        flow.invalidate_recordset(['state'])
        invoice.invalidate_recordset(['l10n_fr_pdp_sent_in_flow_ids'])
        self.assertEqual(send_mock.call_count, 1)
        self.assertEqual(flow.state, 'sent')
        self.assertEqual(invoice.l10n_fr_pdp_sent_in_flow_ids, flow)

    def test_draft_and_cancelled_invoices_are_excluded_from_ready_payload(self):
        kept_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        draft_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        cancelled_invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = kept_invoice.l10n_fr_pdp_last_flow_id

        draft_invoice.button_draft()
        cancelled_invoice.button_cancel()
        self._refresh_pdp_fields(draft_invoice | cancelled_invoice)
        xml = self._build_flow_xml(flow)
        reported_ids = [
            node.findtext('ID')
            for node in xml.findall('./TransactionsReport/Invoice')
        ]

        self.assertEqual(reported_ids, [kept_invoice.name])
        self.assertNotIn(draft_invoice, flow._get_moves())
        self.assertNotIn(cancelled_invoice, flow._get_moves())

    def test_multiple_b2c_transactions_same_day_and_category_are_aggregated(self):
        tax = self._get_tax_sale_good_20_tax_included()
        first_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=120.0,
            invoice_date='2025-09-03',
            tax_ids=tax,
        )
        second_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=240.0,
            invoice_date='2025-09-03',
            tax_ids=tax,
        )

        self.assertEqual(first_invoice.l10n_fr_pdp_last_flow_id, second_invoice.l10n_fr_pdp_last_flow_id)
        xml = self._build_flow_xml(first_invoice.l10n_fr_pdp_last_flow_id)
        transactions = xml.findall('./TransactionsReport/Transactions')

        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].findtext('CategoryCode'), 'TLB1')
        self.assertAlmostEqual(
            float(transactions[0].findtext('TaxExclusiveAmount')),
            first_invoice.amount_untaxed + second_invoice.amount_untaxed,
            places=2,
        )
        self.assertAlmostEqual(
            float(transactions[0].findtext('TaxTotal')),
            first_invoice.amount_tax + second_invoice.amount_tax,
            places=2,
        )

    def test_multiple_b2bi_invoices_in_same_period_remain_individual_in_payload(self):
        invoices = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        ) | self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-04',
        )
        flow = invoices[0].l10n_fr_pdp_last_flow_id

        self.assertEqual(flow, invoices[1].l10n_fr_pdp_last_flow_id)
        xml = self._build_flow_xml(flow)
        reported_ids = [
            node.findtext('ID')
            for node in xml.findall('./TransactionsReport/Invoice')
        ]

        self.assertEqual(Counter(reported_ids), Counter(invoices.mapped('name')))

    def test_partial_then_final_payment_reports_each_collection_once(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
            tax_ids=self._get_tax_on_payment_20(),
        )
        first_payment = self._register_payment(invoice, '2025-09-09', amount=40.0)
        second_payment = self._register_payment(invoice, '2025-09-10', amount=invoice.amount_residual)
        payment_flow = first_payment.move_id.l10n_fr_pdp_last_flow_id

        self.assertEqual(second_payment.move_id.l10n_fr_pdp_last_flow_id, payment_flow)
        xml = self._build_flow_xml(payment_flow)
        payment_invoices = xml.findall('./PaymentsReport/Invoice')
        amounts = [
            float(node.findtext('Payment/SubTotals/Amount'))
            for node in payment_invoices
        ]

        self.assertEqual(len(payment_invoices), 2)
        self.assertEqual(
            Counter(node.findtext('InvoiceID') for node in payment_invoices),
            Counter({invoice.name: 2}),
        )
        self.assertCountEqual(amounts, [first_payment.amount, second_payment.amount])
        self.assertAlmostEqual(sum(amounts), first_payment.amount + second_payment.amount, places=2)

    def test_report_header_issue_datetime_uses_required_format(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        issue_datetime = xml.find('./ReportDocument/IssueDateTime/DateTimeString')

        self.assertIsNotNone(issue_datetime)
        self.assertRegex(issue_datetime.text or '', r'^\d{14}$')

    def test_b2bi_invoice_line_reports_gross_price_without_discount(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=100.0,
            invoice_date='2025-09-03',
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        price = xml.find('./TransactionsReport/Invoice/Line/Price')
        allowance_charge_amount = price.findtext('AllowanceChargeAmount')

        self.assertIsNotNone(price)
        if allowance_charge_amount:
            self.assertEqual(float(allowance_charge_amount), 0.0)
        self.assertEqual(
            float(price.findtext('PriceAmount')),
            float(price.findtext('AllowanceChargeBaseAmount')),
        )

    def test_b2bi_discounted_line_reports_consistent_net_gross_and_allowance(self):
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 125.0,
                'quantity': 2.0,
                'discount': 20.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        price = xml.find('./TransactionsReport/Invoice/Line/Price')
        net_price = float(price.findtext('PriceAmount'))
        discount = float(price.findtext('AllowanceChargeAmount'))
        gross_price = float(price.findtext('AllowanceChargeBaseAmount'))

        self.assertAlmostEqual(net_price, gross_price - discount, places=2)

    def test_b2bi_invoice_tax_totals_match_tax_subtotals(self):
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[
                {'price_unit': 100.0, 'tax_ids': self._get_tax_on_payment_20()},
                {'price_unit': 50.0, 'tax_ids': self._get_tax_on_payment()},
            ],
        )

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        invoice_node = xml.find('./TransactionsReport/Invoice')
        tax_subtotals = invoice_node.findall('TaxSubTotal')
        taxable_amount = sum(float(node.findtext('TaxableAmount')) for node in tax_subtotals)
        tax_amount = sum(float(node.findtext('TaxAmount')) for node in tax_subtotals)

        self.assertGreaterEqual(len(tax_subtotals), 2)
        self.assertAlmostEqual(
            taxable_amount,
            float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')),
            places=2,
        )
        self.assertAlmostEqual(
            tax_amount,
            float(invoice_node.findtext('MonetaryTotal/TaxAmount')),
            places=2,
        )

    def _get_eco_and_vat_taxes(self, include_eco_in_vat_base=False, vat_on_payment=False):
        eco_group = self.env['account.tax.group'].create({
            'name': 'Eco-participation',
            'company_id': self.company.id,
        })
        eco_tax = self.env['account.tax'].create({
            'name': 'Eco-participation 12.85',
            'amount_type': 'fixed',
            'amount': 12.85,
            'type_tax_use': 'sale',
            'tax_scope': 'consu',
            'company_id': self.company.id,
            'tax_group_id': eco_group.id,
            'sequence': 5,
            'include_base_amount': include_eco_in_vat_base,
        })
        vat_ref = 'tva_normale_encaissement' if vat_on_payment else 'tva_normale'
        vat_tax = self.env['account.chart.template'].ref(vat_ref).copy({
            'name': 'PDP eco-fee VAT 20%',
            'sequence': 10,
            'is_base_affected': True,
        })
        return eco_tax | vat_tax

    def test_b2c_fixed_eco_charge_outside_vat_base(self):
        """A separately billed fixed charge must not be declared as a VAT rate."""
        # This reproduces the ticket: 1.20 + 0.24 VAT + 12.85 eco = 14.29.
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=1.20,
            tax_ids=self._get_eco_and_vat_taxes(),
        )
        self.assertFalse(invoice.l10n_fr_pdp_has_error)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        transaction = xml.find('./TransactionsReport/Transactions')
        self.assertAlmostEqual(float(transaction.findtext('TaxExclusiveAmount')), 14.05)
        self.assertAlmostEqual(float(transaction.findtext('TaxTotal')), 0.24)
        subtotals = {
            float(node.findtext('TaxPercent')): node
            for node in transaction.findall('TaxSubtotal')
        }
        self.assertEqual(set(subtotals), {0.0, 20.0})
        self.assertAlmostEqual(float(subtotals[0.0].findtext('TaxableAmount')), 12.85)
        self.assertAlmostEqual(float(subtotals[0.0].findtext('TaxTotal')), 0.0)
        self.assertAlmostEqual(float(subtotals[20.0].findtext('TaxableAmount')), 1.20)
        self.assertAlmostEqual(float(subtotals[20.0].findtext('TaxTotal')), 0.24)

    def test_b2bi_fixed_eco_charge_outside_vat_base(self):
        """A detailed report keeps the fixed amount as a charge, not as VAT."""
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            amount=1.20,
            tax_ids=self._get_eco_and_vat_taxes(),
        )
        self.assertFalse(invoice.l10n_fr_pdp_has_error)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        node = xml.find('./TransactionsReport/Invoice')
        self.assertAlmostEqual(float(node.findtext('MonetaryTotal/TaxExclusiveAmount')), 14.05)
        self.assertAlmostEqual(float(node.findtext('MonetaryTotal/TaxAmount')), 0.24)
        charge = node.find('Line/AllowanceCharge')
        self.assertEqual(charge.get('ChargeIndicator'), 'true')
        self.assertAlmostEqual(float(charge.findtext('Amount')), 12.85)
        subtotals = {
            float(tax.findtext('TaxCategory/Percent')): tax
            for tax in node.findall('TaxSubTotal')
        }
        self.assertEqual(subtotals[0.0].findtext('TaxCategory/Code'), 'O')
        self.assertAlmostEqual(float(subtotals[0.0].findtext('TaxableAmount')), 12.85)
        self.assertAlmostEqual(float(subtotals[20.0].findtext('TaxAmount')), 0.24)

    def test_fixed_eco_charge_in_vat_base(self):
        """Do not count a fixed charge twice when Odoo includes it in the VAT base."""
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=1.20,
            tax_ids=self._get_eco_and_vat_taxes(include_eco_in_vat_base=True),
        )
        self.assertFalse(invoice.l10n_fr_pdp_has_error)

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        transaction = xml.find('./TransactionsReport/Transactions')
        self.assertAlmostEqual(float(transaction.findtext('TaxExclusiveAmount')), 14.05)
        self.assertAlmostEqual(float(transaction.findtext('TaxTotal')), 2.81)
        subtotals = transaction.findall('TaxSubtotal')
        self.assertEqual(len(subtotals), 1)
        self.assertEqual(float(subtotals[0].findtext('TaxPercent')), 20.0)
        self.assertAlmostEqual(float(subtotals[0].findtext('TaxableAmount')), 14.05)
        self.assertAlmostEqual(float(subtotals[0].findtext('TaxTotal')), 2.81)

    def test_fixed_eco_charge_on_service_payment(self):
        """A service payment keeps its fixed fee in the zero-rate subtotal."""
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=1.20,
            invoice_date='2025-09-03',
            tax_ids=self._get_eco_and_vat_taxes(vat_on_payment=True),
        )
        payment = self._register_payment(invoice, '2025-09-09')
        xml = self._build_flow_xml(payment.move_id.l10n_fr_pdp_last_flow_id)
        subtotals = {
            float(node.findtext('TaxPercent')): float(node.findtext('Amount'))
            for node in xml.findall('./PaymentsReport/Transactions/Payment/SubTotals')
        }

        self.assertEqual(set(subtotals), {0.0, 20.0})
        self.assertAlmostEqual(subtotals[0.0], 12.85)
        self.assertAlmostEqual(subtotals[20.0], 1.44)

    def test_price_included_fixed_tax_remains_blocked(self):
        """An included fixed tax cannot be declared as an added line charge."""
        taxes = self._get_eco_and_vat_taxes()
        eco_tax = taxes.filtered(lambda tax: tax.amount_type == 'fixed')
        eco_tax.price_include = True
        invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            amount=20.0,
            tax_ids=taxes,
        )

        self.assertTrue(invoice.l10n_fr_pdp_has_error)
        self.assertIn(
            'is not supported by French e-reporting',
            '\n'.join(invoice._get_l10n_fr_pdp_errors()),
        )

    def test_invalid_invoice_identifier_is_rejected_for_flow_reporting(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            name='INVALID_IDENTIFIER_123456789',
        )

        self.assertRecordValues(invoice, [{
            'l10n_fr_pdp_has_error': True,
            'l10n_fr_pdp_status': 'error',
        }])

    def test_b2c_transaction_flow_is_sent_by_cron_with_form(self):
        invoice = self._create_form_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 120.0,
                'tax_ids': self._get_tax_on_payment_20_tax_included(),
            }],
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FULL-FORM-B2C')

        self.assertRecordValues(flow, [{'state': 'sent'}])
        self.assertTrue(flow.payload_id)
        xml = etree.fromstring(flow.payload_id.raw)
        transactions = xml.findall('./TransactionsReport/Transactions')

        self.assertFalse(xml.findall('./TransactionsReport/Invoice'))
        self.assertEqual(len(transactions), 1)
        self.assertEqual(transactions[0].findtext('CategoryCode'), 'TPS1')
        self.assertIn(invoice, flow.sent_move_ids)

    def test_b2bi_transaction_flow_is_sent_by_cron_with_form(self):
        invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FULL-FORM-B2BI')

        self.assertRecordValues(flow, [{'state': 'sent'}])
        self.assertTrue(flow.payload_id)
        xml = etree.fromstring(flow.payload_id.raw)
        invoice_nodes = xml.findall('./TransactionsReport/Invoice')

        self.assertEqual(len(invoice_nodes), 1)
        self.assertEqual(invoice_nodes[0].findtext('ID'), invoice.name)
        self.assertFalse(xml.findall('./TransactionsReport/Transactions'))
        self.assertIn(invoice, flow.sent_move_ids)

    def test_mixed_transaction_flow_aggregates_and_sends_with_form(self):
        goods_tax = self._get_tax_sale_good_20_tax_included()
        service_tax = self._get_tax_on_payment_20_tax_included()
        b2bi_invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        first_b2c_goods_invoice = self._create_form_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 120.0,
                'tax_ids': goods_tax,
            }],
        )
        second_b2c_goods_invoice = self._create_form_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 240.0,
                'tax_ids': goods_tax,
            }],
        )
        b2c_service_invoice = self._create_form_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 60.0,
                'tax_ids': service_tax,
            }],
        )
        flow = b2bi_invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FULL-FORM-MIXED')

        self.assertRecordValues(flow, [{'state': 'sent'}])
        self.assertTrue(flow.payload_id)
        xml = etree.fromstring(flow.payload_id.raw)
        invoice_nodes = xml.findall('./TransactionsReport/Invoice')
        transactions = {
            node.findtext('CategoryCode'): node
            for node in xml.findall('./TransactionsReport/Transactions')
        }

        self.assertEqual([node.findtext('ID') for node in invoice_nodes], [b2bi_invoice.name])
        self.assertEqual(set(transactions), {'TLB1', 'TPS1'})
        self.assertAlmostEqual(
            float(transactions['TLB1'].findtext('TaxExclusiveAmount')),
            first_b2c_goods_invoice.amount_untaxed + second_b2c_goods_invoice.amount_untaxed,
            places=2,
        )
        self.assertAlmostEqual(
            float(transactions['TPS1'].findtext('TaxExclusiveAmount')),
            b2c_service_invoice.amount_untaxed,
            places=2,
        )
        self.assertEqual(
            set(flow.sent_move_ids.ids),
            set((b2bi_invoice | first_b2c_goods_invoice | second_b2c_goods_invoice | b2c_service_invoice).ids),
        )

    def test_service_payment_flow_is_sent_by_cron_with_form(self):
        service_product = self.env['product.product'].create({
            'name': 'Full Form Service',
            'type': 'service',
        })
        invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'product_id': service_product,
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        transaction_flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FULL-FORM-PAYMENT-TRANSACTION')
        payment = self._register_form_payment(invoice, '2025-09-21')
        payment_move = payment.move_id
        payment_flow = payment_move.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-10-10', identifier='FULL-FORM-PAYMENT')

        self.assertRecordValues(transaction_flow | payment_flow, [
            {'state': 'sent'},
            {'state': 'sent'},
        ])
        self.assertTrue(payment_flow.payload_id)
        xml = etree.fromstring(payment_flow.payload_id.raw)
        payment_invoice = xml.find('./PaymentsReport/Invoice')

        self.assertIsNotNone(payment_invoice)
        self.assertEqual(payment_invoice.findtext('InvoiceID'), invoice.name)
        self.assertAlmostEqual(
            float(payment_invoice.findtext('Payment/SubTotals/Amount')),
            payment.amount,
            places=2,
        )
        self.assertIn(payment_move, payment_flow.sent_move_ids)

    def test_error_move_creates_and_sends_rectificative_flow_with_form(self):
        valid_invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        invalid_invoice = self._create_form_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 200.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        initial_flow = valid_invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-20', identifier='FULL-FORM-RE-INITIAL')
        rectificative_flow = invalid_invoice.l10n_fr_pdp_last_flow_id

        self.assertRecordValues(initial_flow, [{'state': 'sent'}])
        self.assertIn(valid_invoice, initial_flow.sent_move_ids)
        self.assertNotIn(invalid_invoice, initial_flow.sent_move_ids)
        self.assertNotEqual(initial_flow, rectificative_flow)
        self.assertRecordValues(rectificative_flow, [{
            'state': 'ready',
            'transmission_type': 'rectificative',
            'initial_flow_id': initial_flow.id,
        }])

        self._correct_partner(invalid_invoice)
        self._run_send_cron('2025-09-21', identifier='FULL-FORM-RE-SENT')

        self.assertRecordValues(rectificative_flow, [{'state': 'sent'}])
        self.assertTrue(rectificative_flow.payload_id)
        xml = etree.fromstring(rectificative_flow.payload_id.raw)
        invoice_nodes = xml.findall('./TransactionsReport/Invoice')

        self.assertEqual(xml.findtext('./ReportDocument/TypeCode'), 'RE')
        self.assertIn(invalid_invoice.name, [node.findtext('ID') for node in invoice_nodes])
        self.assertIn(invalid_invoice, rectificative_flow.sent_move_ids)

    def test_force_update_l10n_fr_f10_moves(self):
        invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2024-12-01',
            lines=[{
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        self.assertFalse(invoice.l10n_fr_pdp_last_flow_id)
        self.env['ir.config_parameter'].set_param(
            f'l10n_fr_pdp.flow10.start.date.{invoice.company_id.id}',
            '2024-11-01',
        )
        self.company._force_update_l10n_fr_f10_moves()
        self.assertTrue(invoice.l10n_fr_pdp_last_flow_id)
        # test _force_update_l10n_fr_f10_moves skips compagnies with l10n_fr_pdp_flow_10_start_date = None
        self.company.l10n_fr_pdp_annuaire_start_date = False
        self.assertFalse(self.company.l10n_fr_pdp_flow_10_start_date)
        self.company._force_update_l10n_fr_f10_moves()
        self.assertTrue(invoice.l10n_fr_pdp_last_flow_id)

    def test_reset_move_to_draft(self):
        invoice = self._create_form_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
            lines=[{
                'price_unit': 100.0,
                'tax_ids': self._get_tax_on_payment_20(),
            }],
        )
        self.assertFalse(invoice.l10n_fr_pdp_last_flow_id.initial_flow_id)  # IN
        self.assertTrue(invoice.l10n_fr_pdp_last_flow_id)  # IN
        self._run_send_cron('2025-09-20', identifier='FULL-FORM-RE-INITIAL')
        invoice.button_draft()
        # check RE flow has been created and can successfully build a payload
        re_flow = self.env['l10n.fr.pdp.reports.flow'].search([('initial_flow_id', '!=', False)])
        self.assertFalse(re_flow.payload_id)
        xml = self._build_flow_xml(re_flow)
        # RE with no invoice
        invoices = xml.findall('./TransactionsReport/Invoice')
        self.assertFalse(invoices)
        invoice.action_post()
        # RE with re-posted invoice
        xml = self._build_flow_xml(re_flow)
        invoices = xml.findall('./TransactionsReport/Invoice')
        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0].findtext('ID'), invoice.name)

    def test_force_update_f10_moves_find_parent_receivable_account_on_branch(self):
        """
        Activating PDP flow-10 reporting on a branch company should allow
        invoices to create a PDP flow using the parent company's receivable account.
        """
        branch = self.env['res.company'].create({
            'name': 'Test Branch FR',
            'parent_id': self.company.id,
            'country_id': self.env.ref('base.fr').id,
            'l10n_fr_pdp_send_to_ppf': True,
            'l10n_fr_pdp_annuaire_start_date': '2025-01-01',
        })
        self.proxy_user.company_id = branch.id

        # Ensure the partner has a receivable account for the branch by copying from parent company
        self.b2bi_customer.with_company(branch).property_account_receivable_id = self.b2bi_customer.with_company(self.company).property_account_receivable_id

        invoice = self._create_invoice_one_line(
            move_type='out_invoice',
            company_id=branch,
            partner_id=self.b2bi_customer.id,
            invoice_date='2025-01-01',
            product_id=self.product_a,
            price_unit=100.0,
            tax_ids=self._get_tax_on_payment_20(),
            post=True,
        )
        self.assertTrue(branch.l10n_fr_f10_enable_reporting)
        self.assertTrue(invoice.l10n_fr_pdp_last_flow_id)

    def _get_reverse_charge_repartition_lines(self, template_tax, deductible_percent):
        tax_lines = template_tax.invoice_repartition_line_ids.filtered(lambda line: line.repartition_type == 'tax')
        lines = [Command.create({'repartition_type': 'base'})]
        if deductible_percent:
            lines.append(Command.create({
                'repartition_type': 'tax',
                'factor_percent': deductible_percent,
                'account_id': tax_lines.filtered(lambda line: line.factor > 0).account_id.id,
            }))
        if deductible_percent < 100.0:
            # Without account, the non-deductible VAT is added to the purchase cost.
            lines.append(Command.create({'repartition_type': 'tax', 'factor_percent': 100.0 - deductible_percent}))
        lines.append(Command.create({
            'repartition_type': 'tax',
            'factor_percent': -100.0,
            'account_id': tax_lines.filtered(lambda line: line.factor < 0).account_id.id,
        }))
        return lines

    def _get_reverse_charge_purchase_tax(self, deductible_percent=100.0, tax_exigibility='on_invoice'):
        """Return a 20% intra-community acquisition tax, self-assessed then deducted for `deductible_percent`."""
        template_tax = self.env['account.chart.template'].ref('tva_intra_normale_biens')
        if not float_compare(deductible_percent, 100.0, precision_digits=2) and tax_exigibility == 'on_invoice':
            return template_tax
        return self.env['account.tax'].create({
            'name': f'20% EU reverse charge, {deductible_percent:g}% deductible ({tax_exigibility})',
            'amount': 20.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'tax_scope': template_tax.tax_scope,
            'company_id': self.company.id,
            'country_id': template_tax.country_id.id,
            'tax_group_id': template_tax.tax_group_id.id,
            'tax_exigibility': tax_exigibility,
            'cash_basis_transition_account_id': (
                self._get_purchase_tax_on_payment().cash_basis_transition_account_id.id
                if tax_exigibility == 'on_payment' else False
            ),
            'invoice_repartition_line_ids': self._get_reverse_charge_repartition_lines(template_tax, deductible_percent),
            'refund_repartition_line_ids': self._get_reverse_charge_repartition_lines(template_tax, deductible_percent),
        })

    def _create_reverse_charge_vendor_bill(self, tax_ids, amount=1000.0, invoice_date='2025-02-05'):
        return self._create_reporting_move(
            'in_invoice',
            self.b2bi_italian_customer,
            amount=amount,
            invoice_date=invoice_date,
            tax_ids=tax_ids,
        )

    def _find_invoice_node(self, xml, move):
        return next(node for node in xml.findall('./TransactionsReport/Invoice') if node.findtext('ID') == move.name)

    def _get_vat_breakdown(self, invoice_node):
        return sorted(
            (
                node.findtext('TaxCategory/Code'),
                float(node.findtext('TaxCategory/Percent')),
                float(node.findtext('TaxableAmount')),
                float(node.findtext('TaxAmount')),
            )
            for node in invoice_node.findall('TaxSubTotal')
        )

    def test_intra_community_acquisition_reports_self_assessed_vat(self):
        """G1.53: the self-assessed VAT is reported once on its base, whatever its deduction (AIFE UC7)."""
        for deductible_percent in (100.0, 50.0):
            with self.subTest(deductible_percent=deductible_percent):
                bill = self._create_reverse_charge_vendor_bill(self._get_reverse_charge_purchase_tax(deductible_percent))
                # The self-assessed VAT is offset in accounting, the supplier is only paid the base.
                self.assertAlmostEqual(bill.amount_total, 1000.0)
                self.assertFalse(bill._get_l10n_fr_pdp_errors())

                invoice_node = self._find_invoice_node(self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id), bill)
                self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')), 1000.0)
                self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), 200.0)
                self.assertEqual(self._get_vat_breakdown(invoice_node), [('S', 20.0, 1000.0, 200.0)])

    def test_reverse_charge_vat_keeps_the_sign_of_its_lines(self):
        """G1.53: a negative self-assessed VAT reduces the VAT total, a credit note reports positive amounts."""
        bill = self._create_invoice(
            move_type='in_invoice',
            partner_id=self.b2bi_italian_customer,
            invoice_date=fields.Date.to_date('2025-02-05'),
            invoice_line_ids=[
                self._prepare_invoice_line(product_id=self.product_a, price_unit=1000.0, tax_ids=self.env['account.chart.template'].ref('tva_acq_normale')),
                self._prepare_invoice_line(product_id=self.product_a, price_unit=-100.0, tax_ids=self._get_reverse_charge_purchase_tax()),
            ],
            post=True,
        )
        refund = self._create_reporting_credit_note(self._create_reverse_charge_vendor_bill(self._get_reverse_charge_purchase_tax()), '2025-02-05')
        self._refresh_pdp_fields(bill)

        xml = self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id)
        bill_node = self._find_invoice_node(xml, bill)
        self.assertAlmostEqual(float(bill_node.findtext('MonetaryTotal/TaxAmount')), 180.0)
        self.assertEqual(self._get_vat_breakdown(bill_node), [('S', 20.0, -100.0, -20.0), ('S', 20.0, 1000.0, 200.0)])
        refund_node = self._find_invoice_node(xml, refund)
        self.assertAlmostEqual(float(refund_node.findtext('MonetaryTotal/TaxAmount')), 200.0)
        self.assertEqual(self._get_vat_breakdown(refund_node), [('S', 20.0, 1000.0, 200.0)])

    def test_reverse_charge_vat_is_not_reported_as_paid(self):
        """The self-assessed VAT is part of the transaction, not of the amount paid to the supplier."""
        bill = self._create_reverse_charge_vendor_bill(
            self._get_reverse_charge_purchase_tax(tax_exigibility='on_payment'),
            invoice_date='2025-09-03',
        )
        payment = self._register_payment(bill, '2025-09-09', amount=400.0)
        xml = self._build_flow_xml(payment.move_id.l10n_fr_pdp_last_flow_id)
        subtotals = xml.findall('./PaymentsReport/Invoice/Payment/SubTotals')
        self.assertEqual(len(subtotals), 1)
        self.assertEqual(float(subtotals[0].findtext('TaxPercent')), 20.0)
        self.assertAlmostEqual(float(subtotals[0].findtext('Amount')), 400.0)

    def test_reverse_charge_acquisition_keeps_fixed_charge_outside_vat(self):
        """A fixed charge stays out of the VAT breakdown and total of a reverse charge acquisition."""
        fixed_tax = self.env['account.tax'].create({
            'name': 'Purchase eco-participation 12.85',
            'amount_type': 'fixed',
            'amount': 12.85,
            'type_tax_use': 'purchase',
            'tax_scope': 'consu',
            'company_id': self.company.id,
            'tax_group_id': self.env['account.tax.group'].create({'name': 'Eco-participation', 'company_id': self.company.id}).id,
            'sequence': 5,
        })
        bill = self._create_reverse_charge_vendor_bill(fixed_tax | self._get_reverse_charge_purchase_tax(), amount=100.0)
        self.assertFalse(bill._get_l10n_fr_pdp_errors())

        invoice_node = self._find_invoice_node(self._build_flow_xml(bill.l10n_fr_pdp_last_flow_id), bill)
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')), 112.85)
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), 20.0)
        self.assertEqual(self._get_vat_breakdown(invoice_node), [('O', 0.0, 12.85, 0.0), ('S', 20.0, 100.0, 20.0)])

    def test_cash_rounding_line_is_not_reported_as_taxable_amount(self):
        """G1.53: an 'add_invoice_line' cash rounding adjusts the amount to pay, not the taxable amount."""
        cash_rounding = self.env['account.cash.rounding'].create({
            'name': '0.05',
            'rounding': 0.05,
            'strategy': 'add_invoice_line',
            'rounding_method': 'HALF-UP',
            'profit_account_id': self.company_data['default_account_revenue'].id,
            'loss_account_id': self.company_data['default_account_expense'].id,
        })
        # 10.02 + 2.00 VAT = 12.02, rounded to 12.00.
        invoice = self._create_invoice_one_line(
            move_type='out_invoice',
            partner_id=self.b2bi_customer,
            product_id=self.product_a,
            price_unit=10.02,
            tax_ids=self.env['account.chart.template'].ref('tva_normale'),
            invoice_cash_rounding_id=cash_rounding,
            invoice_date=fields.Date.to_date('2025-02-05'),
            post=True,
        )
        invoice.is_move_sent = True
        self._refresh_pdp_fields(invoice)
        self.assertAlmostEqual(invoice.amount_untaxed, 10.0)

        invoice_node = self._find_invoice_node(self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id), invoice)
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')), 10.02)
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), 2.0)
        self.assertEqual(self._get_vat_breakdown(invoice_node), [('S', 20.0, 10.02, 2.0)])

    def test_global_tax_rounding_keeps_vat_breakdown_consistent(self):
        """G1.53: with a global tax rounding, the VAT breakdown matches the VAT total."""
        self.company.tax_calculation_rounding_method = 'round_globally'
        vat_20 = self.env['account.chart.template'].ref('tva_normale')
        # Without any VAT left after the global rounding, Accounting creates no tax line.
        for price_units, base, vat in (
            ([0.03] * 10, 0.3, 0.06),
            ([0.03] * 4 + [-0.10], 0.02, 0.0),
        ):
            with self.subTest(price_units=price_units):
                invoice = self._create_reporting_invoice_with_lines(
                    partner=self.b2bi_customer,
                    lines=[{'price_unit': price_unit, 'tax_ids': vat_20} for price_unit in price_units],
                )
                self.assertAlmostEqual(invoice.amount_tax, vat)

                invoice_node = self._find_invoice_node(self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id), invoice)
                self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxAmount')), vat)
                self.assertEqual(self._get_vat_breakdown(invoice_node), [('S', 20.0, base, vat)])

    def test_exempt_tax_without_exemption_reason_code_is_rejected(self):
        """G1.40: an exempt VAT breakdown cannot be reported without exemption reason code."""
        exempt_tax = self._get_tax_on_payment().copy({
            'ubl_cii_tax_category_code': 'E',
            'ubl_cii_tax_exemption_reason_code': False,
        })
        invoice = self._create_reporting_invoice(partner=self.b2bi_customer, tax_ids=exempt_tax)
        valid_invoice = self._create_reporting_invoice(partner=self.b2bi_customer)
        flow = invoice.l10n_fr_pdp_last_flow_id
        self.assertTrue(invoice.l10n_fr_pdp_has_error)
        self.assertIn('requires a Tax Exemption Reason Code', '\n'.join(invoice._get_l10n_fr_pdp_errors()))
        reported_ids = [node.findtext('ID') for node in self._build_flow_xml(flow).findall('./TransactionsReport/Invoice')]
        self.assertEqual(reported_ids, [valid_invoice.name])

        # The flow re-evaluates its moves before building, the fixed invoice is reported again.
        exempt_tax.ubl_cii_tax_exemption_reason_code = 'VATEX-EU-151'
        reported_ids = [node.findtext('ID') for node in self._build_flow_xml(flow).findall('./TransactionsReport/Invoice')]
        self.assertEqual(sorted(reported_ids), sorted([invoice.name, valid_invoice.name]))
        self.assertFalse(invoice.l10n_fr_pdp_has_error)

        # Untaxed lines are reported as exempt when no other category applies.
        us_vendor = self.env['res.partner'].create({
            'name': 'CREATORS COUTURE COMPANY',
            'street': '1 Main Street',
            'zip': '10001',
            'city': 'New York',
            'country_id': self.env.ref('base.us').id,
        })
        bill = self._create_reporting_move('in_invoice', us_vendor, tax_ids=self.env['account.tax'])
        self.assertIn('Lines without tax are reported as exempt', '\n'.join(bill._get_l10n_fr_pdp_errors()))

    def test_negative_line_reports_positive_price_and_negative_quantity(self):
        """G1.16: a negative line keeps its amount through a negative quantity."""
        self.b2bi_italian_customer.state_id = self.env.ref('base.state_it_pa')
        invoice = self._create_reporting_invoice_with_lines(
            partner=self.b2bi_italian_customer,
            lines=[
                {'price_unit': 100.0, 'tax_ids': self._get_tax_on_payment()},
                {'price_unit': -20.0, 'tax_ids': self._get_tax_on_payment()},
            ],
        )

        invoice_node = self._find_invoice_node(self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id), invoice)
        self.assertAlmostEqual(float(invoice_node.findtext('MonetaryTotal/TaxExclusiveAmount')), 80.0)
        lines = invoice_node.findall('Line')
        self.assertEqual(
            [(float(line.findtext('BilledQuantity')), float(line.findtext('Price/PriceAmount'))) for line in lines],
            [(1.0, 100.0), (-1.0, 20.0)],
        )
        self.assertEqual(float(lines[1].findtext('Price/AllowanceChargeBaseAmount')), 20.0)
        self.assertEqual(invoice_node.findtext('Delivery/Location/CountrySubentity'), 'Palermo')

    def test_b2c_credit_notes_are_deducted_from_daily_aggregates(self):
        """B2C credit notes reduce the amounts of their day, which can become negative."""
        vat_20 = self.env['account.chart.template'].ref('tva_normale')
        invoice = self._create_reporting_invoice(self.b2c_customer, amount=100.0, invoice_date='2025-02-03', tax_ids=vat_20)
        self._create_reporting_invoice(self.b2c_customer, amount=30.0, invoice_date='2025-02-05', tax_ids=vat_20)
        self._create_reporting_credit_note(invoice, '2025-02-05')

        xml = self._build_flow_xml(invoice.l10n_fr_pdp_last_flow_id)
        aggregates = {
            node.findtext('Date'): (
                float(node.findtext('TaxExclusiveAmount')),
                float(node.findtext('TaxTotal')),
                [
                    (float(subtotal.findtext('TaxPercent')), float(subtotal.findtext('TaxableAmount')), float(subtotal.findtext('TaxTotal')))
                    for subtotal in node.findall('TaxSubtotal')
                ],
            )
            for node in xml.findall('./TransactionsReport/Transactions')
        }
        self.assertEqual(aggregates, {
            '20250203': (100.0, 20.0, [(20.0, 100.0, 20.0)]),
            '20250205': (-70.0, -14.0, [(20.0, -70.0, -14.0)]),
        })

    def test_get_moves_recomputes_has_error_without_orm_write(self):
        invalid_invoice = self._create_reporting_invoice(
            partner=self.b2bi_invalid_customer,
            invoice_date='2025-09-03',
        )
        valid_invoice = self._create_reporting_invoice(
            partner=self.b2c_customer,
            invoice_date='2025-09-04',
        )
        flow = invalid_invoice.l10n_fr_pdp_last_flow_id
        self.assertEqual(flow, valid_invoice.l10n_fr_pdp_last_flow_id)
        self.assertTrue(invalid_invoice.l10n_fr_pdp_has_error)
        self.assertFalse(valid_invoice.l10n_fr_pdp_has_error)

        # Fix the partner without modifying the invoice directly
        self._correct_partner(invalid_invoice)

        account_move_cls = self.env.registry['account.move']
        orig_write = account_move_cls.write
        write_calls = []

        def spy_write(records, vals):
            write_calls.append((records.ids, set(vals.keys())))
            return orig_write(records, vals)

        self.env.invalidate_all()
        with patch.object(account_move_cls, 'write', spy_write):
            moves = flow._get_moves()
            self.env.flush_all()

        self.assertEqual(moves, invalid_invoice | valid_invoice)
        self.assertEqual(write_calls, [])
        self.assertFalse(invalid_invoice.l10n_fr_pdp_has_error)
        self.assertEqual(flow.error_moves_count, 0)

    def test_cron_sends_overdue_initial_flow(self):
        invoice = self._create_reporting_invoice(
            partner=self.b2bi_customer,
            invoice_date='2025-09-03',
        )
        flow = invoice.l10n_fr_pdp_last_flow_id

        self._run_send_cron('2025-09-25', identifier='FLOW-CRON-OVERDUE')
        flow.invalidate_recordset(['state', 'payload_id'])

        self.assertRecordValues(flow, [{'state': 'sent'}])
