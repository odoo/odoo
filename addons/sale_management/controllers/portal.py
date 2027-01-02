# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.exceptions import AccessError, MissingError
from odoo.http import request, route

from odoo.addons.sale.controllers import portal


class CustomerPortal(portal.CustomerPortal):
    @route(
        ["/my/orders/<int:order_id>/update_line_dict"], type="jsonrpc", auth="public", website=True
    )
    def portal_quote_option_update(
        self,
        order_id,
        line_id,
        access_token=None,
        remove=False,
        input_quantity=False,
        **kwargs,  # noqa: ARG002
    ):
        """Update the quantity of an optional SOline from a SO.

        :param int order_id: `sale.order` id
        :param int line_id: `sale.order.line` id
        :param str access_token: portal access_token of the specified order
        :param bool remove: if true, 1 unit will be removed from the line
        :param float input_quantity: if specified, will be set as new line qty
        :param dict kwargs: unused parameters
        """
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return request.redirect("/my")

        # Redundant with can be edited on portal for line, ask sales if can rbe removed
        if not order_sudo._can_be_edited_on_portal():
            return None

        order_line = self.env["sale.order.line"].sudo().browse(int(line_id)).exists()
        if (
            not order_line
            or order_line.order_id != order_sudo
            or not order_line._can_be_edited_on_portal()
        ):
            # Do not allow updating non-optional lines from a quotation
            return None

        if input_quantity is not False:
            quantity = max(input_quantity, 0)
        else:
            number = -1 if remove else 1
            quantity = max((order_line.product_uom_qty + number), 0)

        onsite_address = order_sudo.onsite_address_id
        if order_line.product_type == "combo":
            # for combo products, we update the quantities of the combo items too
            combo_item_lines = order_line._get_linked_lines().filtered("combo_item_id")
            combo_item_lines.update({"product_uom_qty": quantity})

        with self.env.protecting(
            [order_line._fields["discount"], order_line._fields["price_unit"]], order_line
        ):
            order_line.product_uom_qty = quantity
        if order_sudo.onsite_address_id != onsite_address:
            # Picking or removing an optional service used on site, e.g. a hotel room, moves where
            # the order is delivered and taxed, see `sale.order._get_onsite_lines`.
            order_sudo._update_onsite_delivery_address_and_taxes()

        disabled = self.env['ir.config_parameter'].sudo().get_bool('sale.disable_sale_update', default=False)
        if not disabled and order_sudo.has_active_pricelist and order_line.product_id:
            order_line._compute_price_unit()
