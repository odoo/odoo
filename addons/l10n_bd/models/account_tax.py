from odoo import fields, models


class AccountTax(models.Model):
    _inherit = 'account.tax'

    l10n_bd_is_supplementary_duty = fields.Boolean(
        string="Is Supplementary Duty",
        help="Whether this tax is a supplementary duty under the Value Added Tax and Supplementary Duty Act, 2012.",
    )
