from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class GymMembershipPlan(models.Model):
    _name = "gym.membership.plan"
    _description = "Gym Membership Plan"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    description = fields.Text(translate=True)
    duration_months = fields.Integer(string="Duration (Months)", required=True, default=1)
    price = fields.Monetary(required=True, default=0)
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("duration_months_positive", "CHECK(duration_months > 0)", "Plan duration must be at least one month."),
        ("price_nonnegative", "CHECK(price >= 0)", "Plan price cannot be negative."),
    ]


class GymMembership(models.Model):
    _name = "gym.membership"
    _description = "Gym Membership"
    _order = "start_date desc, id desc"

    name = fields.Char(
        string="Reference",
        required=True,
        copy=False,
        default=lambda self: self.env["ir.sequence"].next_by_code("gym.membership") or _("New"),
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="restrict",
    )
    plan_id = fields.Many2one(
        "gym.membership.plan",
        string="Plan",
        required=True,
        ondelete="restrict",
    )
    start_date = fields.Date(required=True, default=fields.Date.context_today)
    end_date = fields.Date(required=True)
    currency_id = fields.Many2one(related="plan_id.currency_id", readonly=True)
    state = fields.Selection(
        [
            ("upcoming", "Upcoming"),
            ("active", "Active"),
            ("expired", "Expired"),
            ("cancelled", "Cancelled"),
        ],
        compute="_compute_state",
    )
    is_cancelled = fields.Boolean(default=False, copy=False, readonly=True)

    @api.depends("start_date", "end_date", "is_cancelled")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for membership in self:
            if membership.is_cancelled:
                membership.state = "cancelled"
            elif membership.start_date and membership.start_date > today:
                membership.state = "upcoming"
            elif membership.end_date and membership.end_date < today:
                membership.state = "expired"
            else:
                membership.state = "active"

    @api.constrains("start_date", "end_date")
    def _check_dates(self):
        for membership in self:
            if membership.start_date and membership.end_date and membership.end_date < membership.start_date:
                raise ValidationError(_("The end date must be on or after the start date."))

    def action_cancel(self):
        self.write({"is_cancelled": True})
