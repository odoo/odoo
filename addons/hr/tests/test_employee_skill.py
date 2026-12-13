# Part of Odoo. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta
import datetime

from odoo import Command, fields

from odoo.exceptions import ValidationError
from odoo.tests import Form, new_test_user
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import expr_eval


class TestEmployeeSkills(TransactionCase):

    @classmethod
    def _create_skill_types(cls, vals_list):
        return cls.env['hr.skill.type'].create([
            {
                'name': vals['name'],
                'is_certification': vals.get('certificate', False),
                'skill_ids': [Command.create({'name': skill_val['name']}) for skill_val in vals['skills']],
                'skill_level_ids': [
                    Command.create({'name': level_val['name'], 'level_progress': level_val['level_progress']})
                    for level_val in vals['levels']
                ],
            }
            for vals in vals_list
        ])

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(
            cls.env.context,
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_notrack=True,
            tracking_disable=True,
        ))
        cls.company_a = cls.add_class_company('base.test_company', {'name': 'Company A'})
        cls.company_b = cls.add_class_company('base.test_company_template', {'name': 'Company B'})
        cls.employee = cls.env['hr.employee'].with_company(cls.company_a).create([
            {
                'name': 'Test Employee',
                'company_id': cls.company_a.id,
            },
        ])
        cls.certification, cls.language = cls._create_skill_types([
            {
                'name': "Certificate",
                'certificate': True,
                'skills': [
                    {'name': 'Odoo'},
                    {'name': 'Scrum'},
                ],
                'levels': [
                    {'name': '20%', 'level_progress': 20},
                    {'name': '50%', 'level_progress': 50},
                    {'name': '70%', 'level_progress': 70},
                    {'name': '100%', 'level_progress': 100},
                ],
            }, {
                'name': "Languages",
                'skills': [
                    {'name': 'Arabic'},
                    {'name': 'English'},
                    {'name': 'French'},
                ],
                'levels': [
                    {'name': 'A1', 'level_progress': 10},
                    {'name': 'A2', 'level_progress': 30},
                    {'name': 'B1', 'level_progress': 50},
                    {'name': 'B2', 'level_progress': 70},
                    {'name': 'C1', 'level_progress': 90},
                    {'name': 'C2', 'level_progress': 100},
                ],
            },
        ])

# |-------------------------------|  |----------------------------------|
# |           Skills              |  |              Level               |
# |-------------------------------|  |----------------------------------|---------------------------------|
# | Id  |  Skill Type  |   Name   |  |   Id  |  Skill Type  |   Name    | Index (in skill_type.level_ids) |
# |   1 |  Certificate |     Odoo |  |     1 |  Certificate |       20% |                               0 |
# |   2 |  Certificate |    Scrum |  |     2 |  Certificate |       50% |                               1 |
# |     |              |          |  |     3 |  Certificate |       70% |                               2 |
# |     |              |          |  |     4 |  Certificate |      100% |                               3 |
# |-------------------------------|  |----------------------------------|---------------------------------|
# |   2 |    Languages |  Arabic  |  |     5 |    Languages |        A1 |                               0 |
# |   3 |    Languages | English  |  |     6 |    Languages |        A2 |                               1 |
# |   4 |    Languages |  French  |  |     7 |    Languages |        B1 |                               2 |
# |     |              |          |  |     8 |    Languages |        B2 |                               3 |
# |     |              |          |  |     9 |    Languages |        C1 |                               4 |
# |     |              |          |  |    10 |    Languages |        C2 |                               5 |
# |-------------------------------|  |----------------------------------|---------------------------------|

