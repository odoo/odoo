# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, timedelta

from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.base.tests.common import reset_apikey


@tagged('post_install', '-at_install')
class TestApiKeyRestrictions(TransactionCase):

    def test_restriction_messages_activities(self):
        """ The chatter of records hidden by an API key is hidden too. """
        user = new_test_user(self.env, 'apikey_mail_user', groups='base.group_user,base.group_partner_manager')
        partners = self.env['res.partner'].create([{'name': 'Alpha'}, {'name': 'Beta'}])
        # not notified to the user, who would then be able to read them
        admin = self.env.ref('base.user_admin')
        for partner in partners:
            partner.message_post(body='secret')
            partner.activity_schedule('mail.mail_activity_data_todo', summary='secret', user_id=admin.id)

        Apikeys = self.env['res.users.apikeys']
        key = Apikeys.with_user(user)._generate(
            'rpc', 'test', datetime.now() + timedelta(days=1),
            access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('name', '=', 'Alpha')]"}],
        )
        uid = Apikeys._check_credentials(scope='rpc', key=key)
        self.addCleanup(reset_apikey, self.env)
        env = self.env(user=uid)

        domain = [('model', '=', 'res.partner'), ('res_id', 'in', partners.ids)]
        messages = env['mail.message'].search(domain)
        self.assertTrue(messages)
        self.assertEqual(set(messages.mapped('res_id')), {partners[0].id})
        activities = env['mail.activity'].search([('res_model', '=', 'res.partner'), ('res_id', 'in', partners.ids)])
        self.assertEqual(activities.mapped('res_id'), partners[0].ids)
