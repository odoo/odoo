# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.pos_self_order_loyalty.controllers.orders import PosSelfOrderControllerLoyalty


class PosSelfOrderControllerLoyaltySms(PosSelfOrderControllerLoyalty):
    """Customers of a POS with "SMS Enabled" can identify with their phone number."""

    def _accepts_self_phone(self, pos_config):
        return super()._accepts_self_phone(pos_config) or pos_config.module_pos_sms
