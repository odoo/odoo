# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.fields import Domain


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

        Only when ``compute_leaves`` is set: such attendances are then treated like leaves.
        """
        work_intervals = super()._work_intervals_from_windows(
            dt_from, dt_to, windows, domain, att_domain, availability, compute_leaves)
        if not compute_leaves:
            return work_intervals
        absence_attendance_intervals = self.sudo()._attendance_intervals_from_windows(
            dt_from, dt_to, windows,
            Domain.AND([att_domain or Domain.TRUE, self._get_attendance_exception_domain()]),
            availability,
        )
        return {resource: work_intervals[resource] - absence_attendance_intervals[resource] for resource in self}
