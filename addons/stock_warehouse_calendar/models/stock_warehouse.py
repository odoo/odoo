# Copyright 2018-19 ForgeFlow S.L. (https://www.forgeflow.com)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).

from datetime import datetime, time, timedelta

from pytz import timezone

from odoo import fields, models
from odoo.tools.date_utils import localized, to_timezone


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    calendar_id = fields.Many2one(
        comodel_name="resource.calendar", string="Working Schedules", check_company=True
    )

    def wh_plan_days(self, date_from, delta):
        """Helper method to schedule warehouse operations based on its
        working days (if set).

        :param datetime date_from: reference date.
        :param integer delta: offset to apply.
        :return: datetime: resulting date.
        """
        self.ensure_one()
        if isinstance(delta, float):
            delta = round(delta)
        if not isinstance(date_from, datetime):
            date_from = fields.Datetime.to_datetime(date_from)
        if delta == 0:
            return date_from

        if self.calendar_id:
            calendar_tz = timezone(self.calendar_id.tz)
            local_date = localized(date_from).astimezone(calendar_tz).date()
            if delta > 0:
                local_date += timedelta(days=1)
            # Exclude the reference day, including shifts ending at midnight.
            # Localize the boundary separately to account for DST changes.
            dt_planned = calendar_tz.localize(datetime.combine(local_date, time.min))
            dt_planned = to_timezone(date_from.tzinfo)(dt_planned)
            date_result = self.calendar_id.plan_days(delta, dt_planned)
        else:
            date_result = date_from + timedelta(days=delta)
        return date_result
