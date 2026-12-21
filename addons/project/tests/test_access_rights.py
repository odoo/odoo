# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.addons.project.tests.test_project_base import TestProjectCommon
from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form
from odoo.tests.common import tagged, users
from odoo.tools import mute_logger

class TestAccessRights(TestProjectCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.task = cls.env['project.task'].create({'name': 'Make the world a better place', 'project_id': cls.project_pigs.id})
        cls.user = mail_new_test_user(cls.env, 'Internal user', groups='base.group_user')
        cls.portal = mail_new_test_user(cls.env, 'Portal user', groups='base.group_portal')

    def create_task(self, name, *, with_user=None, **kwargs):
        values = dict(name=name, project_id=self.project_pigs.id, **kwargs)
        return self.env['project.task'].with_user(with_user or self.env.user).create(values)


class TestCRUDVisibilityFollowers(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_pigs.privacy_visibility = 'followers'

    @users('Internal user', 'Portal user')
    def test_project_no_write(self):
        with self.assertRaises(AccessError, msg="%s should not be able to write on the project" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).name = "Take over the world"

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to write on the project" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).name = "Take over the world"

    @users('Internal user', 'Portal user')
    def test_project_no_unlink(self):
        self.project_pigs.task_ids.unlink()
        with self.assertRaises(AccessError, msg="%s should not be able to unlink the project" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).unlink()

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        self.project_pigs.task_ids.unlink()
        with self.assertRaises(AccessError, msg="%s should not be able to unlink the project" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).unlink()

    @users('Internal user', 'Portal user')
    def test_project_no_read(self):
        with self.assertRaises(AccessError, msg="%s should not be able to read the project" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).name

    @users('Portal user')
    def test_project_allowed_portal_no_read(self):
        self.project_pigs.privacy_visibility = 'invited_users'
        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to read the project just by being a follower" % self.env.user.name):
            self.project_pigs.with_user(self.env.user).name

    @users('Internal user')
    def test_project_allowed_internal_read(self):
        self.project_pigs.write({
            'allowed_internal_user_ids': [(4, self.env.user.id)]
        })
        self.project_pigs.flush_model()
        self.project_pigs.invalidate_model()
        self.project_pigs.with_user(self.env.user).name

    @users('Internal user', 'Portal user')
    def test_task_no_read(self):
        with self.assertRaises(AccessError, msg="%s should not be able to read the task" % self.env.user.name):
            self.task.with_user(self.env.user).name

    @users('Portal user')
    def test_task_allowed_portal_no_read(self):
        self.project_pigs.privacy_visibility = 'invited_users'
        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to read the task just by following the parent project" % self.env.user.name):
            self.task.with_user(self.env.user).name

    @users('Internal user')
    def test_task_allowed_internal_read(self):
        self.project_pigs.write({
            'allowed_internal_user_ids': [(4, self.env.user.id)]
        })
        self.task.flush_model()
        self.task.invalidate_model()
        self.task.with_user(self.env.user).name

    @users('Internal user', 'Portal user')
    def test_task_no_write(self):
        with self.assertRaises(AccessError, msg="%s should not be able to write on the task" % self.env.user.name):
            self.task.with_user(self.env.user).name = "Paint the world in black & white"

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to write on the task" % self.env.user.name):
            self.task.with_user(self.env.user).name = "Paint the world in black & white"

    @users('Internal user', 'Portal user')
    def test_task_no_create(self):
        with self.assertRaises(AccessError, msg="%s should not be able to create a task" % self.env.user.name):
            self.create_task("Archive the world, it's not needed anymore")

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to create a task" % self.env.user.name):
            self.create_task("Archive the world, it's not needed anymore")

    @users('Internal user', 'Portal user')
    def test_task_no_unlink(self):
        with self.assertRaises(AccessError, msg="%s should not be able to unlink the task" % self.env.user.name):
            self.task.with_user(self.env.user).unlink()

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to unlink the task" % self.env.user.name):
            self.task.with_user(self.env.user).unlink()


class TestCRUDVisibilityPortal(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_pigs.privacy_visibility = 'portal'
        cls.env.flush_all()

    @users('Portal user')
    def test_task_portal_no_read(self):
        with self.assertRaises(AccessError, msg="%s should not be able to read the task" % self.env.user.name):
            self.task.with_user(self.env.user).name

    @users('Portal user')
    def test_task_allowed_portal_read(self):
        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        self.task.flush_model()
        self.task.invalidate_model()
        with self.assertRaises(AccessError, msg=f"{self.env.user.name} should not be able to read the task"):
            self.task.with_user(self.env.user).name

    @users('Internal user')
    def test_task_internal_read(self):
        self.task.flush_model()
        self.task.invalidate_model()
        self.task.with_user(self.env.user).name


class TestCRUDVisibilityEmployees(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_pigs.privacy_visibility = 'employees'

    @users('Portal user')
    def test_task_portal_no_read(self):
        with self.assertRaises(AccessError, msg="%s should not be able to read the task" % self.env.user.name):
            self.task.with_user(self.env.user).name

        self.project_pigs.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        with self.assertRaises(AccessError, msg="%s should not be able to read the task" % self.env.user.name):
            self.task.with_user(self.env.user).name

    @users('Internal user')
    def test_task_allowed_portal_read(self):
        self.task.flush_model()
        self.task.invalidate_model()
        self.task.with_user(self.env.user).name


class TestAllowedUsers(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_pigs.privacy_visibility = 'followers'

    def test_project_permission_added(self):
        self.project_pigs.message_subscribe(partner_ids=[self.user.partner_id.id])
        self.assertIn(self.user.partner_id, self.project_pigs.message_partner_ids)
        # Subscribing to a project should not cause subscription to existing tasks in the project.
        self.assertNotIn(self.user.partner_id, self.task.message_partner_ids)

    def test_project_default_permission(self):
        self.project_pigs.message_subscribe(partner_ids=[self.user.partner_id.id])
        created_task = self.create_task("Review the end of the world")
        # Subscribing to a project should cause subscription to new tasks in the project.
        self.assertIn(self.user.partner_id, created_task.message_partner_ids)

    def test_project_default_customer_permission(self):
        self.project_pigs.privacy_visibility = 'portal'
        self.project_pigs.message_subscribe(partner_ids=[self.portal.partner_id.id])
        # Subscribing a default customer to a project should not cause its subscription to existing tasks in the project.
        self.assertNotIn(self.portal.partner_id, self.task.message_partner_ids)
        self.assertIn(self.portal.partner_id, self.project_pigs.message_partner_ids)

    def test_project_permission_removed(self):
        self.project_pigs.message_subscribe(partner_ids=[self.user.partner_id.id])
        self.project_pigs.message_unsubscribe(partner_ids=[self.user.partner_id.id])
        # Unsubscribing to a project should not cause unsubscription of existing tasks in the project.
        self.assertNotIn(self.user.partner_id, self.project_pigs.message_partner_ids)

    def test_project_specific_permission(self):
        self.project_pigs.message_subscribe(partner_ids=[self.user.partner_id.id])
        john = mail_new_test_user(self.env, 'John')
        self.project_pigs.message_subscribe(partner_ids=[john.partner_id.id])
        self.project_pigs.message_unsubscribe(partner_ids=[self.user.partner_id.id])
        # User specific subscribing to a project should not cause its subscription to existing tasks in the project.
        self.assertNotIn(john.partner_id, self.task.message_partner_ids, "John should not be allowed to read the task")
        task = self.create_task("New task")
        self.assertIn(john.partner_id, task.message_partner_ids, "John should allowed to read the task")

    def test_project_specific_remove_mutliple_tasks(self):
        self.project_pigs.message_subscribe(partner_ids=[self.user.partner_id.id])
        john = mail_new_test_user(self.env, 'John')
        task = self.create_task('task')
        self.task.message_subscribe(partner_ids=[john.partner_id.id])
        self.project_pigs.message_unsubscribe(partner_ids=[self.user.partner_id.id])
        self.assertIn(john.partner_id, self.task.message_partner_ids)
        self.assertNotIn(john.partner_id, task.message_partner_ids)
        # Unsubscribing to a project should unsubscribing of existing tasks in the project.
        self.assertNotIn(self.user.partner_id, task.message_partner_ids)
        self.assertNotIn(self.user.partner_id, self.task.message_partner_ids)

    def test_visibility_changed(self):
        self.project_pigs.privacy_visibility = 'portal'
        self.task.message_subscribe(partner_ids=[self.portal.partner_id.id])
        self.assertNotIn(self.user.partner_id, self.task.message_partner_ids, "Internal user should have been removed from allowed users")
        self.project_pigs.write({'privacy_visibility': 'employees'})
        self.assertIn(
            self.portal.partner_id,
            self.task.message_partner_ids,
            "Portal user should NOT be removed from allowed users per the new spec"
        )

    def test_write_task(self):
        self.user.group_ids |= self.env.ref('project.group_project_user')
        self.assertNotIn(self.user.partner_id, self.project_pigs.message_partner_ids)
        self.task.message_subscribe(partner_ids=[self.user.partner_id.id])
        self.project_pigs.invalidate_model()
        self.task.invalidate_model()
        self.task.with_user(self.user).name = "I can edit a task!"

    def test_no_write_project(self):
        self.user.group_ids |= self.env.ref('project.group_project_user')
        self.assertNotIn(self.user.partner_id, self.project_pigs.message_partner_ids)
        with self.assertRaises(AccessError, msg="User should not be able to edit project"):
            self.project_pigs.with_user(self.user).name = "I can't edit a task!"

class TestProjectPortalCommon(TestProjectCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_noone = cls.env['res.users'].with_context({'no_reset_password': True, 'mail_create_nosubscribe': True}).create({
            'name': 'Noemie NoOne',
            'login': 'noemie',
            'email': 'n.n@example.com',
            'signature': '--\nNoemie',
            'notification_type': 'email',
            'group_ids': [(6, 0, [])]})

        cls.task_3 = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Test3', 'user_ids': cls.user_portal, 'project_id': cls.project_pigs.id})
        cls.task_4 = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Test4', 'user_ids': cls.user_public, 'project_id': cls.project_pigs.id})
        cls.task_5 = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Test5', 'user_ids': False, 'project_id': cls.project_pigs.id})
        cls.task_6 = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Test5', 'user_ids': False, 'project_id': cls.project_pigs.id})


class TestPortalProject(TestProjectPortalCommon):

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_employee_project_access_rights(self):
        pigs = self.project_pigs

        pigs.write({'privacy_visibility': 'employees'})
        # Do: Alfred reads project -> ok (employee ok employee)
        pigs.with_user(self.user_projectuser).fetch(['user_id'])
        # Test: all project tasks visible
        tasks = self.env['project.task'].with_user(self.user_projectuser).search([('project_id', '=', pigs.id)])
        test_task_ids = set([self.task_1.id, self.task_2.id, self.task_3.id, self.task_4.id, self.task_5.id, self.task_6.id])
        self.assertEqual(set(tasks.ids), test_task_ids,
                         'access rights: project user cannot see all tasks of an employees project')
        # Do: Bert reads project -> crash, no group
        self.assertRaises(AccessError, pigs.with_user(self.user_noone).fetch, ['user_id'])
        # Do: Donovan reads project -> ko (public ko employee)
        self.assertRaises(AccessError, pigs.with_user(self.user_public).fetch, ['user_id'])
        # Do: project user is employee and can create a task
        tmp_task = self.env['project.task'].with_user(self.user_projectuser).with_context({'mail_create_nolog': True}).create({
            'name': 'Pigs task',
            'project_id': pigs.id})
        tmp_task.with_user(self.user_projectuser).unlink()

    @mute_logger('odoo.addons.base.models.ir_access')
    def test_favorite_project_access_rights(self):
        pigs = self.project_pigs.with_user(self.user_projectuser)

        # we can't write on project name
        self.assertRaises(AccessError, pigs.write, {'name': 'False Pigs'})
        # we can write on is_favorite
        pigs.write({'is_favorite': True})

    @mute_logger('odoo.addons.base.ir.ir_model')
    def test_team_members_project_access_rights(self):
        pigs = self.project_pigs
        pigs.write({'privacy_visibility': 'followers'})
        # Do: Alfred reads project -> ko (employee ko followers)
        self.assertRaises(AccessError, pigs.with_user(self.user_projectuser).fetch, ['user_id'])
        # Test: no project task visible
        tasks = self.env['project.task'].with_user(self.user_projectuser).search([('project_id', '=', pigs.id)])
        self.assertEqual(tasks, self.task_1,
                         'access rights: employee user should not see tasks of a not-followed followers project, only assigned')

        # Do: Bert reads project -> crash, no group
        self.assertRaises(AccessError, pigs.with_user(self.user_noone).fetch, ['user_id'])

        # Do: Donovan reads project -> ko (public ko employee)
        self.assertRaises(AccessError, pigs.with_user(self.user_public).fetch, ['user_id'])

        pigs.write({'allowed_internal_user_ids': [(4, self.user_projectuser.id)]})

        # Do: Alfred reads project -> ok (follower ok followers)
        donkey = pigs.with_user(self.user_projectuser)
        donkey.invalidate_model()
        donkey.fetch(['user_id'])

        # Do: Donovan reads project -> ko (public ko follower even if follower)
        self.assertRaises(AccessError, pigs.with_user(self.user_public).fetch, ['user_id'])
        # Do: project user is follower of the project and can create a task
        self.env['project.task'].with_user(self.user_projectuser).with_context({'mail_create_nolog': True}).create({
            'name': 'Pigs task', 'project_id': pigs.id
        })
        # only team members users should be able to create a task
        pigs.write({'allowed_internal_user_ids': [(3, self.user_projectuser.id)]})
        self.assertRaises(AccessError, self.env['project.task'].with_user(self.user_projectuser).with_context({
            'mail_create_nolog': True}).create, {'name': 'Pigs task', 'project_id': pigs.id})


@tagged('at_install', '-post_install')  # LEGACY at_install, fails post install
class TestAccessRightsPrivateTask(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_task = cls.env['project.task'].create({'name': 'OdooBot Private Task'})

        cls.project_user = mail_new_test_user(cls.env, 'Project user', groups='project.group_project_user')

    def create_private_task(self, name, with_user=None, **kwargs):
        user = with_user or self.env.user
        values = {'name': name, 'user_ids': [Command.set(user.ids)], **kwargs}
        return self.env['project.task'].with_user(user).create(values)

    @users('Internal user', 'Portal user')
    def test_internal_cannot_crud_private_task(self):
        with self.assertRaises(AccessError):
            self.create_private_task('Private task')

        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).write({'name': 'Test write'})

        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).unlink()

        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).fetch(['name'])

    @users('Project user')
    def test_project_user_crud_own_private_task(self):
        private_task = self.create_private_task('Private task')

        private_task.with_user(self.env.user).write({'name': 'Test write'})
        vals = private_task.with_user(self.env.user).read(['name'])
        self.assertEqual(vals[0]['id'], private_task.id)
        self.assertEqual(vals[0]['name'], private_task.name)

    @users('Project user')
    def test_project_user_can_create_private_task_for_another_user(self):
        self.create_private_task('Private task', user_ids=[Command.set(self.user_projectuser.ids)])

    @users('Project user')
    def test_project_current_user_is_added_in_private_task_assignees(self):
        task_values = {'name': 'Private task'}
        my_private_task = self.env['project.task'].create(task_values)
        self.assertEqual(my_private_task.user_ids, self.env.user, 'When no assignee is set on a private task, the task should be assigned to the current user.')
        user_projectuser_private_task = self.env['project.task'].create({**task_values, 'user_ids': [Command.set(self.user_projectuser.ids)]})
        self.assertTrue(self.env.user in user_projectuser_private_task.user_ids, 'When creating a private task for another user, the current user should be added to the assignees.')

    @users('Project user')
    def test_project_current_user_is_added_in_task_assignees_when_project_id_is_set(self):
        task_values = {'name': 'Private task', 'project_id': self.project_pigs.id, 'user_ids': [Command.set(self.user_projectuser.ids)]}
        user_projectuser_task = self.env['project.task'].create(task_values)
        self.assertFalse(self.env.user in user_projectuser_task.user_ids, "When creating a task that has a project for another user, the current user should not be added to the assignees.")

    @users('Project user')
    def test_project_current_user_is_set_as_assignee_in_task_when_project_id_is_set_with_no_assignees(self):
        task = self.env['project.task'].create({'name': 'Private task', 'project_id': self.project_pigs.id})
        self.assertEqual(task.user_ids, self.env.user, "When creating a task that has a project without assignees, the task will be assigned to the current user if no default_project_id is provided in the context (which is handled in _default_personal_stage_type_id).")

    @users('Project user')
    def test_project_current_user_is_not_added_in_private_task_assignees_when_default_project_id_is_in_the_context(self):
        task_values = {'name': 'Private task'}
        context = {'default_project_id': self.project_pigs.id}
        ProjectTask_with_default_project_id = self.env['project.task'].with_context(context)
        task = ProjectTask_with_default_project_id.create(task_values)
        self.assertNotEqual(task.user_ids, self.env.user, "When creating a task without assignees and providing default_project_id in the context, the task should not be assigned to the current user.")
        user_projectuser_task = ProjectTask_with_default_project_id.create({**task_values, 'user_ids': [Command.set(self.user_projectuser.ids)]})
        self.assertFalse(self.env.user in user_projectuser_task.user_ids, "When creating a task for another user and providing default_project_id in the context, the current user should not be added to the assignees.")

    @users('Project user')
    def test_project_user_cannot_write_private_task_of_another_user(self):
        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).write({'name': 'Test write'})

    @users('Project user')
    def test_project_user_cannot_read_private_task_of_another_user(self):
        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).fetch(['name'])

    @users('Project user')
    def test_project_user_cannot_unlink_private_task_of_another_user(self):
        with self.assertRaises(AccessError):
            self.private_task.with_user(self.env.user).unlink()


class TestAccessRightsInvitedUsers(TestAccessRights):

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_pigs.privacy_visibility = 'invited_users'
        cls.project_user = mail_new_test_user(cls.env, 'Project user', groups='project.group_project_user')

    def test_customer_access_invited_project(self):
        self.project_pigs.write({'partner_id': self.partner_4.id})
        self.assertIn(
            self.partner_4,
            self.project_pigs.collaborator_ids.partner_id,
            "The auto-generated collaborator list should include partner_4."
        )
        collaborator = self.project_pigs.collaborator_ids.filtered(lambda c: c.partner_id == self.partner_4)

        self.assertEqual(
            collaborator.access_mode,
            'view',
            "The auto-generated collaborator should have 'view' access mode."
        )
        collab_user = self.partner_4.user_ids[0]
        customer_project = self.project_pigs.with_user(collab_user)

        self.assertEqual(
            customer_project.name,
            'Pigs',
            "The customer should be able to read the project name with 'view' access."
        )

        with self.assertRaises(AccessError, msg="The collaborator only has 'view' access mode and should be blocked from writing."):
            customer_project.write({'name': 'Hacked by Customer'})

    @users('Project user', 'Internal user', 'Portal user')
    def test_other_users_access_invited_project(self):
        with self.assertRaises(AccessError, msg="The user has no explicit access rights and should be blocked."):
            self.assertEqual(self.project_pigs.with_user(self.env.user).name, 'Pigs')

        if self.env.user.share:
            # Portal users need a collaborator record
            self.env['project.collaborator'].sudo().create({
                'project_id': self.project_pigs.id,
                'partner_id': self.env.user.partner_id.id,
                'access_mode': 'view',
            })
        else:
            # Internal users need to be added as team members
            self.project_pigs.sudo().write({
                'allowed_internal_user_ids': [(4, self.env.user.id)]
            })
        self.assertEqual(
            self.project_pigs.with_user(self.env.user).name,
            'Pigs',
            "The user was granted explicit access and should be able to read the project.")

    @users('admin')
    def test_admin_access_invited_task(self):
        self.assertEqual(self.task.with_user(self.env.user).name, 'Make the world a better place')

    @users('Project user')
    def test_assignee_access_invited_task(self):
        self.project_pigs.privacy_visibility = 'followers'
        self.task.user_ids = self.env.user

        self.assertNotIn(self.env.user.partner_id, self.project_pigs.message_partner_ids)
        self.env.invalidate_all()
        task = self.task.with_user(self.env.user)
        task_form = Form(task)
        self.assertEqual(task_form.name, self.task.name)

        self.assertEqual(task.allow_task_dependencies, self.task.sudo().allow_task_dependencies)
        self.assertEqual(task.allow_recurring_tasks, self.task.sudo().allow_recurring_tasks)
        self.assertEqual(task.is_template, self.task.sudo().is_template)

        with self.assertRaises(AccessError, msg="The assignee is not a follower of the project, they're not supposed to have access to it."):
            self.project_pigs.with_user(self.env.user).name

    @users('Project user', 'Internal user', 'Portal user')
    def test_other_users_access_invited_task(self):
        with self.assertRaises(AccessError, msg="The user is not a follower of the project, he's not supposed to have access to the project."):
            self.assertEqual(self.task.with_user(self.env.user).name, 'Make the world a better place')
        self.task.message_subscribe(partner_ids=[self.env.user.partner_id.id])
        self.assertEqual(self.task.with_user(self.env.user).name, 'Make the world a better place', "The user was set as a follower of the project, he's supposed to have access to the project.")


class TestProjectManagerStageAccess(TestProjectCommon):
    """ A Project User designated as manager of a project (project.user_id) may edit a stage
        that belongs exclusively to that project, even though stages are typically created by
        someone else (and project stages have no owner).
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_manager = cls.user_projectuser
        cls.other_manager = mail_new_test_user(cls.env, 'Other PM', groups='project.group_project_user')
        cls.my_project, cls.my_other_project = cls.env['project.project'].create([
            {'name': 'Managed project', 'user_id': cls.project_manager.id},
            {'name': 'Other managed project', 'user_id': cls.project_manager.id},
        ])
        cls.foreign_project = cls.env['project.project'].create({'name': 'Foreign project', 'user_id': cls.other_manager.id})

    def _create_stage(self, projects):
        # Stages are created by an admin, not by the project manager
        stage = self.env['project.task.type'].create({'name': 'Stage', 'project_ids': [Command.set(projects.ids)]})
        self.assertFalse(stage.user_id, "Project stages should not have an owner")
        return stage

    def test_manager_can_edit_exclusive_stage(self):
        stage = self._create_stage(self.my_project)
        self.assertTrue(stage.with_user(self.project_manager).user_can_edit)
        stage.with_user(self.project_manager).write({'name': 'Renamed', 'fold': True, 'sequence': 42})
        self.assertEqual(stage.name, 'Renamed')
        self.assertTrue(stage.fold)
        self.assertEqual(stage.sequence, 42)

    def test_manager_cannot_resequence_all_project_stages(self):
        """ Dragging and dropping stages in the kanban view resequences every stage of the
            project, including the ones shared with other projects, so it must be refused.
        """
        exclusive_stage = self._create_stage(self.my_project)
        shared_stage = self._create_stage(self.my_project | self.foreign_project)
        stages = (exclusive_stage | shared_stage).sorted('id')
        stages.write({'sequence': 1})
        with self.assertRaises(AccessError):
            stages[::-1].with_user(self.project_manager).web_resequence({'sequence': {}})
        self.assertEqual(stages.mapped('sequence'), [1, 1], "No stage should have been resequenced")

    @mute_logger('odoo.addons.base.models.ir_rule')
    def test_manager_cannot_edit_stage_shared_with_foreign_project(self):
        stage = self._create_stage(self.my_project | self.foreign_project)
        self.assertFalse(stage.with_user(self.project_manager).user_can_edit)
        with self.assertRaises(AccessError):
            stage.with_user(self.project_manager).write({'name': 'Renamed'})

    def test_manager_cannot_edit_stage_shared_between_own_projects(self):
        stage = self._create_stage(self.my_project | self.my_other_project)
        self.assertFalse(stage.with_user(self.project_manager).user_can_edit)
        with self.assertRaises(AccessError):
            stage.with_user(self.project_manager).write({'name': 'Renamed'})

    @mute_logger('odoo.addons.base.models.ir_rule')
    def test_manager_cannot_edit_foreign_exclusive_stage(self):
        stage = self._create_stage(self.foreign_project)
        with self.assertRaises(AccessError):
            stage.with_user(self.project_manager).write({'name': 'Renamed'})

    def test_manager_cannot_change_projects_of_exclusive_stage(self):
        stage = self._create_stage(self.my_project)
        with self.assertRaises(AccessError):
            stage.with_user(self.project_manager).write({'project_ids': [Command.link(self.my_other_project.id)]})

    def test_batch_write_checks_each_stage(self):
        personal_stage = self.env['project.task.type'].with_user(self.project_manager).create({'name': 'Personal'})
        self.assertEqual(personal_stage.user_id, self.project_manager)
        shared_stage = self._create_stage(self.my_project | self.my_other_project)
        with self.assertRaises(AccessError):
            (personal_stage | shared_stage).with_user(self.project_manager).write({'name': 'Renamed'})

    def test_is_user_project_manager_compute(self):
        self.assertTrue(self.my_project.with_user(self.project_manager).is_user_project_manager)
        self.assertFalse(self.my_project.with_user(self.other_manager).is_user_project_manager)
        self.assertTrue(self.my_project.with_user(self.user_projectmanager).is_user_project_manager)
