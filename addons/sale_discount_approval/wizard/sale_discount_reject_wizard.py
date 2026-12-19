from odoo import fields, models


class SaleDiscountRejectWizard(models.TransientModel):
    _name = "sale.discount.reject.wizard"
    _description = "Reject Discount Approval Wizard"

    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Quotation",
        required=True,
        readonly=True,
    )
    reason = fields.Text(
        string="Rejection Reason",
        required=True,
    )

    def action_confirm_reject(self):
        self.ensure_one()
        self.order_id._action_reject_discount(self.reason)
        return {"type": "ir.actions.act_window_close"}
