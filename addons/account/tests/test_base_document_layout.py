from odoo.tests import Form, tagged
from odoo.tests.common import new_test_user

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestAccountBaseDocumentLayout(AccountTestInvoicingCommon):

    _test_user_groups = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.account_user = new_test_user(
            cls.env,
            login='account_layout_user',
            groups='account.group_account_basic',
            company_id=cls.company_data['company'].id,
        )

    def test_account_user_can_configure_document_layout(self):
        company = self.company_data['company']
        company.external_report_layout_id = False
        report_layout = self.env['report.layout'].search([], limit=1)

        layout_form = Form(self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
        ))
        layout_form.report_layout_id = report_layout
        layout_form.report_header = 'Test invoice header'
        wizard = layout_form.save()

        wizard.document_layout_save()

        self.assertEqual(company.external_report_layout_id, report_layout.view_id)
        self.assertEqual(company.report_header, '<p>Test invoice header</p>')

    def test_create_keeps_company_layout_translations(self):
        self.env['res.lang']._activate_lang('fr_FR')
        company = self.company_data['company']
        company.write({
            'report_footer': '<p>Footer text</p>',
            'company_details': '<p>Company address</p>',
        })
        company.update_field_translations('report_footer', {'fr_FR': {'Footer text': 'Pied de page'}})
        company.update_field_translations('company_details', {'fr_FR': {'Company address': 'Adresse'}})

        layout_form = Form(self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
        ))
        layout_form.save()

        company_fr = company.with_context(lang='fr_FR')
        self.assertEqual(company_fr.report_footer, '<p>Pied de page</p>')
        self.assertEqual(company_fr.company_details, '<p>Adresse</p>')

    def test_configure_later_continues_send_flow_without_configuring_layout(self):
        company = self.company_data['company']
        company.external_report_layout_id = False
        report_layout = self.env['report.layout'].search([], limit=1)
        report_action = {
            'type': 'ir.actions.report',
            'context': {},
        }

        wizard = self.env['base.document.layout'].with_user(self.account_user).with_context(
            account_document_layout_configurator=True,
            can_configure_later=True,
            report_action=report_action,
        ).create({
            'company_id': company.id,
            'report_layout_id': report_layout.id,
        })

        action = wizard.action_configure_later()

        self.assertEqual(action, report_action)
        self.assertFalse(company.external_report_layout_id)
