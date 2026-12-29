# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.fields import Domain
from odoo.tools.intervals import Intervals


class ResourceResource(models.Model):
    _inherit = 'resource.resource'

    @api.model
    def _get_attendance_exception_domain(self):
        """ Domain on ``resource.calendar.attendance`` of the attendances removed from the work
        intervals, like leaves, when ``compute_leaves`` is set. """
        return Domain([('work_entry_type_id.count_as', '=', 'absence')])

    def _work_intervals_from_windows(self, dt_from, dt_to, windows, domain=None, att_domain=None, availability=False, compute_leaves=True):
        """Remove the attendances of :meth:`_get_attendance_exception_domain` (by default, those
        whose work entry type counts as absence) from the work intervals.

        Only when ``compute_leaves`` is set: such attendances are then treated like leaves. They
        are removed once placed, so that the other attendances of a duration-based day keep the
        hours they have in the schedule.
        """
        work_intervals = super()._work_intervals_from_windows(
            dt_from, dt_to, windows, domain, att_domain, availability, compute_leaves)
        if not compute_leaves:
            return work_intervals
        calendars = self.env['resource.calendar'].union(
            calendar for resource_windows in windows.values() for _start, _stop, calendar, _zone in resource_windows
        )
        # sudo: the work entry type of an attendance is restricted to HR users
        exceptions = self.env['resource.calendar.attendance'].sudo().search(Domain.AND([
            self._get_attendance_exception_domain(),
            Domain('calendar_id', 'in', calendars.ids),
        ]))
        if not exceptions:
            return work_intervals
        return {
            resource: Intervals(
                [(start, stop, attendance) for start, stop, attendance in intervals if not attendance & exceptions],
                keep_distinct=True,
            )
            for resource, intervals in work_intervals.items()
        }
