# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import SUPERUSER_ID
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tests.common import TransactionCase, new_test_user


class TestAccessRules(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = new_test_user(cls.env, 'rules_user', groups='base.group_user')
        cls.manager = new_test_user(cls.env, 'rules_manager', groups='base.group_erp_manager')
        cls.group1, cls.group2 = cls.env['res.groups'].create([{'name': 'rules 1'}, {'name': 'rules 2'}])
        cls.groups = cls.group1 + cls.group2

    def test_with_restriction(self):
        groups = self.groups.with_user(self.manager)
        self.assertTrue(groups.has_access('write'))

        scoped = groups.with_restriction([('res.groups', 'r', [('id', '=', self.group1.id)])])
        self.assertEqual(scoped.search([('id', 'in', self.groups.ids)]), self.group1)
        self.assertEqual(scoped.filtered_domain(scoped._access_domain('read')), self.group1)
        with self.assertRaises(AccessError):
            scoped.check_access('read')
        # other operations are not restricted
        scoped.check_access('write')
        self.assertEqual(groups.search([('id', 'in', self.groups.ids)]), self.groups)

        # read-only
        scoped = groups.with_restriction([('res.groups', 'cud', Domain.FALSE)])
        scoped.check_access('read')
        self.assertFalse(scoped.has_access('write'))
        self.assertFalse(scoped.has_access('create'))
        self.assertFalse(scoped.has_access('unlink'))
        with self.assertRaises(AccessError):
            scoped[0].write({'name': 'nope'})

        # restrictions add up
        scoped = groups.with_restriction([
            ('res.groups', 'r', [('id', 'in', self.groups.ids)]),
        ]).with_restriction([
            ('res.groups', 'r', [('id', '!=', self.group1.id)]),
        ])
        self.assertEqual(scoped.search([('id', 'in', self.groups.ids)]), self.group2)

    def test_with_permission(self):
        groups = self.groups.with_user(self.user)
        groups.check_access('read')
        self.assertFalse(groups.has_access('write'))

        scoped = groups.with_permission([('res.groups', 'u', [('id', '=', self.group1.id)])])
        scoped[0].check_access('write')
        with self.assertRaises(AccessError):
            scoped[1].check_access('write')
        self.assertFalse(groups.has_access('write'))

        # actual write, as res.groups also needs other models
        tag = self.env['res.partner.category'].create({'name': 'tag'})
        tags = tag.with_user(self.user)
        with self.assertRaises(AccessError):
            tags.write({'name': 'renamed'})
        tags.with_permission([('res.partner.category', 'u', [('id', '=', tag.id)])]).write({'name': 'renamed'})
        self.assertEqual(tag.name, 'renamed')

        # permissions add up
        scoped = scoped.with_permission([('res.groups', 'u', [('id', '=', self.group2.id)])])
        scoped.check_access('write')

    def test_restrictions_apply_to_permissions(self):
        groups = self.groups.with_user(self.user)

        # restrictions of the environment
        scoped = groups.with_permission([('res.groups', 'u', [])]).with_restriction(
            [('res.groups', 'u', [('id', '!=', self.group2.id)])],
        )
        scoped[0].check_access('write')
        with self.assertRaises(AccessError):
            scoped[1].check_access('write')

        # restrictions of ir.access
        self.env['ir.access'].create({
            'name': 'not group 1',
            'model_id': self.env['ir.model']._get_id('res.groups'),
            'operation': 'u',
            'domain': f"[('id', '!=', {self.group1.id})]",
        })
        scoped = groups.with_permission([('res.groups', 'u', [])])
        scoped[1].check_access('write')
        with self.assertRaises(AccessError):
            scoped[0].check_access('write')

    def test_with_group(self):
        """ Permissions and restrictions combine with the groups. """
        groups = self.groups.with_user(self.manager)
        scoped = groups.with_group('base.group_user', exclusive=True)
        self.assertFalse(scoped.has_access('write'))
        scoped = scoped.with_permission([('res.groups', 'u', [('id', '=', self.group1.id)])])
        scoped[0].check_access('write')
        with self.assertRaises(AccessError):
            scoped[1].check_access('write')

        scoped = groups.with_group('base.group_system').with_restriction([('res.groups', 'u', Domain.FALSE)])
        self.assertFalse(scoped.has_access('write'))

    def test_environment(self):
        groups = self.groups.with_user(self.user)
        rules = [('res.groups', 'u', [('id', '=', self.group1.id)])]
        self.assertIs(groups.with_permission(rules).env, groups.with_permission(rules).env)
        self.assertIs(groups.with_permission(rules).with_permission(rules).env, groups.with_permission(rules).env)
        self.assertIsNot(groups.with_permission(rules).env, groups.with_restriction(rules).env)

        scoped = groups.with_permission(rules)
        self.assertTrue(scoped.sudo().sudo(False)[0].has_access('write'))
        self.assertFalse(scoped.with_user(self.manager).env.access_scope)

    def test_with_user_reset_scope(self):
        groups = self.groups.with_user(self.user)
        rules = [('res.groups', 'u', [('id', '=', self.group1.id)])]
        for scoped in (groups.with_permission(rules), groups.with_restriction(rules)):
            # same user: kept by default and with reset_scope=False
            for reset_scope in (None, False):
                kept = scoped.with_user(self.user, reset_scope=reset_scope)
                self.assertEqual(kept.env.access_scope, scoped.env.access_scope)
            # same user: dropped on demand
            self.assertFalse(scoped.with_user(self.user, reset_scope=True).env.access_scope)
            # another user: dropped by default, never carried over
            self.assertFalse(scoped.with_user(self.manager).env.access_scope)
            self.assertFalse(scoped.with_user(self.manager, reset_scope=True).env.access_scope)
            with self.assertRaises(ValueError):
                scoped.with_user(self.manager, reset_scope=False)

        # the permission is effectively lost with the scope
        scoped = groups.with_permission(rules)
        self.assertTrue(scoped[0].has_access('write'))
        self.assertFalse(scoped.with_user(self.user, reset_scope=True)[0].has_access('write'))

    def test_invalid(self):
        records = self.env['res.groups'].with_user(self.user)
        for method in (records.with_permission, records.with_restriction):
            with self.assertRaises(ValueError):
                method([('no.such.model', 'r', [])])
            with self.assertRaises(ValueError):
                method([('res.groups', 'x', [])])
            with self.assertRaises(ValueError):
                method([('res.groups', '', [])])
            with self.assertRaises(TypeError):
                method([('res.groups', 'r', "[('id', '=', 1)]")])
            with self.assertRaises(ValueError):
                method([('res.groups', 'r', [('no_such_field', '=', 1)])])
            # the 'access' operator would evaluate the access domain itself
            with self.assertRaisesRegex(ValueError, "'access'"):
                method([('res.groups', 'r', [('id', 'access', 'read')])])
            with self.assertRaisesRegex(ValueError, "'access'"):
                method([('res.groups', 'r', ['|', ('id', '=', 1), ('id', 'access', 'read')])])
            with self.assertRaisesRegex(ValueError, "'access'"):
                method([('res.groups', 'r', [('user_ids', 'any', [('partner_id', 'access', 'read')])])])

    def test_restriction_true(self):
        """ A restriction matching all records restricts nothing: it is rejected. """
        records = self.env['res.groups'].with_user(self.user)
        for domain in ([], Domain.TRUE, [(1, '=', 1)]):
            with self.subTest(domain=domain), self.assertRaisesRegex(ValueError, "Domain.FALSE"):
                records.with_restriction([('res.groups', 'cud', domain)])
        # it is valid as a permission
        self.assertTrue(records.with_permission([('res.groups', 'u', [])]).has_access('write'))
        # an empty restriction is FALSE
        self.assertFalse(records.with_restriction([('res.groups', 'u', [(0, '=', 1)])]).has_access('write'))

    def test_rule_immutable(self):
        """ The rules do not depend on the values given by the caller afterwards. """
        group_ids = [self.group1.id]
        domain = [('id', 'in', group_ids)]
        groups = self.groups.with_user(self.manager)
        scoped = groups.with_restriction([('res.groups', 'r', domain)])
        rule = scoped.env.access_scope.restrictions[0]
        key, hash_ = rule._key, hash(rule)

        group_ids.append(self.group2.id)
        domain.append(('name', '!=', False))
        self.assertEqual((rule._key, hash(rule)), (key, hash_))
        self.assertEqual(scoped.search([('id', 'in', self.groups.ids)]), self.group1)
        self.assertIs(groups.with_restriction([('res.groups', 'r', [('id', 'in', [self.group1.id])])]).env, scoped.env)

        # rules cannot be modified
        with self.assertRaises(AttributeError):
            rule.domain = Domain.TRUE
        with self.assertRaises(AttributeError):
            rule.other = 1
        with self.assertRaises(AttributeError):
            del rule.domain
        self.assertFalse(hasattr(rule, '__dict__'))

    def test_superuser(self):
        """ The superuser is always in superuser mode: restrictions do not limit
        it, which is logged. """
        groups = self.groups.with_user(SUPERUSER_ID)
        with self.assertLogs('odoo.models', 'WARNING'):
            scoped = groups.with_restriction([('res.groups', 'cud', Domain.FALSE)])
        self.assertTrue(scoped.has_access('write'))

        # sudo mode on another user is legitimate: it ends with sudo(False)
        with self.assertNoLogs('odoo.models', 'WARNING'):
            scoped = groups.with_user(self.manager).sudo().with_restriction([('res.groups', 'cud', Domain.FALSE)])
        self.assertFalse(scoped.sudo(False).has_access('write'))

    def test_access_error_message(self):
        """ Access errors due to restrictions point to the access scope. """
        scope_info = "This operation is not allowed by the access scope of the current session."
        groups = self.groups.with_user(self.manager)
        for rule, header in (
            # no record at all: model access error
            (('res.groups', 'u', Domain.FALSE), "You are not allowed to modify"),
            # some records: record access error
            (('res.groups', 'u', [('id', '!=', self.group1.id)]), "doesn't have 'write' access to"),
        ):
            with self.subTest(rule=rule), self.assertRaises(AccessError) as catcher:
                groups.with_restriction([rule])[0].check_access('write')
            message = str(catcher.exception)
            self.assertIn(header, message)
            self.assertIn(scope_info, message)
            self.assertNotIn("following groups", message)
            self.assertNotIn("freshly baked cookies", message)

    def test_visible_menus(self):
        """ The visibility of menus depends on the access rules. """
        action = self.env['ir.actions.act_window'].create({'name': 'tags', 'res_model': 'res.partner.category'})
        menu = self.env['ir.ui.menu'].create({'name': 'tags', 'action': f'{action._name},{action.id}'})
        menus = self.env['ir.ui.menu'].with_user(self.user)
        self.assertIn(menu.id, menus._visible_menu_ids())
        scoped = menus.with_restriction([('res.partner.category', 'r', Domain.FALSE)])
        self.assertNotIn(menu.id, scoped._visible_menu_ids())
        self.assertIn(menu.id, menus._visible_menu_ids())
