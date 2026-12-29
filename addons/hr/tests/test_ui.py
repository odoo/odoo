# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import Form, HttpCase, tagged, new_test_user


@tagged('-at_install', 'post_install', 'is_tour')
class TestEmployeeUi(HttpCase):
    def test_employee_flow(self):
        # as payroll tap access will be overridden by hr_payroll
        is_payroll_installed = self.env['ir.module.module'].search_count([
            ('name', '=', 'hr_payroll'), ('state', '=', 'installed')])
        group = 'hr_payroll.group_hr_payroll_manager' if is_payroll_installed else 'hr.group_hr_manager'
        new_test_user(self.env, login='alice', groups=group)

        with Form(self.env['hr.skill.type']) as skill_type:
            skill_type.name = 'Best Music'
            with skill_type.skill_ids.new() as skill:
                skill.name = 'Fortunate Son'
            with skill_type.skill_ids.new() as skill:
                skill.name = 'Oh Mary'
            for x in range(10):
                with skill_type.skill_level_ids.new() as level:
                    level.name = f"level {x}"
                    level.level_progress = x * 10
                    level.default_level = x % 2
        skill_type.save()

        with Form(self.env['hr.skill.type']) as skill_type:
            skill_type.name = 'Music Certification'
            skill_type.is_certification = True
            with skill_type.skill_ids.new() as skill:
                skill.name = 'Piano'
            with skill_type.skill_ids.new() as skill:
                skill.name = 'Guitar'
            with skill_type.skill_level_ids.new() as level:
                level.name = "Certified"
                level.level_progress = 100
                level.default_level = True
        skill_type.save()

        self.start_tour("/odoo", 'hr_employee_flow_tour', login='alice', timeout=120)

        skill_type = self.env['hr.skill.type'].search([('name', '=', 'Cooking Skill')])
        self.assertEqual(skill_type.skill_level_ids.filtered('default_level').name, "Intermediate")
        employee = self.env['hr.employee'].search([('name', '=', 'Jony McHallyFace')])
        self.assertEqual(employee.resume_line_ids.filtered(lambda line: line.name == 'Mamie Rock').line_type_id.name, "Other Experience")
        self.assertEqual(set(employee.employee_skill_ids.skill_id.mapped('name')), {'Fortunate Son', 'Piano'})
        self.assertEqual(len(employee.version_ids), 2)
        self.assertTrue(employee.version_ids[0].contract_date_end)
        self.assertFalse(employee.version_ids[-1].contract_date_start)

    def test_create_employee_with_hr_rights(self):
        new_test_user(self.env, login='hr_user', groups='hr.group_hr_user')
        self.start_tour('/odoo', 'hr_officer_create_employee_tour', login='hr_user')

        employee = self.env['hr.employee'].search([('name', '=', 'My Employee')])
        self.assertEqual(len(employee.bank_account_ids), 3)
        allocations = employee.salary_distribution.values()
        self.assertTrue(all(allocation['amount_is_percentage'] for allocation in allocations))
        for allocation in allocations:
            self.assertAlmostEqual(allocation['amount'], 33.33, delta=0.011)
        self.assertAlmostEqual(sum(allocation['amount'] for allocation in allocations), 100.0)
