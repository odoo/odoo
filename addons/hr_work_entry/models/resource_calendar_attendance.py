# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models, fields, api
from odoo.tools import format_time
from odoo.tools.date_utils import float_to_time
from odoo.tools.misc import format_duration


class ResourceCalendarAttendance(models.Model):
    _inherit = 'resource.calendar.attendance'

    work_entry_type_id = fields.Many2one(
        'hr.work.entry.type', 'Time Type', groups="hr.group_hr_user", index='btree_not_null',
        domain="[('id', 'in', allowed_work_entry_type_ids)]")
    allowed_work_entry_type_ids = fields.Many2many(
        'hr.work.entry.type', compute='_compute_allowed_work_entry_type_ids')
    display_code = fields.Char(related='work_entry_type_id.display_code')
    color = fields.Integer(related='work_entry_type_id.color')

    @api.depends('calendar_id.company_id')
    def _compute_allowed_work_entry_type_ids(self):
        for attendance in self:
            country = attendance.calendar_id.company_id.country_id or self.env.company.country_id
            if not country or not self.env['hr.work.entry.type'].search_count([('country_id', '=', country.id)], limit=1):
                domain = [('country_id', '=', False)]
            else:
                domain = [('country_id', '=', country.id)]
            attendance.allowed_work_entry_type_ids = self.env['hr.work.entry.type'].search(domain)

    def _compute_display_name(self):
        attendances_without_type = self.env['resource.calendar.attendance']
        for attendance in self:
            if attendance.work_entry_type_id:
                duration = format_duration(attendance.duration_hours)
                work_entry = attendance.work_entry_type_id.display_code or attendance.work_entry_type_id.display_name
                if attendance.duration_based:
                    attendance.display_name = self.env._("%(duration)s hours %(work_entry_type)s",
                                                        duration=duration,
                                                        work_entry_type=work_entry)
                else:
                    attendance.display_name = self.env._("%(hour_from)s - %(hour_to)s (%(duration)s) %(work_entry_type)s",
                                                        hour_from=format_time(self.env, float_to_time(attendance.hour_from), time_format="short"),
                                                        hour_to=format_time(self.env, float_to_time(attendance.hour_to), time_format="short"),
                                                        duration=duration,
                                                        work_entry_type=work_entry)
            else:
                attendances_without_type |= attendance
        if attendances_without_type:
            super(ResourceCalendarAttendance, attendances_without_type)._compute_display_name()

    @classmethod
    def _to_dict_fields(cls):
        return super()._to_dict_fields() + ['work_entry_type_id']

    def _is_work_period(self):
<<<<<<< 577c5b7f1ad45c3dfa141a0188be5c1fac580bec
        self.ensure_one()
        work_entry_type_sudo = self.sudo().work_entry_type_id
        return ((not work_entry_type_sudo) or work_entry_type_sudo.count_as == 'working_time') and super()._is_work_period()
||||||| a18577ac8394b8bbf5a2fc8b273105d6861b0472
        return self.work_entry_type_id.count_as == 'working_time' and super()._is_work_period()
=======
        return (
            not self.work_entry_type_id or self.work_entry_type_id.count_as == 'working_time'
        ) and super()._is_work_period()
>>>>>>> 31fe912743b3107abc23f33af665e413d45e4e87
