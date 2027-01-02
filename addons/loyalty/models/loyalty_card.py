# Part of Odoo. See LICENSE file for full copyright and licensing details.

from uuid import uuid4

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, float_is_zero, format_amount


class LoyaltyCard(models.Model):
    _name = "loyalty.card"
    _inherit = ["mail.thread"]
    _description = "Loyalty Coupon"
    _rec_name = "code"

    @api.model
    def _generate_code(self):
        """Barcode identifiable codes."""
        return "044" + str(uuid4())[7:-18]

    @api.depends("program_id", "code")
    def _compute_display_name(self):
        for card in self:
            card.display_name = f"{card.program_id.name}: {card.code}"

    program_id = fields.Many2one(
        comodel_name="loyalty.program",
        ondelete="restrict",
        required=True,
        index="btree_not_null",
        default=lambda self: self.env.context.get("active_id", None),
    )
    program_type = fields.Selection(related="program_id.program_type")
    # TODO probably isn't useful to store this company_id anymore
    company_id = fields.Many2one(related="program_id.company_id", store=True, precompute=True)
    currency_id = fields.Many2one(related="program_id.currency_id")
    # Reserved for this partner if non-empty
    partner_id = fields.Many2one(comodel_name="res.partner", index=True)
    points = fields.Float(
        compute="_compute_points", inverse="_inverse_points", search="_search_points"
    )
    point_name = fields.Char(related="program_id.portal_point_name", readonly=True)
    points_display = fields.Char(compute="_compute_points_display")

    code = fields.Char(required=True, default=lambda self: self._generate_code())
    expiration_date = fields.Date()

    use_count = fields.Integer(compute="_compute_use_count")
    active = fields.Boolean(default=True)
    history_ids = fields.One2many(
        comodel_name="loyalty.history", inverse_name="card_id", readonly=True
    )

    _card_code_unique = models.Constraint(
        "UNIQUE(code)", "A coupon/loyalty card must have a unique code."
    )

    @api.constrains("expiration_date")
    def _check_expiration_date(self):
        for card in self:
            if card.expiration_date and card.expiration_date < fields.Date.context_today(card):
                raise ValidationError(
                    card.env._("The expiry date cannot be in the past. Please select a valid date.")
                )

    @api.constrains("code")
    def _contrains_code(self):
        """Prevent a coupon from having the same code a program."""
        if self.env["loyalty.rule"].search_count([
            ("mode", "=", "with_code"),
            ("code", "in", self.mapped("code")),
        ]):
            raise ValidationError(
                self.env._("A trigger with the same code as one of your coupon already exists.")
            )

    @api.constrains("active", "partner_id", "program_id")
    def _check_single_loyalty_card_per_partner(self):
        for card in self:
            if not card.partner_id or card.program_type != "loyalty":
                continue
            loyalty_card_count = self.search_count(
                [
                    ("id", "!=", card.id),
                    ("partner_id", "=", card.partner_id.id),
                    ("program_id", "=", card.program_id.id),
                ],
                limit=1,
            )
            if loyalty_card_count:
                raise ValidationError(
                    card.env._("A customer can only have one active loyalty card per program.")
                )

    @api.depends(
        "history_ids.expiration_date",
        "history_ids.issued",
        "history_ids.used",
        "history_ids.linked_loyalty_history_id",
    )
    def _compute_points(self):
        points_per_card = self.env["loyalty.history"]._get_points_by_card(self)
        for card, points in points_per_card.items():
            card.points = points

    def _inverse_points(self):
        """Store the balance written on the card as a point movement in its history.

        The field isn't shown in any view, but its inverse method is necessary to
        enable loyalty card imports.
        """
        balances = self.env["loyalty.history"]._get_points_by_card(self)
        points_per_card = {}
        for card in self:
            difference = card.points - balances[card]
            if not float_is_zero(difference, precision_digits=2):
                points_per_card[card] = difference
        if points_per_card:
            self._adjust_points_batch(points_per_card, self.env._("Manual Adjustment"))

    @api.depends("points", "point_name")
    def _compute_points_display(self):
        for card in self:
            card.points_display = card._format_points(card.points)

    def _format_points(self, points):
        self.ensure_one()
        if self.program_id.currency_id and self.point_name == self.program_id.currency_id.symbol:
            return format_amount(self.env, points, self.program_id.currency_id)
        if points == int(points):
            return f"{int(points)} {self.point_name or ''}"
        return f"{points:.2f} {self.point_name or ''}"

    # Meant to be overriden
    def _compute_use_count(self):
        self.use_count = 0

    def _search_points(self, operator, value):
        if operator not in (">", "="):
            return NotImplemented
        value = float(value)
        # Filter in SQL: loading the balance of every card in Python does not scale.
        History = self.env["loyalty.history"]
        query = History._search(History._get_points_domain())
        balance = SQL(
            "COALESCE(SUM(%s), 0) - COALESCE(SUM(%s), 0)",
            query.table.issued,
            query.table.used,
        )
        query.groupby = query.table.card_id
        if operator == ">":
            query.having = SQL("%s > %s", balance, value)
        else:
            # same as float_compare(balance, value, precision_digits=2) == 0
            query.having = SQL("ROUND((%s - %s)::numeric, 2) = 0", balance, value)
        return Domain("id", "in", query.subselect(query.table.card_id))

    def _get_default_template(self):
        self.ensure_one()
        return self.program_id.communication_plan_ids.filtered(
            lambda m: m.trigger == "create"
        ).mail_template_id[:1]

    def _get_mail_author(self):
        self.ensure_one()
        return (
            (self.env.user._is_internal() and self.env.user) or self.company_id or self.env.company
        ).partner_id

    def _get_signature(self):
        """To be overriden."""
        self.ensure_one()

    def _has_source_order(self):
        return False

    def action_coupon_send(self):
        """Open a window to compose an email, with the default template returned by
        `_get_default_template` message loaded by default.
        """
        self.ensure_one()
        default_template = self._get_default_template()
        compose_form = self.env.ref("mail.email_compose_message_wizard_form", False)
        ctx = dict(
            default_model="loyalty.card",
            default_res_ids=self.ids,
            default_template_id=default_template and default_template.id,
            default_composition_mode="comment",
            force_email=True,
        )
        return {
            "name": self.env._("Compose Email"),
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "mail.compose.message",
            "views": [(compose_form.id, "form")],
            "view_id": compose_form.id,
            "target": "new",
            "context": ctx,
        }

    def _send_creation_communication(self, force_send=False):
        """Send the 'At Creation' communication plan if it exists for the given coupons."""
        mail_ids = []
        if self.env.context.get("loyalty_no_mail", False) or self.env.context.get(
            "action_no_send_mail", False
        ):
            return []
        # Ideally one per program, but multiple is supported
        create_comm_per_program = dict()
        for program in self.program_id:
            create_comm_per_program[program] = program.communication_plan_ids.filtered(
                lambda c: c.trigger == "create"
            )
        for coupon in self:
            if not create_comm_per_program[coupon.program_id] or not coupon._mail_get_customer():
                continue
            for comm in create_comm_per_program[coupon.program_id]:
                mail_template = comm.mail_template_id
                email_values = {}
                if not mail_template.email_from:
                    # provide author_id & email_from values to ensure the email gets sent
                    author = coupon._get_mail_author()
                    email_values.update(author_id=author.id, email_from=author.email_formatted)
                mail_ids.append(
                    mail_template.send_mail(
                        res_id=coupon.id,
                        force_send=force_send,
                        email_layout_xmlid="mail.mail_notification_light",
                        email_values=email_values,
                    )
                )
        return mail_ids

    def _send_points_reach_communication(self, points_changes):
        """Send the 'When Reaching' communication plans for the given coupons.

        If a coupons passes multiple milestones we will only send the one with the highest target.
        """
        if self.env.context.get("loyalty_no_mail", False):
            return
        milestones_per_program = dict()
        for program in self.program_id:
            milestones_per_program[program] = program.communication_plan_ids.filtered(
                lambda c: c.trigger == "points_reach"
            ).sorted("points", reverse=True)
        for coupon in self:
            if not coupon._mail_get_customer():
                continue
            coupon_change = points_changes[coupon]
            # Do nothing if coupon lost points or did not change
            if (
                not milestones_per_program[coupon.program_id]
                or not coupon.partner_id
                or coupon_change["old"] >= coupon_change["new"]
            ):
                continue
            this_milestone = False
            for milestone in milestones_per_program[coupon.program_id]:
                if coupon_change["old"] < milestone.points <= coupon_change["new"]:
                    this_milestone = milestone
                    break
            if not this_milestone:
                continue
            this_milestone.mail_template_id.send_mail(
                res_id=coupon.id, email_layout_xmlid="mail.mail_notification_light"
            )

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._send_creation_communication()
        return res

    def action_loyalty_update_balance(self):
        return {
            "name": self.env._("Update Balance"),
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "loyalty.card.update.balance",
            "target": "new",
            "context": {"default_card_id": self.id},
        }

    def _adjust_points(self, diff, description, order_model=False, order_id=False):
        """Create the loyalty history line(s) needed to change this card's balance by difference.

        :param float diff: amount to adjust the card's balance by.
        :param str description: description stored on the created history line(s)
        :param str order_model: model name of the record that triggered this adjustment, if any
        :param int order_id: id of the record that triggered this adjustment, if any
        """
        self.ensure_one()
        return self._adjust_points_batch({self: diff}, description, order_model, order_id)

    def _adjust_points_batch(self, points_per_card, description, order_model=False, order_id=False):
        """Create the loyalty history lines needed to change the balance of several cards. Used
        when importing multiple cards at once.

        :param dict points_per_card: amount to adjust the balance by, per card
        :param str description: description stored on the created history lines
        :param str order_model: model name of the record that triggered this adjustment, if any
        :param int order_id: id of the record that triggered this adjustment, if any
        """
        values = {"description": description, "order_model": order_model, "order_id": order_id}
        LoyaltyHistory = self.env["loyalty.history"]
        return LoyaltyHistory.create([
            line_values
            for card, diff in points_per_card.items()
            for line_values in LoyaltyHistory._get_history_lines_values(card, values, diff)
        ])
