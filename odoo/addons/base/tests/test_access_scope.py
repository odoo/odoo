# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import datetime, timedelta

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestAccessScope(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'scope_user', groups='base.group_user,base.group_partner_manager')
        Partner = cls.env['res.partner']
        cls.alpha = Partner.create({'name': 'Alpha'})
        cls.beta = Partner.create({'name': 'Beta'})
        cls.partners = cls.alpha | cls.beta

    def test_with_and_without_group(self):
        Users = self.env['res.users'].with_user(self.user)
        self.assertFalse(Users.env.user._has_group('base.group_system'))
        admin = Users.with_group('base.group_system')
        self.assertTrue(admin.env.user._has_group('base.group_system'))
        self.assertTrue(admin.env.user._has_group('base.group_user'))
        # the original environment is untouched
        self.assertFalse(Users.env.user._has_group('base.group_system'))
        # the last call wins
        self.assertFalse(admin.without_group('base.group_system').env.user._has_group('base.group_system'))
        self.assertTrue(admin.without_group('base.group_system').with_group('base.group_system').env.user._has_group('base.group_system'))
        # removing a group removes the groups that imply it
        no_user = Users.without_group('base.group_user')
        self.assertFalse(no_user.env.user._has_group('base.group_user'))
        self.assertFalse(no_user.env.user._has_group('base.group_partner_manager'))
        # another user resets the adjustments
        other = new_test_user(self.env, 'scope_other', groups='base.group_user')
        self.assertTrue(no_user.with_user(other).env.user._has_group('base.group_user'))

    def test_group_grants_access(self):
        Config = self.env['ir.config_parameter'].with_user(self.user)
        with self.assertRaises(AccessError):
            Config.search([])
        self.env['ir.config_parameter'].sudo().set_str('scope.test', '1')
        self.assertTrue(Config.with_group('base.group_system').search([('key', '=', 'scope.test')]))

    def test_scope_only_concerns_env_user(self):
        other = new_test_user(self.env, 'scope_other2', groups='base.group_user')
        Users = self.env['res.users'].with_user(self.user).without_group('base.group_user')
        self.assertFalse(Users.env.user._has_group('base.group_user'))
        self.assertTrue(Users.browse(other.id)._has_group('base.group_user'))

    def test_rule_reads_effective_groups(self):
        group = self.env.ref('base.group_partner_manager')
        self.env['ir.access'].sudo().create({
            'name': 'only alpha without partner manager',
            'model_id': self.env['ir.model']._get('res.partner').id,
            'operation': 'r',
            'domain': f"[('name', '=', 'Alpha')] if {group.id} not in user.all_group_ids.ids else []",
        })
        domain = [('id', 'in', self.partners.ids)]
        Partner = self.env['res.partner'].with_user(self.user)
        self.assertEqual(Partner.search(domain), self.partners)
        self.assertEqual(Partner.without_group(group).search(domain), self.alpha)
        # the membership is unchanged
        self.assertIn(group, Partner.without_group(group).env.user.all_group_ids)
        self.assertEqual(Partner.search(domain), self.partners)

    def test_without_group_removes_access(self):
        Partner = self.env['res.partner'].with_user(self.user)
        self.assertTrue(Partner.search([('id', 'in', self.partners.ids)]))
        with self.assertRaises(AccessError):
            Partner.without_group('base.group_user').create({'name': 'x'})

    def test_with_restriction(self):
        Partner = self.env['res.partner'].with_user(self.user)
        domain = [('id', 'in', self.partners.ids)]
        self.assertEqual(Partner.search(domain), self.partners)
        restricted = Partner.with_restriction([('res.partner', 'r', [('name', '=', 'Alpha')])])
        self.assertEqual(restricted.search(domain), self.alpha)
        # only the given operations are restricted
        self.assertEqual(
            restricted.with_restriction([('res.partner', 'u', [('name', '=', 'Beta')])]).search(domain), self.alpha,
        )
        beta = self.beta.with_user(self.user).with_restriction([('res.partner', 'u', [('name', '=', 'Alpha')])])
        with self.assertRaises(AccessError):
            beta.write({'comment': 'x'})
        self.alpha.with_env(beta.env).write({'comment': 'x'})
        # the restrictions are cumulated
        both = restricted.with_restriction([('res.partner', 'r', [('name', '=', 'Beta')])])
        self.assertFalse(both.search(domain))
        with self.assertRaises(ValueError):
            Partner.with_restriction([('res.partner', 'x', [])])
        with self.assertRaises(TypeError):
            Partner.with_restriction([('res.partner', 'r', "[('name', '=', 'Alpha')]")])
        with self.assertRaises(ValueError):
            Partner.without_group('base.group_sytem')

    def test_bypass(self):
        access = self.env['ir.access'].sudo().create({
            'name': 'only alpha', 'model_id': self.env['ir.model']._get('res.partner').id,
            'operation': 'r', 'domain': "[('name', '=', 'Alpha')]",
        })
        domain = [('id', 'in', self.partners.ids)]
        Partner = self.env['res.partner'].with_user(self.user)
        self.assertEqual(Partner.search(domain), self.alpha)
        self.assertEqual(Partner.bypass(access).search(domain), self.partners)
        self.assertEqual(Partner.bypass(access.id).search(domain), self.partners)
        permission = self.env['ir.access'].sudo().search([('group_id', '!=', False)], limit=1)
        with self.assertRaises(ValueError):
            Partner.bypass(permission)


