from odoo import http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.sale.controllers import portal


class CustomerPortal(portal.CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, report_type=None, access_token=None, **kw):
        # EXTENDS sale
        # A customer's request must not issue an order: it runs as superuser, and any bot following the link
        # could trigger it. An unissued order has no report to hand out (Despacho 8632/2014 2.2.1).
        if report_type in ('html', 'pdf', 'text') and request.env.user.share:
            try:
                order_sudo = self._document_check_access('sale.order', order_id, access_token=access_token)
            except (AccessError, MissingError):
                order_sudo = None
            if order_sudo and order_sudo._l10n_pt_is_unissued_document():
                return request.redirect(order_sudo.get_portal_url())
        return super().portal_order_page(order_id, report_type=report_type, access_token=access_token, **kw)

    @http.route()
    def portal_quote_decline(self, order_id, access_token=None, decline_message=None, **kwargs):
        # EXTENDS sale
        # An issued PT quotation is cancelled with a reason (Portaria 302/2016 4.3.4.3.3): the customer's
        # message. The conditions are those of core's decline.
        try:
            order_sudo = self._document_check_access('sale.order', order_id, access_token=access_token)
        except (AccessError, MissingError):
            order_sudo = None
        if (
            order_sudo
            and decline_message and decline_message.strip()
            and order_sudo._has_to_be_signed()
            and order_sudo._l10n_pt_issued()
        ):
            order_sudo._l10n_pt_unlocked().l10n_pt_cancel_reason = decline_message.strip()
        return super().portal_quote_decline(order_id, access_token=access_token, decline_message=decline_message, **kwargs)

    @http.route()
    def portal_quote_accept(self, order_id, access_token=None, name=None, signature=None):
        # EXTENDS sale
        # Land on the sales order confirmed from the quotation. A quotation with a sales order cannot be
        # accepted again, so a live one is the one just confirmed.
        result = super().portal_quote_accept(order_id, access_token=access_token, name=name, signature=signature)
        if result.get('redirect_url'):
            # Core has checked the token, which it also reads from the query string.
            order_sudo = self._document_check_access(
                'sale.order', order_id, access_token=access_token or request.httprequest.args.get('access_token'),
            )
            if sales_order_sudo := order_sudo._l10n_pt_live_sales_orders()[-1:]:
                result['redirect_url'] = sales_order_sudo.get_portal_url(query_string='&message=sign_ok')
        return result
