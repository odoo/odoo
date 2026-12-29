# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import xmlrpc.client
from datetime import datetime, timedelta

from odoo.tests import common, new_test_user, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestApiKeyRestrictions(common.HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'apikey_rpc_user', groups='base.group_user,base.group_partner_manager,base.group_system')
        cls.partners = cls.env['res.partner'].create([{'name': 'Alpha'}, {'name': 'Beta'}])
        cls.key = cls.env['res.users.apikeys'].with_user(cls.user)._generate(
            'rpc', 'test', datetime.now() + timedelta(days=1),
            group_ids=cls.env.ref('base.group_user').ids,
            access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('name', '=', 'Alpha')]"}],
        )

    @mute_logger('odoo.addons.rpc.controllers.xmlrpc')
    def test_xmlrpc(self):
        def execute(model, method, *args, **kwargs):
            return self.xmlrpc_object.execute_kw(
                common.get_db_name(), self.user.id, self.key, model, method, args, kwargs,
            )

        self.assertEqual(execute('res.partner', 'search', [('id', 'in', self.partners.ids)]), self.partners[0].ids)
        self.assertFalse(execute('res.users', 'has_group', [self.user.id], 'base.group_system'))
        with mute_logger('odoo.http'), self.assertRaises(xmlrpc.client.Fault):
            execute('ir.model', 'search', [], limit=1)

    def test_json2(self):
        def execute(model, method, **params):
            return self.url_open(
                f'/json/2/{model}/{method}',
                data=json.dumps(params),
                headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {self.key}'},
            )

        res = execute('res.partner', 'search', domain=[('id', 'in', self.partners.ids)])
        self.assertEqual(res.json(), self.partners[0].ids)
        res = execute('res.users', 'has_group', ids=[self.user.id], group_ext_id='base.group_system')
        self.assertIs(res.json(), False)
        with mute_logger('odoo.http'):
            res = execute('ir.model', 'search', domain=[], limit=1)
        self.assertEqual(res.status_code, 403)
