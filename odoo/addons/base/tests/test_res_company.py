# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tests import Command, TransactionCase, tagged, Form
from odoo.tools import BinaryBytes


@tagged('at_install', '-post_install')
class TestCompany(TransactionCase):

    def test_check_active(self):
        """Tests the ability to archive a company whether or not it still has active users.
        Tests an archived user in an archived company cannot be unarchived
        without changing its company to an active company."""
        company = self.env['res.company'].create({'name': 'foo'})
        user = self.env['res.users'].create({
            'name': 'foo',
            'login': 'foo',
            'company_id': company.id,
            'company_ids': company.ids,
        })

        # The company cannot be archived because it still has active users
        with self.assertRaisesRegex(ValidationError, 'The company foo cannot be archived'):
            company.action_archive()

        # The company can be archived because it has no active users
        user.action_archive()
        company.action_archive()

        # The user cannot be unarchived because it's default company is archived
        with self.assertRaisesRegex(ValidationError, 'Company foo is not in the allowed companies'):
            user.action_unarchive()

        # The user can be unarchived once we set another, active, company
        main_company = self.env.ref('base.main_company')
        user.write({
            'company_id': main_company.id,
            'company_ids': main_company.ids,
        })
        user.action_unarchive()

    def test_logo_check(self):
        """Ensure uses_default_logo is properly (re-)computed."""
        company = self.env['res.company'].create({'name': 'foo'})

        self.assertTrue(company.logo, 'Should have a default logo')
        self.assertTrue(company.uses_default_logo)
        company.partner_id.image_1920 = False
        # No logo means we fall back to another default logo for the website route -> uses_default
        self.assertTrue(company.uses_default_logo)
        company.partner_id.image_1920 = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
        self.assertFalse(company.uses_default_logo)

    def test_logo_web_svg_mimetype(self):
        """An SVG company logo is stored with the SVG mimetype."""
        company = self.env['res.company'].create({
            'name': 'foo',
            'logo': BinaryBytes(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'),
        })
        company.flush_recordset(['logo_web'])
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'res.company'),
            ('res_field', '=', 'logo_web'),
            ('res_id', '=', company.id),
        ])
        self.assertEqual(attachment.mimetype, 'image/svg+xml')

    def test_create_branch_with_default_parent_id(self):
        branch = self.env['res.company'].with_context(default_parent_id=self.env.company.id).create({'name': 'Branch Company'})
        self.assertFalse(branch.partner_id.parent_id)

    def test_correct_order_of_company(self):
        """Ensure that companies are correctly ordered in a hierarchy"""
        Company = self.env['res.company']
        main_company = self.env.ref('base.main_company')
        self.assertEqual(len(main_company), 1, "main company do not exists")

        second_company = Company.create({
            'name': main_company.name + '2',
            'sequence': main_company.sequence + 999,
        })
        companies = Company.search([('id', 'in', [main_company.id, second_company.id])])

        # If main_company will not have sequence then the child company will be before the main_company
        # If the main_company has sequence (default 10) then it will be before the child company due to order by name
        self.assertListEqual(
            companies.ids,
            [main_company.id, second_company.id],
            "Companies are not in the correct order",
        )

    def test_create_company_with_default_company_id_context(self):
        company = self.env['res.company'].with_context(default_company_id=self.env.company.id).create({'name': 'foo'})
        self.assertFalse(company.partner_id.company_id)

    def test_write_company_root_delegated_field_names(self):
        self.env['res.company'].with_context(default_parent_id=self.env.company.id).create({'name': 'foo'})
        new_currency = self.env['res.currency'].create({
            'name': 'AAA',
            'symbol': 'AAA',
            'rate_ids': [Command.create({'name': '2009-09-09', 'rate': 1})]
        })
        with patch('odoo.addons.base.models.res_company.ResCompany._get_company_root_delegated_field_names', return_value=["currency_id", "zip"]):
            self.env.company.write({'currency_id': new_currency.id, 'zip': '12345'})

    def test_name_unique_per_country(self):
        """ Companies of different countries may share a legal name; the country then tells them apart. """
        Company = self.env['res.company']
        lush_de = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.de').id})
        lush_at = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.at').id})
        lush_be = Company.create({'name': 'Lush NV', 'country_id': self.env.ref('base.be').id})
        self.assertEqual(lush_de.display_name, 'Lush GmbH (Germany)')
        self.assertEqual(lush_at.display_name, 'Lush GmbH (Austria)')
        self.assertEqual(lush_be.display_name, 'Lush NV')

        with self.assertRaisesRegex(ValidationError, 'unique per country and state'):
            Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.de').id})
        with self.assertRaisesRegex(ValidationError, 'unique per country and state'):
            lush_be.write({'name': 'Lush GmbH', 'country_id': self.env.ref('base.at').id})

    def test_name_unique_per_state(self):
        """ Companies of different states of a country may share a legal name, e.g. a company registered
        for GST in several Indian states; the state then tells them apart. """
        Company = self.env['res.company']
        india = self.env.ref('base.in')
        lush_ka = Company.create({'name': 'Lush Pvt Ltd', 'state_id': self.env.ref('base.state_in_ka').id, 'country_id': india.id})
        lush_mh = Company.create({'name': 'Lush Pvt Ltd', 'state_id': self.env.ref('base.state_in_mh').id, 'country_id': india.id})
        self.assertEqual(lush_ka.display_name, 'Lush Pvt Ltd (Karnataka)')
        self.assertEqual(lush_mh.display_name, 'Lush Pvt Ltd (Maharashtra)')

        with self.assertRaisesRegex(ValidationError, 'unique per country and state'):
            Company.create({'name': 'Lush Pvt Ltd', 'state_id': self.env.ref('base.state_in_ka').id, 'country_id': india.id})

    def test_name_shared_with_and_without_state(self):
        """ Companies sharing a name are told apart by their state, or by their country when they have none. """
        Company = self.env['res.company']
        india = self.env.ref('base.in')
        lush_ka = Company.create({'name': 'Lush', 'state_id': self.env.ref('base.state_in_ka').id, 'country_id': india.id})
        lush_in = Company.create({'name': 'Lush', 'country_id': india.id})
        lush_us = Company.create({'name': 'Lush', 'state_id': self.env.ref('base.state_us_5').id, 'country_id': self.env.ref('base.us').id})
        self.assertEqual(lush_ka.display_name, 'Lush (Karnataka)')
        self.assertEqual(lush_in.display_name, 'Lush (India)')
        self.assertEqual(lush_us.display_name, 'Lush (California)')

    def test_name_unique_without_country(self):
        """ Companies without a country still need a unique name. """
        Company = self.env['res.company']
        no_country = Company.create({'name': 'Lush'})
        self.assertEqual(no_country.display_name, 'Lush')
        with self.assertRaisesRegex(ValidationError, 'unique per country and state'):
            Company.create({'name': 'Lush'})

    def test_name_unique_archived_company(self):
        """ An archived company still takes its name in its country. """
        Company = self.env['res.company']
        lush_de = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.de').id})
        lush_at = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.at').id})
        lush_at.active = False
        with self.assertRaisesRegex(ValidationError, 'unique per country and state'):
            Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.at').id})
        lush_de.invalidate_recordset(['display_name'])
        self.assertEqual(lush_de.display_name, 'Lush GmbH (Germany)')

    def test_search_display_name_with_country(self):
        """ The display name of companies sharing a name can be searched back, e.g. when it is imported. """
        Company = self.env['res.company']
        lush_de = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.de').id})
        lush_at = Company.create({'name': 'Lush GmbH', 'country_id': self.env.ref('base.at').id})
        lush_retail = Company.create({'name': 'Lush (Retail)'})

        self.assertEqual(Company.search([('display_name', '=', 'Lush GmbH (Germany)')]), lush_de)
        self.assertEqual(Company.search([('display_name', 'in', ['Lush GmbH (Austria)'])]), lush_at)
        self.assertEqual(Company.search([('display_name', '=', 'Lush GmbH')]), lush_de + lush_at)
        self.assertEqual(Company.search([('display_name', '=', 'Lush (Retail)')]), lush_retail)
        self.assertFalse(Company.search([('display_name', '=', 'Lush GmbH (Belgium)')]))

        result = self.env['res.partner'].load(['name', 'company_id'], [['Lush employee', 'Lush GmbH (Austria)']])
        self.assertFalse(result['messages'])
        self.assertEqual(self.env['res.partner'].browse(result['ids']).company_id, lush_at)

    def test_search_display_name_with_state(self):
        """ The display name of companies sharing a name in a country can be searched back, even when the
        name of their state contains a comma. """
        Company = self.env['res.company']
        india = self.env.ref('base.in')
        lush_ka = Company.create({'name': 'Lush Pvt Ltd', 'state_id': self.env.ref('base.state_in_ka').id, 'country_id': india.id})
        lush_dn = Company.create({'name': 'Lush Pvt Ltd', 'state_id': self.env.ref('base.state_in_dn').id, 'country_id': india.id})

        self.assertEqual(Company.search([('display_name', '=', 'Lush Pvt Ltd (Karnataka)')]), lush_ka)
        self.assertEqual(Company.search([('display_name', '=', lush_dn.display_name)]), lush_dn)
        self.assertEqual(Company.search([('display_name', '=', 'Lush Pvt Ltd (India)')]), lush_ka + lush_dn)
        self.assertFalse(Company.search([('display_name', '=', 'Lush Pvt Ltd (Maharashtra)')]))

    def test_write_country_installs_l10n_modules(self):
        company = self.env['res.company'].create({'name': 'foo'})
        with patch('odoo.addons.base.models.res_company.ResCompany.install_l10n_modules', autospec=True) as install:
            company.write({'country_id': self.env.ref('base.be').id})
            install.assert_called_once_with(company)
            install.reset_mock()
            company.write({'country_id': self.env.ref('base.fr').id})
            install.assert_not_called()

    def test_parent_of_many2many_cached(self):
        Company = self.env['res.company']
        root = Company.create({'name': 'Root'})
        branch = Company.create({'name': 'Branch', 'parent_id': root.id})
        archived = Company.create({'name': 'Archived'})
        archived.active = False
        self.env.flush_all()

        Users = self.env['res.users'].with_user(self.env.ref('base.user_admin'))

        def to_sql(domain):
            # the domain is ('company_ids', 'any!', Query): compare the queries
            self.assertTrue(domain.is_condition('company_ids', operator='any!'))
            return domain.value.select()

        expected = to_sql(Domain('company_ids', 'in', [root.id, branch.id]).optimize_full(Users))
        domain = Domain('company_ids', 'parent_of', [branch.id, archived.id, 999_999_999])

        # archived and missing companies are ignored, like with a search
        self.assertEqual(to_sql(domain.optimize_full(Users)), expected)

        # with the cache warm, no query is needed
        Users.env.invalidate_all()
        Domain('company_ids', 'parent_of', [branch.id]).optimize_full(Users)
        with self.assertQueryCount(0):
            result = Domain('company_ids', 'parent_of', [branch.id]).optimize_full(Users)
        self.assertEqual(to_sql(result), expected)


class TestResCompanyForm(TransactionCase):
    def test_create_res_company(self):
        company_form = Form(self.env['res.company'])
        company_form.name = 'a company'
        company_form.save()
