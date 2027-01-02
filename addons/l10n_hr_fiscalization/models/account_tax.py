from odoo import fields, models


class TaxGroups(models.Model):
    _inherit = 'account.tax.group'

    l10n_hr_fiscalization_tax_group_id = fields.Selection(
        [
            ('pdv', "PDV"),
            ('pnp', "PNP"),
            ('other_taxes', "Ostali porezi")
        ],
        default='pdv',
        string="Tax Group Type",
    )
