# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import date

from odoo import Command
from odoo.tests import Form, TransactionCase, freeze_time, new_test_user, tagged


@tagged('-at_install', 'post_install')
class TestEmployeeUi(TransactionCase):
    def test_employee_profile_tour(self):
        user = new_test_user(self.env, login='davidelora', groups='base.group_user')
        johnny_user = new_test_user(self.env, login="johnny", name="Johnny H.")

        johnny_emp, _david_emp = self.env['hr.employee'].create([{
            'name': 'Johnny H.',
            "user_id": johnny_user.id,
        }, {
            'name': 'David Elora',
            'user_id': user.id,
        }])

        # Open Employees app (public directory kanban) as a regular internal user
        PublicEmployee = self.env['hr.employee.public'].with_user(user)
        views = PublicEmployee.get_views([(False, 'kanban'), (False, 'form')])
        self.assertIn('kanban', views['views'])
        self.assertIn('form', views['views'])
        records = PublicEmployee.web_search_read(
            [('name', '=', 'Johnny H.')],
            {'name': {}, 'work_email': {}},
        )['records']
        self.assertEqual([r['id'] for r in records], [johnny_emp.id])

        # Open Johnny H.'s public profile form view
        johnny_public = PublicEmployee.browse(johnny_emp.id)
        public_form = Form(johnny_public)
        self.assertEqual(public_form.name, 'Johnny H.')

        # Open My Preferences form view for davidelora
        prefs_action = self.env.ref('hr.res_users_action_my').sudo().read(['view_id'])[0]
        self.assertEqual(prefs_action['view_id'][0], self.env.ref('hr.res_users_view_form_preferences').id)
        prefs_form = Form(user.with_user(user), view='hr.res_users_view_form_preferences')
        self.assertEqual(prefs_form.name, user.name)

    @freeze_time('2024-01-01')
    def test_version_timeline_auto_save_tour(self):
        # as payroll tap access will be overridden by hr_payroll
        is_payroll_installed = self.env['ir.module.module'].search_count([
            ('name', '=', 'hr_payroll'), ('state', '=', 'installed')])
        group = 'hr_payroll.group_hr_payroll_manager' if is_payroll_installed else 'hr.group_hr_manager'
        user = new_test_user(self.env, login='alice', groups=group)
        bob_user = new_test_user(self.env, login="Bob", name="Bob M.")

        _, bob_employee = self.env['hr.employee'].create([
            {
                'name': 'Alice',
                'user_id': user.id,
            },
            {
                'name': 'Bob M.',
                "user_id": bob_user.id,
                'employee_type_id': self.env.ref('hr.contract_type_employee').id,
            },
        ])

        bob_as_alice = bob_employee.with_user(user)
        self.assertFalse(bob_as_alice.contract_date_start)

        # Set contract start date and save via Form
        with Form(bob_as_alice) as emp_form:
            emp_form.contract_date_start = date(2024, 1, 10)
        self.assertEqual(bob_employee.version_id.contract_date_start, date(2024, 1, 10))

        # Set contract end date (and confirm "Correct terms" -> fixed_term=True)
        with Form(bob_as_alice) as emp_form:
            emp_form.contract_date_end = date(2024, 1, 11)
        bob_as_alice.write({'fixed_term': True})
        self.assertEqual(bob_employee.version_id.contract_date_end, date(2024, 1, 11))
        self.assertTrue(bob_employee.version_id.fixed_term)

        # Create a new version after the contract end date -> new version has no contract
        new_version = bob_as_alice.create_version({'date_version': '2024-01-12'})
        self.assertEqual(new_version, bob_employee.version_ids[-1])
        self.assertFalse(bob_employee.version_ids[-1].contract_date_start)

    def test_create_employee_with_hr_rights(self):
        hr_user = new_test_user(self.env, login='hr_user', groups='hr.group_hr_user')
        Employee = self.env['hr.employee'].with_user(hr_user)
        views = Employee.get_views([(False, 'kanban'), (False, 'form')])
        self.assertIn('kanban', views['views'])
        self.assertIn('form', views['views'])

        with Form(Employee) as emp_form:
            emp_form.name = 'My Employee'

        emp = self.env['hr.employee'].search([('name', 'ilike', 'My Employee')])
        self.assertTrue(emp)
        self.assertEqual(emp.name, 'My Employee')

    def test_first_contract_date_with_hr_user_rights(self):
        hr_user = new_test_user(self.env, login='hr_user', groups='hr.group_hr_user')
        Employee = self.env['hr.employee'].with_user(hr_user)
        views = Employee.get_views([
            (self.env.ref('hr.hr_kanban_view_employees').id, 'kanban'),
            (False, 'search'),
        ])
        self.assertIn('first_contract_date', views['models']['hr.employee']['fields'])
        result = Employee.web_search_read(
            [],
            {
                'name': {},
                'first_contract_date': {},
                'contract_date_end': {},
                'version_ids': {'fields': {'date_version': {}, 'contract_date_start': {}, 'contract_date_end': {}}},
                'hr_icon_display': {},
                'show_hr_icon_display': {},
            },
        )
        self.assertIsInstance(result['records'], list)

    def test_skills_tour(self):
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
        best_music = skill_type.save()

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
        music_cert = skill_type.save()

        # Create employee Jony McHallyFace
        with Form(self.env['hr.employee']) as emp_form:
            emp_form.name = 'Jony McHallyFace'
        employee = emp_form.save()

        # Add a Resume experience line and then edit its type to Other Experience
        with Form(employee) as emp_form:
            with emp_form.resume_line_ids.new() as resume_line:
                resume_line.name = 'Mamie Rock'
                resume_line.date_start = date(2017, 12, 5)
                resume_line.description = '<p>Sang some songs and played some music</p>'
        self.assertEqual(employee.resume_line_ids.mapped('name'), ['Mamie Rock'])

        other_experience = self.env.ref('hr.resume_type_experience')
        with Form(employee) as emp_form:
            with emp_form.resume_line_ids.edit(0) as resume_line:
                resume_line.line_type_id = other_experience
        self.assertEqual(employee.resume_line_ids.line_type_id, other_experience)

        # Add regular skill (Fortunate Son, level 2) and certification (Piano, Certified)
        fortunate_son = best_music.skill_ids.filtered(lambda s: s.name == 'Fortunate Son')
        level_2 = best_music.skill_level_ids.filtered(lambda l: l.name == 'level 2')
        piano = music_cert.skill_ids.filtered(lambda s: s.name == 'Piano')

        with Form(employee) as emp_form:
            with emp_form.current_employee_skill_ids.new() as emp_skill:
                emp_skill.skill_type_id = best_music
                emp_skill.skill_id = fortunate_son
                emp_skill.skill_level_id = level_2
        self.assertIn(fortunate_son, employee.current_employee_skill_ids.skill_id)

        with Form(employee) as emp_form:
            with emp_form.current_employee_skill_ids.new() as emp_skill:
                emp_skill.skill_type_id = music_cert
                emp_skill.skill_id = piano
                emp_skill.valid_from = date(2025, 2, 3)
                emp_skill.valid_to = date(2025, 3, 4)

        self.assertEqual(employee.current_employee_skill_ids.skill_id, fortunate_son | piano)
        piano_skill = employee.current_employee_skill_ids.filtered(lambda s: s.skill_id == piano)
        self.assertEqual(piano_skill.skill_level_id.name, 'Certified')
        self.assertEqual(piano_skill.valid_from, date(2025, 2, 3))
        self.assertEqual(piano_skill.valid_to, date(2025, 3, 4))

    def test_skills_type_tour(self):
        # Exercise the onchange that enforces a single default_level when toggling boolean_toggle_load
        skill_type_draft = self.env['hr.skill.type'].new({
            'name': 'Cooking Skill',
            'skill_ids': [Command.create({'name': 'Macaroon'})],
            'skill_level_ids': [
                Command.create({'name': 'Beginner', 'default_level': True, 'technical_is_new_default': True}),
            ],
        })
        skill_type_draft._onchange_skill_level_ids()
        self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), ['Beginner'])

        skill_type_draft.skill_level_ids |= self.env['hr.skill.level'].new({
            'name': 'Intermediate',
            'default_level': True,
            'technical_is_new_default': True,
        })
        skill_type_draft._onchange_skill_level_ids()
        self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), ['Intermediate'])

        skill_type_draft.skill_level_ids |= self.env['hr.skill.level'].new({
            'name': 'Expert',
            'default_level': True,
            'technical_is_new_default': True,
        })
        skill_type_draft._onchange_skill_level_ids()
        self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), ['Expert'])

        beginner_draft, intermediate_draft, _expert_draft = skill_type_draft.skill_level_ids
        beginner_draft.update({'default_level': True, 'technical_is_new_default': True})
        skill_type_draft._onchange_skill_level_ids()
        self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), ['Beginner'])

        intermediate_draft.update({'default_level': True, 'technical_is_new_default': True})
        skill_type_draft._onchange_skill_level_ids()
        self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), ['Intermediate'])
        self.assertFalse(intermediate_draft.technical_is_new_default)

        # Persist Cooking Skill via Form and verify create/write default_level exclusivity
        with Form(self.env['hr.skill.type']) as st_form:
            st_form.name = 'Cooking Skill'
            with st_form.skill_ids.new() as skill:
                skill.name = 'Macaroon'
            with st_form.skill_level_ids.new() as level:
                level.name = 'Beginner'
                level.default_level = True
            with st_form.skill_level_ids.new() as level:
                level.name = 'Intermediate'
                level.default_level = True
            with st_form.skill_level_ids.new() as level:
                level.name = 'Expert'
                level.default_level = True
        skill_type = st_form.save()
        beginner = skill_type.skill_level_ids.filtered(lambda l: l.name == 'Beginner')
        intermediate = skill_type.skill_level_ids.filtered(lambda l: l.name == 'Intermediate')
        beginner.default_level = True
        intermediate.default_level = True

        default_levels = self.env['hr.skill.level'].search([
            ('default_level', '=', True),
            ('skill_type_id', '=', skill_type.id),
        ])
        self.assertEqual(len(default_levels), 1)
        self.assertEqual(default_levels.name, "Intermediate")
