from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    first_invoice = fields.Char(string="First Invoice", compute='_compute_l10n_es_sii_pos_range')
    last_invoice = fields.Char(string="Last Invoice", compute='_compute_l10n_es_sii_pos_range')

    @api.depends('l10n_es_invoice_type', 'pos_session_sales_id.order_ids.sequence_number')
    def _compute_l10n_es_sii_pos_range(self):
        for move in self:
            orders = move.pos_session_sales_id.order_ids.filtered('sequence_number').sorted('sequence_number')
            if move.is_sale_document() and move.l10n_es_invoice_type == 'F4' and orders:
                move.first_invoice = orders[0]._l10n_es_sii_get_ticket_name()
                move.last_invoice = orders[-1]._l10n_es_sii_get_ticket_name()
            else:
                move.first_invoice = False
                move.last_invoice = False

    def _l10n_es_edi_get_invoices_info(self):
        infos = super()._l10n_es_edi_get_invoices_info()
        for move, info in zip(self, infos):
            if (
                move.is_sale_document()
                and move.l10n_es_invoice_type == 'F4'
                and move.first_invoice
                and move.last_invoice
            ):
                info['IDFactura']['NumSerieFacturaEmisor'] = move.first_invoice[:60]
                info['IDFactura']['NumSerieFacturaEmisorResumenFin'] = move.last_invoice[:60]
        return infos
