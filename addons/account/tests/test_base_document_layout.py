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

    def test_document_layout_keeps_company_translations(self):
        self.env['res.lang']._activate_lang('fr_FR')
        company = self.company_data['company']
        company_fr = company.with_context(lang='fr_FR')
        report_layout = self.env['report.layout'].search([], limit=1)
        DocumentLayout = self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
        )

        # The fields that are not provided still get their default
        company.write({'email': 'info@example.com', 'report_footer': False})
        DocumentLayout.create({'company_id': company.id, 'report_layout_id': report_layout.id})
        self.assertIn('info@example.com', company.report_footer or '')

        for lang in ('en_US', 'fr_FR'):
            with self.subTest(lang=lang):
                company.write({
                    'report_footer': '<p>English Footer</p>',
                    'company_details': '<p>English Details</p>',
                })
                company.update_field_translations('report_footer', {'fr_FR': {'English Footer': 'French Footer'}})
                company.update_field_translations('company_details', {'fr_FR': {'English Details': 'French Details'}})

                layout_form = Form(DocumentLayout.with_context(lang=lang))
                layout_form.report_layout_id = report_layout
                layout_form.save().document_layout_save()

                self.assertEqual(company.report_footer, '<p>English Footer</p>')
                self.assertEqual(company_fr.report_footer, '<p>French Footer</p>')
                self.assertEqual(company.company_details, '<p>English Details</p>')
                self.assertEqual(company_fr.company_details, '<p>French Details</p>')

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
