# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged


@tagged('-at_install', 'post_install')
class TestWebsitePageProperties(HttpCase):

    def test_website_page_properties_common(self):
        self.start_tour(self.env["website"].get_client_action_url('/test_view'), 'website_page_properties_common', login='admin')

    def test_website_page_properties_can_publish(self):
        item_id = self.env['test.model'].search([], limit=1).ensure_one().id
        self.start_tour(self.env["website"].get_client_action_url(f'/test_website/model_item/{item_id}'), 'website_page_properties_can_publish', login='admin')

    def test_website_page_properties_website_page(self):
        # Create a website page with a different URL to be tested for dependency
        # tracking
        self.env['website.page'].create({
            'name': 'Base',
            'type': 'qweb',
            'arch': '<div><a href="/cool-page">Cool page</a></div>',
            'key': 'test.cool_page',
            'url': '/dependency_page',
            'website_id': self.env['website'].search([], limit=1).id,
        })

        self.start_tour(self.env["website"].get_client_action_url('/'), 'website_page_properties_website_page', login='admin')

    def test_website_page_properties_seo_name(self):
        record = self.env['test.model'].create({'name': 'Test Record'})
        website = self.env.ref('base.default_website')
        PageProperties = self.env['website.page.properties.base']

        # Check if a user can edit the `seo_name` of the record.
        designer = new_test_user(self.env, 'designer', groups='base.group_user,website.group_website_designer')
        properties = PageProperties.with_user(designer).create({
            'target_model_id': f'test.model,{record.id}',
            'url': f'/test_website/test-record-{record.id}',
            'website_id': website.id,
        })
        self.assertFalse(properties.can_edit_seo_name, "The user cannot modify the record")

        # Check the update of `seo_name` from the page properties.
        properties = PageProperties.create({
            'target_model_id': f'test.model,{record.id}',
            'url': f'/test_website/test-record-{record.id}',
            'website_id': website.id,
        })
        self.assertTrue(properties.can_edit_seo_name)
        self.assertFalse(properties.seo_name)
        properties.seo_name = 'My Custom Name'
        self.assertEqual(record.seo_name, 'my-custom-name', "The custom URL should be slugified")
        properties.seo_name = ''
        self.assertFalse(record.seo_name, "Emptying the custom URL should restore the default one")

        lang_fr = self.env['res.lang']._activate_lang('fr_FR')
        website.language_ids = [Command.link(lang_fr.id)]
        properties.with_context(lang='en_US').seo_name = 'english-test-record'
        properties.update_field_translations('seo_name', {'fr_FR': 'Enregistrement de Test'})

        # Check the update of the `seo_name` translation.
        self.assertEqual(record.with_context(lang='fr_FR').seo_name, 'enregistrement-de-test',
                         "The translations of the custom URL should be slugified on the record")
        self.assertEqual(record.with_context(lang='en_US').seo_name, 'english-test-record',
                         "The other languages should be kept")

        properties.with_context(lang='fr_FR').seo_name = ''
        self.assertFalse(record.with_context(lang='fr_FR').seo_name)
        self.assertEqual(record.with_context(lang='en_US').seo_name, 'english-test-record',
                         "Emptying the custom URL in a language should keep the other ones")
