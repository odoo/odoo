# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _action_confirm(self):
        result = super()._action_confirm()
        self._add_course_members()
        return result

    def _add_course_members(self):
        """ Enroll the customers in the courses sold by their order. """
        for order, channels in self._get_course_channels_per_order().items():
            channels.sudo()._action_add_members(order.partner_id)

    def _get_course_channels_per_order(self):
        """ Return the courses sold on payment by each order: {sale.order: slide.channel}. """
        paid_channels = self.env['slide.channel'].search([
            ('product_id', 'in', self.order_line.product_id.ids), ('enroll', '=', 'payment'),
        ])
        if not paid_channels:
            return {}

        channels_per_order = {}
        for order in self:
            order_products = order.order_line.product_id
            channels_per_order[order] = paid_channels.filtered(lambda channel: channel.product_id in order_products)
        return channels_per_order

    def _verify_updated_quantity(self, order_line, product_id, new_qty, uom_id, **kwargs):
        """Forbid quantity updates on courses lines."""
        product = self.env['product.product'].browse(product_id)
        if product.service_tracking == 'course' and new_qty > 1:
            return 1, _('You can only add a course once in your cart.')
        return super()._verify_updated_quantity(order_line, product_id, new_qty, uom_id, **kwargs)
