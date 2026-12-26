# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools import format_list


class AccountAnalyticAccount(models.Model):
    _inherit = 'account.analytic.account'
    _description = 'Analytic Account'

    project_ids = fields.One2many('project.project', 'account_id', string='Projects', export_string_translation=False)
    project_count = fields.Integer("Project Count", compute='_compute_project_count', export_string_translation=False)

    @api.depends('project_ids')
    def _compute_project_count(self):
        Project = self.env['project.project']
        project_count = defaultdict(int)
        for *accounts, count in Project._read_group([('auto_account_id', 'in', self.ids)], Project._get_plan_fnames(), ['__count']):
            for account in set(accounts):
                project_count[account.id] += count
        for account in self:
            account.project_count = project_count[account.id]

    @api.ondelete(at_uninstall=False)
    def _unlink_except_existing_tasks(self):
        projects = self.env['project.project'].search([('account_id', 'in', self.ids)])
        has_tasks = self.env['project.task'].search_count([('project_id', 'in', projects.ids)])
        if has_tasks:
            raise UserError(_('Please remove existing tasks in the project linked to the accounts you want to delete.'))

    def get_plan_change_warning(self, plan_id):
        self.check_access('write')
        new_plan = self.env['account.analytic.plan'].browse(plan_id)
        new_fname = new_plan._column_name()
        projects = self.env['project.project'].sudo().search([('auto_account_id', 'in', self.ids)])
        moved_projects = main_account_projects = conflicting_projects = projects.browse()
        for plan, accounts in self.grouped('plan_id').items():
            current_fname = plan._column_name()
            if current_fname == new_fname:
                continue
            plan_projects = projects.filtered_domain([(current_fname, 'in', accounts.ids)])
            if current_fname == 'account_id':
                main_account_projects |= plan_projects
            conflicting_projects |= plan_projects.filtered(new_fname) | (plan_projects & moved_projects)
            moved_projects |= plan_projects

        messages = []
        if main_account_projects:
            messages.append(self._get_project_account_removal_warning(main_account_projects))
        if conflicting_projects:
            values = {
                'plan': new_plan.root_id.name,
                'projects': format_list(self.env, conflicting_projects.mapped('display_name')),
            }
            if messages:
                messages.append(_("The account(s) will also be removed from the project(s) that already have an account in the '%(plan)s' plan: %(projects)s.", **values))
            else:
                messages.append(_("The analytic account(s) will be removed from the project(s) that already have an account in the '%(plan)s' plan: %(projects)s.", **values))
        if not messages:
            return False
        return "\n".join([" ".join(messages), _("Are you sure you want to continue?")])

    def _get_project_account_removal_warning(self, projects):
        return _(
            "Moving the analytic account(s) to another plan will exclude the related costs and revenues "
            "from the profitability of the following project(s): %(projects)s.",
            projects=format_list(self.env, projects.mapped('display_name')),
        )

    def _update_accounts_in_analytic_lines(self, new_fname, current_fname, accounts):
        super()._update_accounts_in_analytic_lines(new_fname, current_fname, accounts)
        if current_fname != new_fname:
            projects = self.env['project.project'].sudo().with_context(active_test=False).search([(current_fname, 'in', accounts.ids)])
            projects_to_clear = projects.filtered(new_fname)
            projects_to_clear.write({current_fname: False})
            for account, projects_to_move in (projects - projects_to_clear).grouped(current_fname).items():
                projects_to_move.write({new_fname: account.id, current_fname: False})

    def action_view_projects(self):
        kanban_view_id = self.env.ref('project.view_project_kanban').id
        domain = [('auto_account_id', '=', self.id)]
        result = {
            "type": "ir.actions.act_window",
            "res_model": "project.project",
            "views": [[kanban_view_id, "kanban"], [False, "form"]],
            "domain": domain,
            "context": {"create": False},
            "name": _("Projects"),
        }
        projects = self.env['project.project'].search(domain, limit=2)
        if len(projects) == 1:
            result['views'] = [(False, "form")]
            result['res_id'] = projects.id
        return result
