# Part of Odoo. See LICENSE file for full copyright and licensing details.
from lxml import html

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestWebsiteAuthSignupCustomFieldFlow(HttpCase):

    def setUp(self):
        super().setUp()
        self.env['res.config.settings'].create({'auth_signup_uninvited': 'b2c'}).execute()

    def test_website_auth_signup_form_fields(self):
        """ The fields added to the signup form in the editor are saved on the
        partner of the user as in the other website forms, while `auth_signup`
        still handles the signup (e.g. the redirection).
        """
        self.env.ref('website.website_signup_fields').arch = """
            <data>
                <xpath expr="//t[@t-call='auth_signup.fields']" position="after">
                    <div class="s_website_form_rows">
                        <div class="s_website_form_field">
                            <input class="s_website_form_input" name="function"/>
                        </div>
                        <div class="s_website_form_field s_website_form_custom">
                            <input class="s_website_form_input" name="Hobby"/>
                        </div>
                    </div>
                </xpath>
            </data>
        """
        self.authenticate(None, None)
        response = self.url_open('/web/signup', data={
            'csrf_token': self.csrf_token(),
            'name': 'Signup Bot',
            'login': 'signup_bot@example.com',
            'password': 'Signup-Bot-1234',
            'confirm_password': 'Signup-Bot-1234',
            'redirect': '/contactus',
            'website_signup_field_function': 'Developer',
            # A name given to several fields, as the default label of the added
            # ones, keeps all their values and files.
            'website_signup_field_Hobby': ['Chess', 'Music'],
            'website_signup_field_ref': 'Not In The Form',
        }, files={'website_signup_field_Hobby': ('notes.txt', b'Some notes', 'text/plain')})
        self.assertURLEqual(response.url, '/contactus')

        user = self.env['res.users'].search([('login', '=', 'signup_bot@example.com')])
        self.assertEqual(user.function, 'Developer', "The existing fields put in the form should be written")
        self.assertFalse(user.ref, "The fields not put in the form should never be written")
        messages = user.partner_id.message_ids
        bodies = ''.join(messages.mapped('body'))
        self.assertNotIn('Developer', bodies, "The written fields should not be logged")
        self.assertIn('Hobby : Chess,Music', bodies, "The custom fields should be logged")
        self.assertIn('notes.txt', messages.attachment_ids.mapped('name'))

    def test_website_auth_signup_edited_form_stays_live(self):
        """ The fields added in the editor are saved apart from the ones of
        `auth_signup`, which keep being rendered by it once the form is edited.
        """
        self.authenticate('admin', 'admin')
        page = html.fromstring(self.url_open('/web/signup').content)
        [rows_el] = page.xpath("//div[contains(@class, 's_website_form_rows')]")
        rows_el.append(html.fromstring(
            '<div class="s_website_form_field s_website_form_custom" data-type="char">'
            '<input class="form-control s_website_form_input" name="Hobby"/></div>',
        ))
        self.env['ir.ui.view'].with_context(website_id=self.env.ref('base.default_website').id).browse(
            int(rows_el.get('data-oe-id')),
        ).save(html.tostring(rows_el, encoding='unicode'), rows_el.get('data-oe-xpath'))
        self.assertEqual(
            self.env['ir.ui.view'].search([
                ('key', 'in', ['website.website_signup', 'website.website_signup_fields']),
                ('website_id', '!=', False),
            ]).mapped('key'),
            ['website.website_signup_fields'],
            "Only the view of the added fields should be copied for the website",
        )
        self.env['ir.ui.view'].create({
            'name': 'Signup Extension',
            'type': 'qweb',
            'inherit_id': self.env.ref('auth_signup.fields').id,
            'arch': '<xpath expr="//input[@name=\'password\']" position="after"><input name="extension_field"/></xpath>',
        })

        self.authenticate(None, None)
        page = html.fromstring(self.url_open('/web/signup?name=Live').content)
        self.assertTrue(page.xpath("//input[@name='Hobby']"), "The field added in the editor should be saved")
        self.assertEqual(page.xpath("//input[@name='name']/@value"), ['Live'])
        self.assertTrue(
            page.xpath("//input[@name='extension_field']"),
            "The views extending the fields of auth_signup should still apply",
        )
