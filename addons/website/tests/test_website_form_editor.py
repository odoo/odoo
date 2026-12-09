# Part of Odoo. See LICENSE file for full copyright and licensing details.

import ast

from lxml import html

from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.http import request
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.base.tests.common import HttpCaseWithUserPortal
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.controllers.form import WebsiteForm


@tagged('post_install', '-at_install')
class TestWebsiteFormEditor(HttpCaseWithUserPortal):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.email = "info@yourcompany.example.com"

    def test_tour(self):
        self.start_tour(self.env['website'].get_client_action_url('/', True), 'website_form_editor_tour', login='admin', timeout=240)
        self.start_tour('/', 'website_form_editor_tour_submit')
        mail = self.env['mail.mail'].search([('email_to', '=', 'test@test.test')])
        self.assertEqual(len(mail), 1)
        self.assertIn('Products : Option 3', mail.body_html)
        self.assertIn('Service : Option 2', mail.body_html)
        self.assertIn('State : Option 3', mail.body_html)

    def test_contactus_form_email_stays_dynamic(self):
        # The /contactus form has no recipient of its own: the page gives it
        # the current company email, which is used unless the recipient was
        # edited in the form options (covered by the Hoot tests).
        # Logged in, as the page is cached for public visitors.
        self.authenticate('portal', 'portal')

        def contactus_form_values():
            page = html.fromstring(self.url_open('/contactus').content)
            [data_for] = page.xpath('//*[@data-for="contactus_form"]')
            self.assertEqual(page.xpath('//form[@id="contactus_form"]//input[@name="email_to"]/@value'), [])
            return ast.literal_eval(data_for.get('data-values'))

        self.env.company.email = 'before.change@mail.com'
        self.assertEqual(contactus_form_values()['email_to'], 'before.change@mail.com')
        self.env.company.email = 'after.change@mail.com'
        self.assertEqual(contactus_form_values()['email_to'], 'after.change@mail.com')


