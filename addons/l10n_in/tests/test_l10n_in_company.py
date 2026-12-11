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

    def _assert_l10n_in_branch_accounting(self, branch):
        """Check the accounting set up automatically on a Karnataka branch with its own GSTIN."""
        env = branch.env
        ChartTemplate = env['account.chart.template'].with_company(branch)
        self.assertRecordValues(branch, [{
            'chart_template': 'in',
            'l10n_in_gst_registration_type': 'regular',
            'l10n_in_tds_feature': True,
            'l10n_in_tcs_feature': True,
        }])

        # Check: branch has its own Sales and Purchase journals, used before the parent's ones
        branch_journals = env['account.journal'].search([
            ('company_id', '=', branch.id),
            ('type', 'in', ('sale', 'purchase')),
        ])
        self.assertRecordValues(branch_journals.sorted('type'), [
            {'type': 'purchase', 'sequence': 1},
            {'type': 'sale', 'sequence': 1},
        ])

        # Check: fiscal positions are based on the branch state, not the parent's
        self.assertRecordValues(ChartTemplate.ref('fiscal_position_in_intra_state'), [{
            'name': "Within Karnataka",
            'state_ids': env.ref('base.state_in_ka').ids,
            'company_id': branch.id,
        }])
        self.assertEqual(ChartTemplate.ref('fiscal_position_in_inter_state').company_id, branch)

        # Check: no accounting entry of the parent is created on the branch
        self.assertFalse(
            env['account.move'].search_count([('company_id', '=', branch.id)]),
            "Branch should not have any accounting entry",
        )

    def test_l10n_in_branch_with_own_gstin(self):
        """
        Ensure that a branch with its own GSTIN gets its own journals and fiscal positions
        when it is created, and that its invoices use them.
        """
        state_ka = self.env.ref('base.state_in_ka')
        branch = self.env['res.company'].create({
            'name': "IN KA Branch",
            'parent_id': self.default_company.id,
            'country_id': self.country_in.id,
            'state_id': state_ka.id,
            'vat': '29AAGCB1286Q000',
        })
        self.env.cr.precommit.run()  # load the CoA

        self._assert_l10n_in_branch_accounting(branch)

        # Check: branch invoice uses the branch Sales journal
        branch_invoice = self._create_invoice(company_id=branch.id)
        self.assertEqual(branch_invoice.journal_id.company_id, branch, "Branch invoice should use the branch journal")

        # Check: customer in Karnataka is intra-state, customer in Gujarat (partner_a) is inter-state
        ChartTemplate = self.env['account.chart.template'].with_company(branch)
        FiscalPosition = self.env['account.fiscal.position'].with_company(branch)
        partner_ka = self.env['res.partner'].create({
            'name': "Partner Karnataka",
            'country_id': self.country_in.id,
            'state_id': state_ka.id,
        })
        self.assertEqual(FiscalPosition._get_fiscal_position(partner_ka), ChartTemplate.ref('fiscal_position_in_intra_state'))
        self.assertEqual(FiscalPosition._get_fiscal_position(self.partner_a), ChartTemplate.ref('fiscal_position_in_inter_state'))

    def test_l10n_in_demo_branch_company(self):
        """
        Ensure that the demo data has the branch "My IN KA Company" with its own GSTIN
        under "My IN GJ Company", in sandbox mode and with its accounting ready.
        """
        branch = self.env.ref('l10n_in.demo_company_in_ka', raise_if_not_found=False)
        if not branch:
            self.skipTest("Indian demo data is not installed")

        self.assertRecordValues(branch, [{
            'name': "My IN KA Company",
            'parent_id': self.env.ref('base.demo_company_in').id,
            'vat': '29AAGCB1286Q000',
            'state_id': self.env.ref('base.state_in_ka').id,
            'l10n_in_edi_production_env': False,
        }])
        self.assertEqual(branch.parent_id.name, "My IN GJ Company")
        self.assertIn(branch, self.env.ref('base.user_admin').company_ids, "Admin should have access to the branch")

        # Records of the demo branch are hidden from the test user by the company rules
        self._assert_l10n_in_branch_accounting(branch.sudo())

        # The branch shares the demo partners of its parent, they must stay on the parent
        ParentChartTemplate = self.env['account.chart.template'].sudo().with_company(branch.parent_id)
        self.assertEqual(ParentChartTemplate.ref('res_partner_registered_customer').company_id, branch.parent_id)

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
