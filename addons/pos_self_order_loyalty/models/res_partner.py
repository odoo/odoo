# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    # The self-order forms let anyone create a contact with any email and phone: such a
    # contact is no one's until proven, a self-order identification code never matches it
    # (see PosSelfOrderControllerLoyalty._get_or_create_partner)
    self_order_unverified = fields.Boolean(copy=False)
