from odoo import _, api, models, fields
from odoo.exceptions import AccessError


class PosPayment(models.Model):
    _inherit = "pos.payment"

    viva_com_session_id = fields.Char(help="Session ID of the transaction, stored so that it can be used to refund the payment.")

    @api.model
    def _get_additional_payment_fields(self):
        return super()._get_additional_payment_fields() + ["viva_com_session_id"]

    def viva_com_get_order_code(self):
        """
        Return the Viva.com order code of this payment, so the Viva.com app can refund it.
        It is a string since it can exceed JavaScript's safe integers.
        """
        self.ensure_one()
        if not self.env.user.has_group('point_of_sale.group_pos_user'):
            raise AccessError(_("Only 'group_pos_user' are allowed to get a Viva.com order code"))
        if self.payment_method_id.payment_provider != 'viva_com' or not self.transaction_id:
            return False
        transactions = self.payment_method_id.sudo()._viva_com_get_transactions(self.transaction_id)
        order_code = next((
            (transaction.get('Order') or {}).get('OrderCode')
            for transaction in transactions
            if transaction.get('StatusId') in ('F', 'R')
        ), None)
        return str(order_code) if order_code else False

    def _viva_com_verify_transactions(self, transaction_id):
        """
        Confirm with Viva.com that a transaction is genuine and matches this payment line.
        Returns the verification results for this payment attempt::

            {'status': 'not final'}                                still processing
            {'status': 'valid'}                                    finalized and matches the order
            {'status': 'mismatch', 'amount': .., 'currency': ..}   finalized but charged differently

        For 'not final' and 'valid' the amount/currency are omitted; on 'mismatch' they hold the
        amount and (numeric) currency actually captured, so the caller can show them to the customer.
        """
        self.ensure_one()
        if not transaction_id:
            return []
        transactions = self.payment_method_id.sudo()._viva_com_get_transactions(transaction_id)
        results = []
        for transaction in transactions:
            if transaction.get('StatusId') != 'F':
                results.append({'status': 'not final'})
                continue

            session_id = (transaction.get('MerchantTrns') or '').split('/')[0]
            if not session_id or session_id != self.viva_com_session_id:
                continue
            # A tip can increase a sale. A refund must match the signed amount exactly.
            comparison = self.currency_id.compare_amounts(transaction.get('Amount') or 0.0, self.amount)
            amount_matches = comparison == 0 if self.amount < 0 else comparison >= 0
            currency_matches = str(self.currency_id.iso_numeric) == str(transaction.get('CurrencyCode'))
            if not currency_matches:
                results.append({
                    'status': 'mismatch',
                    'currency': transaction.get('CurrencyCode'),
                    'amount': None,
                })
                continue
            if not amount_matches:
                results.append({
                    'status': 'mismatch',
                    'currency': None,
                    'amount': transaction.get('Amount'),
                })
                continue
            results.append({'status': 'valid'})

        return results