@tagged('post_install', '-at_install')
class TestWebsiteForm(TransactionCase):

    def setUp(self):
        super().setUp()
        self.partner_model = self.env['ir.model'].search([('model', '=', 'res.partner')])
        self.test_field = self.env['ir.model.fields'].create({
            'name': 'x_test_field',
            'model_id': self.partner_model.id,
            'ttype': 'char',
            'field_description': 'test',
        })

    def test_website_form_html_escaping(self):
        website = self.env.ref('base.default_website')
        WebsiteFormController = WebsiteForm()
        with MockRequest(self.env, website=website):
            WebsiteFormController.insert_record(
                request,
                self.env['ir.model'].search([('model', '=', 'mail.mail')]),
                {'email_from': 'odoobot@example.com', 'subject': 'John <b>Smith</b>', 'email_to': 'company@company.company'},
                "John <b>Smith</b>",
            )
            mail = self.env['mail.mail'].search([], order='id desc', limit=1)
            self.assertNotIn('<b>', mail.body_html, "HTML should be escaped in website form")
            self.assertIn('&lt;b&gt;', mail.body_html, "HTML should be escaped in website form (2)")

    def test_website_form_special_characters_in_field_name(self):
        website = self.env.ref('base.default_website')
        WebsiteFormController = WebsiteForm()
        with MockRequest(self.env, website=website):
            model_sudo = self.env['ir.model'].sudo().search([('model', '=', 'mail.mail')])
            data = WebsiteFormController.extract_data(model_sudo, {
                'email_from': 'odoobot@example.com',
                'subject': 'Subject',
                'email_to': 'company@company.company',
                'Test1&quot;\'': 'test1',
            })
            WebsiteFormController.insert_record(request, model_sudo, data['record'], data['custom'], data.get('meta'))
            mail = self.env['mail.mail'].search([], order='id desc', limit=1)
            self.assertIn('Test1&#34;&#39; : test1', mail.body_html, 'The single quotes and double quotes characters should be visible on the received mail')

    def test_website_form_mail_sent_to_submitted_recipient(self):
        website = self.env.ref('base.default_website')
        WebsiteFormController = WebsiteForm()
        with MockRequest(self.env, website=website):
            model_sudo = self.env['ir.model'].sudo().search([('model', '=', 'mail.mail')])
            data = WebsiteFormController.extract_data(model_sudo, {
                'email_from': 'odoobot@example.com',
                'subject': 'Subject',
                'email_to': 'test@test.test',
            })
            mail_id = WebsiteFormController.insert_record(request, model_sudo, data['record'], data['custom'], data.get('meta'))
            self.assertEqual(self.env['mail.mail'].browse(mail_id).email_to, 'test@test.test')

    def test_website_form_mail_body_holds_submitted_values(self):
        website = self.env.ref('base.default_website')
        WebsiteFormController = WebsiteForm()
        with MockRequest(self.env, website=website):
            model_sudo = self.env['ir.model'].sudo().search([('model', '=', 'mail.mail')])
            data = WebsiteFormController.extract_data(model_sudo, {
                'email_from': 'odoobot@example.com',
                'subject': 'Subject',
                'email_to': 'test@test.test',
                'body_html': 'A useless message',
                'Products': 'Xperia,Wiko Stairway',
                'Service': 'Development Service',
                'State': '44 - UK',
            })
            mail_id = WebsiteFormController.insert_record(request, model_sudo, data['record'], data['custom'], data.get('meta'))
            body = self.env['mail.mail'].browse(mail_id).body_html
            self.assertIn('A useless message', body)
            self.assertIn('Products : Xperia,Wiko Stairway', body)
            self.assertIn('Service : Development Service', body)
            self.assertIn('State : 44 - UK', body)

    def test_website_form_commit_when_creating(self):
        self.env.ref('base.model_res_partner').website_form_access = True
        self.env['ir.model.fields'].formbuilder_whitelist('res.partner', ['name'])
        WebsiteFormController = WebsiteForm()
        original_insert_record = WebsiteFormController.insert_record

        with (
            self.enter_registry_test_mode(),
            self.env.registry.cursor() as test_cr,
            MockRequest(self.env(cr=test_cr)),
        ):
            def dummy_insert_record(*args, **kwargs):
                res = original_insert_record(*args, **kwargs)
                test_cr.commit()
                return res
            WebsiteFormController.insert_record = dummy_insert_record
            request.params = {
                'model_name': 'res.partner',
                'name': 'test partner',
            }
            response = WebsiteFormController.website_form(
                **request.params,
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data.startswith(b'{"id":'))

    def test_cannot_delete_field_used_in_website_form(self):
        """
        Test that deleting a field used in a website form raises a ValidationError.
        """
        self.env['ir.ui.view'].create({
            'name': 'Test Form for Deletion Constraint',
            'type': 'qweb',
            'arch_db': f'''
                <template id="test_form_template_for_deletion">
                    <form action="/website/form/" data-model_name="res.partner">
                        <label for="my_input">Test Input</label>
                        <input type="text" name="{self.test_field.name}" id="my_input"/>
                        <button type="submit">Submit</button>
                    </form>
                </template>
            ''',
        })
        with self.assertRaises(ValidationError):
            self.test_field.unlink()
        self.assertTrue(self.test_field.exists())

    def test_can_delete_field_when_no_access_other_field(self):
        """
        Tests that a user without access to an html field checked by the website form delete hook can still delete other fields
        """
        self.test_field_2 = self.env['ir.model.fields'].create({
            'name': 'x_test_field_2',
            'model_id': self.partner_model.id,
            'ttype': 'html',
            'field_description': 'test2',
            'sanitize': False,
        })
        user = self.env['res.users'].create({
            'name': 'A User',
            'login': 'a_user',
            'email': 'a@user.com',
            'group_ids': [(6, 0, [self.env.ref('base.group_system').id])],
        })
        self.env['ir.access'].create({
            'name': 'Read Restriction',
            'model_id': self.partner_model.id,
            'operation': 'r',
            'domain': Domain.FALSE
        })
        with self.with_user(user.login):
            with self.assertRaises(AccessError):
                self.env['res.partner'].search([])
            activity_model = self.env['ir.model'].search([('model', '=', 'mail.activity')])
            other_test_field = self.env['ir.model.fields'].create({
                'name': 'x_test_field',
                'model_id': activity_model.id,
                'ttype': 'char',
                'field_description': 'test',
            })
            other_test_field.unlink()
            self.assertFalse(other_test_field.exists())

    def test_reference_field_not_offered_in_form_builder(self):
        """
        Reference-type fields have no input template in the website form
        builder, so they must not appear in the field list it offers
        """
        self.env["ir.model.fields"].create(
            {
                "name": "x_test_website_form_ref",
                "field_description": "Test Reference",
                "model_id": self.env["ir.model"]._get("res.partner").id,
                "ttype": "reference",
                "selection_ids": [(0, 0, {"value": "res.partner", "name": "Contact"})],
            },
        )

        authorized_fields = self.env["ir.model"].get_authorized_fields(
            "res.partner",
            [],
        )
        self.assertNotIn(
            "x_test_website_form_ref",
            authorized_fields,
            "Reference fields must not be offered in the website form builder.",
        )
