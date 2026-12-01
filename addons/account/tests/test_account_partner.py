# -*- coding: utf-8 -*-
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import tagged

from freezegun import freeze_time


@tagged('post_install', '-at_install')
class TestAccountPartner(AccountTestInvoicingCommon):

    _test_user_groups = None  # FIXME list needed groups

    @freeze_time("2023-05-31")
    def test_days_sales_outstanding(self):
        partner = self.env['res.partner'].create({'name': 'MyCustomer'})
        self.assertEqual(partner.days_sales_outstanding, 0.0)
        move_1 = self.init_invoice("out_invoice", partner, invoice_date="2023-01-01", amounts=[3000], taxes=self.tax_sale_a)
        self.assertEqual(partner.days_sales_outstanding, 0.0)
        move_1.action_post()
        self.env.invalidate_all() #needed to force the update of partner.credit
        self.assertEqual(partner.days_sales_outstanding, 150) #DSO = number of days since move_1
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=move_1.ids).create({
            'amount': move_1.amount_total,
            'partner_id': partner.id,
            'payment_type': 'inbound',
            'partner_type': 'customer',
        })._create_payments()
        self.env.invalidate_all()
        self.assertEqual(partner.days_sales_outstanding, 0.0)
        self.init_invoice("out_invoice", partner, "2023-05-15", amounts=[1500], taxes=self.tax_sale_a, post=True)
        self.env.invalidate_all()
        self.assertEqual(partner.days_sales_outstanding, 50)

    def test_account_move_count(self):
        self.env['account.move'].create([
            {
                'move_type': 'out_invoice',
                'date': '2017-01-01',
                'invoice_date': '2017-01-01',
                'partner_id': self.partner_a.id,
                'invoice_line_ids': [(0, 0, {'name': 'aaaa', 'price_unit': 100.0})],
            },
            {
                'move_type': 'in_invoice',
                'date': '2017-01-01',
                'invoice_date': '2017-01-01',
                'partner_id': self.partner_a.id,
                'invoice_line_ids': [(0, 0, {'name': 'aaaa', 'price_unit': 100.0})],
            },
        ]).action_post()

        # rank updates are updated in the post-commit phase
        with self.enter_registry_test_mode():
            self.env.cr.postcommit.run()
        self.assertEqual(self.partner_a.supplier_rank, 1)
        self.assertEqual(self.partner_a.customer_rank, 1)

        # a second move is updated in postcommit
        self.env['account.move'].create([
            {
                'move_type': 'out_invoice',
                'date': '2017-01-02',
                'invoice_date': '2017-01-02',
                'partner_id': self.partner_a.id,
                'invoice_line_ids': [(0, 0, {'name': 'aaaa', 'price_unit': 100.0})],
            },
        ]).action_post()
        # rank updates are updated in the post-commit phase
        with self.enter_registry_test_mode():
            self.env.cr.postcommit.run()
        self.assertEqual(self.partner_a.customer_rank, 2)

    def test_manually_write_partner_id(self):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2025-04-29',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({
                'quantity': 1,
                'price_unit': 500.0,
                'tax_ids': [Command.link(self.tax_sale_a.id)],
            })],
        })
        move.action_post()
        reversal = move._reverse_moves(cancel=True)

        receivable_lines = (move + reversal).line_ids.filtered(lambda l: l.display_type == 'payment_term')

        # Changing the partner should be possible despite being in locked periods as long as the VAT is the same
        move.company_id.fiscalyear_lock_date = '9999-12-31'
        move.company_id.tax_lock_date = '9999-12-31'

        # Initially, move's commercial partner should be partner_a
        self.assertEqual(move.commercial_partner_id, self.partner_a)
        self.assertEqual(receivable_lines.mapped('reconciled'), [True, True])

        self.partner_a.parent_id = self.partner_b

        # Assert accounting move and move lines now use new commercial partner
        self.assertEqual(move.commercial_partner_id, self.partner_b)
        self.assertTrue(
            all(line.partner_id == self.partner_b for line in move.line_ids),
            "All move lines should be reassigned to the new commercial partner."
        )
        self.assertEqual(receivable_lines.mapped('reconciled'), [True, True])

    def test_manually_write_partner_id_different_vat(self):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2025-04-29',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({
                'quantity': 1,
                'price_unit': 500.0,
            })],
        })
        move.action_post()
        self.partner_a.vat = 'SOMETHING'
        self.partner_b.vat = 'DIFFERENT'
        with self.assertRaisesRegex(UserError, f"different {self.partner_a.vat_label}"):
            self.partner_a.parent_id = self.partner_b

    def test_manually_write_partner_id_empty_string_vs_False(self):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'invoice_date': '2025-04-29',
            'partner_id': self.partner_a.id,
            'invoice_line_ids': [Command.create({
                'quantity': 1,
                'price_unit': 500.0,
            })],
        })
        move.action_post()
        self.partner_a.vat = ''
        self.partner_b.vat = False

        self.partner_a.parent_id = self.partner_b

    def test_res_partner_bank(self):
        self.env.user.group_ids = (
            self.env.ref('base.group_partner_manager')
            + self.env.ref('account.group_account_user')
            + self.env.ref('account.group_validate_bank_account')
        )

        partner = self.env['res.partner'].create({'name': 'MyCustomer'})
        account = self.env['res.partner.bank'].create({
            'account_number': '123456789',
            'partner_id': partner.id,
        })
        account.allow_out_payment = True

        with self.assertRaisesRegex(UserError, "has been trusted"), self.cr.savepoint():
            account.write({'account_number': '1234567890999'})
        with self.assertRaisesRegex(UserError, "has been trusted"), self.cr.savepoint():
            account.write({'sanitized_account_number': '1234567890999'})
        with self.assertRaisesRegex(UserError, "has been trusted"), self.cr.savepoint():
            account.write({'partner_id': self.env['res.partner'].create({'name': 'MyCustomer 2'}).id})

        account.allow_out_payment = False
        account.write({'account_number': '1234567890999000'})

        self.env.user.group_ids -= self.env.ref('account.group_validate_bank_account')
        with self.assertRaisesRegex(UserError, "You do not have the rights to trust"), self.cr.savepoint():
            account.write({'allow_out_payment': True})

    def test_clabe_only_for_mexican_accounts(self):
        # 18 digits that pass the CLABE checksum
        account_number = '002010077777777771'
        mx_account = self.env['res.partner.bank'].create({
            'account_number': account_number,
            'partner_id': self.partner_a.id,
            'country_id': self.env.ref('base.mx').id,
        })
        self.assertEqual(mx_account.account_type, 'clabe')

        ar_partner = self.env['res.partner'].create({'name': 'AR Partner', 'country_id': self.env.ref('base.ar').id})
        ar_account = self.env['res.partner.bank'].create({
            'account_number': account_number,
            'partner_id': ar_partner.id,
        })
        self.assertEqual(ar_account.country_id, self.env.ref('base.ar'))
        self.assertEqual(ar_account.account_type, 'bank')
        self.assertFalse(ar_account.phishing_warnings)

        # Without a record, as the account number widget calls it, the company's country is used
        self.env.company.country_id = self.env.ref('base.ar')
        self.assertEqual(self.env['res.partner.bank'].retrieve_account_type(account_number), 'bank')

    def test_res_partner_converted_total_invoiced(self):
        """Test that the partner form's total_invoiced stat button accurately consolidates and
        converts invoices across multiple companies, currencies, contact hierarchies, and rate dates."""

        def _get_or_create_currency(code, rates=()):
            currency = self.env['res.currency'].search([('name', '=', code)], limit=1)
            if currency:
                currency.active = True
                return currency
            return self.setup_other_currency(code, rates=rates)

        company_base = self.company_data['company']
        company_base.currency_id = _get_or_create_currency('EUR')
        currency_curr_a = _get_or_create_currency('USD', rates=[('2025-01-01', 2.0), ('2026-01-01', 4.0)])
        currency_curr_b = _get_or_create_currency('GBP', rates=[('2025-01-01', 0.8), ('2026-01-01', 0.5)])

        company_curr_a = self.setup_other_company(name='Company Curr A', currency_id=currency_curr_a.id)['company']
        company_curr_b = self.setup_other_company(name='Company Curr B', currency_id=currency_curr_b.id)['company']

        # Ensure exact test rates exist on company_base and company_curr_a for our dated moves
        # without unlinking any pre-existing rate rows.
        rate_model = self.env['res.currency.rate']
        for comp, curr, date_str, rate_val in [
            (company_base, currency_curr_a, '2025-01-01', 2.0),
            (company_base, currency_curr_a, '2026-01-01', 4.0),
            (company_base, currency_curr_b, '2025-01-01', 0.8),
            (company_base, currency_curr_b, '2026-01-01', 0.5),
            (company_curr_a, company_base.currency_id, '2025-01-01', 0.5),
            (company_curr_a, currency_curr_b, '2026-01-01', 0.125),
        ]:
            existing = rate_model.search([
                ('company_id', '=', comp.id),
                ('currency_id', '=', curr.id),
                ('name', '=', date_str),
            ])
            if existing:
                existing[:1].write({'rate': rate_val})
            else:
                rate_model.with_company(comp).create({
                    'name': date_str,
                    'rate': rate_val,
                    'currency_id': curr.id,
                    'company_id': comp.id,
                })
        self.env.flush_all()

        parent_partner = self.env['res.partner'].create({'name': 'Global Parent Corp'})
        child_partner = self.env['res.partner'].create({
            'name': 'Subsidiary Contact',
            'parent_id': parent_partner.id,
        })
        restricted_partner = self.env['res.partner'].create({
            'name': 'Base Company Only Partner',
            'company_id': company_base.id,
        })
        restricted_child = self.env['res.partner'].create({
            'name': 'Base Company Only Child Contact',
            'parent_id': restricted_partner.id,
            'company_id': company_base.id,
        })

        with freeze_time('2025-01-01'):
            move_base = self.env['account.move'].with_company(company_base).create({
                'move_type': 'out_invoice',
                'partner_id': parent_partner.id,
                'company_id': company_base.id,
                'invoice_line_ids': [Command.create({'price_unit': 100.0})],
            })
            move_base.action_post()

            move_a_2025 = self.env['account.move'].with_company(company_curr_a).create({
                'move_type': 'out_invoice',
                'partner_id': child_partner.id,
                'company_id': company_curr_a.id,
                'invoice_line_ids': [Command.create({'price_unit': 200.0})],
            })
            move_a_2025.action_post()

            move_restricted_parent = self.env['account.move'].with_company(company_base).create({
                'move_type': 'out_invoice',
                'partner_id': restricted_partner.id,
                'company_id': company_base.id,
                'invoice_line_ids': [Command.create({'price_unit': 150.0})],
            })
            move_restricted_parent.action_post()

            move_restricted_child = self.env['account.move'].with_company(company_base).create({
                'move_type': 'out_invoice',
                'partner_id': restricted_child.id,
                'company_id': company_base.id,
                'invoice_line_ids': [Command.create({'price_unit': 50.0})],
            })
            move_restricted_child.action_post()

        with freeze_time('2026-01-01'):
            move_a_2026 = self.env['account.move'].with_company(company_curr_a).create({
                'move_type': 'out_invoice',
                'partner_id': parent_partner.id,
                'company_id': company_curr_a.id,
                'invoice_line_ids': [Command.create({'price_unit': 400.0})],
            })
            move_a_2026.action_post()

            refund_b_2026 = self.env['account.move'].with_company(company_curr_b).create({
                'move_type': 'out_refund',
                'partner_id': child_partner.id,
                'company_id': company_curr_b.id,
                'invoice_line_ids': [Command.create({'price_unit': 50.0})],
            })
            refund_b_2026.action_post()

        all_companies = company_base | company_curr_a | company_curr_b

        # Do NOT call invalidate_all() between context switches to verify @api.depends_context.
        for partner, active_company, allowed_companies, expected_total in [
            # Active company = base: 100 + 200/2.0 + 400/4.0 - 50/0.5 = 200.0
            (parent_partner, company_base, all_companies, 200.0),
            # Active company = curr_a: 100/0.5 + 200 + 400 - 50/0.125 = 400.0
            (parent_partner, company_curr_a, all_companies, 400.0),
            # Single active company in switcher (base only): only the 100.0 invoice is visible
            (parent_partner, company_base, company_base, 100.0),
            # Child contact viewed directly (must NOT include parent_partner's invoices): 200/2.0 - 50/0.5 = 0.0
            (child_partner, company_base, all_companies, 0.0),
            # Restricted partner + restricted child: rolls up 150 + 50 = 200.0 and stays in base currency under curr_a
            (restricted_partner, company_curr_a, all_companies, 200.0),
        ]:
            with self.subTest(
                partner=partner.name,
                active_company=active_company.name,
                allowed_companies=allowed_companies.mapped('name'),
            ):
                partner_ctx = partner.with_context(
                    allowed_company_ids=allowed_companies.ids,
                ).with_company(active_company)
                self.assertAlmostEqual(partner_ctx.total_invoiced, expected_total, places=2)
