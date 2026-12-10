import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AccountTax(models.Model):
    _inherit = 'account.tax'

    l10n_vn_sinvoice_tax_percentage = fields.Char(
        string="SInvoice Tax Percentage",
        compute='_compute_l10n_vn_sinvoice_tax_percentage',
        store=True,
        readonly=False,
        precompute=True,
        copy=False,
        help="Tax rate sent to SInvoice for this tax (e.g. 10, 8, 5, 0), or one of these codes:\n"
             "-1: not declared and paid (KKKTT)\n"
             "-2: not subject to VAT (KCT)\n"
             "-4: not included in the VAT calculation (KTGTT)\n"
             "-5: not subject to the VAT law (KTPVDC)",
    )

    @api.depends('type_tax_use')
    def _compute_l10n_vn_sinvoice_tax_percentage(self):
        for tax in self:
            tax.l10n_vn_sinvoice_tax_percentage = '-2'

    @api.constrains('l10n_vn_sinvoice_tax_percentage')
    def _check_l10n_vn_sinvoice_tax_percentage(self):
        for tax in self:
            if tax.l10n_vn_sinvoice_tax_percentage and not re.fullmatch(r'-?\d+(\.\d+)?', tax.l10n_vn_sinvoice_tax_percentage):
                raise ValidationError(self.env._(
                    "The SInvoice Tax Percentage of tax %(tax)s must be a number, e.g. 10, 0, -1 or -2.",
                    tax=tax.name,
                ))

    def _l10n_vn_get_sinvoice_tax_percentage(self):
        """ Return the 'taxPercentage' value to send to SInvoice for this tax. """
        self.ensure_one()
        return float(self.l10n_vn_sinvoice_tax_percentage)
