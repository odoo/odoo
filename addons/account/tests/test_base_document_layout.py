from odoo.exceptions import AccessError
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

    def test_document_layout_preserves_report_footer_translations(self):
        self.env['res.lang']._activate_lang('fr_FR')
        company = self.company_data['company']
        report_layout = self.env['report.layout'].search([], limit=1)
        company.with_context(lang='en_US').report_footer = '<p>default_footer</p>'
        company.update_field_translations('report_footer', {'fr_FR': {'default_footer': 'default_footer_fr'}})

        layout_form = Form(self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
            lang='en_US',
        ))
        layout_form.report_layout_id = report_layout
        wizard = layout_form.save()
        wizard.document_layout_save()

        self.assertEqual(company.with_context(lang='en_US').report_footer, '<p>default_footer</p>')
        self.assertEqual(company.with_context(lang='fr_FR').report_footer, '<p>default_footer_fr</p>')

        # Reopening and saving the wizard again must still preserve the French translation
        layout_form = Form(self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
            lang='en_US',
        ))
        layout_form.save().document_layout_save()

        self.assertEqual(company.with_context(lang='en_US').report_footer, '<p>default_footer</p>')
        self.assertEqual(company.with_context(lang='fr_FR').report_footer, '<p>default_footer_fr</p>')

    def test_account_user_can_translate_report_footer(self):
        self.env['res.lang']._activate_lang('fr_FR')
        company = self.company_data['company']
        report_layout = self.env['report.layout'].search([], limit=1)
        company.with_context(lang='en_US').report_footer = '<p>default_footer</p>'

        wizard = self.env['base.document.layout'].with_user(self.account_user).with_company(company).with_context(
            account_document_layout_configurator=True,
            lang='en_US',
        ).create({
            'company_id': company.id,
            'report_layout_id': report_layout.id,
        })

        # Mimic translation dialog RPC, which does not pass account_document_layout_configurator in context
        res = wizard.with_context(account_document_layout_configurator=False).update_field_translations(
            'report_footer',
            {'fr_FR': {'default_footer': 'default_footer_fr'}},
        )
        self.assertTrue(res)
        self.assertEqual(company.with_context(lang='fr_FR').report_footer, '<p>default_footer_fr</p>')

        # Multi-company check: account_user cannot update translations for an inaccessible company
        other_company = self.env['res.company'].create({'name': 'Other Company'})
        other_company.with_context(lang='en_US').report_footer = '<p>other_footer</p>'
        other_wizard = self.env['base.document.layout'].create({
            'company_id': other_company.id,
            'report_layout_id': report_layout.id,
        })
        with self.assertRaises(AccessError):
            other_wizard.with_user(self.account_user).update_field_translations(
                'report_footer',
                {'fr_FR': {'other_footer': 'other_footer_fr'}},
            )
