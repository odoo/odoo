from odoo.tests import HttpCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestItEdiSettingsUi(HttpCase):

    def test_settings_update_company_tour(self):
        """ In Settings, ticking Fattura Elettronica without Fiscal Code leads to the company form """
        italy = self.env.ref('base.it')
        company = self.env.ref('base.main_company')
        company.write({
            'country_id': italy.id,
            'account_fiscal_country_id': italy.id,
            'l10n_it_codice_fiscale': False,
        })
        self.env.ref('base.user_admin').group_ids |= self.env.ref('account.group_account_manager')

        self.start_tour('/odoo/settings#account', 'l10n_it_edi_settings_update_company', login='admin')

        self.assertFalse(company.l10n_it_edi_proxy_user_id, "No proxy user can be registered without Fiscal Code")
