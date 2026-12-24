# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import TransactionCase, tagged
from odoo.tools import SQL
from odoo.tools.sql import column_exists


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nIdConfigSettings(TransactionCase):

    def setUp(self):
        super().setUp()
        if column_exists(self.env.cr, 'res_company', 'l10n_id_pajakio_enabled'):
            self.skipTest("l10n_id_pajakio is installed, there is nothing left to activate")

    def test_activate_pajakio_enables_current_company_only(self):
        company_a, company_b = self.env['res.company'].create([{'name': 'ID A'}, {'name': 'ID B'}])
        settings = self.env['res.config.settings'].with_company(company_a).create({'module_l10n_id_pajakio': True})

        settings.set_values()

        rows = self.env.execute_query(SQL(
            "SELECT id, l10n_id_pajakio_enabled FROM res_company WHERE id IN %s",
            (company_a.id, company_b.id),
        ))
        self.assertEqual(dict(rows), {company_a.id: True, company_b.id: False})

    def test_retry_activation_from_another_company(self):
        # a first attempt can leave the column behind without the module being installed
        company_a, company_b = self.env['res.company'].create([{'name': 'ID A'}, {'name': 'ID B'}])
        for company in (company_a, company_b):
            self.env['res.config.settings'].with_company(company).create({'module_l10n_id_pajakio': True}).set_values()

        rows = self.env.execute_query(SQL(
            "SELECT id, l10n_id_pajakio_enabled FROM res_company WHERE id IN %s",
            (company_a.id, company_b.id),
        ))
        self.assertEqual(dict(rows), {company_a.id: False, company_b.id: True})

    def test_pajakio_not_ticked_creates_no_column(self):
        self.env['res.config.settings'].create({'module_l10n_id_pajakio': False}).set_values()

        self.assertFalse(column_exists(self.env.cr, 'res_company', 'l10n_id_pajakio_enabled'))
