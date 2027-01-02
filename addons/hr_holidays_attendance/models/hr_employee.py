# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _get_kiosk_total_overtime(self):
        """Deduct the compensation time off from the total extra hours of the kiosk: the extra hours
        the employee took back as rest are spent. 10 hours of overtime and 4 hours of compensation
        time off leave 6 hours.

        The compensation time off types are the standard compensatory time off (``LEAVE105``) and
        the types the time rules allocate the extra hours to, archived rules included. The approved
        time off counts as soon as it is approved, even for a future day. The time off created by
        the time rules themselves (linked to an attendance) is not a request of the employee: its
        hours are already in the overtime of the attendances.

        :rtype: float
        """
        total = super()._get_kiosk_total_overtime()
        compensation_types = (
            self.env['hr.work.entry.type'].sudo().search([('code', '=', 'LEAVE105')])
            | self.env['hr.time.rule'].sudo().with_context(active_test=False).search([
                ('allocation_type_id', '!=', False),
            ]).allocation_type_id
        )
        if not compensation_types:
            return total
        [(compensation_hours,)] = self.env['hr.leave'].sudo()._read_group(
            domain=[
                ('employee_id', '=', self.id),
                ('state', '=', 'validate'),
                ('attendance_id', '=', False),
                ('work_entry_type_id', 'in', compensation_types.ids),
            ],
            aggregates=['number_of_hours:sum'],
        )
        return total - compensation_hours
