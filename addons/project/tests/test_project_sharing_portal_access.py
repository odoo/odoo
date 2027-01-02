# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from collections import OrderedDict
from lxml import etree
from re import search

from odoo import Command
from odoo.tools import mute_logger, config
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged
from odoo.addons.mail.tests.common import mail_new_test_user

from .test_project_sharing import TestProjectSharingCommon


@tagged('post_install', '-at_install')
class TestProjectSharingPortalAccess(TestProjectSharingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['project.share.wizard'].create({
            'res_model': 'project.project',
            'res_id': cls.project_portal.id,
            'collaborator_ids': [
                Command.create({'partner_id': cls.partner_portal.id, 'access_mode': 'advanced_edit'}),
            ],
        })

        Task = cls.env['project.task']
        readable_fields, writeable_fields = Task._portal_accessible_fields()

        # html_field_history is always silently ignored.
        field_exception = {"html_field_history"}

        cls.read_protected_fields_task = OrderedDict([
            (k, v)
            for k, v in Task._fields.items()
            if k in readable_fields and k not in field_exception
        ])
        cls.write_protected_fields_task = OrderedDict([
            (k, v)
            for k, v in Task._fields.items()
            if k in writeable_fields and k not in field_exception
        ])
        cls.readonly_protected_fields_task = OrderedDict([
            (k, v)
            for k, v in Task._fields.items()
            if k in readable_fields and k not in writeable_fields and k not in field_exception
        ])
        cls.other_fields_task = OrderedDict([
            (k, v)
            for k, v in Task._fields.items()
            if k not in readable_fields and k not in field_exception
        ])

    def test_collaborator_search_any_respects_portal_record_rules(self):
        portal_partner = self.user_portal.partner_id
        other_partner = self.user_projectuser.partner_id
        # A portal user only sees the projects they collaborate on.
        projects = self.env['project.project'].create([{
            'name': "Shared with other collaborator",
            'privacy_visibility': 'portal',
            'collaborator_ids': [
                Command.create({'partner_id': portal_partner.id}),
                Command.create({'partner_id': other_partner.id}),
            ],
        }, {
            'name': "Own collaborator only",
            'privacy_visibility': 'portal',
            'collaborator_ids': [Command.create({'partner_id': portal_partner.id})],
        }])
        Project = self.env['project.project'].with_user(self.user_portal)
        domain = [('id', 'in', projects.ids)]
        self.assertCountEqual(Project.search(domain).ids, projects.ids)

        # Ordinary 'any' must only consider collaborators visible to the portal user.
        for operator, partner, expected in (
            ('any', portal_partner, projects),
            ('not any', portal_partner, self.env['project.project']),
            ('any', other_partner, self.env['project.project']),
            ('not any', other_partner, projects),
        ):
            with self.subTest(operator=operator, partner=partner.name):
                self.assertCountEqual(
                    Project.search(domain + [
                        ('collaborator_ids', operator, [('partner_id', '=', partner.id)]),
                    ]).ids,
                    expected.ids,
                )

    def test_mention_suggestions(self):
        data = (
            self.task_portal.with_user(self.user_portal)
            .get_mention_suggestions(search="")
            ._build_result()
        )
        suggestion_ids = {partner.get("id") for partner in data.get("res.partner")}
        self.assertEqual(
            suggestion_ids,
            {self.user_projectuser.partner_id.id, self.user_portal.partner_id.id},
            "Portal user as a project collaborator should have access to mention suggestions",
        )
        self.assertEqual(
            data["res.partner"][0]["mention_token"],
            self.user_projectuser.partner_id._get_mention_token(),
        )
        self.assertEqual(
            data["res.partner"][1]["mention_token"],
            self.user_portal.partner_id._get_mention_token(),
        )
        data = (
            self.task_portal.with_user(self.user_portal)
            .get_mention_suggestions(search="xxx")
            ._build_result()
        )
        self.assertEqual(data, {})
        # remove portal user from the project collaborators
        self.project_portal.collaborator_ids.filtered(
            lambda rec: rec.partner_id == self.user_portal.partner_id
        ).unlink()
        with self.assertRaises(AccessError, msg="Non collaborator portal user should not have access to mention suggestions"):
            self.task_portal.with_user(self.user_portal).get_mention_suggestions(search="")

    def test_readonly_fields(self):
        """ The fields are not writeable should not be editable by the portal user. """
        view_infos = self.task_portal.get_view(self.env.ref(self.project_sharing_form_view_xml_id).id)
        fields = [el.get('name') for el in etree.fromstring(view_infos['arch']).xpath('//field[not(ancestor::field)]')]
        project_task_fields = {
            field_name
            for field_name in fields
            if field_name not in self.write_protected_fields_task
        }
        with self.get_project_sharing_form_view(self.task_portal, self.user_portal) as form:
            for field in project_task_fields:
                with self.assertRaises(AssertionError, msg="Field '%s' should be readonly in the project sharing form view "):
                    form.__setattr__(field, 'coucou')

    def test_read_task_with_portal_user(self):
        task = self.task_portal.with_user(self.user_portal)
        task.check_access('read')
        task.read(self.read_protected_fields_task)

        for field in self.other_fields_task:
            task.invalidate_recordset()
            with self.assertRaises(AccessError, msg=f"Field {field} should be inaccessible"):
                task.read([field])

        self.project_portal.allow_task_dependencies = True
        self.task_portal.depend_on_ids = self.task_cow
        task.invalidate_recordset()
        self.assertEqual((task.depend_on_count, task.depend_on_ids), (1, self.env['project.task']))

        message = self.task_portal.message_post(body="Hello", message_type="comment", subtype_xmlid="mail.mt_comment")
        self.env['mail.message.reaction'].create({
            'message_id': message.id,
            'content': '👀',
            'partner_id': self.user_projectuser.partner_id.id,
        })
        message = message.with_user(self.user_portal)
        [values] = message._portal_message_format(message._portal_get_default_format_properties_names())
        self.assertEqual(
            values['reactions'][0]['partners'],
            [{'id': self.user_projectuser.partner_id.id, 'name': self.user_projectuser.partner_id.name}],
        )

    def test_write_task_with_portal_user(self):
        task = self.task_portal.with_user(self.user_portal)
        task.check_access('write')

        def dummy_value(field_name):
            field = task._fields[field_name]
            if field.is_text:
                value = 'dummy'
                if field.type == 'html':
                    value = f'<p>{value}</p>'
                return value
            if field.relational and field.comodel_name != 'ir.attachment':
                value = task.env[field.comodel_name].search([], limit=1).id
                if field.type != 'many2one':
                    value = [value]
                return value
            if field.name == 'id':
                return 42
            return task.default_get([field_name]).get(field_name, False)

        for field_name in self.write_protected_fields_task:
            field = task._fields[field_name]
            if field.relational and field.comodel_name == 'project.task':
                other_task = self.env['project.task'].create({'name': 'Parent task', 'project_id': task.project_id.id})
                value = other_task.id if field.type == 'many2one' else other_task.ids
                task.write({field_name: value})
                self.assertEqual(task[field_name], other_task)
            else:
                value = dummy_value(field_name)
                task.write({field_name: value})
                actual_value = task[field_name]
                expected_value = field.convert_to_record(value, task)
                self.assertEqual(actual_value, expected_value, f"Field {field} should be editable.")

        for field in self.readonly_protected_fields_task:
            with self.assertRaises(AccessError, msg=f"Field {field} should be readonly"):
                task.write({field: dummy_value(field)})

        for field in self.other_fields_task:
            with self.assertRaises(AccessError, msg=f"Field {field} should be inaccessible"):
                task.write({field: dummy_value(field)})

    def test_wizard_confirm(self):
        self.env['ir.config_parameter'].set_str('web.base.url', "gopher://example.org")
        partner_portal_no_user = self.env['res.partner'].create({
            'name': 'NoUser portal',
            'email': 'no@user.portal',
            'company_id': False,
            'user_ids': [],
        })

        project_share_wizard_no_user = self.env['project.share.wizard'].create({
            'res_model': 'project.project',
            'res_id': self.project_portal.id,
            'collaborator_ids': [
                Command.create({'partner_id': partner_portal_no_user.id, 'access_mode': 'advanced_edit'}),
            ],
        })
        self.env["res.config.settings"].create({"auth_signup_uninvited": 'b2b'}).execute()

        project_share_wizard_no_user_action = project_share_wizard_no_user.action_share_record()
        self.assertEqual(project_share_wizard_no_user_action['type'], 'ir.actions.act_window', 'Sharing a project with partner without user should display a confimation dialog')
        project_share_wizard_confirmation = self.env['project.share.wizard'].browse(project_share_wizard_no_user_action['res_id'])

        project_share_wizard_confirmation.action_send_mail()
        mail_partner = self.env['mail.message'].search([('partner_ids', '=', partner_portal_no_user.id)], limit=1)
        self.assertTrue(mail_partner, 'A mail should have been sent to the non portal user')
        self.assertIn('href="gopher://example.org/web/signup', str(mail_partner.body), 'The message link should contain the url to register to the portal')
        self.assertIn('token=', str(mail_partner.body), 'The message link should contain a personalized token to register to the portal')

    def test_followers_task_created_by_portal_user(self):
        """Tests that the auto-subscription system properly add the followers of
        the parent project when a portal user creates a task
        """
        self.project_portal.collaborator_ids.filtered(
            lambda c: c.partner_id == self.user_portal.partner_id
        ).write({'access_mode': 'advanced_edit'})
        self.project_portal.message_subscribe(self.user_projectmanager.partner_id.ids)
        task = self.env["project.task"].with_user(self.user_portal).with_context(default_project_id=self.project_portal.id).create({'name': 'Task created by portal_user'})
        self.assertIn(self.user_portal.partner_id, task.sudo().message_partner_ids)
        self.assertIn(self.user_projectmanager.partner_id, task.sudo().message_partner_ids)

    def test_display_follow_button(self):
        """ The follow button is displayed for project users (e.g. customer
        preview) and for portal collaborators, but not for internal users
        without access to Project nor for portal users who do not collaborate
        on the project. The value depends on the current user, so it must not
        be shared between users reading the same task. """
        user_internal = mail_new_test_user(self.env, 'internal_no_project', groups='base.group_user')
        user_portal_not_collaborator = mail_new_test_user(self.env, 'portal_not_collaborator', groups='base.group_portal')
        for user, expected in (
            (self.user_projectuser, True),
            (self.user_portal, True),
            (user_internal, False),
            (user_portal_not_collaborator, False),
        ):
            with self.subTest(user=user.login):
                self.assertEqual(self.task_portal.with_user(user).display_follow_button, expected)


@tagged('post_install', '-at_install')
class TestProjectSharingPartnerHierarchy(TestProjectSharingCommon):
    """ Project sharing with a partner hierarchy:

        Company
        ├── Partner A
        │   └── Partner A child
        └── Partner B
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Partner = cls.env['res.partner']
        cls.company_partner = Partner.create({'name': 'Company', 'is_company': True})
        cls.partner_a = Partner.create({'name': 'Partner A', 'parent_id': cls.company_partner.id})
        cls.partner_a_child = Partner.create({'name': 'Partner A child', 'parent_id': cls.partner_a.id})
        cls.partner_b = Partner.create({'name': 'Partner B', 'parent_id': cls.company_partner.id})

        cls.user_company = cls._create_portal_user('portal_company', cls.company_partner)
        cls.user_a = cls._create_portal_user('portal_a', cls.partner_a)
        cls.user_a_child = cls._create_portal_user('portal_a_child', cls.partner_a_child)
        cls.user_b = cls._create_portal_user('portal_b', cls.partner_b)

        cls.task_cows = cls.env['project.task'].create({
            'name': 'Cows task',
            'project_id': cls.project_cows.id,
        })

    @classmethod
    def _create_portal_user(cls, login, partner):
        return mail_new_test_user(
            cls.env, login=login, name=partner.name,
            groups='base.group_portal', partner_id=partner.id,
        )

    def _can_see_project(self, user):
        return bool(self.env['project.project'].with_user(user).search_count([('id', '=', self.project_cows.id)]))

    def _can_see_task(self, user):
        return bool(self.env['project.task'].with_user(user).search_count([('id', '=', self.task_cows.id)]))

    def _get_access_mode(self, user):
        return self.project_cows.with_user(user)._get_user_collaborator().access_mode

    # ------------------------------------------------------------
    # Visibility
    # ------------------------------------------------------------

    def test_project_shared_with_contact_hidden_from_sibling_contact(self):
        self.project_cows._add_collaborators(self.partner_a)

        self.assertTrue(self._can_see_project(self.user_a))
        self.assertFalse(self._can_see_project(self.user_b))
        with self.assertRaises(AccessError):
            self.project_cows.with_user(self.user_b).check_access('read')

    def test_project_shared_with_contact_visible_to_parent(self):
        self.project_cows._add_collaborators(self.partner_a)

        self.assertTrue(self._can_see_project(self.user_company))
        self.assertTrue(self._can_see_task(self.user_company))

    def test_project_shared_with_company_visible_to_children(self):
        self.assertFalse(self._can_see_project(self.user_a))

        self.project_cows._add_collaborators(self.company_partner)

        for user in (self.user_a, self.user_a_child, self.user_b):
            with self.subTest(user=user.login):
                self.assertTrue(self._can_see_project(user))
                self.assertTrue(self._can_see_task(user))

    def test_followed_task_not_visible_to_sibling(self):
        self.assertFalse(self._can_see_task(self.user_a))

        self.task_cows.message_subscribe([self.partner_a.id])

        self.assertTrue(self._can_see_task(self.user_a))
        self.assertFalse(self._can_see_task(self.user_b))

    def test_task_followed_by_company_visible_to_children(self):
        self.assertFalse(self._can_see_task(self.user_a))

        self.task_cows.message_subscribe([self.company_partner.id])

        self.assertTrue(self._can_see_task(self.user_a))
        self.assertTrue(self._can_see_task(self.user_b))

    # ------------------------------------------------------------
    # Access mode (_get_user_collaborator)
    # ------------------------------------------------------------

    def test_access_mode_own_collaborator(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='edit')

        collaborator = self.project_cows.with_user(self.user_a)._get_user_collaborator()
        self.assertEqual(collaborator.partner_id, self.partner_a)
        self.assertEqual(collaborator.access_mode, 'edit')

    def test_access_mode_parent_grants_more_permissive_mode(self):
        self.project_cows._add_collaborators(self.company_partner, access_mode='advanced_edit')
        self.project_cows._add_collaborators(self.partner_a, access_mode='view')

        self.assertEqual(self._get_access_mode(self.user_a), 'advanced_edit')
        self.assertEqual(self._get_access_mode(self.user_a_child), 'advanced_edit')
        self.assertEqual(self._get_access_mode(self.user_b), 'advanced_edit')

    def test_access_mode_parent_does_not_restrict_child(self):
        self.project_cows._add_collaborators(self.company_partner, access_mode='view')
        self.project_cows._add_collaborators(self.partner_a, access_mode='edit')

        self.assertEqual(self._get_access_mode(self.user_a), 'edit')
        self.assertEqual(self._get_access_mode(self.user_a_child), 'edit')
        self.assertEqual(self._get_access_mode(self.user_b), 'view')

    def test_access_mode_child_does_not_override(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='view')
        self.project_cows._add_collaborators(self.partner_a_child, access_mode='advanced_edit')

        self.assertEqual(self._get_access_mode(self.user_a), 'view')
        self.assertEqual(self._get_access_mode(self.user_a_child), 'advanced_edit')

    def test_access_mode_falls_back_on_children(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='edit')
        self.project_cows._add_collaborators(self.partner_b, access_mode='view')

        # the company itself is no collaborator: its most permissive child applies
        self.assertEqual(self._get_access_mode(self.user_company), 'edit')

    def test_access_mode_sibling_not_applied(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='advanced_edit')

        self.assertFalse(self.project_cows.with_user(self.user_b)._get_user_collaborator())

    # ------------------------------------------------------------
    # Write access (edit rule, stage/priority check)
    # ------------------------------------------------------------

    def _assert_can_edit(self, user, edit=True, advanced_edit=True):
        """ ``edit``: can write a basic field, ``advanced_edit``: can change the stage and priority """
        task = self.task_cows.with_user(user)
        if edit:
            task.write({'name': f'Edited by {user.login}'})
        else:
            with self.assertRaises(AccessError):
                task.write({'name': f'Edited by {user.login}'})
        if advanced_edit:
            task.write({'stage_id': self.project_cows.type_ids[1].id, 'priority': '1'})
        else:
            for vals in ({'stage_id': self.project_cows.type_ids[1].id}, {'priority': '1'}):
                with self.subTest(vals=vals), self.assertRaises(AccessError):
                    task.write(vals)

    def test_write_parent_grants_more_permissive_mode(self):
        self.project_cows._add_collaborators(self.company_partner, access_mode='advanced_edit')
        self.project_cows._add_collaborators(self.partner_a, access_mode='view')

        self._assert_can_edit(self.user_a)
        self._assert_can_edit(self.user_a_child)

    def test_write_child_does_not_grant_edit(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='view')
        self.project_cows._add_collaborators(self.partner_a_child, access_mode='advanced_edit')

        self._assert_can_edit(self.user_a, edit=False, advanced_edit=False)
        self._assert_can_edit(self.user_a_child)

    def test_write_child_does_not_grant_advanced_edit(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='edit')
        self.project_cows._add_collaborators(self.partner_a_child, access_mode='advanced_edit')

        self._assert_can_edit(self.user_a, advanced_edit=False)
        self._assert_can_edit(self.user_a_child)

    def test_write_falls_back_on_children(self):
        self.project_cows._add_collaborators(self.partner_a, access_mode='advanced_edit')
        self.project_cows._add_collaborators(self.partner_b, access_mode='view')

        self._assert_can_edit(self.user_company)
        self._assert_can_edit(self.user_b, edit=False, advanced_edit=False)


@tagged('post_install', '-at_install')
class TestProjectSharingSessionInfo(HttpCase, TestProjectSharingCommon):

    def _get_session_info(self):
        response = self.url_open(f'/my/projects/{self.project_portal.id}/project_sharing')
        self.assertEqual(response.status_code, 200)
        return json.loads(search(r'odoo\.__session_info__ = (.*);', response.text).group(1))

    def test_portal_session_info(self):
        password = 'chell_portal_user'
        self.user_portal.password = password
        collaborator = self.project_portal.collaborator_ids.filtered(
            lambda collaborator: collaborator.partner_id == self.user_portal.partner_id,
        )
        self.assertTrue(collaborator, "the portal user should be a collaborator of the project")

        self.authenticate(self.user_portal.login, password)
        for access_mode, can_advanced_edit in [('view', False), ('edit', False), ('advanced_edit', True)]:
            with self.subTest(access_mode=access_mode):
                collaborator.access_mode = access_mode
                self.assertEqual(
                    self._get_session_info()['portal_can_advanced_edit'], can_advanced_edit,
                    "The project sharing kanban hides its quick create based on this flag, "
                    "since the quick create assigns the stage of the column it is opened from.",
                )

        for allow_milestones in (True, False):
            self.project_portal.allow_milestones = allow_milestones
            self.assertEqual(self._get_session_info()['user_context']['allow_milestones'], allow_milestones)
