# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import html2plaintext


class ProjectTask(models.Model):
    _inherit = 'project.task'

    todo_conversion_user_ids = fields.Many2many(
        'res.users', string='Conversion Assignees',
        compute='_compute_todo_conversion_user_ids',
        inverse='_inverse_todo_conversion_user_ids',
        ui_domain=lambda self: f"""[
            '|',
                '&',
                    ('share', '=', False),
                    ('all_group_ids', 'in', [{self.env.ref('project.group_project_user').id}]),
                ('id', 'in', project_sharing_portal_user_ids),
            ('active', '=', True),
            '|',
                ('company_id', '=?', company_id),
                ('company_ids', 'in', company_id),
        ]""",
    )

    def _get_todo_conversion_assignees(self, users):
        self.ensure_one()
        return users.filtered_domain([
            '|',
                '&',
                    ('share', '=', False),
                    ('all_group_ids', 'in', [self.env.ref('project.group_project_user').id]),
                ('id', 'in', self.project_sharing_portal_user_ids.ids),
            ('active', '=', True),
            '|',
                ('company_id', '=?', self.company_id.id),
                ('company_ids', 'in', self.company_id.id),
        ])

    @api.depends('user_ids', 'company_id', 'project_sharing_portal_user_ids')
    def _compute_todo_conversion_user_ids(self):
        for task in self:
            task.todo_conversion_user_ids = task._get_todo_conversion_assignees(task.user_ids)

    def _inverse_todo_conversion_user_ids(self):
        for task in self:
            task.user_ids = task.todo_conversion_user_ids

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') and not vals.get('project_id') and not vals.get('parent_id'):
                if vals.get('description'):
                    # Generating name from first line of the description
                    text = html2plaintext(vals['description'])
                    name = text.strip().replace('*', '').partition("\n")[0]
                    vals['name'] = (name[:97] + '...') if len(name) > 100 else name
                else:
                    vals['name'] = self.env._('Untitled to-do')
        return super().create(vals_list)

    def action_convert_to_task(self):
        self.ensure_one()
        self.company_id = self.project_id.company_id
        users = self._get_todo_conversion_assignees(self.user_ids)
        if self.user_ids != users:
            self.user_ids = users
        return {
            'view_mode': 'form',
            'res_model': 'project.task',
            'res_id': self.id,
            'type': 'ir.actions.act_window',
        }

    @api.model
    def get_todo_views_id(self):
        """ Returns the ids of the main views used in the To-Do app.

        :return: a list of views id and views type
                 e.g. [(kanban_view_id, "kanban"), (list_view_id, "list"), ...]
        :rtype: list(tuple())
        """
        return [
            (self.env['ir.model.data']._xmlid_to_res_id("project_todo.project_task_view_todo_kanban"), "kanban"),
            (self.env['ir.model.data']._xmlid_to_res_id("project_todo.project_task_view_todo_tree"), "list"),
            (self.env['ir.model.data']._xmlid_to_res_id("project_todo.project_task_view_todo_form"), "form"),
            (self.env['ir.model.data']._xmlid_to_res_id("project_todo.project_task_view_todo_calendar"), "calendar"),
            (self.env['ir.model.data']._xmlid_to_res_id("project_todo.project_task_view_todo_activity"), "activity"),
        ]

    def _notify_get_recipients_groups(self, message, model_description):
        groups = super()._notify_get_recipients_groups(message, model_description)
        self.ensure_one()
        if not self.project_id:
            for group_name, _group_method, group_data in groups:
                if group_name == 'portal':
                    group_data['has_button_access'] = False

        return groups
