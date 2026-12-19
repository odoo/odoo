# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, time, UTC
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.fields import Datetime


class ResourceCalendarLeaves(models.Model):
    _name = 'resource.calendar.leaves'
    _description = "Resource Time Off Detail"
    _order = "date_from"

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        if 'date_from' in fields and 'date_to' in fields and not res.get('date_from') and not res.get('date_to'):
            # Then we give the current day and we search the begin and end hours for this day in resource.calendar of the current company
            today = Datetime.now()
            tz = ZoneInfo(self.env.company.tz or 'UTC')
            date_from = datetime.combine(today, time.min, tzinfo=tz)
            date_to = datetime.combine(today, time.max, tzinfo=tz)
            res.update(
                date_from=date_from.astimezone(UTC).replace(tzinfo=None),
                date_to=date_to.astimezone(UTC).replace(tzinfo=None)
            )
        return res

    name = fields.Char('Reason')
    company_id = fields.Many2one(
        'res.company', string="Company", readonly=True, store=True,
        default=lambda self: self.env.company, compute='_compute_company_id')
    calendar_id = fields.Many2one(
        'resource.calendar', "Working Hours",
        compute='_compute_calendar_id', store=True, readonly=False,
        ui_domain="[('company_id', 'in', [company_id, False])]",
        check_company=True, index=True,
    )
    date_from = fields.Datetime('Start Date', required=True)
    date_to = fields.Datetime('End Date', compute="_compute_date_to", readonly=False, required=True, store=True)
    resource_id = fields.Many2one(
        "resource.resource", 'Resource', index=True,
        help="If empty, this is a generic time off for the company. If a resource is set, the time off is only for this resource")
    count_as = fields.Selection(
        [('absence', 'Absence'), ('working_time', 'Working Time'), ('extra_time', 'Extra Time')], default='absence',
        help="Whether this should be computed as a time off, as work time (eg: formation) or as hours worked outside of "
             "the planned working schedule")

    @api.depends('resource_id.calendar_id')
    def _compute_calendar_id(self):
        for leave in self.filtered('resource_id'):
            leave.calendar_id = leave.resource_id.calendar_id

    @api.depends('calendar_id')
    def _compute_company_id(self):
        for leave in self:
            leave.company_id = leave.calendar_id.company_id or leave.company_id or self.env.company

    @api.depends('date_from')
    def _compute_date_to(self):
        user_tz = self.env.tz
        if not (self.env.user.tz or self.env.context.get('tz')):
            user_tz = ZoneInfo(self.company_id.tz or 'UTC')
        for leave in self:
            if not leave.date_from or (leave.date_to and leave.date_to > leave.date_from):
                continue
            local_date_from = leave.date_from.replace(tzinfo=UTC).astimezone(user_tz)
            local_date_to = local_date_from + relativedelta(hour=23, minute=59, second=59)
            leave.date_to = local_date_to.astimezone(UTC).replace(tzinfo=None)

    @api.constrains('date_from', 'date_to')
    def check_dates(self):
        if self.filtered(lambda leave: leave.date_from > leave.date_to):
            raise ValidationError(_('The start date of the time off must be earlier than the end date.'))

    @api.model
    def _get_leave_intervals_domain(self):
        """Return the domain of the leaves that :meth:`resource.calendar._leave_intervals_batch`
        may return, whatever the domain it is given. All by default.

        :rtype: list
        """
        return []

    def _copy_leave_vals(self):
        """ Return the values to duplicate this (global) leave on another calendar, used
        to copy the company's public holidays to a new calendar. """
        self.ensure_one()
        return {
            'name': self.name,
            'date_from': self.date_from,
            'date_to': self.date_to,
            'count_as': self.count_as,
        }
