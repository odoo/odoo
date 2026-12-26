from odoo import api, models


class PortalShare(models.TransientModel):
    _inherit = 'portal.share'

    @api.model
    def default_get(self, fields):
        # EXTENDS portal
        # The link presents the order to the customer, whose page never issues it: issue it now. Not in
        # `sale.order._get_share_url`, which core also calls for a portal user following a `/mail/view` link.
        if self.env.context.get('active_model') == 'sale.order' and (order_id := self.env.context.get('active_id')):
            self.env['sale.order'].browse(order_id)._l10n_pt_issue()
        return super().default_get(fields)
