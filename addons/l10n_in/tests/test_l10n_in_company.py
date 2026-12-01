from odoo import Command
from odoo.addons.l10n_in.tests.common import L10nInTestInvoicingCommon
from odoo.exceptions import ValidationError
from odoo.tests import tagged


@tagged('post_install', '-at_install', 'post_install_l10n')
class TestL10nInCompany(L10nInTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    def test_l10n_in_journal_priority(self):
        """
        Ensure that when a branch company has its own journals,
        it is selected instead of falling back to the parent company's journal.
        """
        # Create a branch company under the default company
        self.company_data['company'].write({
            'child_ids': [Command.create({
                'name': 'IN Branch',
                'country_id': self.country_in.id,
                'vat': '24FANCY1234AAZA',
            })],
        })
        self.in_branch = self.company_data['company'].child_ids

        # Check: branch has no journal initially
        branch_sale_journal = self.env['account.journal'].search([
            ('company_id', '=', self.in_branch.id),
            ('type', '=', 'sale'),
        ], limit=1)
        self.assertFalse(branch_sale_journal)

        # Load the chart template for the branch (creates branch journals)
        self._use_chart_template(self.in_branch)

        # After branch journal, Ensure branch and parent
        # companies select their respective journals.
        branch_invoice = self._create_invoice(company_id=self.in_branch.id)
        parent_company_invoice = self._create_invoice(company_id=self.default_company.id)
        self.assertEqual(self.in_branch.id, branch_invoice.journal_id.company_id.id)
        self.assertEqual(self.default_company.id, parent_company_invoice.journal_id.company_id.id)

    def test_l10n_in_audit_trail(self):
        """Audit trail behavior for Indian companies:
        - Can be enabled/disabled when no accounting entries exist
        - Cannot be disabled once entries exist
        """
        in_company = self._create_company(country_code='IN')

        # No accounting entries → audit trail should be freely toggleable
        self.assertFalse(in_company.root_id._existing_accounting())
        in_company.restrictive_audit_trail = True
        in_company.restrictive_audit_trail = False
        self.assertFalse(in_company.restrictive_audit_trail)

        # Create and post an invoice to generate an accounting entry
        self._create_invoice_one_line(
            product_id=self.product_a,
            invoice_payment_term_id=self.pay_terms_b,
            post=True,
            company_id=in_company,
        )
        self.assertTrue(in_company.root_id._existing_accounting())
        in_company.restrictive_audit_trail = True

        # We get incorrect force_restrictive_audit_trail if we don't invalidate the cache,
        in_company.invalidate_recordset(fnames=['force_restrictive_audit_trail'])

        # Disabling audit trail should fail
        with self.assertRaises(ValidationError):
            in_company.restrictive_audit_trail = False

        # Audit Trail should remain True
        self.assertTrue(in_company.restrictive_audit_trail)

    def test_l10n_in_cash_rounding_created_per_company(self):
        """
        Each IN company must have its own `Half Up` cash rounding record
        Creating a new IN company must not reassign the existing record
        """
        in_company = self._create_company(country_code='IN')
        self.assertTrue(self.env['account.chart.template'].with_company(in_company).ref('cash_rounding_in_half_up', raise_if_not_found=False))
<<<<<<< 84bd9e14255d98849fdcf2f29ddf2e5c0a4eace7

    def test_l10n_in_registration_type_activates_expected_taxes(self):
        company = self.default_company

        with self.subTest(registration_type='regular'):
            # Regular: standard GST and 0% on, No ITC off
            self.assertTrue(self.sgst_sale_5.active)
            self.assertTrue(self.sgst_purchase_5.active)
            self.assertTrue(self.exempt.active)
            self.assertTrue(self.exempt_purchase.active)
            self.assertFalse(self.sgst_purchase_5_no_itc.active)

        with self.subTest(registration_type='composition'):
            # Composition: No ITC + reverse-charge purchase + 0% on, standard GST off
            company.l10n_in_gst_registration_type = 'composition'
            company.l10n_in_composition_tax_rate = '1'
            self.assertTrue(self.sgst_purchase_5_no_itc.active)
            self.assertTrue(self.sgst_purchase_5_rc.active)
            self.assertTrue(self.exempt_purchase.active)
            self.assertTrue(self.exempt.active)
            self.assertFalse(self.sgst_sale_5.active)
            self.assertFalse(self.sgst_purchase_5.active)

        with self.subTest(registration_type='unregistered'):
            # Unregistered: No ITC taxes and 0% purchase on, standard GST and sale 0% percent off
            company.vat = False
            company.l10n_in_gst_registration_type = False
            self.assertTrue(self.sgst_purchase_5_no_itc.active)
            self.assertTrue(self.exempt_purchase.active)
            self.assertFalse(self.exempt.active)
            self.assertFalse(self.sgst_sale_5.active)
            self.assertFalse(self.sgst_purchase_5.active)
||||||| 67aa3ac857289fcee54beb0f670fc009582a3158
=======

    def test_l10n_in_reload_chart_template_keeps_default_taxes(self):
        """Reloading the chart template must not reset the default taxes
        when the GST registration status does not change."""
        company = self.default_company
        chart_template = self.env['account.chart.template']
        sgst_purchase_18 = chart_template.ref('sgst_purchase_18')
        company.write({
            'account_sale_tax_id': self.sgst_sale_18.id,
            'account_purchase_tax_id': sgst_purchase_18.id,
        })

        self.assertRecordValues(company, [{
            'l10n_in_is_gst_registered': True,
            'account_sale_tax_id': self.sgst_sale_18.id,
            'account_purchase_tax_id': sgst_purchase_18.id,
        }])

        chart_template.try_loading(company.chart_template, company=company, install_demo=False)

        self.assertRecordValues(company, [{
            'l10n_in_is_gst_registered': True,
            'account_sale_tax_id': self.sgst_sale_18.id,
            'account_purchase_tax_id': sgst_purchase_18.id,
        }])
>>>>>>> 072e9a77f0cdf74f6e741be4fdea69d0849a5c26