# |-------------------------------------------------------------------------------------|
# |                                Employee Skill                                       |
# |-------------------------------------------------------------------------------------|
# |  Id  |  Skill Type  |  Skill  |  Level  | Certificate  |  Start Date  |  Stop Date  |
# |    1 |  Certificate |    Odoo |     50% |        True  |     24-03-02 |           - |
# |    2 |  Certificate |    Odoo |     20% |        True  |     24-01-01 |    24-04-01 | <- not present in current_employee_skill (because a valid certification for this skill exist)
# |    3 |    Languages | English |     A2  |       False  |     24-01-01 |           - |
# |    4 |    Languages |  Arabic |     A2  |       False  |     24-02-01 |           - |
# |    4 |    Languages |  Arabic |     A1  |       False  |     24-01-01 |    24-01-31 | <- not present in current_employee_skill (because this regular skill is expired)
# |-------------------------------------------------------------------------------------|

        cls.line1, cls.line2, cls.line3, cls.line4, cls.line5 = cls.env['hr.employee.skill'].create([
            {
                'skill_type_id': cls.certification.id,
                'skill_id': cls.certification.skill_ids[0].id,
                'skill_level_id': cls.certification.skill_level_ids[1].id,
                'employee_id': cls.employee.id,
                'valid_from': datetime.date(2024, 3, 2),
            }, {
                'skill_type_id': cls.certification.id,
                'skill_id': cls.certification.skill_ids[0].id,
                'skill_level_id': cls.certification.skill_level_ids[0].id,
                'employee_id': cls.employee.id,
                'valid_from': datetime.date(2024, 1, 1),
                'valid_to': datetime.date(2024, 4, 1),
            }, {
                'skill_type_id': cls.language.id,
                'skill_id': cls.language.skill_ids[1].id,
                'skill_level_id': cls.language.skill_level_ids[1].id,
                'employee_id': cls.employee.id,
                'valid_from': datetime.date(2024, 1, 1),
            }, {
                'skill_type_id': cls.language.id,
                'skill_id': cls.language.skill_ids[0].id,
                'skill_level_id': cls.language.skill_level_ids[1].id,
                'employee_id': cls.employee.id,
                'valid_from': datetime.date(2024, 2, 1),
            }, {
                'skill_type_id': cls.language.id,
                'skill_id': cls.language.skill_ids[0].id,
                'skill_level_id': cls.language.skill_level_ids[0].id,
                'employee_id': cls.employee.id,
                'valid_from': datetime.date(2024, 1, 1),
                'valid_to': datetime.date(2024, 1, 31),
            },
        ])

    def test_training_attendances_active_companies(self):
        """ The training attendances of the employees outside of the active companies are not
        displayed: their employee (and avatar) can not be read by the HR officers """
        company = self.employee.company_id
        other_company = self.company_b
        other_employee = self.env['hr.employee'].create({'name': 'Other Employee', 'company_id': other_company.id})
        course_type = self.env['hr.resume.line.type'].create({'name': 'Course', 'is_course': True})
        line, other_line = self.env['hr.resume.line'].create([{
            'name': 'Training',
            'employee_id': employee.id,
            'line_type_id': course_type.id,
        } for employee in (self.employee, other_employee)])
        hr_officer = new_test_user(
            self.env, login='skills_hr_officer', groups='hr.group_hr_user',
            company_id=company.id, company_ids=[(6, 0, (company | other_company).ids)],
        )
        action = self.env.ref('hr.hr_resume_lines_training_action')
        domain = expr_eval(action.domain, {'allowed_company_ids': company.ids})
        lines = self.env['hr.resume.line'].with_user(hr_officer).with_context(allowed_company_ids=company.ids).search(domain)
        self.assertIn(line, lines)
        self.assertNotIn(other_line, lines)
        lines.employee_id.read(['avatar_128'])


    def test_add_odoo_50_from_2_mar_to_infinite(self):
        employee_form = Form(self.employee)
        previous_employee_skills = self.employee.employee_skill_ids
        with employee_form.current_employee_skill_ids.new() as employee_skill_form:
            employee_skill_form.skill_type_id = self.certification
            employee_skill_form.skill_id = self.certification.skill_ids[0]
            employee_skill_form.skill_level_id = self.certification.skill_level_ids[1]
            employee_skill_form.valid_from = datetime.date(2024, 3, 2)

        employee = employee_form.save()
        new_employee_skill = employee.employee_skill_ids - previous_employee_skills
        self.assertFalse(new_employee_skill, "this certificate already exist for this date range")
        self.assertEqual(len(self.employee.employee_skill_ids.ids), 5)


    def test_archiving_vs_deleting_certification(self):
        employee_form = Form(self.employee)
        self.assertEqual(
            len(self.employee.employee_skill_ids.ids), 5, "The test employee should start with 5 skills."
        )

        # Remove one of certification from the setup (not expired certification)
        index = self.employee.current_employee_skill_ids.ids.index(self.line1.id)
        employee_form.current_employee_skill_ids.remove(index=index)
        employee = employee_form.save()
        self.assertEqual(len(employee.employee_skill_ids.ids), 5, "The test employee should have 5 skills")
        self.assertEqual(self.line1.valid_to, fields.Date.context_today(self) - relativedelta(days=1))

        # Remove one of certification from the setup (expired certification)
        index = self.employee.current_employee_skill_ids.ids.index(self.line1.id)
        employee_form.current_employee_skill_ids.remove(index=index)
        employee = employee_form.save()
        self.assertEqual(
            len(employee.employee_skill_ids.ids),
            4,
            "The test employee should have 4 skills since the expired certification is removed"
        )


    def test_multiple_exact_same_skills_are_deduplicated_before_creation(self):
        """
        Assert that when you add multiple entries of the same skill:level,
        only one applicant skill will be created.
        """
        employee_form = Form(self.employee)
        previous_employee_skills = self.employee.employee_skill_ids
        for i in range(3):
            with employee_form.current_employee_skill_ids.new() as employee_skill_form:
                employee_skill_form.skill_type_id = self.certification
                employee_skill_form.skill_id = self.certification.skill_ids[0]
                employee_skill_form.skill_level_id = self.certification.skill_level_ids[1]
        employee_form.save()
        new_skill = self.employee.employee_skill_ids - previous_employee_skills

        self.assertTrue(new_skill)
        self.assertEqual(len(new_skill), 1)
        self.assertEqual(new_skill.valid_from, fields.Date.context_today(self))
        self.assertEqual(len(self.employee.employee_skill_ids), 6)


    def test_rpc_call_editing_range_date_regular_skill(self):
        """
            This test is to ensure if a client call directly the create without our form view or with a custom
            then he can modify the date range of a regular skill

            French level for Employee Test
            start:
                    2025-01-15        2025-03-20                             2025-05-20
            -------------|-----------------|--------------------------------------|------------------
                        A1                 A2                                     B1
            stop:
                    2025-01-15                          2025-04-20           2025-05-20
            -------------|----------------------------------|---------------------|------------------
                        A1                                  A2                    B1
        """

        french_a1, french_a2, _ = self.env['hr.employee.skill'].create([
            {
                'skill_type_id': self.language.id,
                'skill_id': self.language.skill_ids[2].id,
                'skill_level_id': self.language.skill_level_ids[0].id,
                'employee_id': self.employee.id,
                'valid_from': datetime.date(2025, 1, 15),
                'valid_to': datetime.date(2025, 3, 19),
            }, {
                'skill_type_id': self.language.id,
                'skill_id': self.language.skill_ids[2].id,
                'skill_level_id': self.language.skill_level_ids[1].id,
                'employee_id': self.employee.id,
                'valid_from': datetime.date(2025, 3, 20),
                'valid_to': datetime.date(2025, 5, 19),
            }, {
                'skill_type_id': self.language.id,
                'skill_id': self.language.skill_ids[2].id,
                'skill_level_id': self.language.skill_level_ids[2].id,
                'employee_id': self.employee.id,
                'valid_from': datetime.date(2025, 5, 20)
            },
        ])
        french_a2.write({'valid_from': datetime.date(2025, 4, 20)})
        french_a1.write({'valid_to': datetime.date(2025, 4, 19)})
        self.assertEqual(french_a1.valid_to, datetime.date(2025, 4, 19))
        self.assertEqual(french_a2.valid_from, datetime.date(2025, 4, 20))
        with self.assertRaises(ValidationError):
            french_a1.write({'valid_to': datetime.date(2025, 4, 25)})
        with self.assertRaises(ValidationError):
            french_a2.write({'valid_from': datetime.date(2025, 2, 25)})

    def test_expire_current_certification_with_one_expired_for_the_same_date(self):
        employee_form = Form(self.employee)
        previous_employee_skills = self.employee.employee_skill_ids

        with employee_form.current_employee_skill_ids.new() as employee_skill_form:
            employee_skill_form.skill_type_id = self.certification
            employee_skill_form.skill_id = self.certification.skill_ids[0]
            employee_skill_form.skill_level_id = self.certification.skill_level_ids[2]
            employee_skill_form.valid_from = fields.Date.context_today(self) - relativedelta(years=2)
            employee_skill_form.valid_to = fields.Date.context_today(self) + relativedelta(years=2)
        employee_form.save()
        new_skill = self.employee.employee_skill_ids - previous_employee_skills

        with employee_form.current_employee_skill_ids.new() as employee_skill_form:
            employee_skill_form.skill_type_id = self.certification
            employee_skill_form.skill_id = self.certification.skill_ids[0]
            employee_skill_form.skill_level_id = self.certification.skill_level_ids[2]
            employee_skill_form.valid_from = fields.Date.context_today(self) - relativedelta(years=2)
            employee_skill_form.valid_to = fields.Date.context_today(self) - relativedelta(days=1)
        employee_form.save()

        self.assertEqual(len(self.employee.employee_skill_ids), 7)

        index = self.employee.current_employee_skill_ids.ids.index(new_skill.id)
        employee_form.current_employee_skill_ids.remove(index=index)
        employee_form.save()
        self.assertEqual(len(self.employee.employee_skill_ids), 6, "the certification is removed because an other expired certification has the same validity range")

    def test_update_and_delete_same_skill_in_one_write(self):
        """ A skill both updated and deleted in the same write is only deleted, the other updates
        are still applied. """
        today = fields.Date.context_today(self)
        self.employee.write({'current_employee_skill_ids': [
            Command.update(self.line3.id, {'skill_level_id': self.language.skill_level_ids[2].id}),
            Command.update(self.line4.id, {'skill_level_id': self.language.skill_level_ids[2].id}),
            Command.delete(self.line4.id),
        ]})
        current_skills = self.employee.current_employee_skill_ids
        self.assertEqual(self.line3.valid_to, today - relativedelta(days=1), "English A2 should be archived")
        self.assertEqual(self.line4.valid_to, today - relativedelta(days=1), "Arabic A2 should be archived")
        self.assertEqual(
            current_skills.filtered(lambda s: s.skill_type_id == self.language).mapped('display_name'),
            ['English: B1'],
            "English should be updated to B1 and Arabic should be removed",
        )


    def test_company_specific_skill_type_not_proposed(self):
        self.certification.company_id = self.company_b
        self.language.company_id = self.company_a
        EmployeeSkill = self.env['hr.employee.skill'].with_context(default_employee_id=self.employee.id)
        self.assertFalse(EmployeeSkill._default_skill_type_id().company_id - self.company_a)
        self.assertNotEqual(EmployeeSkill.with_context(certificate_skill=True)._default_skill_type_id(), self.certification,
            "The certification type of another company is not proposed")
        # "Update Skills" dialog: the skill types are filtered on the company of the employee skill
        self.assertIn("company_id", EmployeeSkill.fields_get(['skill_type_id'])['skill_type_id']['domain'])
        views = EmployeeSkill.get_views([(self.env.ref('hr.employee_skill_view_form').id, 'form')])
        self.assertIn('company_id', views['models']['hr.employee.skill']['fields'],
            "The company is loaded in the dialog to evaluate the skill type domain")


    def test_certifications_help_data(self):
        EmployeeSkill = self.env['hr.employee.skill']
        self.assertTrue(EmployeeSkill.get_help_data([])['has_certification_skill_type'])
        self.env['hr.skill.type'].search([('is_certification', '=', True)]).is_certification = False
        self.assertFalse(EmployeeSkill.get_help_data([])['has_certification_skill_type'])

    def test_company_specific_skill_type_hidden_on_employee_company_change(self):
        """ Moving an employee to another company hides the skills of a type dedicated to the
            former company, without any error, and shows them again when coming back. """
        self.language.company_id = self.company_a
        language_skills = self.employee.employee_skill_ids.filtered(lambda s: s.skill_type_id == self.language)
        self.assertTrue(language_skills)
        self.assertLessEqual(language_skills.filtered(lambda s: not s.valid_to), self.employee.current_employee_skill_ids)

        self.employee.company_id = self.company_b
        self.assertFalse(self.employee.current_employee_skill_ids.filtered(lambda s: s.skill_type_id == self.language))
        self.assertFalse(self.employee.skill_ids & self.language.skill_ids)
        self.assertTrue(language_skills.exists(), "The hidden skills are kept")
        self.assertTrue(self.employee.current_employee_skill_ids.filtered(lambda s: s.skill_type_id == self.certification),
            "The skills of a shared type stay visible")

        self.employee.company_id = self.company_a
        self.assertLessEqual(language_skills.filtered(lambda s: not s.valid_to), self.employee.current_employee_skill_ids)
        self.assertTrue(self.employee.skill_ids & self.language.skill_ids)

    def test_company_specific_skill_type_hidden_on_skill_type_company_change(self):
        self.language.company_id = self.company_b
        self.assertFalse(self.employee.current_employee_skill_ids.filtered(lambda s: s.skill_type_id == self.language))
        self.language.company_id = False
        self.assertTrue(self.employee.current_employee_skill_ids.filtered(lambda s: s.skill_type_id == self.language))
