# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PortalWizard(models.TransientModel):
    _inherit = "portal.wizard"

    def _default_partner_ids(self):
        """Override of `portal` to leave out the on-site addresses: they are copies of the places
        where customers use services on site, and share their customer's email, see
        `sale.order._get_onsite_delivery_address`."""
        commands = super()._default_partner_ids()
        onsite_addresses = (
            self
            .env["res.partner"]
            .sudo()
            .browse(command[1] for command in commands)
            .filtered("is_onsite_address")
        )
        return [command for command in commands if command[1] not in onsite_addresses.ids]

    partner_ids = fields.Many2many(default=_default_partner_ids)
