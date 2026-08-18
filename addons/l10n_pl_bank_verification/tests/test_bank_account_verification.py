import json
from datetime import date, datetime

from freezegun import freeze_time
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError

from odoo.tests import Form, new_test_user, tagged
from odoo.tools.misc import mute_logger
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_pl_bank_verification.tests.utils.utils import FakeResponse


def _make_request_patched(self, combinations, date=False):
    return FakeResponse(combinations)


def _make_request_answering_previous_day_patched(self, endpoint, params=None):
    # the API answers with the validity date of its data, which can differ from the requested date
    response = FakeResponse(endpoint)
    content = json.loads(response.content)
    content['validity_date'] = '2026-01-30'
    response.content = json.dumps(content).encode()
    return response


@tagged('post_install', 'post_install_l10n', '-at_install')
class TestL10nPlBankAccountVerification(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('pl')
    def setUpClass(cls):
        super().setUpClass()

        cls.verification_sudo = cls.env['l10n_pl.bank.account.verification'].sudo()
        cls.pl_supplier, cls.pl_supplier_bank_account, cls.pl_supplier_move = cls._create_partner_bank_and_move(cls, '1111111111', 'PL61109010140000071219812874')  # valid bank account number
        cls.invoicing_user = new_test_user(cls.env, login='invoicing_user', groups='account.group_account_invoice')
        cls.startClassPatcher(freeze_time('2026-01-31 10:00:00'))
        cls.date = datetime(2026, 1, 31, 10, 0)

    def _create_payments_for_moves(self, moves):
        action_register_payment = moves.action_register_payment()
        self.assertTrue(action_register_payment)
        wizard = self.env[action_register_payment['res_model']].with_context(action_register_payment['context']).create({})

        action_create_payment = wizard.action_create_payments()
        if action_create_payment.get('res_id'):
            return self.env[action_create_payment['res_model']].browse(action_create_payment['res_id'])
        return self.env[action_create_payment['res_model']].search(action_create_payment['domain'])

    def _create_payment(self, payment_type='outbound', partner=None, amount=15000, journal=False, partner_bank=False, post=True):
        partner = partner or self.pl_supplier
        journal = journal or self.company_data['default_journal_bank']
        payment_method = journal.outbound_payment_method_line_ids[0]
        partner_bank = partner_bank or partner.bank_ids[0]

        payment = self.env['account.payment'].with_company(self.company_data['company']).create({
            'payment_type': payment_type,
            'partner_id': partner.id,
            'amount': amount,
            'journal_id': journal.id,
            'payment_method_line_id': payment_method.id,
            'partner_bank_id': partner_bank.id,
        })

        if post:
            payment.action_post()
        return payment

    def _create_partner_bank_and_move(self, vat, account_number=False, amount=15000, country='pl', post_move=True):
        supplier = self.env['res.partner'].create({
            'name': f'Other {country} supplier',
            'street': 'Church street, 45',
            'city': 'Los Alamos',
            'zip': '1234',
            'country_id': self.env.ref(f'base.{country}').id,
            'vat': vat,
        })
        bank_account = self.env['res.partner.bank']
        if account_number:
            bank_account = self.env['res.partner.bank'].create({
                'account_number': account_number,
                'partner_id': supplier.id,
            })
        move = self.env['account.move'].create({
            'partner_id': supplier.id,
            'move_type': 'in_invoice',
            'invoice_date': '2026-02-16',
            'journal_id': self.company_data['default_journal_purchase'].id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'quantity': 1.0,
                'name': 'product test sale',
                'price_unit': amount,
            })]
        })
        if post_move:
            move.action_post()
        return supplier, bank_account, move

    def _check_form_fields(self, moves, invalid_bank_accounts=False, incomplete_partners=False, wrong_format_bank_ids=False):
        """
        invalid_bank_accounts: bank account number is not linked to partner vat in gov files
        incomplete_partners: no api call, partner missing a vat or a bank account
        """
        with Form.from_action(self.env, moves.action_register_payment()) as wiz_form:
            self.assertEqual(set(wiz_form.l10n_pl_bank_verification_invalid_bank_account_ids.ids), set((invalid_bank_accounts or self.env['res.partner.bank']).ids))
            self.assertEqual(set(wiz_form.l10n_pl_incomplete_data_partner_ids.ids), set((incomplete_partners or self.env['res.partner']).ids))
            self.assertEqual(set(wiz_form.l10n_pl_wrong_format_bank_ids.ids), set((wrong_format_bank_ids or self.env['res.partner']).ids))

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_single_payment_with_valid_bank_account_check(self):
        self._check_form_fields(self.pl_supplier_move)

        payment = self._create_payments_for_moves(self.pl_supplier_move)

        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_timestamp': self.date,
            'verification_request_id': 'AZERTYUIOP-01',
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_single_payment_with_valid_bank_account_check_as_invoicing_user(self):
        self.assertTrue(self.invoicing_user.has_group('account.group_account_invoice'))
        self.assertFalse(self.invoicing_user.has_group('account.group_account_user'))
        with self.assertRaises(AccessError):
            self.env['l10n_pl.bank.account.verification'].with_user(self.invoicing_user).search([])

        move = self.pl_supplier_move.with_user(self.invoicing_user)
        with self.with_user(self.invoicing_user.login):
            self._check_form_fields(move)
            payment = self._create_payments_for_moves(move)

        # invoicing users can't read verifications, so check them as superuser
        self.assertRecordValues(payment.sudo().l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_timestamp': self.date,
            'verification_request_id': 'AZERTYUIOP-01',
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_single_payment_with_verification_done_day_before_should_check_again(self):
        self.verification_sudo.create({
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-99',
            'verification_timestamp': datetime(2026, 1, 30, 10, 0, 0),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })
        self._check_form_fields(self.pl_supplier_move)
        payment = self._create_payments_for_moves(self.pl_supplier_move)
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-01',
            'verification_timestamp': self.date,
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_answering_previous_day_patched)
    def test_api_answering_another_day_keeps_its_verification(self):
        verification = self.verification_sudo.create({
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-99',
            'verification_timestamp': '2026-01-30 09:00:00',
            'verification_date': date(2026, 1, 30),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })
        payment = self._create_payments_for_moves(self.pl_supplier_move)
        self.assertEqual(payment.l10n_pl_verification_id, verification)
        self.assertRecordValues(verification, [{
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-99',
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_answering_previous_day_patched)
    def test_api_answering_another_day_refreshes_its_failed_verification(self):
        verification = self.verification_sudo.create({
            'verification_status': 'error',
            'verification_request_id': 'AZERTYUIOP-99',
            'verification_timestamp': '2026-01-30 09:00:00',
            'verification_date': date(2026, 1, 30),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })
        payment = self._create_payments_for_moves(self.pl_supplier_move)
        self.assertEqual(payment.l10n_pl_verification_id, verification)
        self.assertRecordValues(verification, [{
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-01',
            'verification_timestamp': self.date,
            'verification_date': date(2026, 1, 30),
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_single_payment_with_incomplete_partner_then_invalid(self):
        # partner has no vat and no bank account
        supplier, _bank_account, move = self._create_partner_bank_and_move(vat=False)

        self._check_form_fields(move, incomplete_partners=supplier)

        # assign a vat number but still no bank account
        supplier.vat = '0000000000'
        self._check_form_fields(move, incomplete_partners=supplier)

        # assign a bank account number
        bank_account = self.pl_supplier_bank_account = self.env['res.partner.bank'].create({
            'account_number': '61109010140000071219812870',
            'partner_id': supplier.id,
        })
        move.partner_bank_id = bank_account
        self._check_form_fields(move, invalid_bank_accounts=bank_account)

        payment = self._create_payments_for_moves(move)
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'invalid',
            'verification_timestamp': self.date,
            'verification_request_id': False,
            'partner_bank_id': bank_account.id,
            'partner_bank_account_number': bank_account.sanitized_account_number,
            'partner_id': supplier.id,
            'partner_vat': supplier.vat,
        }])
        # 1 incomplete_partner and 1 invalid
        self.assertEqual(len(self.env['l10n_pl.bank.account.verification'].search([('partner_id', '=', supplier.id)])), 2)
        self.env['l10n_pl.bank.account.verification']._gc_bank_account_verification()
        self.assertEqual(len(self.env['l10n_pl.bank.account.verification'].search([('partner_id', '=', supplier.id)])), 1)

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_partner_no_vat_but_bank_account(self):
        self.pl_supplier.vat = '/'
        payment = self._create_payment(partner=self.pl_supplier, partner_bank=self.pl_supplier_bank_account)
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'incomplete_partner',
            'verification_timestamp': self.date,
            'verification_request_id': False,
            'partner_bank_id': False,
            'partner_bank_account_number': False,
            'partner_id': self.pl_supplier.id,
            'partner_vat': '/',
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_multiple_payments_with_an_invalid_bank_account(self):
        supplier, supplier_bank, move = self._create_partner_bank_and_move('0000000000', '61109010140000071219812870')  # invalid bank account
        moves = move + self.pl_supplier_move
        self._check_form_fields(moves, invalid_bank_accounts=supplier_bank)

        payments = self._create_payments_for_moves(moves)
        self.assertRecordValues(payments.l10n_pl_verification_id, [
            {
                'verification_status': 'invalid',
                'verification_timestamp': self.date,
                'verification_request_id': False,
                'partner_bank_id': supplier_bank.id,
                'partner_bank_account_number': supplier_bank.sanitized_account_number,
                'partner_id': supplier.id,
                'partner_vat': supplier.vat,
            },
            {
                'verification_status': 'valid',
                'verification_timestamp': self.date,
                'verification_request_id': 'AZERTYUIOP-01',
                'partner_bank_id': self.pl_supplier_bank_account.id,
                'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
        ])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_multiple_payments_with_valid_bank_account_check(self):
        supplier, supplier_bank, move = self._create_partner_bank_and_move('2222222222', '61109010140000071219812875')  # valid bank account number
        moves = move + self.pl_supplier_move
        self._check_form_fields(moves)

        payments = self._create_payments_for_moves(moves)
        self.assertRecordValues(payments.l10n_pl_verification_id, [
            {
                'verification_status': 'valid',
                'verification_timestamp': self.date,
                'verification_request_id': 'AZERTYUIOP-02',
                'partner_bank_id': supplier_bank.id,
                'partner_bank_account_number': supplier_bank.sanitized_account_number,
                'partner_id': supplier.id,
                'partner_vat': supplier.vat,
            },
            {
                'verification_status': 'valid',
                'verification_timestamp': self.date,
                'verification_request_id': 'AZERTYUIOP-01',
                'partner_bank_id': self.pl_supplier_bank_account.id,
                'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
        ])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_register_payments_of_accounts_already_checked_dont_call_api(self, _make_request_not_called_patched):
        # At date, if the bank account was already checked, we shouldn't call the API
        self.verification_sudo.create({
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-01',
            'verification_timestamp': self.date,
            'verification_date': self.date.date(),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })

        self._check_form_fields(self.pl_supplier_move)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_register_payment_of_account_already_checked_failed_dont_call_api_if_data_is_the_same(self, _make_request_not_called_patched):
        supplier, _bank_account, move = self._create_partner_bank_and_move('1111111111')
        self.verification_sudo.create({
            'verification_status': 'incomplete_partner',
            'verification_request_id': False,
            'verification_timestamp': self.date,
            'partner_bank_id': False,
            'partner_bank_account_number': False,
            'partner_id': supplier.id,
            'partner_vat': supplier.vat,
        })

        # Datas are the same, shouldn't call the api
        self._check_form_fields(move, incomplete_partners=supplier)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_register_payment_under_verification_limit(self):
        move = self.env['account.move'].create({
            'partner_id': self.pl_supplier.id,
            'move_type': 'in_invoice',
            'invoice_date': '2026-02-16',
            'journal_id': self.company_data['default_journal_purchase'].id,
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'quantity': 1.0,
                'name': 'product test sale',
                'price_unit': 500,
            })]
        })
        move.action_post()
        self._check_form_fields(move)

        _supplier, _bank_account, move_other_partner = self._create_partner_bank_and_move('PL2222222222', '61109010140000071219812800', amount=500)

        moves = self.pl_supplier_move + move + move_other_partner
        self._check_form_fields(moves)

        payments = self._create_payments_for_moves(moves)
        self.assertRecordValues(payments.l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_timestamp': self.date,
            'verification_request_id': 'AZERTYUIOP-01',
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_register_payment_for_non_pl_supplier(self, _make_request_not_called_patched):
        _supplier, _bank_account, move = self._create_partner_bank_and_move('BE0477472701', country='be')
        self._check_form_fields(move)

        payments = self._create_payments_for_moves(move)
        self.assertFalse(payments.l10n_pl_verification_id)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_register_payment_for_non_pl_company(self, _make_request_not_called_patched):
        self.company_data['company'].country_id = self.env.ref('base.be')
        self._check_form_fields(self.pl_supplier_move)

        payments = self._create_payments_for_moves(self.pl_supplier_move)
        self.assertFalse(payments.l10n_pl_verification_id)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_create_single_payment_valid_partner(self):
        # Creating the payment without going through the wizard should still trigger the verification computation when reading data
        payment = self._create_payment()
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_timestamp': self.date,
            'verification_request_id': 'AZERTYUIOP-01',
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_create_single_payment_invalid_bank_account(self):
        self.pl_supplier_bank_account.account_number = 'PL61109010140000071219812999'  # invalid
        payment = self._create_payment()
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'invalid',
            'verification_timestamp': self.date,
            'verification_request_id': False,
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_create_single_payment_for_already_checked_bank_account(self, _make_request_not_called_patched):
        old_verif = self.verification_sudo.create({
            'verification_status': 'valid',
            'verification_request_id': 'AZERTYUIOP-99',
            'verification_timestamp': self.date,
            'verification_date': self.date.date(),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })
        payment = self._create_payment()
        self.assertEqual(payment.l10n_pl_verification_id, old_verif)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_create_single_payment_and_update_vat(self):
        self.pl_supplier.vat = '0000000000'
        payment = self._create_payment()
        verif = payment.l10n_pl_verification_id
        self.assertTrue(verif)
        self.pl_supplier.vat = '1111111111'
        payment_2 = self._create_payment()
        self.assertNotEqual(verif, payment_2.l10n_pl_verification_id)

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_no_verification_duplicated(self):
        # Create a verification for the bank account
        self._check_form_fields(self.pl_supplier_move)
        verification_start_count = self.env['l10n_pl.bank.account.verification'].search_count([])

        # Create a second bank account and trigger the verification creation
        second_bank_account = self.env['res.partner.bank'].create({
            'account_number': 'PL61109010140000071219812000',  # invalid
            'partner_id': self.pl_supplier.id,
        })
        move = self.env['account.move'].create({
            'partner_id': self.pl_supplier.id,
            'move_type': 'in_invoice',
            'invoice_date': '2026-02-16',
            'journal_id': self.company_data['default_journal_purchase'].id,
            'partner_bank_id': second_bank_account.id,  # Set second bank account for payment
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'quantity': 1.0,
                'name': 'product test sale',
                'price_unit': 16000,
            })]
        })
        move.action_post()
        moves = self.pl_supplier_move + move
        self._check_form_fields(moves, invalid_bank_accounts=second_bank_account)
        # Only 2 verifications should have been created: 1 for each bank account
        verifications = self.env['l10n_pl.bank.account.verification'].search([])
        self.assertEqual(len(verifications), verification_start_count + 1)

    def test_partner_no_vat_dont_create_multiple_verifications(self):
        """
        If a partner has no VAT, only 1 'incomplete_partner' verification should be created
        """
        self.pl_supplier.vat = False
        verification_start_count = self.env['l10n_pl.bank.account.verification'].search_count([])
        # _check_form_fields triggers the verification computation twice, but it should create only 1 verification
        self._check_form_fields(self.pl_supplier_move, incomplete_partners=self.pl_supplier)
        verification_end_count = self.env['l10n_pl.bank.account.verification'].search_count([])
        self.assertEqual(verification_end_count, verification_start_count + 1)

    def test_incomplete_partners_reuse_existing_verifications(self):
        supplier_1, _bank_account, move_1 = self._create_partner_bank_and_move(vat=False)
        supplier_2, _bank_account, move_2 = self._create_partner_bank_and_move(vat=False)
        self._check_form_fields(move_1, incomplete_partners=supplier_1)
        # supplier_1 already has a verification, only supplier_2 needs a new one
        self._check_form_fields(move_1 + move_2, incomplete_partners=supplier_1 + supplier_2)
        verifications = self.env['l10n_pl.bank.account.verification'].search([('partner_id', 'in', (supplier_1 + supplier_2).ids)])
        self.assertEqual(verifications.partner_id, supplier_1 + supplier_2)
        self.assertEqual(len(verifications), 2)

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_multiple_check_valid_and_incomplete(self):
        supplier, _bank_account, move = self._create_partner_bank_and_move(vat=False)  # no vat
        supplier2, _bank_account, move2 = self._create_partner_bank_and_move(vat='PL2222222222')  # no bank account
        moves = move + move2 + self.pl_supplier_move
        self._check_form_fields(moves, incomplete_partners=supplier + supplier2)

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_previous_verif_in_error_state_current_day(self, _make_request_not_called_patched):
        """If a previous verification in error state exists for the combination for the current day, it should be used (and no call to iap)"""
        old_verif = self.verification_sudo.create({
            'verification_status': 'error',
            'verification_request_id': False,
            'verification_timestamp': self.date,
            'verification_date': self.date.date(),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })

        payment = self._create_payment(partner=self.pl_supplier, partner_bank=self.pl_supplier_bank_account)

        self.assertEqual(payment.l10n_pl_verification_id.id, old_verif.id)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_previous_verif_in_pending_state_should_become_valid(self):
        """ Previous verification in pending state should be checked again and updated"""
        old_verif = self.verification_sudo.create({
            'verification_status': 'pending',
            'verification_request_id': False,
            'verification_timestamp': datetime(2026, 1, 30, 10, 0, 0),
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        })

        payment = self._create_payment(partner=self.pl_supplier, partner_bank=self.pl_supplier_bank_account)

        self.assertEqual(payment.l10n_pl_verification_id.id, old_verif.id)
        self.assertRecordValues(payment.l10n_pl_verification_id, [{
            'verification_status': 'valid',
            'verification_timestamp': self.date,
            'verification_request_id': 'AZERTYUIOP-01',
            'partner_bank_id': self.pl_supplier_bank_account.id,
            'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
            'partner_id': self.pl_supplier.id,
            'partner_vat': self.pl_supplier.vat,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_2_payments_same_partner_one_without_bank(self):
        payment_1 = self._create_payment(post=False)
        payment_2 = self._create_payment(amount=16000, post=False)
        payment_2.partner_bank_id = False
        payments = payment_1 + payment_2
        payments.action_post()
        self.assertRecordValues(payments.l10n_pl_verification_id, [
            {
                'verification_status': 'valid',
                'verification_timestamp': self.date,
                'verification_request_id': 'AZERTYUIOP-01',
                'partner_bank_id': self.pl_supplier_bank_account.id,
                'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
            {
                'verification_status': 'incomplete_partner',
                'verification_timestamp': self.date,
                'verification_request_id': False,
                'partner_bank_id': False,
                'partner_bank_account_number': False,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
        ])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request')
    def test_partner_with_invalid_account_number_is_incorrect_data(self, _make_request_not_called_patched):
        """A bank account that's not 26 long should produce a verification in 'incorrect_data' state (and iap not called)"""
        self.pl_supplier_bank_account.account_number = 'PL6110901014000007121981299'  # 25 chars
        self._check_form_fields(self.pl_supplier_move, wrong_format_bank_ids=self.pl_supplier_bank_account)
        _make_request_not_called_patched.assert_not_called()

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_error_response_bad_arg(self):
        """
        400 and bad_arg code: will log the error in the logger, but should not
        raise any error and should create a verification in 'error' status
        """
        partner, bank_account, _move = self._create_partner_bank_and_move('pl4444444444', account_number='61109010140000071219812879')
        payment = self._create_payment(partner=partner, partner_bank=bank_account)
        with mute_logger('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification'):
            self.assertRecordValues(payment.l10n_pl_verification_id, [{
                'verification_status': 'error',
                'verification_timestamp': self.date,
                'verification_date': self.date.date(),
                'verification_request_id': False,
                'partner_bank_id': bank_account.id,
                'partner_bank_account_number': bank_account.sanitized_account_number,
                'partner_id': partner.id,
                'partner_vat': partner.vat,
            }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_error_response_try_again(self):
        """
        400 and try_again code: will log the error in the logger, but should not
        raise any error and should create a verification in 'pending' status
        """
        partner, bank_account, _move = self._create_partner_bank_and_move('pl4444444444', account_number='61109010140000071219812899')
        payment = self._create_payment(partner=partner, partner_bank=bank_account)
        with mute_logger('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification'):
            self.assertRecordValues(payment.l10n_pl_verification_id, [{
                'verification_status': 'pending',
                'verification_timestamp': self.date,
                'verification_date': False,  # pending verifs are not dated as we should try to check them again later
                'verification_request_id': False,
                'partner_bank_id': bank_account.id,
                'partner_bank_account_number': bank_account.sanitized_account_number,
                'partner_id': partner.id,
                'partner_vat': partner.vat,
            }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_error_response_try_again_on_pending_verification(self):
        """A pending verification still failing with try_again stays pending and undated, and is reused"""
        partner, bank_account, _move = self._create_partner_bank_and_move('pl4444444444', account_number='61109010140000071219812899')
        old_verif = self.verification_sudo.create({
            'verification_status': 'pending',
            'verification_timestamp': datetime(2026, 1, 30, 10, 0, 0),
            'partner_bank_id': bank_account.id,
            'partner_bank_account_number': bank_account.sanitized_account_number,
            'partner_id': partner.id,
            'partner_vat': partner.vat,
        })
        with mute_logger('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification'):
            payment = self._create_payment(partner=partner, partner_bank=bank_account)
            self.assertEqual(payment.l10n_pl_verification_id, old_verif)
        self.assertRecordValues(old_verif, [{
            'verification_status': 'pending',
            'verification_timestamp': self.date,
            'verification_date': False,
        }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_error_response_500(self):
        """
        500: will log the error in the logger, but should not
        raise any error and should create a verification in 'error' status
        """
        partner, bank_account, _move = self._create_partner_bank_and_move('pl4444444444', account_number='99109010140000071219812879')
        payment = self._create_payment(partner=partner, partner_bank=bank_account)
        with mute_logger('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification'):
            self.assertRecordValues(payment.l10n_pl_verification_id, [{
                'verification_status': 'error',
                'verification_timestamp': self.date,
                'verification_date': self.date.date(),
                'verification_request_id': False,
                'partner_bank_id': bank_account.id,
                'partner_bank_account_number': bank_account.sanitized_account_number,
                'partner_id': partner.id,
                'partner_vat': partner.vat,
            }])

    @patch('odoo.addons.l10n_pl_bank_verification.models.bank_account_verification.BankAccountVerification._make_request', _make_request_patched)
    def test_pending_verif_cron(self):
        supplier, bank_account, _move = self._create_partner_bank_and_move('PL2222222222', '61109010140000071219812875')
        old_verifs = self.verification_sudo.create([
            {
                'verification_status': 'pending',
                'verification_request_id': False,
                'verification_timestamp': datetime(2026, 1, 30, 10, 0, 0),
                'verification_date': False,
                'partner_bank_id': self.pl_supplier_bank_account.id,
                'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
            {
                'verification_status': 'pending',
                'verification_request_id': False,
                'verification_timestamp': datetime(2026, 1, 31, 9, 59, 50),
                'verification_date': False,
                'partner_bank_id': bank_account.id,
                'partner_bank_account_number': bank_account.sanitized_account_number,
                'partner_id': supplier.id,
                'partner_vat': supplier.vat,
            },
        ])

        self.env['l10n_pl.bank.account.verification']._cron_check_pending_verification()
        self.assertRecordValues(old_verifs, [
            {
                'verification_status': 'valid',
                'verification_request_id': 'AZERTYUIOP-01',
                'verification_timestamp': self.date,  # should have been updated as last check was older than 30 seconds
                'verification_date': self.date.date(),
                'partner_bank_id': self.pl_supplier_bank_account.id,
                'partner_bank_account_number': self.pl_supplier_bank_account.sanitized_account_number,
                'partner_id': self.pl_supplier.id,
                'partner_vat': self.pl_supplier.vat,
            },
            {
                'verification_status': 'pending',
                'verification_request_id': False,
                'verification_timestamp': datetime(2026, 1, 31, 9, 59, 50),  # shouldn't have been updated as last check was done in the last 30 seconds
                'verification_date': False,
                'partner_bank_id': bank_account.id,
                'partner_bank_account_number': bank_account.sanitized_account_number,
                'partner_id': supplier.id,
                'partner_vat': supplier.vat,
            },
        ])
