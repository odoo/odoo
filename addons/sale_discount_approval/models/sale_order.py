from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    approval_state = fields.Selection(
        selection=[
            ("not_required", "Not Required"),
            ("waiting", "Waiting"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        string="Approval Status",
        default="not_required",
        copy=False,
        tracking=True,
    )
    is_discount_over_limit = fields.Boolean(
        string="Has Over-Limit Discount",
        compute="_compute_discount_approval_info",
    )
    discount_warning_message = fields.Text(
        string="Discount Warning",
        compute="_compute_discount_approval_info",
    )
    over_limit_summary = fields.Text(
        string="Over-Limit Lines Summary",
        compute="_compute_discount_approval_info",
    )
    requested_by_id = fields.Many2one(
        comodel_name="res.users",
        string="Approval Requested By",
        copy=False,
        readonly=True,
    )
    approved_by_id = fields.Many2one(
        comodel_name="res.users",
        string="Approved By",
        copy=False,
        readonly=True,
    )
    approved_date = fields.Datetime(
        string="Approved On",
        copy=False,
        readonly=True,
    )
    approved_max_discount = fields.Float(
        string="Approved Max Discount (%)",
        copy=False,
        readonly=True,
    )
    rejection_reason = fields.Text(
        string="Rejection Reason",
        copy=False,
        readonly=True,
    )
    can_approve_discount = fields.Boolean(
        string="Can Approve Discount",
        compute="_compute_can_approve_discount",
    )

    @api.depends_context("uid")
    @api.depends("company_id.discount_approver_group_id", "approval_state")
    def _compute_can_approve_discount(self):
        for order in self:
            approver_group = order.company_id.discount_approver_group_id
            if not approver_group or order.approval_state != "waiting":
                order.can_approve_discount = False
            else:
                order.can_approve_discount = self.env.user in approver_group.user_ids

    @api.depends(
        "order_line.discount",
        "order_line.display_type",
        "order_line.product_id",
        "order_line.name",
        "company_id.max_discount_limit",
    )
    def _compute_discount_approval_info(self):
        for order in self:
            limit = order.company_id.max_discount_limit
            if not limit or limit <= 0.0 or limit >= 100.0:
                order.is_discount_over_limit = False
                order.discount_warning_message = False
                order.over_limit_summary = False
                continue

            over_lines = order.order_line.filtered(
                lambda l: (
                    l.display_type not in ("line_section", "line_note")
                    and l.discount > limit
                ),
            )
            if not over_lines:
                order.is_discount_over_limit = False
                order.discount_warning_message = False
                order.over_limit_summary = False
                continue

            order.is_discount_over_limit = True
            warning_lines = []
            summary_lines = []
            for line in over_lines:
                product_label = line.product_id.display_name or line.name or _("Line")
                diff = line.discount - limit
                warning_lines.append(
                    _(
                        "'%s' has %g%% discount. Your limit is %g%%.",
                        product_label,
                        line.discount,
                        limit,
                    ),
                )
                summary_lines.append(
                    _("%s %g%% (+%g%% over limit)", product_label, line.discount, diff),
                )

            order.discount_warning_message = "\n".join(warning_lines)
            order.over_limit_summary = ", ".join(summary_lines)

    def _is_approval_blocking(self):
        """Return True if the quotation currently requires approval and is not yet approved."""
        self.ensure_one()
        return self.is_discount_over_limit and self.approval_state != "approved"

    def _check_approved_discounts_exceeded(self):
        """Cancel existing approval if any line is edited/added above its approved discount."""
        for order in self:
            if order.approval_state != "approved":
                continue
            limit = order.company_id.max_discount_limit
            if not limit or limit <= 0.0 or limit >= 100.0:
                continue

            exceeded = False
            for line in order.order_line:
                if line.display_type in ("line_section", "line_note"):
                    continue
                # Line approved discount is the higher of its snapshot or the company limit
                allowed_for_line = max(line.approved_discount, limit)
                if line.discount > allowed_for_line:
                    exceeded = True
                    break

            if exceeded:
                order.write(
                    {
                        "approval_state": "not_required",
                        "approved_by_id": False,
                        "approved_date": False,
                        "approved_max_discount": 0.0,
                    },
                )
                order.order_line.write({"approved_discount": 0.0})
                order.message_post(
                    body=_(
                        "Discount approval was cancelled because a line discount was increased above the approved level.",
                    ),
                )

    def action_request_approval(self):
        todo_activity_type = self.env.ref(
            "mail.mail_activity_data_todo",
            raise_if_not_found=False,
        )
        for order in self:
            if not order.is_discount_over_limit:
                raise UserError(
                    _("This quotation does not exceed the allowed discount limit."),
                )

            approver_group = order.company_id.discount_approver_group_id
            approvers = (
                approver_group.user_ids if approver_group else self.env["res.users"]
            )
            if not approvers:
                raise UserError(
                    _("No discount approvers are configured in Sales Settings."),
                )

            order.write(
                {
                    "approval_state": "waiting",
                    "requested_by_id": self.env.user.id,
                    "rejection_reason": False,
                },
            )

            order._clear_discount_approval_activities()

            summary = _("Discount Approval Needed: %s", order.name)

            note = _(
                "<p>Over-limit discount on quotation <strong>%s</strong>:</p><p>%s</p>",
                order.name,
                order.over_limit_summary,
            )
            for approver in approvers:
                order.activity_schedule(
                    activity_type_id=todo_activity_type.id
                    if todo_activity_type
                    else False,
                    summary=summary,
                    note=note,
                    user_id=approver.id,
                )
            order.message_post(
                body=_(
                    "Discount approval requested by %s (%s).",
                    self.env.user.name,
                    order.over_limit_summary,
                ),
            )

    def action_approve_discount(self):
        for order in self:
            if order.approval_state != "waiting":
                raise UserError(
                    _("Only quotations waiting for approval can be approved."),
                )
            approver_group = order.company_id.discount_approver_group_id
            if not approver_group or self.env.user not in approver_group.user_ids:
                raise UserError(
                    _("You are not authorized to approve discount requests."),
                )
            if order.requested_by_id == self.env.user:
                raise UserError(
                    _(
                        "You cannot approve a discount request that you submitted yourself.",
                    ),
                )

            normal_lines = order.order_line.filtered(
                lambda l: l.display_type not in ("line_section", "line_note"),
            )
            max_disc = max(normal_lines.mapped("discount") or [0.0])

            for line in normal_lines:
                line.approved_discount = line.discount

            order.write(
                {
                    "approval_state": "approved",
                    "approved_by_id": self.env.user.id,
                    "approved_date": fields.Datetime.now(),
                    "approved_max_discount": max_disc,
                },
            )

            order._clear_discount_approval_activities()
            order.message_post(
                body=_(
                    "Discount approved by %s (Max discount: %g%%).",
                    self.env.user.name,
                    max_disc,
                ),
            )

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.approval_state != "waiting":
            raise UserError(_("Only quotations waiting for approval can be rejected."))

        approver_group = self.company_id.discount_approver_group_id
        if not approver_group or self.env.user not in approver_group.user_ids:
            raise UserError(_("You are not authorized to reject discount requests."))

        if self.requested_by_id == self.env.user:
            raise UserError(
                _("You cannot reject a discount request that you submitted yourself."),
            )

        return {
            "name": _("Reject Discount Approval"),
            "type": "ir.actions.act_window",
            "res_model": "sale.discount.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    def _action_reject_discount(self, reason):
        self.ensure_one()
        self.write(
            {
                "approval_state": "rejected",
                "rejection_reason": reason,
                "approved_by_id": False,
                "approved_date": False,
                "approved_max_discount": 0.0,
            },
        )
        self.order_line.write({"approved_discount": 0.0})
        self._clear_discount_approval_activities()

        partner_ids = (
            [self.requested_by_id.partner_id.id] if self.requested_by_id else []
        )
        self.message_post(
            body=_(
                "Discount approval rejected by %s. Reason: %s",
                self.env.user.name,
                reason,
            ),
            partner_ids=partner_ids,
        )

    def _clear_discount_approval_activities(self):
        for order in self:
            activities = order.activity_ids.filtered(
                lambda a: (
                    a.summary and a.summary.startswith("Discount Approval Needed:")
                ),
            )
            activities.action_feedback(feedback=_("Discount approval processed."))

    def _check_discount_approval_before_customer_action(self):
        for order in self:
            if order._is_approval_blocking():
                raise UserError(
                    _(
                        "Quotation %s has discounts exceeding the allowed limit (%g%%) and cannot be "
                        "sent, shared, or printed for the customer until approved by a manager.",
                        order.name,
                        order.company_id.max_discount_limit,
                    ),
                )

    def action_quotation_send(self):
        self._check_discount_approval_before_customer_action()
        return super().action_quotation_send()

    def action_share(self):
        self._check_discount_approval_before_customer_action()
        return super().action_share()
