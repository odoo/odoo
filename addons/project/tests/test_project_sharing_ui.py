from markupsafe import Markup

from odoo import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.mail.tests.common import mail_new_test_user

@tagged('post_install', '-at_install')
class TestProjectSharingUi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_portal = cls.env['res.users'].with_context({'no_reset_password': True, 'mail_create_nolog': True}).create({
            'name': 'Georges',
            'login': 'georges1',
            'password': 'georges1',
            'email': 'georges@project.portal',
            'signature': 'SignGeorges',
            'notification_type': 'email',
            'group_ids': [Command.set([cls.env.ref('base.group_portal').id, cls.env.ref('project.group_project_milestone').id])],
        })

        cls.partner_portal = cls.env['res.partner'].with_context({'mail_create_nolog': True}).create({
            'name': 'Georges',
            'email': 'georges@project.portal',
            'company_id': False,
            'user_ids': [cls.user_portal.id],
        })
        cls.project_portal = cls.env['project.project'].with_context({'mail_create_nolog': True}).create({
            'name': 'Project Sharing',
            'privacy_visibility': 'portal',
            'alias_name': 'project+sharing',
            'partner_id': cls.partner_portal.id,
            'type_ids': [
                Command.create({'name': 'To Do', 'sequence': 1}),
                Command.create({'name': 'Done', 'sequence': 10})
            ],
            'allow_milestones': True,
        })
        cls.env.user.group_ids |= cls.env.ref('project.group_project_milestone')
        cls.project_portal.write({
            'collaborator_ids': [Command.create({'partner_id': cls.partner_portal.id, 'access_mode': 'advanced_edit'})],
        })
        cls.project_portal.allow_task_dependencies = True
        cls.project_portal.message_subscribe(partner_ids=mail_new_test_user(cls.env, 'alice', name='Alice').partner_id.ids)
        blocking_task = cls.env['project.task'].with_context({'mail_create_nolog': True}).create({
            'name': 'Test Task',
            'project_id': cls.env['project.project'].create({'name': 'Test Project'}).id,
        })
        task_source, task_target = cls.env['project.task'].with_context({'mail_create_nolog': True}).create([
            {
                'name': "Test Project Sharing",
                'project_id': cls.project_portal.id,
                'stage_id': cls.project_portal.type_ids.filtered(lambda stage: stage.sequence == 10)[:1].id,
            },
            {
                'name': 'Portal Task',
                'project_id': cls.project_portal.id,
                'depend_on_ids': blocking_task.ids,
                'stage_id': cls.project_portal.type_ids[0].id,
            },
            {'name': 'Source Task', 'project_id': cls.project_portal.id},
            {'name': 'Target Task', 'project_id': cls.project_portal.id},
        ])[2:]
        target_message = task_target.message_post(
            body="Target message",
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        link = f"{task_source.get_base_url()}/mail/message/{target_message.id}"
        task_source.message_post(
            body=Markup(
                '<a class="o_message_redirect" data-oe-model="mail.message" data-oe-id="%(id)s" href="%(link)s">%(link)s</a>'
            ) % {"id": target_message.id, "link": link},
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )

    def test_project_sharing(self):
        self.start_tour("/my/projects", 'portal_project_sharing_tour', login='georges1')
