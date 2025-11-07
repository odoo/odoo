from datetime import date
from itertools import pairwise

from psycopg2.errors import UniqueViolation

from odoo import Command
from odoo.exceptions import (
    AccessError,
    RedirectWarning,
    UserError,
    ValidationError,
)
from odoo.tests import freeze_time, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_pt_certification.tests.common import REPRINT, TestL10nPtCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPtAtSeries(TestL10nPtCommon):
    """
    An AT series numbers one document type without gaps, under the AT's validation code (Portaria 195/2020); once
    used it is frozen and kept, closed by its end date (Despacho 8632/2014 1.9, 2.5.1; FAQ 4327).

    Branches may share their root's series, whose rules hold over every document in it, whoever may see it. The tests
    that need several PT companies are here too.
    """

    extra_companies = ('branch', 'pt_2')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = 'base.group_user,account.group_account_invoice'
        cls.root_only_user = new_test_user(
            cls.env, login='pt_root_only', groups=groups, company_id=cls.company_pt.id, company_ids=[Command.set(cls.company_pt.ids)],
        )
        cls.branch_only_user = new_test_user(
            cls.env, login='pt_branch_only', groups=groups, company_id=cls.branch_pt.id, company_ids=[Command.set(cls.branch_pt.ids)],
        )

    # -------------------------------------------------------------------------
    # Series
    # -------------------------------------------------------------------------

    def test_invalid_series_refused(self):
        """
        Name and prefix are made of letters and digits: they form the document number. A receipt series needs a payment
        journal, an invoice series a sales journal.
        """
        for vals, message in (
            ({'name': '2026/B'}, "name of the series"),
            ({'name': '2026B', 'prefix': 'F-T'}, "prefix of the series"),
            ({'name': '2026B', 'document_type': 'payment_receipt', 'journal_id': False}, "A Payment Journal is required"),
            ({'name': '2026B', 'journal_id': False}, "A Sales Journal is required"),
        ):
            with self.subTest(vals=vals), self.assertRaisesRegex(ValidationError, message), self.env.cr.savepoint():
                self.series_factory(**vals)

    @mute_logger('odoo.sql_db')
    def test_uniqueness(self):
        """
        A name is unique per document type and company, whatever its case; a prefix per name and company; an AT
        code everywhere.
        """
        def assertViolates(constraint, **vals):
            with self.assertRaises(UniqueViolation) as cm:
                self.series_factory(**vals)
            self.assertEqual(cm.exception.diag.constraint_name, f'l10n_pt_at_series_{constraint}', vals)

        self.assertTrue(self.series_factory(name='2026B'))
        assertViolates('type_per_series_name_uniq', name='2026b')
        # No credit note series is named 2026B: only the FT prefix, taken by that name, is refused.
        assertViolates('prefix_per_series_uniq', name='2026B', document_type='out_refund', prefix='FT')
        assertViolates('at_code_uniq', name='2026C', at_code=self.series_ft.at_code)

    def test_validity(self):
        """
        A series is valid from its start to its end date, bounds included. `active` follows the end date, also within the
        transaction that changes it. Searches agree with both.
        """
        Series = self.env['l10n_pt.at.series'].with_context(active_test=False)
        ended = self.series_factory(name='2025', date_start='2025-01-01', date_end='2025-12-31')
        open_ended = self.series_factory(name='2026B', date_end=False)
        ends_today = self.series_factory(name='2026C', date_end='2026-06-15')
        self.assertEqual((ended + open_ended + ends_today).mapped('active'), [False, True, True])
        self.assertEqual(Series.search([('active', '=', False), ('id', 'in', (ended + open_ended + ends_today).ids)]), ended)
        self.assertEqual(Series.search([('active', '=', True), ('id', 'in', (ended + open_ended + ends_today).ids)]), open_ended + ends_today)
        ends_today.date_end = date(2026, 6, 14)
        self.assertFalse(ends_today.active)
        with freeze_time('2026-06-16'):
            self.env.invalidate_all()
            self.assertTrue(self.series_ft.active)
            self.assertEqual(Series.search([('active', '=', False), ('id', '=', ends_today.id)]), ends_today)

        for day, valid in ((date(2025, 12, 31), False), (date(2026, 1, 1), True), (date(2026, 12, 31), True), (date(2027, 1, 1), False)):
            with self.subTest(day=day):
                self.assertEqual(self.series_ft._l10n_pt_is_valid_on(day), valid)
                self.assertEqual(bool(Series.search([('id', '=', self.series_ft.id), *Series._l10n_pt_validity_domain(day)])), valid)

    def test_used_series_frozen(self):
        """A series in which a document took its number keeps its properties and code, and is not deleted."""
        origin = self.issue(self.post(self.make_invoice()))
        # Numbered, then reset to draft.
        self.post(self.make_invoice('out_receipt')).button_draft()
        # Not matched to any invoice yet: the receipt is still being processed.
        receipt = self.post(self.make_payment(amount=50.0))
        self.assertEqual(receipt.state, 'in_process')
        self.post(self.reverse(origin)).button_cancel()
        for field_name, value in (
            ('prefix', 'XX'), ('name', '2026Z'), ('document_type', 'debit_note'), ('date_start', '2026-02-01'),
            ('training_series', True), ('journal_id', self.company_data['default_journal_misc'].id),
            ('company_exclusive_series', True), ('company_id', self.company_pt_2.id),
        ):
            with self.subTest(field=field_name), self.assertRaisesRegex(UserError, "cannot change the properties of a series"):
                self.series_ft.write({field_name: value})
        for series in self.series_ft + self.series_fs + self.series_rg + self.series_nc:
            with self.subTest(series=series.document_identifier):
                with self.assertRaisesRegex(UserError, "cannot change the properties of a series"):
                    series.name = '2026Z'
                with self.assertRaisesRegex(UserError, "cannot change the AT Validation Code"):
                    series.at_code = 'ATOTHER'
                with self.assertRaisesRegex(UserError, "cannot delete a series in which documents were already issued"):
                    series.unlink()
        self.series_fr.write({'name': '2026Z', 'at_code': 'ATOTHER'})
        self.series_fr.unlink()

    def test_closing(self):
        """
        A used series is closed by its end date, from its last document's date on; it can be
        moved while open, not removed, and not reopened once ended.
        """
        self.post(self.make_invoice(invoice_date=date(2026, 6, 10)))
        with self.assertRaisesRegex(UserError, "cannot end before its last document"):
            self.series_ft.date_end = date(2026, 6, 9)
        self.series_ft.date_end = date(2026, 6, 30)
        with self.assertRaisesRegex(UserError, "cannot be removed"):
            self.series_ft.date_end = False
        self.series_ft.date_end = date(2026, 6, 10)
        self.assertFalse(self.series_ft.active)
        with self.assertRaisesRegex(UserError, "has ended and cannot be reopened"):
            self.series_ft.date_end = date(2026, 12, 31)

    def test_prepare_series_vals(self):
        """
        The series a move would need is derived from its sequence: per year, month or year range; a
        name another series of the company holds for the type or prefix gets the journal's code.
        """
        journal = self.company_data['default_journal_sale']
        for name, invoice_date, expected in (
            ('FT 2027/00001', date(2027, 6, 15), {'name': '2027', 'prefix': 'FT', 'date_start': '2027-01-01', 'date_end': '2027-12-31'}),
            ('FT 2027A/00001', date(2027, 6, 15), {'name': '2027A', 'prefix': 'FT', 'date_start': '2027-01-01', 'date_end': '2027-12-31'}),
            ('FT 2027/06/0001', date(2027, 6, 15), {'name': '202706', 'prefix': 'FT', 'date_start': '2027-06-01', 'date_end': '2027-06-30'}),
            ('XX 2026/00001', date(2026, 6, 15), {'name': f'{journal.code.upper()}2026', 'prefix': 'XX'}),
            ('FT 2026B/00001', date(2026, 6, 15), {'name': '2026B', 'prefix': 'FT'}),
        ):
            with self.subTest(name=name):
                move = self.env['account.move'].new({
                    'move_type': 'out_invoice', 'journal_id': journal.id, 'invoice_date': invoice_date, 'date': invoice_date, 'name': name,
                })
                vals = move._l10n_pt_prepare_at_series_vals()
                self.assertEqual({key: vals[key] for key in expected}, expected)
                self.assertEqual((vals['document_type'], vals['journal_id'], vals['company_id']), ('out_invoice', journal.id, self.company_pt.id))

    # -------------------------------------------------------------------------
    # Multi-company
    # -------------------------------------------------------------------------

    def test_shared_and_exclusive_series(self):
        """A branch numbers in its parent's shared series, not in its exclusive ones, and in its own."""
        branch_invoice = self.issue(self.post(self.make_invoice(company=self.branch_pt)))
        self.assertEqual(branch_invoice.l10n_pt_at_series_id, self.series_ft)
        self.assertEqual(branch_invoice.name, 'FT 2026/00001')
        self.assertEqual(self.post(self.make_invoice()).name, 'FT 2026/00002')

        self.series_fs.company_exclusive_series = True
        with self.assertRaisesRegex(RedirectWarning, "There is no AT series"):
            self.post(self.make_invoice('out_receipt', company=self.branch_pt))
        branch_fs = self.series_factory(name='2026PORTO', document_type='out_receipt', company_id=self.branch_pt.id, company_exclusive_series=True, journal_id=self.company_data['default_journal_sale'].id)
        self.assertEqual(self.post(self.make_invoice('out_receipt', company=self.branch_pt)).l10n_pt_at_series_id, branch_fs)
        self.assertEqual(self.post(self.make_invoice('out_receipt')).l10n_pt_at_series_id, self.series_fs)

    def test_signed_in_own_company_chain(self):
        """Invoices of two companies issued together are each signed in their own company's chain, whatever company is active."""
        series_pt_2 = self.series_factory(company_id=self.company_pt_2.id)
        invoice_pt = self.post(self.make_invoice())
        invoice_pt_2 = self.post(self.make_invoice(company=self.company_pt_2))
        self.assertEqual(invoice_pt_2.l10n_pt_at_series_id, series_pt_2)
        both = (invoice_pt + invoice_pt_2).with_context(allowed_company_ids=(self.company_pt + self.company_pt_2).ids)
        self.issue(both)
        self.assertIssued(invoice_pt + invoice_pt_2)
        self.assertEqual({p['previous_signature'] for p in self.signing.payloads}, {''})
        self.assertChainVerified(invoice_pt)
        self.assertChainVerified(invoice_pt_2)

    def test_series_rules_see_every_branch(self):
        """
        The series' rules count the branch's invoices a user cannot see. Issuing the root's last invoice first issues
        those before it, of the branch and of the root in turn, in one verified chain.
        """
        branch_invoice = self.post(self.make_invoice(company=self.branch_pt, invoice_date=date(2026, 6, 20)))
        # Only the branch's invoice uses the series so far.
        manager = new_test_user(
            self.env, login='pt_root_manager', groups='base.group_user,account.group_account_manager',
            company_id=self.company_pt.id, company_ids=[Command.set(self.company_pt.ids)],
        )
        with self.assertRaisesRegex(UserError, "cannot change the properties of a series"):
            self.series_ft.with_user(manager).write({'name': '2026X'})
        root_invoice = self.make_invoice().with_user(self.root_only_user)
        with self.assertRaisesRegex(UserError, "dated earlier than the last document issued in this AT series"):
            self.post(root_invoice)
        root_invoice.invoice_date = date(2026, 6, 20)
        self.post(root_invoice)
        branch_invoice_2 = self.post(self.make_invoice(company=self.branch_pt, invoice_date=date(2026, 6, 20)))
        root_invoice_2 = self.post(self.make_invoice(invoice_date=date(2026, 6, 20)))
        self.issue(root_invoice_2.with_user(self.root_only_user))

        invoices = branch_invoice + root_invoice + branch_invoice_2 + root_invoice_2
        self.assertEqual(invoices.mapped('name'), ['FT 2026/00001', 'FT 2026/00002', 'FT 2026/00003', 'FT 2026/00004'])
        self.assertIssued(invoices)
        self.assertEqual(invoices.l10n_pt_issue_user_id, self.root_only_user)
        for previous, invoice in pairwise(invoices):
            self.assertEqual(self._previous_signed(invoice), previous)
        self.assertChainVerified(invoices)

    def test_series_visibility(self):
        """A user sees the series of its companies and of their parents, not another company's."""
        series_pt_2 = self.series_factory(company_id=self.company_pt_2.id)
        Series = self.env['l10n_pt.at.series']
        self.assertIn(self.series_ft, Series.with_user(self.branch_only_user).search([]))
        self.assertNotIn(series_pt_2, Series.with_user(self.branch_only_user).search([]))
        self.assertEqual(Series.with_user(self.other_company_user).search([]), series_pt_2)

    def test_integrity_access_error(self):
        """
        A series shared with a branch holds invoices of both: an accountant who may see the branch is
        asked to select it, one who may not gets the access error as is.
        """
        # Each posted in its own company: a recordset keeps the companies allowed to its first record.
        invoices = self.issue(self.post(self.make_invoice())) + self.issue(self.post(self.make_invoice(company=self.branch_pt)))
        self.assertEqual(invoices.l10n_pt_at_series_id, self.series_ft)
        accountant = new_test_user(
            self.env, login='pt_accountant', groups='base.group_user,account.group_account_user', company_id=self.company_pt.id,
            company_ids=[Command.set((self.company_pt + self.branch_pt).ids)],
        )
        company = self.company_pt.with_context(allowed_company_ids=self.company_pt.ids).with_user(accountant)
        # A refused report rolls back its request, which closes the SQL cursor the walk left open.
        with self.assertRaisesRegex(UserError, "please also select company_pt_branch"), self.env.cr.savepoint():
            company._check_hash_integrity()
        accountant.company_ids = self.company_pt
        with self.assertRaises(AccessError):
            company._check_hash_integrity()

    def test_stored_prints_by_company(self):
        """Stored prints are private to their company, yet found when printing with another company active."""
        invoice = self.post(self.make_invoice()).with_user(self.billing_user)
        self.print_pdf(invoice)
        attachments = self.stored_prints(invoice)
        self.assertEqual(attachments.company_id, self.company_pt)
        self.assertFalse(self.env['l10n_pt.attachment'].with_user(self.other_company_user).search([('id', 'in', attachments.ids)]))
        both = self.env.user.with_context(allowed_company_ids=(self.company_pt_2 + self.company_pt).ids)
        self.assertIn(REPRINT, self.print_pdf(invoice.with_env(both.env)))
        self.assertEqual(self.stored_prints(invoice), attachments)
