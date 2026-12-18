# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.tests import tagged, Form, HttpCase

@tagged('-at_install', 'post_install')
class SkillsTestUI(HttpCase):
    def test_ui(self):
        """The hr_skills tour runs on a skill type with ten levels and a certification skill type."""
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

        self.start_tour("/odoo", 'hr_skills_tour', login='admin')

    def test_ui2(self):
        """A skill type keeps a single default level, the last one flagged, in the onchange and on write."""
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

        for level_name in ('Intermediate', 'Expert'):
            skill_type_draft.skill_level_ids |= self.env['hr.skill.level'].new({
                'name': level_name,
                'default_level': True,
                'technical_is_new_default': True,
            })
            skill_type_draft._onchange_skill_level_ids()
            self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level').mapped('name'), [level_name])

        beginner_draft, intermediate_draft, _expert_draft = skill_type_draft.skill_level_ids
        for level_draft in (beginner_draft, intermediate_draft):
            level_draft.update({'default_level': True, 'technical_is_new_default': True})
            skill_type_draft._onchange_skill_level_ids()
            self.assertEqual(skill_type_draft.skill_level_ids.filtered('default_level'), level_draft)
        self.assertFalse(intermediate_draft.technical_is_new_default)

        # saved skill type: a single default level, the last one set
        with Form(self.env['hr.skill.type']) as skill_type_form:
            skill_type_form.name = 'Cooking Skill'
            with skill_type_form.skill_ids.new() as skill:
                skill.name = 'Macaroon'
            for level_name in ('Beginner', 'Intermediate', 'Expert'):
                with skill_type_form.skill_level_ids.new() as level:
                    level.name = level_name
                    level.default_level = True
        skill_type = skill_type_form.save()
        levels = skill_type.skill_level_ids.grouped('name')
        levels['Beginner'].default_level = True
        levels['Intermediate'].default_level = True
        self.assertEqual(skill_type.skill_level_ids.filtered('default_level').name, "Intermediate")
