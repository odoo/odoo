from odoo import http
from odoo.addons.sale.controllers.portal import CustomerPortal
from odoo.http import request


class DiscountApprovalCustomerPortal(CustomerPortal):
    @http.route(["/my/orders/<int:order_id>"], type="http", auth="public", website=True)
    def portal_order_page(
        self,
        order_id,
        report_type=None,
        access_token=None,
        message=False,
        download=False,
        **kw,
    ):
        order_sudo = request.env["sale.order"].sudo().browse(order_id).exists()
        if order_sudo and order_sudo._is_approval_blocking():
            is_internal = request.env.user._is_internal()
            # Block customer portal view completely; allow internal HTML preview only
            if not is_internal or report_type == "pdf":
                return request.redirect("/my")
        return super().portal_order_page(
            order_id=order_id,
            report_type=report_type,
            access_token=access_token,
            message=message,
            download=download,
            **kw,
        )
