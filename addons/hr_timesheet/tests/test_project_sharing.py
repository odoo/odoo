from odoo import Command
from odoo.tests import Form, HttpCase, tagged


@tagged('post_install', '-at_install')
class TestProjectSharingHrTimesheet(HttpCase):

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
                Command.create({'name': 'Done', 'sequence': 10}),
            ],
            'allow_milestones': True,
        })
        cls.env.user.group_ids |= cls.env.ref('project.group_project_milestone')

    def test_portal_user_can_access_shared_global_project_with_timesheet_in_another_company(self):
        """
        A portal user from Company A should be able to access a global project
        (no company set) shared with them, even when a timesheet entry on that
        project was recorded under a different company (Company 2).
        """
        company_2 = self.add_company('base.test_company')
        employee = self.env['hr.employee'].create({
            'name': 'Employee',
            'company_id': company_2.id,
        })
        self.project_portal.collaborator_ids.filtered(
            lambda c: c.partner_id == self.partner_portal
        ).write({'access_mode': 'advanced_edit'})
        task_portal = self.env['project.task'].create({
            'name': 'Test',
            'project_id': self.project_portal.id,
        })
        self.env['account.analytic.line'].with_company(company_2).create({
            'project_id': self.project_portal.id,
            'task_id': task_portal.id,
            'name': 'Timesheet under Company 2',
            'unit_amount': 4,
            'employee_id': employee.id,
        })

        # Verify portal HTTP routes (/my/projects and /my/projects/<id>/project_sharing) succeed
        self.authenticate('georges1', 'georges1')
        res_projects = self.url_open('/my/projects')
        self.assertEqual(res_projects.status_code, 200)
        self.assertIn(b'Project Sharing', res_projects.content)

        res_sharing = self.url_open(f'/my/projects/{self.project_portal.id}/project_sharing')
        self.assertEqual(res_sharing.status_code, 200)

        # Verify portal user can load project sharing views, search/read tasks & portal timesheets, and edit tasks
        TaskPortal = self.env['project.task'].with_user(self.user_portal).with_context(
            default_project_id=self.project_portal.id,
            active_id=self.project_portal.id,
        )
        views = TaskPortal.get_views([
            (self.env.ref('project.project_sharing_project_task_view_kanban').id, 'kanban'),
            (self.env.ref('project.project_sharing_project_task_view_tree').id, 'list'),
            (self.env.ref('project.project_sharing_project_task_view_form').id, 'form'),
            (self.env.ref('project.project_sharing_project_task_view_search').id, 'search'),
        ])
        self.assertIn('kanban', views['views'])
        self.assertIn('list', views['views'])
        self.assertIn('form', views['views'])

        records = TaskPortal.web_search_read(
            [('project_id', '=', self.project_portal.id)],
            {
                'name': {},
                'stage_id': {'fields': {'display_name': {}}},
                'effective_hours': {},
                'allow_timesheets': {},
                'show_portal_timesheets': {},
            },
        )['records']
        self.assertEqual([r['id'] for r in records], [task_portal.id])

        read_data = task_portal.with_user(self.user_portal).web_read({
            'name': {},
            'effective_hours': {},
            'total_hours_spent': {},
            'portal_timesheet_ids': {'fields': {'name': {}, 'unit_amount': {}}},
        })[0]
        self.assertEqual(read_data['name'], 'Test')
        self.assertEqual(read_data['effective_hours'], 4.0)

        # Move the shared task to Done as portal user
        done_stage = self.project_portal.type_ids.filtered(lambda s: s.name == 'Done')
        task_portal.with_user(self.user_portal).write({'stage_id': done_stage.id})
        self.assertEqual(task_portal.stage_id, done_stage)

        # Cover hr_timesheet/models/ir_http.py (session_info + get_timesheet_uoms)
        self.authenticate('admin', 'admin')
        self.env['res.users.settings']._find_or_create_for_user(self.env.ref('base.user_admin'))
        session_info = self.make_jsonrpc_request('/web/session/get_session_info', {})
        self.assertIn('uom_ids', session_info)
