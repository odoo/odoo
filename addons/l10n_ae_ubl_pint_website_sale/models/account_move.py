from odoo import api, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    @api.depends('partner_id', 'country_code', 'journal_id.is_self_billing', 'website_id')
    def _compute_l10n_ae_invoice_type(self):
        """ A website customer is never a company, it only has a company name: it gets a tax invoice when it
        gave a TRN or a TIN (Peppol endpoint) at checkout, a simplified one otherwise.
        """
        # EXTENDS 'l10n_ae_ubl_pint'
        super()._compute_l10n_ae_invoice_type()
        for move in self:
            if move.website_id and move.state == 'draft' and move.l10n_ae_invoice_type in {'simplified', 'tax'}:
                buyer = move.partner_id.commercial_partner_id
                has_tax_id = buyer.vat or (buyer.peppol_eas == '0235' and buyer.peppol_endpoint)
                move.l10n_ae_invoice_type = 'tax' if has_tax_id else 'simplified'

    @api.depends('fiscal_position_id', 'website_id')
    def _compute_l10n_ae_transaction_type_ids(self):
        """ A draft of a website order is a supply through e-commerce, on top of its other types. """
        # EXTENDS 'l10n_ae_ubl_pint'
        super()._compute_l10n_ae_transaction_type_ids()
        e_commerce = self.env.ref('l10n_ae_ubl_pint.transaction_type_e_commerce', raise_if_not_found=False)
        if not e_commerce:
            return
        for move in self:
            if (
                move.website_id
                and move.country_code == 'AE'
                and move.state == 'draft'
                and move.move_type in {'out_invoice', 'out_refund'}
            ):
                move.l10n_ae_transaction_type_ids |= e_commerce
