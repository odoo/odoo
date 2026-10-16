# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
from io import BytesIO

from werkzeug.datastructures import FileStorage

from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Domain
from odoo.http import request
from odoo.tests.common import TransactionCase, new_test_user, tagged

from odoo.addons.base.tests.common import HttpCaseWithUserPortal
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.controllers.form import WebsiteForm


@tagged('post_install', '-at_install')
class TestWebsiteFormEditor(HttpCaseWithUserPortal):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.email = "info@yourcompany.example.com"
        cls.env.ref("base.user_admin").write({
            'name': "Mitchell Admin",
            'phone': "+1 555-555-5555",
        })

    def test_tour(self):
        self.start_tour(self.env['website'].get_client_action_url('/', True), 'website_form_editor_tour', login='admin', timeout=240)
        self.start_tour('/', 'website_form_editor_tour_submit')
        self.start_tour('/', 'website_form_editor_tour_results', login="admin")

    def test_website_form_contact_us_edition_with_email(self):
        self.start_tour(self.env['website'].get_client_action_url('/contactus', True), 'website_form_contactus_edition_with_email', login="admin")
        self.start_tour('/contactus', 'website_form_contactus_submit', login="portal")
        mail = self.env['mail.mail'].search([], order='id desc', limit=1)
        self.assertEqual(
            mail.email_to,
            'test@test.test',
            'The email was edited, the form should have been sent to the configured email')

    def test_website_form_contact_us_edition_no_email(self):
        self.env.company.email = 'website_form_contactus_edition_no_email@mail.com'
        self.start_tour(self.env['website'].get_client_action_url('/contactus', True), 'website_form_contactus_edition_no_email', login="admin")
        self.start_tour('/contactus', 'website_form_contactus_submit', login="portal")
        mail = self.env['mail.mail'].search([], order='id desc', limit=1)
        self.assertEqual(
            mail.email_to,
            self.env.company.email,
            'The email was not edited, the form should still have been sent to the company email')

    def test_website_form_conditional_required_checkboxes(self):
        self.start_tour(self.env['website'].get_client_action_url('/', True), 'website_form_conditional_required_checkboxes', login="admin")

    def test_contactus_form_email_stay_dynamic(self):
        # The contactus form should always be sent to the company email except
        # if the user explicitly changed it in the options.
        self.env.company.email = 'before.change@mail.com'
        self.start_tour(self.env['website'].get_client_action_url('/contactus', True), 'website_form_contactus_change_random_option', login="admin")
        self.env.company.email = 'after.change@mail.com'
        self.start_tour('/contactus', 'website_form_contactus_check_changed_email', login="portal")

    def test_website_form_editable_content(self):
        self.start_tour(self.env['website'].get_client_action_url('/', True), 'website_form_editable_content', login="admin")

    def test_website_form_special_characters(self):
        self.start_tour(self.env['website'].get_client_action_url('/', True), 'website_form_special_characters', login='admin')
        mail = self.env['mail.mail'].search([], order='id desc', limit=1)
        self.assertIn('Test1&#34;&#39;', mail.body_html, 'The single quotes and double quotes characters should be visible on the received mail')

    def test_website_form_nested_forms(self):
        self.start_tour(self.env["website"].get_client_action_url('/my/account', True), 'website_form_nested_forms', login='admin')

    def test_website_form_duplicate_field_ids(self):
        self.start_tour(self.env["website"].get_client_action_url('/', True), 'website_form_duplicate_field_ids', login='admin')


@tagged('post_install', '-at_install')
class TestWebsiteForm(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env['ir.model'].search([('model', '=', 'res.partner')])
        cls.test_field = cls.env['ir.model.fields'].create({
            'name': 'x_test_field',
            'model_id': cls.partner_model.id,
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

    def test_website_form_signature_property(self):
        self.env['properties.base.definition']._get_definition_for_property_field(
            'res.partner', 'properties',
        ).properties_definition = [{'name': 'customer_signature', 'type': 'signature'}]
        self.env['ir.model.fields'].formbuilder_whitelist('res.partner', ['properties'])

        # A signature upload is stored in its property as base64 text, not as an
        # attachment.
        signature_file = FileStorage(BytesIO(b'signature image'))
        with MockRequest(self.env):
            data = WebsiteForm().extract_data(self.partner_model.sudo(), {'customer_signature': signature_file})
        self.assertFalse(data['attachments'])
        [signature_property] = data['record']['properties']
        self.assertEqual(base64.b64decode(signature_property['value']), b'signature image')

        # An upload over the 1 MB cap is rejected.
        oversized_signature = FileStorage(BytesIO(bytes(1_000_001)))
        with self.assertRaises(ValueError):
            WebsiteForm().signature('customer_signature', oversized_signature)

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

    def test_base_definition_property_field_offered_to_designer(self):
        """
        A website designer who is not an administrator must be able to build
        a form on a model whose properties are defined in
        properties.base.definition (e.g. res.partner), as they can read
        those definitions in the backend.
        """
        self.env["properties.base.definition"]._get_definition_for_property_field(
            "res.partner", "properties",
        ).properties_definition = [{"name": "website_color", "type": "char"}]
        designer = new_test_user(
            self.env,
            login="designer_property_form",
            groups="base.group_user,website.group_website_designer",
        )

        authorized_fields = self.env["ir.model"].with_user(designer).get_authorized_fields(
            "res.partner",
            {},
        )
        self.assertIn("website_color", authorized_fields)
        self.assertEqual(authorized_fields["website_color"]["_property"]["field"], "properties")
