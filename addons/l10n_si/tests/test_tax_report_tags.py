import re

from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon

# Deductible VAT tag of the DDV-O (lines 41, 42, 42a) and its twin on the PR report (lines 18, 19, 19a), by rate.
DEDUCTION_TAGS_BY_RATE = {
    22.0: {'41', 'pr_18'},
    9.5: {'42', 'pr_19'},
    5.0: {'42a', 'pr_19a'},
}
DEDUCTION_TAG_NAMES = set().union(*DEDUCTION_TAGS_BY_RATE.values())
# Account of the domestic deductible VAT (SLO BL ST) by rate.
DOMESTIC_DEDUCTION_ACCOUNT_BY_RATE = {22.0: '160000', 9.5: '160010', 5.0: '160020'}


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestSiTaxReportTags(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('si')
    def setUpClass(cls):
        super().setUpClass()
        cls.purchase_taxes = cls.env['account.tax'].search([
            ('company_id', '=', cls.company_data['company'].id),
            ('type_tax_use', '=', 'purchase'),
        ])

    def _tax_lines(self, tax, document_type):
        lines = tax.invoice_repartition_line_ids if document_type == 'invoice' else tax.refund_repartition_line_ids
        return lines.filtered(lambda line: line.repartition_type == 'tax' and line.factor_percent > 0)

    def test_deductible_vat_tags_match_the_rate(self):
        """The deductible VAT of a purchase tax is reported on the DDV-O line and the PR line of its own rate."""
        checked = 0
        for tax in self.purchase_taxes:
            if tax.amount_type != 'percent' or tax.amount not in DEDUCTION_TAGS_BY_RATE:
                continue
            for document_type in ('invoice', 'refund'):
                for line in self._tax_lines(tax, document_type):
                    names = set(line.tag_ids.mapped('name')) & DEDUCTION_TAG_NAMES
                    if not names:
                        continue  # not deductible: nothing is reported as deducted
                    checked += 1
                    with self.subTest(tax=tax.name, document_type=document_type):
                        self.assertEqual(names, DEDUCTION_TAGS_BY_RATE[tax.amount])
        self.assertGreater(checked, 20)

    def test_invoice_and_refund_report_the_same_way(self):
        """A refund reverses the invoice: same tags and same account on the VAT lines."""
        def signature(lines):
            return sorted((line.account_id.code or '', *sorted(line.tag_ids.mapped('name'))) for line in lines)

        for tax in self.purchase_taxes:
            with self.subTest(tax=tax.name):
                self.assertEqual(
                    signature(self._tax_lines(tax, 'invoice')),
                    signature(self._tax_lines(tax, 'refund')),
                )

    def test_domestic_deductible_vat_account_matches_the_rate(self):
        """Domestic deductible VAT (accounts 1600xx) is booked on the account of its rate."""
        checked = 0
        for tax in self.purchase_taxes:
            if tax.amount_type != 'percent' or tax.amount not in DOMESTIC_DEDUCTION_ACCOUNT_BY_RATE:
                continue
            for line in self._tax_lines(tax, 'invoice'):
                if line.account_id.code and line.account_id.code.startswith('1600'):
                    checked += 1
                    with self.subTest(tax=tax.name):
                        self.assertEqual(line.account_id.code, DOMESTIC_DEDUCTION_ACCOUNT_BY_RATE[tax.amount])
        self.assertGreater(checked, 10)

    def test_ddv_o_charged_lines_are_signed_and_totalled(self):
        """Every VAT charged line (21 to 26) is signed like the others and counted in lines 51 and 52."""
        report = self.env.ref('l10n_si.tax_report')
        lines = report.line_ids

        def children_codes(parent_xmlid):
            return lines.filtered(lambda line: line.parent_id == self.env.ref(parent_xmlid)).mapped('code')

        def terms(expression_xmlid):
            return set(re.findall(r'(c\w+)\.balance', self.env.ref(expression_xmlid).formula))

        charged = children_codes('l10n_si.tax_report_II')
        deducted = children_codes('l10n_si.tax_report_IV')
        self.assertIn('c24c', charged)

        for line in lines.filtered(lambda line: line.code in charged):
            expression = line.expression_ids
            with self.subTest(line=line.code):
                self.assertEqual(expression.engine, 'tax_tags')
                self.assertTrue(expression.formula.startswith('-'), "VAT charged is a credit: tag with a minus sign")
        for line in lines.filtered(lambda line: line.code in deducted):
            with self.subTest(line=line.code):
                self.assertFalse(line.expression_ids.formula.startswith('-'))

        self.assertEqual(terms('l10n_si.tax_report_II_formula'), set(charged))
        self.assertEqual(terms('l10n_si.tax_report_IV_formula'), set(deducted))
        for xmlid in ('l10n_si.tax_report_51_formula', 'l10n_si.tax_report_52_formula'):
            with self.subTest(line=xmlid):
                self.assertEqual(terms(xmlid), set(charged) | set(deducted))

    def test_self_assessed_sales_charge_the_customer_no_vat(self):
        """Article 76 reverse charge sales: the VAT is self-assessed by the buyer, the invoice total stays the base."""
        taxes = self.env['account.tax'].search([
            ('company_id', '=', self.company_data['company'].id),
            ('type_tax_use', '=', 'sale'),
            ('tax_group_id.name', 'ilike', 'RC'),
        ])
        self.assertTrue(taxes)
        for tax in taxes:
            with self.subTest(tax=tax.name):
                result = tax.compute_all(100.0)
                self.assertEqual(result['total_included'], 100.0)
