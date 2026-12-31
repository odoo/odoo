from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_tw_edi_require_paper_format = fields.Boolean(
        string="Require Paper Format",
        help="If checked, the partner requires paper format for ECPay e-invoices.",
    )

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + ['l10n_tw_edi_require_paper_format']

    def write(self, vals):
        """Override of `website_sale` to also update the paper copy of the open carts."""
        res = super().write(vals)
        if {'l10n_tw_edi_require_paper_format', 'vat'} & vals.keys():
            self.env['sale.order'].sudo().search([
                ('state', '=', 'draft'),
                ('website_id', '!=', False),
                ('partner_invoice_id', 'in', self.ids),
            ]).mark_to_compute(['l10n_tw_edi_is_print'])
        return res
