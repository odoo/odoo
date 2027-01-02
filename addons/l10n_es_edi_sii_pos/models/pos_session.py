from odoo import models


class PosSession(models.Model):
    _inherit = 'pos.session'

    def _create_session_account_move(self, orders):
        move = super()._create_session_account_move(orders)
        if move and orders and self.config_id.l10n_es_sii_required:
            move.l10n_es_invoice_type = 'F4'
        return move
