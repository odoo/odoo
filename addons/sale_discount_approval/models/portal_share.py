from odoo import api, models


class PortalShare(models.TransientModel):
    _inherit = "portal.share"

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        res_model = res.get("res_model") or self.env.context.get("active_model")
        res_id = res.get("res_id") or self.env.context.get("active_id")
        if res_model == "sale.order" and res_id:
            order = self.env["sale.order"].browse(res_id).exists()
            if order:
                order._check_discount_approval_before_customer_action()
        return res
