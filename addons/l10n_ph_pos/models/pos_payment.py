# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class PosPayment(models.Model):
    _inherit = 'pos.payment'

    l10n_ph_withholding_payment_id = fields.Many2one(
        comodel_name='account.payment',
        string="Withholding Payment",
        help="The accounting payment which withheld the withholding taxes of this PoS payment.",
        copy=False,
        readonly=True,
        index='btree_not_null',
    )

    def _l10n_ph_filter_can_withhold(self):
        """ Only the bank payments in the currency of their order are account.payment records able to withhold. """
        return self.filtered(lambda payment: (
            payment.payment_method_id.type == 'bank'
            and payment.foreign_currency_id in (self.env['res.currency'], payment.currency_id)
        ))
