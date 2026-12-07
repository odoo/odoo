import json
from unittest.mock import patch

from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestLoadBreadcrumbs(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        model_id = cls.env['ir.model']._get_id('res.partner')

        # Create a user in order to have a fixed name in local and on the runbot
        cls.env = cls.env(user=cls.env.ref('base.user_admin'))
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Partner',
        })

        cls.window_action = cls.env['ir.actions.act_window'].create({
            'name': 'Test Partners',
            'res_model': 'res.partner',
        })

        cls.server_action_without_path = cls.env['ir.actions.server'].create({
            'name': 'Test Server Action Without Path',
            'model_id': model_id,
            'state': 'code',
            'code': """action = {
                'type': 'ir.actions.act_window',
                'name': 'Window Action From Server',
                'res_model': 'res.partner',
            }""",

        })

        cls.server_action = cls.env['ir.actions.server'].create({
            'name': 'Breadcrumb Server Action',
            'model_id': model_id,
            'state': 'code',
            'path': 'test_path',
            'code': """action = {
                'type': 'ir.actions.act_window',
                'name': 'Window Action From Server',
                'res_model': 'res.partner',
                'views': [(False, 'list')],
            }""",
        })

        cls.client_action = cls.env['ir.actions.client'].create({
            'name': 'Breadcrumb Client Action',
            'res_model': 'res.partner',
            'tag': 'account_report',
        })

        cls.server_action_with_form_view = cls.env['ir.actions.server'].create({
            'name': 'Breadcrumb Server Action With Path',
            'model_id': model_id,
            'state': 'code',
            'path': 'test_path_form_view',
            'code': """action = {
                'type': 'ir.actions.act_window',
                'name': 'Window Action From Server',
                'res_model': 'res.partner',
                'views': [(False, 'form')],
            }""",
        })

    def test_breadcrumbs_empty_action(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [],
                },
            }),
        )
        self.assertEqual(resp.json()['result'], [])

    def test_breadcrumbs_window_action(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.window_action.id,
                            'resId': None,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], 'Test Partners')

    def test_breadcrumbs_server_action_path(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.server_action_without_path.id,
                            'resId': None,
                        },
                        {
                            'action': self.server_action.id,
                            'resId': None,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['error'], 'A server action must have a path to be restored')
        self.assertEqual(resp.json()['result'][1]['display_name'], 'Window Action From Server')

    def test_breadcrumbs_client_action(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.client_action.id,
                            'resId': None,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], 'Breadcrumb Client Action')

    def test_breadcrumbs_client_action_multirecord(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.client_action.id,
                            'resId': None,
                        },
                        {
                            'action': self.client_action.id,
                            'resId': 1,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['error'], 'Client actions don\'t have multi-record views')

    def test_breadcrumbs_action_with_res_model(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.client_action.id,
                            'resId': 'new',
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], 'New')

        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.client_action.id,
                            'resId': self.partner.id,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], 'Test Partner')

    def test_breadcrumbs_server_action_without_res_model(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'action': self.server_action.id,
                            'resId': None,
                        },
                        {
                            'action': self.server_action_with_form_view.id,
                            'resId': None,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], 'Window Action From Server')
        self.assertEqual(resp.json()['result'][1]['display_name'], None)

    def test_breadcrumbs_get_model(self):
        self.authenticate("admin", "admin")

        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'resId': None,
                            'model': 'res.users',
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['error']['message'], 'Odoo Server Error')

        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'resId': self.partner.id,
                            'model': 'res.partner',
                        },
                        {
                            'resId': 'new',
                            'model': 'res.partner',
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['result'][0]['display_name'], self.partner.display_name)
        self.assertEqual(resp.json()['result'][1]['display_name'], 'New')

    def test_breadcrumbs_no_action_nor_model(self):
        self.authenticate("admin", "admin")
        resp = self.url_open(
            '/web/action/load_breadcrumbs',
            headers={'Content-Type': 'application/json'},
            data=json.dumps({
                'params': {
                    'actions': [
                        {
                            'resId': None,
                        },
                    ],
                },
            }),
        )
        self.assertEqual(resp.json()['error']['message'], 'Odoo Server Error')


