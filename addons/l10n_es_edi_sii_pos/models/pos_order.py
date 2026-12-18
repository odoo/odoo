from odoo import api, fields, models
from odoo.exceptions import UserError


class PosOrder(models.Model):
    _inherit = 'pos.order'

    l10n_es_sii_required = fields.Boolean(
        string="SII Required",
        related="company_id.l10n_es_sii_required"
    )

    l10n_es_invoice_type = fields.Selection(
        selection="_l10n_es_refund_reason_selection",
        string="SII Refund Reason",
        copy=False
    )

    @api.model
    def _l10n_es_refund_reason_selection(self):
        return self.env['account.move']._l10n_es_refund_reason_selection()

    def _l10n_es_sii_get_ticket_name(self):
        self.ensure_one()
        return f"{self.config_id.id}/{str(self.sequence_number).zfill(6)}"

    def _l10n_es_sii_prepare_refund(self):
        simplified_partner = self.env.ref('l10n_es.partner_simplified', raise_if_not_found=False)
        for order in self:
            if order.l10n_es_sii_required and order.refunded_order_id:
                order.to_invoice = True
                if not order.partner_id and simplified_partner:
                    order.partner_id = simplified_partner

    def refund(self):
        action = super().refund()
        if action.get('res_id'):
            self.browse(action['res_id'])._l10n_es_sii_prepare_refund()
        return action

    def _process_saved_order(self, draft):
        self.ensure_one()
        self._l10n_es_sii_prepare_refund()
        return super()._process_saved_order(draft)

    def _prepare_invoice_vals(self):
        res = super()._prepare_invoice_vals()
        if not any(self.mapped('l10n_es_sii_required')):
            return res

        invoice_types = set(self.mapped('l10n_es_invoice_type')) - {False}
        if len(invoice_types) == 1:
            res['l10n_es_invoice_type'] = invoice_types.pop()
        elif len(invoice_types) > 1:
            raise UserError(self.env._("You cannot consolidate orders with different SII refund reasons."))
        elif self.mapped('refunded_order_id'):
            simplified_partner = self.env.ref('l10n_es.partner_simplified', raise_if_not_found=False)
            partners = self.mapped('partner_id')
            if not partners or partners == simplified_partner:
                res['l10n_es_invoice_type'] = 'R5'
        else:
            res['l10n_es_invoice_type'] = 'F1'

        return res

    def _update_sequence_number(self, session, values):
        """ Override: do not allow updating the sequence number for Spanish pos orders"""
        if self._l10n_es_sii_numbers_at_payment(session.config_id.company_id):
            return
        super()._update_sequence_number(session, values)

    @api.model
    def _l10n_es_sii_numbers_at_payment(self, company):
        """Whether the orders of `company` are numbered at payment instead of at creation.

        Only when SII handles them alone: Veri*Factu reads the number when the order is created
        in the back-end.
        """
        return company.l10n_es_sii_required and not (
            'l10n_es_edi_verifactu_required' in company._fields
            and company.l10n_es_edi_verifactu_required
        )

    def action_pos_order_paid(self):
        res = super().action_pos_order_paid()
        for order in self:
            order._l10n_es_sii_assign_ticket_number()
        return res

    def _l10n_es_sii_assign_ticket_number(self):
        self.ensure_one()
        if not self._l10n_es_sii_numbers_at_payment(self.company_id) or self.to_invoice or self.sequence_number:
            return
        values = {}
        super()._update_sequence_number(self.session_id, values)
        self.sequence_number = values['sequence_number']
