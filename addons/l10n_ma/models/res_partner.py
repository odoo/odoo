# Part of Odoo. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_ma_supplier_type = fields.Selection(
        selection=[
            ('company', "Company"),
            ('individual', "Individual"),
            ('exempt', "Exempt"),
        ],
        string="Supplier Type",
        compute='_compute_l10n_ma_supplier_type',
        store=True,
        readonly=False,
        help="Every company withholds the VAT of the services of individuals, even when they have a Tax ID and an "
             "ICE. Only banks, insurers and large companies withhold the VAT of companies. Telecom operators, "
             "insurance brokers and suppliers of water and electricity are exempt.",
    )
    l10n_ma_tax_certificate_date = fields.Date(
        string="Tax Compliance Certificate Date",
        tracking=True,
        help="Issue date of the tax compliance certificate (attestation de régularité fiscale), valid for 6 months. "
             "75% of the VAT is withheld with a valid certificate, 100% without.",
    )
    l10n_ma_tax_certificate = fields.Binary(
        string="Tax Compliance Certificate",
        attachment=True,
        copy=False,
        help="Each certificate uploaded is kept in the chatter, as the proof of the VAT withheld at 75%.",
    )
    l10n_ma_tax_certificate_filename = fields.Char(copy=False)
    l10n_ma_customer_type = fields.Selection(
        selection=[
            ('state', "State"),
            ('local_authority', "Local Authority"),
            ('public_company', "Public Company"),
            ('public_body', "Other Public Body"),
            ('private', "Private"),
            ('private_withholding', "Private, Withholds VAT"),
        ],
        string="Customer Type",
        default='private',
        required=True,
        help="Public customers withhold 75% of the VAT of the services they buy. Among private customers, only banks, "
             "insurers and large companies withhold VAT: 75% when your company has a valid tax compliance "
             "certificate, 100% without.",
    )

    @api.depends('is_company')
    def _compute_l10n_ma_supplier_type(self):
        # is_company follows the Tax ID, which individuals have too. So it only gives the default type: setting or fixing
        # the Tax ID of an existing partner must not stop the withholding.
        for partner in self:
            if not partner._origin or not partner.l10n_ma_supplier_type:
                partner.l10n_ma_supplier_type = 'company' if partner.is_company else 'individual'

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        partners.filtered('l10n_ma_tax_certificate')._l10n_ma_post_tax_certificate()
        return partners

    def write(self, vals):
        res = super().write(vals)
        if vals.get('l10n_ma_tax_certificate'):
            self._l10n_ma_post_tax_certificate()
        if vals.keys() & {
            'country_id', 'l10n_ma_supplier_type', 'l10n_ma_tax_certificate_date', 'l10n_ma_customer_type',
        }:
            # The draft bills follow their partner, also when a user without access to them changes it.
            self.env['account.move'].sudo().search([
                ('country_code', '=', 'MA'),
                ('state', '=', 'draft'),
                ('move_type', 'in', ('in_invoice', 'out_invoice')),
                '|',
                ('commercial_partner_id', 'in', self.commercial_partner_id.ids),
                # The certificate of the company sets the VAT its customers withhold.
                ('company_id.partner_id', 'in', self.ids),
            ])._l10n_ma_update_vat_withholding_taxes()
        return res

    def _l10n_ma_post_tax_certificate(self):
        """ Keep each certificate in the chatter: it proves the VAT withheld at 75% in its period of validity, after
        the next certificate replaces it.
        """
        for partner in self:
            partner.message_post(
                body=self.env._("Tax compliance certificate issued on %s", partner.l10n_ma_tax_certificate_date or "-"),
                attachments=[(
                    partner.l10n_ma_tax_certificate_filename or 'tax_compliance_certificate.pdf',
                    partner.l10n_ma_tax_certificate.content,
                )],
            )

    def _l10n_ma_has_valid_tax_certificate(self, at_date):
        """ Return whether the partner has a tax compliance certificate issued less than 6 months before the date. """
        self.ensure_one()
        issue_date = self.l10n_ma_tax_certificate_date
        return bool(issue_date) and issue_date <= at_date < issue_date + relativedelta(months=6)
