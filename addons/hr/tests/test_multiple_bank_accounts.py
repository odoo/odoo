# Part of Odoo. See LICENSE file for full copyright and licensing details.
# Consolidated into test_bank_account_trust.py and test_hr_employee_homeworking.py.

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
@tagged('post_install', '-at_install')
class TestEmployeeBankAccount(TransactionCase):


    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.country_id = cls.env.ref('base.us')
        cls.employee = cls.env['hr.employee'].create({'name': 'Paul'})
        cls.partner = cls.employee.work_contact_id

    def _create_account(self, account_number, partner=None):
        return self.env['res.partner.bank'].create({
            'account_number': account_number,
            'partner_id': (partner or self.partner).id,
        })

    def test_wrong_iban_refused(self):
        for account_number in (
            'BE68539007547035',  # wrong check digits
            'BE6853900754703',  # wrong length
            'BE12',
        ):
            with self.subTest(account_number=account_number), \
                    self.assertRaisesRegex(ValidationError, "The bank account of an employee must be a valid IBAN."):
                self._create_account(account_number)

    def test_wrong_iban_of_another_partner_accepted(self):
        partner = self.env['res.partner'].create({'name': 'Not an employee'})
        self.assertTrue(self._create_account('BE68539007547035', partner))

    def test_edit_account_number(self):
        account = self._create_account('BE68539007547034')
        self.employee.bank_account_ids = [Command.link(account.id)]
        with self.assertRaisesRegex(ValidationError, "must be a valid IBAN"):
            account.account_number = 'BE68539007547035'

    def test_older_wrong_account_does_not_block(self):
        """Adding the right account of an employee is not blocked by the wrong one it replaces."""
        old_account = self._create_account('BE68539007547034')
        self.employee.bank_account_ids = [Command.link(old_account.id)]
        # an account entered before the check
        self.env.cr.execute("UPDATE res_partner_bank SET account_number = 'BE68539007547035' WHERE id = %s", [old_account.id])
        old_account.invalidate_recordset(['account_number'])
        new_account = self._create_account('BE71 0961 2345 6769')
        self.employee.bank_account_ids = [Command.link(new_account.id)]
        self.assertEqual(self.employee.bank_account_ids, old_account | new_account)