@tagged('post_install', '-at_install')
class TestApiKeyScope(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'scope_key_user', groups='base.group_user,base.group_partner_manager,base.group_system')
        cls.alpha = cls.env['res.partner'].create({'name': 'Alpha'})
        cls.beta = cls.env['res.partner'].create({'name': 'Beta'})
        cls.tomorrow = datetime.now() + timedelta(days=1)

    def _env_of(self, key):
        Apikeys = self.env['res.users.apikeys']
        uid, apikey_id = Apikeys._authenticate(scope='rpc', key=key)
        self.assertEqual(uid, self.user.id)
        return self.env(user=uid, access_scope=Apikeys._get_access_scope(apikey_id))

    def _env_of_last(self):
        key = self.env['res.users.apikeys'].sudo().search([('user_id', '=', self.user.id)], order='id desc', limit=1)
        return self.env(user=self.user, access_scope=self.env['res.users.apikeys']._get_access_scope(key.id))

    def _generate(self, env=None, **kwargs):
        env = env or self.env(user=self.user)
        return env['res.users.apikeys']._generate('rpc', 'test', self.tomorrow, **kwargs)

    def test_unrestricted(self):
        env = self._env_of(self._generate())
        self.assertFalse(env.access_scope)
        self.assertTrue(env.user._has_group('base.group_system'))

    def test_groups_and_restrictions(self):
        key = self._generate(
            group_ids=self.env.ref('base.group_user').ids,
            access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('name', '=', 'Alpha')]"}],
        )
        env = self._env_of(key)
        self.assertFalse(env.user._has_group('base.group_system'))
        self.assertTrue(env.user._has_group('base.group_user'))
        self.assertEqual(env['res.partner'].search([('id', 'in', (self.alpha | self.beta).ids)]), self.alpha)
        with self.assertRaises(AccessError):
            env['ir.model'].search([], limit=1)

    def test_groups_must_be_subset(self):
        user = new_test_user(self.env, 'scope_plain', groups='base.group_user')
        with self.assertRaises(ValidationError):
            self._generate(self.env(user=user), group_ids=self.env.ref('base.group_system').ids)

    def test_invalid_restriction(self):
        for domain in ("[('parent_id.name', '=', 'x')]", "[('name', '=', __import__('os'))]"):
            with self.assertRaises(ValidationError):
                self._generate(access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': domain}])

    def test_child_key_inherits(self):
        env = self._env_of(self._generate(
            group_ids=self.env.ref('base.group_user').ids,
            access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('name', '=', 'Alpha')]"}],
        ))
        child = self._env_of(self._generate(env))
        self.assertFalse(child.user._has_group('base.group_system'))
        self.assertEqual(child['res.partner'].search([('id', 'in', (self.alpha | self.beta).ids)]), self.alpha)
        with self.assertRaises(ValidationError):
            self._generate(env, group_ids=self.env.ref('base.group_system').ids)

    def test_unknown_or_limited_key_for_uid_only_callers(self):
        key = self._generate(group_ids=self.env.ref('base.group_user').ids)
        self.assertFalse(self.env['res.users.apikeys']._check_credentials(scope='rpc', key=key))
        self.assertFalse(self.env['res.users.apikeys']._check_credentials(scope='rpc', key=self._generate(
            access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': '[]'}],
        )))
        self.assertEqual(self.env['res.users.apikeys']._check_credentials(scope='rpc', key=self._generate()), self.user.id)

    def test_deleting_the_group_keeps_the_key_limited(self):
        group = self.env['res.groups'].create({'name': 'Temporary', 'implied_ids': [(6, 0, self.env.ref('base.group_user').ids)]})
        self.user.group_ids += group
        env = self._env_of(self._generate(group_ids=group.ids))
        self.assertTrue(env.user._has_group('base.group_user'))
        group.unlink()
        env = self._env_of_last()
        self.assertFalse(env.user._has_group('base.group_system'))

    def test_child_key_without_groups_is_limited(self):
        env = self.env['res.users'].with_user(self.user).without_group(*self.env['res.groups'].search([]).ids).env
        child = self._env_of(self._generate(env))
        self.assertFalse(child.user._has_group('base.group_system'))

    def test_relational_restriction_needs_ids(self):
        with self.assertRaises(ValidationError):
            self._generate(access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('parent_id', 'ilike', 'x')]"}])
        self._generate(access_vals_list=[{'model': 'res.partner', 'operation': 'r', 'domain': "[('parent_id', '=', False)]"}])
