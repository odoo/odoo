# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    invoice_edi_format = fields.Selection(selection_add=[('tw_ecpay', "ECPay")])
    l10n_tw_edi_require_paper_format = fields.Boolean(
        string="Require Paper Format",
        help="If checked, the partner requires paper format for ECPay e-invoices.",
        compute='_compute_l10n_tw_edi_require_paper_format',
        store=True,
        readonly=False,
    )

    @api.depends('parent_id')
    def _compute_l10n_tw_edi_require_paper_format(self):
        """Use the choice of the parent as default for its new addresses."""
        for partner in self:
            partner.l10n_tw_edi_require_paper_format = (
                partner.l10n_tw_edi_require_paper_format
                or partner.parent_id.l10n_tw_edi_require_paper_format
            )

    def _get_frontend_writable_fields(self):
        frontend_writable_fields = super()._get_frontend_writable_fields()
        frontend_writable_fields.add('l10n_tw_edi_require_paper_format')

        return frontend_writable_fields

    def _compute_is_company(self):
        l10n_tw_partners = self.filtered(lambda p: p.country_code == 'TW')
        for partner in l10n_tw_partners:
            partner.is_company = False
            if partner.has_vat and partner.vat.isdigit() and len(partner.vat) == 8:
                partner.is_company = True

        super(ResPartner, self - l10n_tw_partners)._compute_is_company()
