# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestWebsiteForm(TransactionCase):

    def test_website_form_deleted_project(self):
        """A form linked to a deleted project must not crash on stale property_origins."""
        project = self.env['project.project'].create({
            'name': "website project",
            'task_properties_definition': [{
                'name': 'my_prop',
                'string': 'My Prop',
                'type': 'char',
            }],
        })
        origins = {'project_id': str(project.id)}

        fields = self.env['ir.model'].get_authorized_fields('project.task', origins)
        self.assertIn('my_prop', fields)  # properties branch was hit and expanded

        project.unlink()

        fields = self.env['ir.model'].get_authorized_fields('project.task', origins)
        self.assertNotIn('my_prop', fields)
