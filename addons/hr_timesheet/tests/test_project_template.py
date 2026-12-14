from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProjectProjectTemplate(TransactionCase):


    def test_convert_project_template_into_regular_project_analytics(self):
        template_project = self.env["project.project"].create(
            {
                "name": "Template Project Timesheet",
                "is_template": True,
                "allow_timesheets": True,
            }
        )
        self.assertFalse(template_project.account_id, "The template project shouldn't have analytic account before conversion")
        template_project.action_undo_convert_to_template()
        self.assertFalse(template_project.is_template, "The project should not be a template anymore after conversion")
        self.assertTrue(template_project.account_id, "Converting a template project with timesheets enabled into a regular project should create an analytic account")

    def test_create_task_from_template_without_project_in_timesheetable_project(self):
        """
        Creating a task from a template without a project.
        It should only enable timesheets if the project has timesheets enabled, as well as copying the allocated hours.
        """
        project = self.env["project.project"].create({
            "name": "Test Project",
        })
        template_task_without_project = self.env["project.task"].create({
            "name": "Task Template without Project",
            "project_id": False,
            "is_template": True,
            "allocated_hours": 5.0,
        })

        project.allow_timesheets = False
        self.assertTrue(template_task_without_project.allow_timesheets, "The template task should have timesheets enabled as it is a template without project.")
        task_1_id = template_task_without_project.with_context(default_project_id=project.id).action_create_from_template()
        task_1 = self.env["project.task"].browse(task_1_id)
        self.assertFalse(task_1.allow_timesheets, "The created task should not have timesheets enabled as the project has timesheets disabled.")
        self.assertEqual(task_1.allocated_hours, 0.0, "The created task should not have allocated hours as the project has timesheets disabled.")

        project.allow_timesheets = True
        task_2_id = template_task_without_project.with_context(default_project_id=project.id).action_create_from_template()
        task_2 = self.env["project.task"].browse(task_2_id)
        self.assertTrue(task_2.allow_timesheets, "The created task should have timesheets enabled as the project has timesheets enabled.")
        self.assertEqual(task_2.allocated_hours, 5.0, "The created task should have the same allocated hours as the template as the project has timesheets enabled.")

    def _setup_import_template(self):
        self.AccountLine = self.env['account.analytic.line']

    def fetch_template_for_timesheet(self, is_timesheet):
        return self.AccountLine.with_context(is_timesheet=is_timesheet).get_import_templates()

    def test_import_template(self):
        self._setup_import_template()
        template = self.fetch_template_for_timesheet(True)
        self.assertEqual(len(template), 1)
        self.assertEqual(
            template[0]['template'], '/hr_timesheet/static/xls/timesheets_import_template.xlsx',
        )
        template = self.fetch_template_for_timesheet(False)
        self.assertEqual(template, [])
        template = self.fetch_template_for_timesheet(None)
        self.assertEqual(template, [])

    def test_template_created_not_having_analytic_account(self):
        template_project, normal_project = self.env["project.project"].create(
            [
                {
                    "name": "Template Project",
                    "is_template": True,
                    "allow_timesheets": True,
                },
                {
                    "name": "Normal Project",
                    "is_template": False,
                    "allow_timesheets": True,
                },
            ]
        )

        self.assertFalse(template_project.account_id, "The template project shouldn't have analytic account")
        self.assertTrue(normal_project.account_id, "A normal project should have a analytic account")