@tagged('post_install', '-at_install')
class TestActionHub(HttpCase):
    """ The routes opening actions add the hub of the opened item, given by
    ``hub_view_ref`` in the context (see ``test_hub`` for the content of the
    hub).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'hub_http_user', groups='base.group_user')
        cls.partners = cls.env['res.partner'].create([{'name': 'Hub partner 1'}, {'name': 'Hub partner 2'}])
        cls.window_action = cls.env['ir.actions.act_window'].create({'name': 'Partners', 'res_model': 'res.partner'})

        def action_hub_test(self):
            return {'type': 'ir.actions.act_window', 'res_model': 'res.partner', 'views': [[False, 'list']]}

        cls.startClassPatcher(patch.object(
            cls.registry['res.partner'], 'action_hub_test', action_hub_test, create=True,
        ))
        cls.startClassPatcher(patch.object(
            cls.registry['res.partner'], 'action_hub_admin', action_hub_test, create=True,
        ))
        cls.hub_view = cls.env['ir.ui.view'].create({
            'model': 'res.partner',
            'arch': f'''
                <hub>
                    <button name="action_hub_test" type="object" string="Method"/>
                    <button name="{cls.window_action.id}" type="action" string="Action"/>
                    <button name="action_hub_admin" type="object" string="Admin" groups="base.group_system"/>
                </hub>
            ''',
        })

    def setUp(self):
        super().setUp()
        self.authenticate('hub_http_user', 'hub_http_user')

    def _call_button(self, partners, method='action_hub_test', context=None):
        if context is None:
            context = {'hub_view_ref': self.hub_view.id}
        return self.make_jsonrpc_request('/web/dataset/call_button', {
            'model': 'res.partner', 'method': method, 'args': [partners.ids], 'kwargs': {'context': context},
        })

    # a button calling an item's method on one record opens that item's hub,
    # named after the record and the item
    def test_call_button_hub(self):
        with self.assertNoLogs('odoo.addons.web.controllers.utils', 'WARNING'):
            action = self._call_button(self.partners[0])
        self.assertEqual(action['hub'], {
            'view_id': self.hub_view.id,
            'active_model': 'res.partner',
            'active_id': self.partners[0].id,
            'item_key': 'object:action_hub_test',
        })
        self.assertEqual(action['display_name'], 'Hub partner 1 - Method')

    # no hub on several records, without hub view in the context, or on an
    # item the user can't see
    def test_call_button_no_hub(self):
        self.assertNotIn('hub', self._call_button(self.partners))
        self.assertNotIn('hub', self._call_button(self.partners[0], context={}))
        self.assertNotIn('hub', self._call_button(self.partners[0], method='action_hub_admin'))

    # the hub view is given by its id or its xmlid, and must be a hub view
    def test_hub_view_ref(self):
        self.env['ir.model.data'].create({
            'module': 'web', 'name': 'test_hub_view', 'model': 'ir.ui.view', 'res_id': self.hub_view.id,
        })
        action = self._call_button(self.partners[0], context={'hub_view_ref': 'web.test_hub_view'})
        self.assertEqual(action['hub']['view_id'], self.hub_view.id)
        form_view = self.env['ir.ui.view'].create({'model': 'res.partner', 'arch': '<form/>'})
        self.assertNotIn('hub', self._call_button(self.partners[0], context={'hub_view_ref': form_view.id}))

    # loading an item's action opens its hub only when given an active record
    # of the hub's model
    def test_action_load_hub(self):
        def load(context):
            return self.make_jsonrpc_request('/web/action/load', {
                'action_id': self.window_action.id, 'context': context,
            })

        partner_id = self.partners[0].id
        context = {'hub_view_ref': self.hub_view.id, 'active_id': partner_id}
        action = load({**context, 'active_model': 'res.partner'})
        self.assertEqual(action['hub']['item_key'], f'action:{self.window_action.id}')
        # restored from the url, without active_model
        self.assertEqual(load(context)['hub']['item_key'], f'action:{self.window_action.id}')
        self.assertNotIn('hub', load({'active_id': partner_id, 'active_model': 'res.partner'}))
        self.assertNotIn('hub', load({'hub_view_ref': self.hub_view.id}))
        self.assertNotIn('hub', load({**context, 'active_model': 'res.users'}))
        missing_id = self.env['res.partner'].search([], order='id desc', limit=1).id + 1
        self.assertNotIn('hub', load({**context, 'active_id': missing_id}))
