# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    l10n_ma_is_individual = fields.Boolean(
        string="Individual",
        help="The partner is a natural person, even with a Tax ID. Every company withholds the VAT of the "
             "services of individuals (CGI art. 117-V).",
    )
    l10n_ma_tax_certificate_date = fields.Date(
        string="Tax Compliance Certificate Date",
        help="Issue date of the tax compliance certificate (attestation de régularité fiscale) of the supplier, "
             "valid for 6 months. 75% of the VAT is withheld with a valid certificate, 100% without.",
    )
    l10n_ma_vat_withholding_exempt = fields.Boolean(
        string="Exempt from VAT Withholding",
        help="Telecom operators, insurance brokers and suppliers of water and electricity are never subject to "
             "VAT withholding (CGI art. 117-V).",
    )

    def _l10n_ma_has_valid_tax_certificate(self, at_date: date) -> bool:
        """ Return whether the partner has a tax compliance certificate issued less than 6 months before the date. """
        self.ensure_one()
        issue_date = self.l10n_ma_tax_certificate_date
        return bool(issue_date) and issue_date <= at_date < issue_date + relativedelta(months=6)
