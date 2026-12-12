# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import UserError


class IrSequence(models.Model):
    _inherit = 'ir.sequence'

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_in_refund_sequence(self):
        if configs := self.env['pos.config'].sudo().with_context(active_test=False).search([
            ('l10n_in_refund_sequence_id', 'in', self.ids),
        ]):
            raise UserError(self.env._(
                'You cannot delete a sequence used by a PoS configuration: %s',
                configs.l10n_in_refund_sequence_id.mapped('name'),
            ))
