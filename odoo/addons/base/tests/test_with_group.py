# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta

from odoo import SUPERUSER_ID, Command
from odoo.exceptions import AccessError, ValidationError
from odoo.orm.environments import NO_ACCESS_SCOPE
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import mute_logger


class TestWithGroup(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'scope_user', groups='base.group_user')
        cls.manager = new_test_user(cls.env, 'scope_manager', groups='base.group_erp_manager')
        cls.group_user = cls.env.ref('base.group_user')
        cls.group_erp_manager = cls.env.ref('base.group_erp_manager')

    def test_with_group(self):
        groups = self.env['res.groups'].with_user(self.user)
        self.assertFalse(groups.has_access('write'))
        self.assertFalse(self.user.with_user(self.user).has_group('base.group_erp_manager'))

        scoped = groups.with_group('base.group_erp_manager')
        self.assertTrue(scoped.has_access('write'))
        self.assertTrue(scoped.env.user.has_group('base.group_erp_manager'))
        self.assertTrue(scoped.env.user.has_group('base.group_user'))
        # the membership of the user is unchanged
        self.assertNotIn(self.group_erp_manager, scoped.env.user.all_group_ids)
        self.assertFalse(groups.has_access('write'))

        # groups are given by external id, id or record, with the groups they imply
        for group in ('base.group_system', self.env.ref('base.group_system').id, self.env.ref('base.group_system')):
            env = groups.with_group(group).env
            self.assertTrue(env.user.has_group('base.group_system'))
            self.assertTrue(env.user.has_group('base.group_erp_manager'))

    def test_exclusive(self):
        groups = self.env['res.groups'].with_user(self.manager)
        self.assertTrue(groups.has_access('write'))

        scoped = groups.with_group('base.group_user', exclusive=True)
        self.assertFalse(scoped.has_access('write'))
        self.assertTrue(scoped.has_access('read'))
        self.assertFalse(scoped.env.user.has_group('base.group_erp_manager'))
        self.assertTrue(scoped.env.user.has_group('base.group_user'))
        self.assertIn(self.group_erp_manager, scoped.env.user.all_group_ids)
        with self.assertRaises(AccessError):
            scoped.check_access('write')

        # the user type can change, as long as there is only one
        portal = groups.with_group('base.group_portal', exclusive=True)
        self.assertTrue(portal.env.user._is_portal())
        self.assertFalse(portal.env.user._is_internal())

        # no group at all
        self.assertEqual(groups.with_group(exclusive=True).env.user._get_group_ids(), ())

    def test_combine(self):
        records = self.env['res.groups'].with_user(self.user)
        self.assertFalse(records.env.user._has_group('base.group_multi_company'))
        env = records.with_group('base.group_erp_manager').with_group('base.group_multi_company').env
        self.assertTrue(env.user._has_group('base.group_erp_manager'))
        self.assertTrue(env.user._has_group('base.group_multi_company'))

        # an exclusive scope replaces the previous one
        env = records.with_group('base.group_erp_manager').with_group('base.group_user', exclusive=True).env
        self.assertFalse(env.user._has_group('base.group_erp_manager'))

        # and further groups come on top of it
        env = records.with_group('base.group_user', exclusive=True).with_group('base.group_multi_company').env
        self.assertTrue(env.user._has_group('base.group_multi_company'))
        self.assertFalse(env.user._has_group('base.group_erp_manager'))

        # same adjustments, same environment
        self.assertIs(records.with_group('base.group_erp_manager').env, records.with_group('base.group_erp_manager').env)

    def test_invalid(self):
        records = self.env['res.groups'].with_user(self.user)
        with self.assertRaises(ValueError):
            records.with_group('base.group_does_not_exist')
        with self.assertRaises(ValueError):
            records.with_group('base.group_portal')
        with self.assertRaises(TypeError):
            records.with_group(self.user)
        # the universal set of the group definitions is not a group
        with self.assertRaises(ValueError):
            records.with_group('*')
        # True is an int, but not a group id
        for value in (True, False, None, 1.0, ['base.group_user'], self.group_user.ids):
            with self.subTest(value=value), self.assertRaises(TypeError):
                records.with_group(value)

    def test_superuser(self):
        """ The superuser is always in superuser mode: an exclusive scope does
        not limit its access, which is logged. """
        groups = self.env['res.groups'].with_user(SUPERUSER_ID)
        with self.assertLogs('odoo.models', 'WARNING'):
            scoped = groups.with_group('base.group_user', exclusive=True)
        self.assertFalse(scoped.env.user.has_group('base.group_system'))
        self.assertTrue(scoped.env.su)
        self.assertTrue(scoped.has_access('write'))

        # adding groups to the superuser is harmless
        with self.assertNoLogs('odoo.models', 'WARNING'):
            groups.with_group('base.group_no_one')

        # sudo mode on another user is legitimate: it ends with sudo(False)
        with self.assertNoLogs('odoo.models', 'WARNING'):
            scoped = groups.with_user(self.manager).sudo().with_group('base.group_user', exclusive=True)
        self.assertFalse(scoped.sudo(False).has_access('write'))

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_sudo_commands(self):
        """ The x2many commands on models that do not allow sudo commands are
        checked with the user and access scope of the default environment. """
        self.assertFalse(self.env['res.users']._allow_sudo_commands)
        self.assertEqual(self.env['res.partner']._fields['user_ids'].type, 'one2many')

        def create_user(partner, login):
            partner.write({'user_ids': [Command.create({'login': login, 'name': login})]})

        transaction = self.env.transaction
        self.addCleanup(setattr, transaction, 'default_env', transaction.default_env)

        # an elevated scope on the default user is not used by sudo commands
        self.uid = self.user
        partner = self.user.partner_id.with_env(self.env)
        self.assertFalse(self.env.access_scope)
        scoped = partner.with_group('base.group_system')
        self.assertTrue(scoped.env['res.users'].has_access('create'))
        with self.assertRaisesRegex(AccessError, "not allowed to create 'User'"):
            create_user(scoped.sudo(), 'scope_sudo_command_1')

        # the scope of the default environment is kept when changing user
        admin = self.env.ref('base.user_admin')
        self.uid = admin
        self.env = self.env['res.users'].with_group('base.group_user', exclusive=True).env
        self.env.transaction.default_env = self.env
        partner = self.user.partner_id.with_user(self.user)
        with self.assertRaisesRegex(AccessError, "not allowed to create 'User'"):
            create_user(partner.sudo(), 'scope_sudo_command_2')

        # without scope, the default user is allowed to do it
        self.env = self.env(access_scope=NO_ACCESS_SCOPE)
        self.assertFalse(self.env.access_scope)
        self.env.transaction.default_env = self.env
        create_user(partner.sudo(), 'scope_sudo_command_3')
        self.assertTrue(self.env['res.users'].search([('login', '=', 'scope_sudo_command_3')]))

    def test_environment(self):
        scoped = self.env['res.groups'].with_user(self.user).with_group('base.group_erp_manager')

        # kept by sudo() and by with_user() on the same user
        self.assertTrue(scoped.sudo().env.user.has_group('base.group_erp_manager'))
        self.assertTrue(scoped.sudo().sudo(False).has_access('write'))
        self.assertTrue(scoped.with_user(self.user).has_access('write'))
        self.assertTrue(scoped.with_context(foo=1).has_access('write'))

        # reset by with_user() on another user, and back
        other = scoped.with_user(self.manager)
        self.assertFalse(other.env.access_scope)
        self.assertFalse(other.with_user(self.user).has_access('write'))

        # only the user of the environment is adjusted
        self.assertFalse(self.manager.with_env(scoped.env)._has_group('base.group_system'))
        self.assertEqual(self.manager.with_env(scoped.env)._get_group_ids(), self.manager._get_group_ids())

    def test_with_user_reset_scope(self):
        """ with_user() keeps the access scope on the same user, unless asked. """
        groups = self.env['res.groups'].with_user(self.manager)
        for scoped, can_write in (
            (groups.with_user(self.user).with_group('base.group_erp_manager'), False),
            (groups.with_group('base.group_user', exclusive=True), True),
        ):
            uid = scoped.env.uid
            for reset_scope in (None, False):
                kept = scoped.with_user(uid, reset_scope=reset_scope)
                self.assertEqual(kept.env.access_scope, scoped.env.access_scope)
                self.assertNotEqual(kept.has_access('write'), can_write)

            reset = scoped.with_user(uid, reset_scope=True)
            self.assertEqual(reset.env.uid, uid)
            self.assertFalse(reset.env.su)
            self.assertFalse(reset.env.access_scope)
            self.assertEqual(reset.has_access('write'), can_write)

            # on another user, the scope is reset, and cannot be kept
            self.assertFalse(scoped.with_user(SUPERUSER_ID).env.access_scope)
            self.assertFalse(scoped.with_user(SUPERUSER_ID, reset_scope=True).env.access_scope)
            with self.assertRaises(ValueError):
                scoped.with_user(SUPERUSER_ID, reset_scope=False)

        # without a scope, there is nothing to keep
        self.assertEqual(groups.with_user(self.user, reset_scope=False).env.uid, self.user.id)

    def test_api_key_expiration(self):
        """ The maximum duration of API keys comes from the effective groups. """
        self.env.ref('base.group_user').api_key_duration = 1
        self.env.ref('base.group_system').api_key_duration = 90
        admin = new_test_user(self.env, 'scope_admin', groups='base.group_system')
        keys = self.env['res.users.apikeys'].with_user(admin)
        now = datetime.now()
        # a system user has no limit
        keys._generate('scope', 'key', now + timedelta(days=365))

        scoped = keys.with_group('base.group_user', exclusive=True)
        self.assertFalse(scoped.env.user._is_system())
        with self.assertRaisesRegex(ValidationError, "You cannot exceed 1.0 days"):
            scoped._generate('scope', 'key', now + timedelta(days=30))
        scoped._generate('scope', 'key', now + timedelta(hours=12))

    def test_access_error_message(self):
        """ Access errors due to the access scope do not describe the groups
        and accesses of the user. """
        scope_info = "This operation is not allowed by the access scope of the current session."
        group = self.env['res.groups'].create({'name': 'scope error'})
        description = self.env['ir.model']._get('res.groups').name
        header = f"You are not allowed to modify '{description}' (res.groups) records."

        # model access error
        records = group.with_user(self.manager)
        records.check_access('write')
        scoped = records.with_group('base.group_user', exclusive=True)
        with self.assertRaises(AccessError) as catcher:
            scoped.check_access('write')
        message = str(catcher.exception)
        self.assertIn(header, message)
        self.assertIn(scope_info, message)
        self.assertNotIn("following groups", message)
        self.assertNotIn(self.group_erp_manager.display_name, message)

        with self.assertRaises(AccessError) as catcher:
            group.with_user(self.user).check_access('write')
        message = str(catcher.exception)
        self.assertIn(header, message)
        self.assertIn("This operation is allowed for the following groups", message)
        self.assertNotIn(scope_info, message)

        # record access error
        self.env['ir.access'].create({
            'name': 'not this group',
            'model_id': self.env['ir.model']._get_id('res.groups'),
            'operation': 'u',
            'domain': f"[('id', '!=', {group.id})]",
        })
        cookies = "freshly baked cookies"
        for records, in_message, not_in_message in (
            (group.with_user(self.manager), cookies, scope_info),
            (group.with_user(self.manager).with_group('base.group_system'), scope_info, cookies),
        ):
            with self.assertRaises(AccessError) as catcher:
                records.check_access('write')
            message = str(catcher.exception)
            self.assertIn("doesn't have 'write' access to:\n- ", message)
            self.assertIn(in_message, message)
            self.assertNotIn(not_in_message, message)

    def test_access_domain(self):
        """ Access domains read the effective groups of the user. """
        records = self.env['res.groups'].with_user(self.user)
        user = records.env['ir.access']._eval_context()['user']
        self.assertNotIn(self.group_erp_manager, user.all_group_ids)

        scoped = records.with_group('base.group_erp_manager')
        user = scoped.env['ir.access']._eval_context()['user']
        self.assertIn(self.group_erp_manager, user.all_group_ids)
        self.assertEqual(user.id, self.user.id)

        # a restriction reading the groups of the user
        self.env['ir.access'].create({
            'name': 'erp managers only',
            'model_id': self.env['ir.model']._get_id('res.groups'),
            'operation': 'r',
            'domain': "[(1, '=', 1) if %d in user.all_group_ids.ids else (0, '=', 1)]" % self.group_erp_manager.id,
        })
        self.assertFalse(records.has_access('read'))
        self.assertTrue(scoped.search([]))

    def test_is_regular(self):
        records = self.env['res.users'].with_user(self.manager)
        self.assertTrue(records.env.user._is_regular())
        self.assertFalse(records.with_group('base.group_user', exclusive=True).env.user._is_regular())

        # a light user becomes regular with a regular group
        records = self.env['res.users'].with_user(self.user)
        self.assertFalse(records.env.user._is_regular())
        self.assertTrue(records.with_group('base.group_erp_manager').env.user._is_regular())
