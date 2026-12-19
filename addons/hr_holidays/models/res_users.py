# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, Command
from odoo.addons.hr.models.res_users import related_employee_field
from odoo.addons.mail.models.res_users import OutOfOfficePeriod
from odoo.addons.mail.tools.discuss import Store


class ResUsers(models.Model):
    _inherit = "res.users"

    leave_back_datetime = fields.Datetime(**related_employee_field('leave_back_datetime'))
    leave_back_in_afternoon = fields.Boolean(**related_employee_field('leave_back_in_afternoon'))
    leave_date_to = fields.Date(**related_employee_field('leave_date_to'))
    leave_next_datetime = fields.Datetime(**related_employee_field('leave_next_datetime'))

    def _clean_leave_responsible_users(self):
        # self = old bunch of leave responsibles
        # This method compares the current leave managers
        # and remove the access rights to those who don't
        # need them anymore
        approver_group = 'hr_holidays.group_hr_holidays_responsible'
        if not any(u.has_group(approver_group) for u in self):
            return

        res = self.env['hr.employee']._read_group(
            [('leave_manager_id', 'in', self.ids)],
            ['leave_manager_id'])
        responsibles_to_remove = self.browse(set(self.ids) - {leave_manager.id for [leave_manager] in res})
        # keep the group of the approval backups of time off approvers
        responsibles_to_remove -= self.env['hr.employee']._get_backups_of_approvers('leave_manager_id', responsibles_to_remove)
        if responsibles_to_remove:
            responsibles_to_remove.write({
                'group_ids': [Command.unlink(self.env.ref(approver_group).id)],
            })

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users.sudo()._clean_leave_responsible_users()
        return users

    @api.depends('leave_back_datetime', 'leave_back_in_afternoon', 'leave_next_datetime')
    def _compute_display_name(self):
        super()._compute_display_name()

    def _get_out_of_office_periods(self):
        periods = super()._get_out_of_office_periods()
        if self.leave_back_datetime:
            periods.append(OutOfOfficePeriod(False, self.leave_back_datetime, self.leave_back_in_afternoon))
        elif self.leave_next_datetime:
            periods.append(OutOfOfficePeriod(self.leave_next_datetime, False, whole_day=True))
        return periods

    def _store_main_user_fields(self, res: Store.FieldList):
        super()._store_main_user_fields(res)
        res.many(
            "all_employee_ids",
            lambda res: (
                res.extend(["active", "company_id", "user_id"]),
                res.attr("leave_back_datetime", version=False),
                res.attr("leave_back_in_afternoon", version=False),
                res.attr("leave_date_to", version=False),
                res.attr("leave_next_datetime", version=False),
            ),
            internal=True,
        )
