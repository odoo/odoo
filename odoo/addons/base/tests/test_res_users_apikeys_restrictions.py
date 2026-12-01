# Part of Odoo. See LICENSE file for full copyright and licensing details.
from contextlib import contextmanager
from datetime import datetime, timedelta

from odoo.exceptions import AccessDenied, AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.base.models.res_users import INDEX_SIZE
from odoo.addons.base.tests.common import reset_apikey


@tagged('post_install', '-at_install')
class TestApiKeysRestrictions(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(
            cls.env, 'apikey_user', groups='base.group_user,base.group_partner_manager,base.group_system',
            password='apikey-user-password',
        )
        cls.tomorrow = datetime.now() + timedelta(days=1)
        Partner = cls.env['res.partner']
        cls.alpha = Partner.create({'name': 'Alpha'})
        cls.beta = Partner.create({'name': 'Beta'})
        cls.child = Partner.create({'name': 'Child', 'parent_id': cls.beta.id})
        cls.gamma = Partner.create({'name': 'Gamma', 'parent_id': cls.alpha.id})
        cls.partners = cls.alpha | cls.beta | cls.child | cls.gamma

    def setUp(self):
        super().setUp()
        # checking a key authenticates the transaction, which is shared by the
        # tests
        self.addCleanup(reset_apikey, self.env)

    def _generate(self, user=None, **kwargs):
        Apikeys = self.env['res.users.apikeys'].with_user(user or self.user)
        return Apikeys._generate('rpc', 'test', self.tomorrow, **kwargs)

    def _get_apikey(self, key):
        return self.env['res.users.apikeys'].search([('index', '=', key[:INDEX_SIZE])])

    def _restriction(self, model_name, operation, domain):
        return {'model': model_name, 'operation': operation, 'domain': domain}

    @contextmanager
    def _authenticate(self, key):
        """ Simulate a request authenticated with the given key, and return its environment. """
        uid = self.env['res.users.apikeys']._check_credentials(scope='rpc', key=key)
        try:
            yield self.env(user=uid)
        finally:
            reset_apikey(self.env)

    def test_no_restriction(self):
        key = self._generate()
        with self._authenticate(key) as env:
            # the key has the access rights of its user
            self.assertEqual(env.apikey_id, self._get_apikey(key).id)
            self.assertTrue(env.user.has_group('base.group_system'))
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.partners)

    def test_groups(self):
        key = self._generate(group_ids=self.env.ref('base.group_user').ids)
        self.assertEqual(self._get_apikey(key).group_ids, self.env.ref('base.group_user'))

        with self._authenticate(key) as env:
            self.assertTrue(env.user.has_group('base.group_user'))
            self.assertFalse(env.user.has_group('base.group_system'))
            self.assertFalse(env.user.has_group('base.group_partner_manager'))
            # model ir.model is only accessible to group_erp_manager
            self.assertFalse(env['ir.model'].has_access('read'))
            with self.assertRaises(AccessError):
                env['ir.model'].search([], limit=1)
            # fields restricted to other groups are not accessible
            MailServer = env['ir.mail_server']
            self.assertFalse(MailServer.has_field_access(MailServer._fields['smtp_pass'], 'read'))

        # the user is not restricted without the key
        user = self.user.with_user(self.user)
        self.assertTrue(user.has_group('base.group_system'))
        self.assertTrue(user.env['ir.model'].search([], limit=1))

    def test_groups_implied(self):
        # group_system implies group_erp_manager, which grants access to ir.model
        key = self._generate(group_ids=self.env.ref('base.group_system').ids)
        with self._authenticate(key) as env:
            self.assertTrue(env.user.has_group('base.group_erp_manager'))
            self.assertTrue(env['ir.model'].search([], limit=1))

    def test_groups_follow_user(self):
        # a group taken from the user is taken from the key, too
        group_system = self.env.ref('base.group_system')
        key = self._generate(group_ids=group_system.ids)
        with self._authenticate(key) as env:
            self.assertTrue(env.user.has_group('base.group_system'))
        self.user.write({'group_ids': [Command.unlink(group_system.id)]})
        with self._authenticate(key) as env:
            self.assertFalse(env.user.has_group('base.group_system'))
            self.assertFalse(env['ir.model'].has_access('read'))

    def test_groups_subset(self):
        user = new_test_user(self.env, 'apikey_user_2', groups='base.group_user')
        with self.assertRaises(ValidationError):
            self._generate(user, group_ids=self.env.ref('base.group_system').ids)

    def test_groups_server_action(self):
        action = self.env['ir.actions.server'].create({
            'name': 'Admin action',
            'model_id': self.env['ir.model']._get_id('res.partner'),
            'state': 'code',
            'code': "",
            'group_ids': self.env.ref('base.group_system').ids,
        })
        key = self._generate(group_ids=self.env.ref('base.group_user').ids)
        with self._authenticate(key) as env, self.assertRaises(AccessError):
            action.with_env(env).run()

    def test_restriction_search(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', 'in', ('Alpha', 'Child'))]"),
        ])
        self.assertEqual(len(self._get_apikey(key).access_ids), 1)

        with self._authenticate(key) as env:
            Partner = env['res.partner']
            self.assertEqual(Partner.search([('id', 'in', self.partners.ids)]), self.alpha | self.child)
            self.assertEqual(Partner.search_count([('id', 'in', self.partners.ids)]), 2)

        # the user is not restricted without the key
        Partner = self.env['res.partner'].with_user(self.user)
        self.assertEqual(Partner.search([('id', 'in', self.partners.ids)]), self.partners)

    def test_restriction_records(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', 'in', ('Alpha', 'Child'))]"),
        ])
        with self._authenticate(key) as env:
            alpha, beta, _child, _gamma = self.partners.with_env(env)
            self.assertTrue(alpha.has_access('read'))
            self.assertFalse(beta.has_access('read'))
            self.assertEqual((alpha + beta)._filtered_access('read'), alpha)
            with self.assertRaises(AccessError):
                beta.check_access('read')
            with self.assertRaises(AccessError):
                beta.read(['name'])
            # the restriction only applies to read
            self.assertTrue(beta.has_access('write'))

    def test_restriction_of_user(self):
        # a new restriction of the user also limits the key, on top of its own
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', 'in', ('Alpha', 'Child'))]"),
        ])
        self.env['ir.access'].create({
            'name': 'No Child',
            'model_id': self.env['ir.model']._get_id('res.partner'),
            'operation': 'r',
            'domain': "[('name', '!=', 'Child')]",
        })
        with self._authenticate(key) as env:
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.alpha)
        Partner = self.env['res.partner'].with_user(self.user)
        self.assertEqual(Partner.search([('id', 'in', self.partners.ids)]), self.partners - self.child)

    def test_restriction_x2many(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', 'in', ('Alpha', 'Child'))]"),
        ])
        with self._authenticate(key) as env:
            # inaccessible x2many values are hidden
            self.assertFalse(self.alpha.with_env(env).child_ids)
        self.assertEqual(self.alpha.with_user(self.user).child_ids, self.gamma)

    def test_restriction_access_operator(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', 'in', ('Alpha', 'Child'))]"),
        ])
        with self._authenticate(key) as env:
            # Child is readable, but its parent Beta is not
            self.assertFalse(env['res.partner'].search([
                ('id', 'in', self.partners.ids), ('parent_id', 'access', 'read'),
            ]))

    def test_restriction_create_unlink(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'cd', "[('name', '=', 'Alpha')]"),
        ])
        with self._authenticate(key) as env:
            Partner = env['res.partner']
            self.assertTrue(Partner.create({'name': 'Alpha'}))
            with self.assertRaises(AccessError):
                Partner.create({'name': 'Delta'})
            with self.assertRaises(AccessError):
                self.beta.with_env(env).unlink()

    def test_restriction_attachments(self):
        attachments = self.env['ir.attachment'].create([
            {'name': 'alpha.txt', 'res_model': 'res.partner', 'res_id': self.alpha.id, 'raw': b'alpha'},
            {'name': 'beta.txt', 'res_model': 'res.partner', 'res_id': self.beta.id, 'raw': b'beta'},
        ])
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'ru', "[('name', '=', 'Alpha')]"),
        ])
        with self._authenticate(key) as env:
            alpha_attachment, beta_attachment = attachments.with_env(env)
            self.assertEqual(env['ir.attachment'].search([('id', 'in', attachments.ids)]), alpha_attachment)
            self.assertTrue(alpha_attachment.has_access('read'))
            self.assertFalse(beta_attachment.has_access('read'))
            self.assertTrue(alpha_attachment.has_access('write'))
            self.assertFalse(beta_attachment.has_access('write'))

    def test_restriction_inherits(self):
        # res.users inherits res.partner: restrictions on partners apply to users
        user_partner = self.user.partner_id
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', f"[('id', '!=', {user_partner.id})]"),
        ])
        with self._authenticate(key) as env:
            self.assertFalse(self.user.with_env(env).has_access('read'))
            self.assertFalse(env['res.users'].search([('id', '=', self.user.id)]))

    def test_restriction_only_applies_to_key_user(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        other = new_test_user(self.env, 'apikey_user_other', groups='base.group_user')
        with self._authenticate(key):
            Partner = self.env['res.partner'].with_user(other)
            self.assertEqual(Partner.search([('id', 'in', self.partners.ids)]), self.partners)

    def test_key_follows_new_cursor(self):
        # the key also limits the work done with another cursor
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        with self._authenticate(key) as env, self.registry.cursor(readonly=True) as cr:
            self.assertEqual(env(cr=cr).apikey_id, self._get_apikey(key).id)

    def test_check_uid_passwd(self):
        # RPC calls are authenticated with _check_uid_passwd(), which is cached:
        # the transaction is authenticated with the key, with or without cache
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        env = self.env(user=self.user)
        for _i in range(2):
            self.env['res.users']._check_uid_passwd(self.user.id, key)
            self.assertEqual(env.apikey_id, self._get_apikey(key).id)
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.alpha)
            reset_apikey(self.env)
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.partners)

    def test_key_cannot_change(self):
        # once the transaction is authenticated with a key, it can only be
        # authenticated again with the same key, e.g. when a request is retried
        self.env['ir.config_parameter'].set_bool('base.enable_programmatic_api_keys', True)
        restricted_key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        key = self._generate()
        Apikeys = self.env['res.users.apikeys']
        Users = self.env['res.users']
        with self._authenticate(restricted_key) as env:
            Apikeys._check_credentials(scope='rpc', key=restricted_key)
            Users._check_uid_passwd(self.user.id, restricted_key)
            with self.assertRaises(AccessDenied):
                Apikeys._check_credentials(scope='rpc', key=key)
            with self.assertRaises(AccessDenied):
                Users._check_uid_passwd(self.user.id, key)
            with self.assertRaises(AccessDenied):
                Users._check_uid_passwd(self.user.id, 'apikey-user-password')
            with self.assertRaises(AccessDenied):
                Apikeys.with_user(self.user).generate(key, 'rpc', 'other', self.tomorrow)
            self.assertEqual(env.apikey_id, self._get_apikey(restricted_key).id)
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.alpha)

        # the cache of _check_uid_passwd() does not depend on the key of the
        # transaction
        Users._check_uid_passwd(self.user.id, 'apikey-user-password')
        self.assertIsNone(self.env(user=self.user).apikey_id)
        Users._check_uid_passwd(self.user.id, key)
        self.assertEqual(self.env(user=self.user).apikey_id, self._get_apikey(key).id)

    def test_key_of_other_user(self):
        # the transaction cannot be authenticated with the key of another user,
        # who can still be used without key
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        other = new_test_user(self.env, 'apikey_user_other', groups='base.group_user,base.group_partner_manager')
        other_key = self._generate(user=other)
        with self._authenticate(key) as env:
            with self.assertRaises(AccessDenied):
                self.env['res.users.apikeys']._check_credentials(scope='rpc', key=other_key)
            self.assertEqual(env.apikey_id, self._get_apikey(key).id)
            self.assertEqual(env['res.partner'].search([('id', 'in', self.partners.ids)]), self.alpha)
            other_env = env(user=other)
            self.assertIsNone(other_env.apikey_id)
            self.assertEqual(other_env['res.partner'].search([('id', 'in', self.partners.ids)]), self.partners)

    def test_restriction_domain_no_code(self):
        # restriction domains are evaluated as superuser: they must not run code
        user = new_test_user(self.env, 'apikey_user_2', groups='base.group_user')
        group_system = self.env.ref('base.group_system')
        payload = f"[('id', '>', 0)] if user.write({{'group_ids': [(4, {group_system.id})]}}) else []"
        with self.assertRaises(ValidationError):
            self._generate(user, access_vals_list=[self._restriction('res.partner', 'r', payload)])
        self.assertNotIn(group_system, user.all_group_ids)
        with self.assertRaises(ValidationError):
            self._generate(user, access_vals_list=[self._restriction('res.partner', 'r', "[('id', '=', user.id)]")])

    def test_restriction_domain_own_fields(self):
        # restriction domains are evaluated as superuser: they must not depend
        # on related records the user may not read
        for domain in (
            "[('parent_id.comment', 'ilike', 'secret')]",
            "[('parent_id', 'any', [('comment', 'ilike', 'secret')])]",
            "[('child_ids', '!=', False)]",
            "[('id', 'child_of', 1)]",
            "[('display_name', '=', 'Alpha')]",
        ):
            with self.subTest(domain=domain), self.assertRaises(ValidationError):
                self._generate(access_vals_list=[self._restriction('res.partner', 'r', domain)])

    def test_restriction_domain_field_access(self):
        # fields restricted to some groups can only be used by users of these groups
        user = new_test_user(self.env, 'apikey_user_2', groups='base.group_user')
        restriction = self._restriction('ir.actions.server', 'r', "[('code', 'ilike', 'password')]")
        with self.assertRaises(ValidationError):
            self._generate(user, access_vals_list=[restriction])
        self.assertTrue(self._generate(access_vals_list=[restriction]))

    def test_restrictions_are_readonly(self):
        key = self._generate(access_vals_list=[
            self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]"),
        ])
        restriction = self._get_apikey(key).access_ids
        # not even an administrator can modify them, with or without the key
        with self.assertRaises(AccessError):
            restriction.with_user(self.user).unlink()
        with self._authenticate(key) as env:
            with self.assertRaises(AccessError):
                restriction.with_env(env).unlink()
            with self.assertRaises(AccessError):
                restriction.with_env(env).domain = "[]"
            with self.assertRaises(AccessError):
                env['res.users.apikeys.access'].create({
                    'apikey_id': restriction.apikey_id.id,
                    'model': restriction.model,
                    'operation': 'r',
                })

    def test_generate_with_key_inherits_restrictions(self):
        key = self._generate(
            group_ids=(self.env.ref('base.group_user') | self.env.ref('base.group_partner_manager')).ids,
            access_vals_list=[self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]")],
        )
        with self._authenticate(key) as env:
            new_key = env['res.users.apikeys']._generate('rpc', 'test', self.tomorrow)
            # a group outside of the key's groups is refused
            with self.assertRaises(ValidationError):
                env['res.users.apikeys']._generate(
                    'rpc', 'test', self.tomorrow, group_ids=self.env.ref('base.group_system').ids)
        self.assertSameRestrictions(self._get_apikey(new_key), self._get_apikey(key))

    def test_programmatic_generate_inherits_restrictions(self):
        # the provided key authenticates the transaction: the new key inherits
        # its restrictions
        self.env['ir.config_parameter'].set_bool('base.enable_programmatic_api_keys', True)
        key = self._generate(
            group_ids=self.env.ref('base.group_user').ids,
            access_vals_list=[self._restriction('res.partner', 'r', "[('name', '=', 'Alpha')]")],
        )
        Apikeys = self.env['res.users.apikeys'].with_user(self.user)
        new_key = Apikeys.generate(key, 'rpc', 'renewed', self.tomorrow)
        self.assertSameRestrictions(self._get_apikey(new_key), self._get_apikey(key))

    def assertSameRestrictions(self, apikey, expected):
        self.assertEqual(apikey.group_ids, expected.group_ids)
        self.assertEqual(
            apikey.access_ids.mapped(lambda a: (a.model, a.operation, a.domain)),
            expected.access_ids.mapped(lambda a: (a.model, a.operation, a.domain)),
        )

    def test_remove_key_deletes_restrictions(self):
        key = self._generate(
            group_ids=self.env.ref('base.group_user').ids,
            access_vals_list=[self._restriction('res.partner', 'r', "[]")],
        )
        apikey = self._get_apikey(key)
        restriction = apikey.access_ids
        apikey._remove()
        self.assertFalse(restriction.exists())

    def test_wizard(self):
        user = new_test_user(self.env, 'apikey_user_2', groups='base.group_user')
        Description = self.env['res.users.apikeys.description'].with_user(user)
        models = dict(Description.access_ids._selection_model())
        self.assertIn('res.partner', models)
        self.assertNotIn('ir.model', models)  # not readable by the user

        description = Description.create({
            'name': 'test',
            'group_ids': self.env.ref('base.group_user').ids,
            'access_ids': [Command.create(
                {'model': 'res.partner', 'for_create': False, 'for_unlink': False, 'domain': "[('name', '=', 'Alpha')]"},
            )],
        })
        self.assertEqual(
            description.access_ids._get_access_values(),
            {'model': 'res.partner', 'operation': 'ru', 'domain': "[('name', '=', 'Alpha')]"},
        )
        no_operation = description.access_ids.create({
            'description_id': description.id, 'model': 'res.partner',
            'for_create': False, 'for_read': False, 'for_write': False, 'for_unlink': False,
        })
        with self.assertRaises(UserError):
            no_operation._get_access_values()
