# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged, users
from odoo.addons.base.tests.common import HttpCaseWithUserDemo


@tagged('post_install', '-at_install')
class TestTodoUi(HttpCaseWithUserDemo):

    @users('admin')
    def test_tour_project_task_activities_split(self):
        """ Activities linked to project.task records can appear either in the
            'Task', either in the 'To-Do' category, depending on wether they are
            linked to a project or not. This test ensures that:
                - activities linked to records with no project_id set and no
                  parent are listed in the 'To-Do' category
                - activities linked to records with either project_id set or
                  linked to a parent task are listed in the 'Task' category
        """
        self.env.user.tz = "UTC"
        project = self.env['project.project'].create([{'name': 'Test project'}])
        stage = self.env['project.task.type'].create([{
            'name': 'Test Stage',
            'project_ids': project.ids,
        }])
        private_task, task = self.env['project.task'].create([{
            'name': 'New To-Do!',
            'project_id': False,
        }, {
            'name': 'New Task!',
            'project_id': project.id,
            'stage_id': stage.id,
            'child_ids': [
                Command.create({
                    'name': 'New Sub-Task!',
                    'project_id': project.id,
                }),
            ]
        }])

        subtask = task.child_ids
        task.activity_schedule(act_type_xmlid='mail.mail_activity_data_todo', user_id=self.env.uid)
        subtask.activity_schedule(act_type_xmlid='mail.mail_activity_data_todo', user_id=self.env.uid)
        private_task.activity_schedule(act_type_xmlid='mail.mail_activity_data_todo', user_id=self.env.uid)

        # Ensure that all activities appear in the systray under the good category
        # name and that clicking on this category opens the correct view where only
        # records of this category are listed.
        self.start_tour("/odoo", 'project_task_activities_split', login="admin")

    def test_tour_todo_main_ui_functions(self):
        """ This test ensure that the main ui functionalities are working including:
        - Create a personal stage from the kanban view
        - Moving a personal stage in the kanban view
        - Create a personal task from the kanban view
        - Opening the form view of a task from the kanban view
        - Mark a task as done from the todo form view
        - Convert a todo to a task
        """
        self.env.ref('base.user_admin').write({
            'email': 'mitchell.admin@example.com',
        })
        self.start_tour("/odoo", 'project_todo_main_functions', login='admin')

    @users('admin')
    def test_project_todo_history(self):
        """This tour will check that the history works properly."""

        self.env['project.task'].create({
            'name': 'Test History Todo',
            'project_id': False
        })

        self.start_tour('/odoo?debug=1', 'project_todo_history_tour', login='admin')

    @users('admin')
    def test_project_todo_last_history_steps(self):
        """Restoring a version then editing and saving again must not raise a history divergence error."""
        self.env['project.task'].create({
            'name': 'Test History Todo',
            'project_id': False,
        })

        self.start_tour('/odoo?debug=1,tests', 'project_todo_last_history_steps_tour', login='admin')
