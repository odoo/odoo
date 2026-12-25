# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    l10n_ph_pos_payment_ids = fields.One2many(
        comodel_name='pos.payment',
        inverse_name='l10n_ph_withholding_payment_id',
        string="Withheld PoS Payments",
    )
