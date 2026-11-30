# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    l10n_ma_vat_withholding = fields.Boolean(
        string="Withhold VAT from Companies",
        help="The company withholds the VAT of its suppliers of services that are legal entities (CGI art. 117-V): "
             "public bodies, banks, insurers, and companies with a turnover of 500 M MAD or more (350 M MAD from "
             "2027, 200 M MAD from 2028). Every company withholds the VAT of its suppliers that are individuals.",
    )
