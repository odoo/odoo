from odoo import fields, models


class AccountTax(models.Model):
    _inherit = 'account.tax'

    ubl_cii_tax_category_code = fields.Selection(
        selection_add=[('BD', "BD - Supplementary Duty")],
    )
