# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PosPayment(models.Model):
    _inherit = 'pos.payment'

    loyalty_card_id = fields.Many2one(
        string="Gift Card or eWallet",
        help="The gift card or eWallet that this payment debits, or credits back on a refund.",
        comodel_name='loyalty.card',
        readonly=True,
        index='btree_not_null',
    )
