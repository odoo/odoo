from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import ValidationError
from odoo.tools import mute_logger
from unittest.mock import patch


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestStructure(TransactionCase):
    @classmethod
    def setUpClass(cls):
        def _check_vies_validity_iap(record):
            return 'valid' if record.vat == 'BE0477472701' else 'unassigned'

        super().setUpClass()
        cls.env.user.company_id.vat_check_vies = False
        cls._check_vies_validity_iap = _check_vies_validity_iap

    @mute_logger('odoo.addons.account.models.res_partner')
    def test_missing_company_country(self):
        company = self.add_company('base.test_company_template', {
            'name': 'Test Company No Country',
            'country_id': False,
            'vat_check_vies': True,
        })
        partner = self.env['res.partner'].create({
            'name': 'Customer BE',
            'country_id': self.env.ref('base.be').id,
            'vat': 'DE123456788',
            'company_id': company.id,
        })
        valid = partner._get_vat_required_valid(company=company)
        self.assertEqual(valid, True)
        partner.vat = False
        invalid = partner._get_vat_required_valid(company=company)
        self.assertEqual(invalid, False)

    @mute_logger('odoo.addons.account.models.res_partner')
    def test_parent_validation(self):
        """Test the validation with company and contact"""

        # set an invalid vat number
        self.env.user.company_id.vat_check_vies = False
        company = self.env["res.partner"].create({
            "name": "World Company",
            "country_id": self.env.ref("base.be").id,
            "vat": "ATU12345675",
        })

        # reactivate it and correct the vat number
        with patch(
            'odoo.addons.l10n_eu_account_vies.models.res_partner.ResPartner._check_vies_validity_iap',
            TestStructure._check_vies_validity_iap
        ):
            self.env.user.company_id.vat_check_vies = True
            with self.assertRaises(ValidationError):
                company.vat = "BE0987654321"  # VIES refused, don't fallback on other check
            company.vat = "BE0477472701"
            self.assertEqual(company.vies_valid, True)

    def test_no_vies_revalidation_when_creating_company_from_contact(self):
        # Test that we don't revalidate the VAT when create a company from a contact where it's already validated
        self.env.user.company_id.vat_check_vies = True
        with patch('odoo.addons.l10n_eu_account_vies.models.res_partner.ResPartner._check_vies_validity_iap', TestStructure._check_vies_validity_iap):
            partner = self.env["res.partner"].create({
                'name': 'Dummy Partner',
                'country_id': self.env.ref("base.be").id,
            })
            partner.vat = 'BE0477472701'
            self.assertEqual(partner.vies_valid, True)

        with patch('odoo.addons.l10n_eu_account_vies.models.res_partner.ResPartner._check_vies_validity_iap',
                   side_effect=Exception('should not call _check_vies_validity_iap()')):
            partner._create_parent_from_name('My Company')
            self.assertEqual(partner.vies_valid, True)
            self.assertEqual(partner.parent_id.name, 'My Company')
            self.assertEqual(partner.parent_id.vies_valid, True)

    def test_vies_valid_propagates_to_children(self):
        company = self.env['res.partner'].create({'name': 'Company', 'vat': 'BE0477472701'})
        contact = self.env['res.partner'].create({'name': 'Contact', 'parent_id': company.id})
        company.vies_valid = True
        self.assertTrue(contact.vies_valid)
