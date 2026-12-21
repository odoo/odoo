# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSnippetFilterSingleRecord(HttpCase):
    """A dynamic snippet linked to a single unpublished record must render the
    record only for authorized users. This test guards against regressions that
    could make '/website/snippet/filters' leak unpublished records to guests"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        super_default_get = cls.env.registry['website.snippet.filter'].default_get

        def default_get(self, fields):
            defaults = super_default_get(self, fields)
            if 'field_names' in defaults and self.env.context.get('model') == 'test.model':
                defaults['field_names'] = 'name'
            return defaults
        # In single-record mode, the fields to show come from default_get()
        cls.classPatch(cls.env.registry['website.snippet.filter'], 'default_get', default_get)

        # The route renders only models that a snippet filter uses.
        ir_filter = cls.env['ir.filters'].create({
            'name': 'Test models',
            'model_id': 'test.model',
            'domain': '[]',
        })
        cls.env['website.snippet.filter'].create({
            'name': 'Test models',
            'filter_id': ir_filter.id,
            'field_names': 'name',
            'limit': 16,
        })
        cls.env['ir.ui.view'].create({
            'name': 'Test model single record',
            'type': 'qweb',
            'key': 'test_website.dynamic_filter_template_test_model_single',
            'arch': """
                <t>
                    <t t-foreach="records" t-as="data">
                        <div class="o_test_single_record" t-out="data['_record'].name"/>
                    </t>
                </t>
            """,
        })
        cls.unpublished_record = cls.env['test.model'].create({
            'name': 'Unpublished record',
            'is_published': False,
        })
        cls.published_record = cls.env['test.model'].create({
            'name': 'Published record',
            'is_published': True,
        })
        new_test_user(cls.env, login='employee_snippet', groups='base.group_user')

    def _fetch(self, record):
        return self.make_jsonrpc_request('/website/snippet/filters', {
            'filter_id': None,
            'template_key': 'test_website.dynamic_filter_template_test_model_single',
            'limit': 1,
            'search_domain': [],
            'res_model': 'test.model',
            'res_id': record.id,
        })

    def test_unpublished_record_not_rendered_for_public_user(self):
        self.assertEqual(self._fetch(self.unpublished_record), [])

    def test_unpublished_record_rendered_for_employee(self):
        self.authenticate('employee_snippet', 'employee_snippet')
        items = self._fetch(self.unpublished_record)
        self.assertEqual(len(items), 1)
        self.assertIn('Unpublished record', items[0])

    def test_published_record_rendered_for_public_user(self):
        items = self._fetch(self.published_record)
        self.assertEqual(len(items), 1)
        self.assertIn('Published record', items[0])
