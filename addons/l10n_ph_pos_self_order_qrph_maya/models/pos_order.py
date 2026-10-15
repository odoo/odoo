# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.tools import format_amount


class PosOrder(models.Model):
    _inherit = 'pos.order'

    def _l10n_ph_qrph_settle_kiosk_payment(self, payment_method, transaction):
        """ Register the payment of this kiosk order with a paid QRPH transaction.

        Only a draft order is paid, so this can be called again for an order that is already paid.

        :param payment_method: the <pos.payment.method> the kiosk customer is paying with
        :param transaction: the paid <l10n_ph.qrph.transaction> being settled, covering the order
        """
        self.ensure_one()
        if self.state == 'draft':
            self.add_payment({
                'amount': self.amount_total,
                'payment_date': fields.Datetime.now(),
                'payment_method_id': payment_method.id,
                'pos_order_id': self.id,
            })
            self.action_pos_order_paid()
            if transaction.currency_id.compare_amounts(transaction.amount, self.amount_total) > 0:
                # The customer removed from their order after this transaction was generated: Maya
                # received more than the order costs, and only the merchant can give it back.
                self.sudo()._message_log(body=self.env._(
                    "QRPH payment %(payment)s was paid %(paid)s, more than the %(owed)s owed. "
                    "The difference has to be refunded to the customer.",
                    payment=transaction._get_html_link(title=transaction.maya_payment_id),
                    paid=format_amount(self.env, transaction.amount, transaction.currency_id),
                    owed=format_amount(self.env, self.amount_total, self.currency_id),
                ))
            transaction.sudo().settled_date = fields.Datetime.now()
