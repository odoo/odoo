from odoo import models
from odoo.exceptions import UserError
from odoo.tools import format_list

from odoo.addons.l10n_pl_edi.exceptions import KSeFUnavailableError
from odoo.addons.l10n_pl_edi.tools.ksef_api_service import KsefApiService


class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    def _init_payments(self, to_process, edit_mode=False):
        if self.country_code == 'PL':
            for payment_values in to_process:
                payment_values['create_vals']['memo'] = self._l10n_pl_edi_get_payment_reference(
                    payment_values['create_vals']['memo'],
                    payment_values['to_reconcile'],
                )
        return super()._init_payments(to_process, edit_mode=edit_mode)

    def _l10n_pl_edi_get_payment_reference(self, memo, lines):
        """ Return the memo of a payment of several vendor bills of the same seller received from
        KSeF: a collective identifier (IZ) generated in KSeF for these bills, as a transfer title
        cannot hold more than 3 KSeF numbers.

        Without KSeF, the memo is the list of KSeF numbers, as long as it fits in a transfer title.

        :param lines: the journal items the payment reconciles.
        """
        bills = lines.move_id
        if len(bills) < 2 or not any(bill.move_type == 'in_invoice' and bill.l10n_pl_edi_number for bill in bills):
            return memo
        if bills_without_ksef_number := bills.filtered(lambda bill: not bill.l10n_pl_edi_number):
            raise UserError(self.env._(
                "The bills paid together must all have a KSeF number, to be paid with a KSeF collective identifier. "
                "These do not: %s",
                format_list(self.env, bills_without_ksef_number.mapped('display_name')),
            ))

        company = bills.company_id[:1]
        if not company.l10n_pl_edi_has_access_to_ksef():
            return self._l10n_pl_edi_get_ksef_numbers_payment_reference(bills, self.env._("The company is not connected to KSeF."))

        invoices = [{'ksefNumber': ksef_number} for ksef_number in bills.mapped('l10n_pl_edi_number')]
        try:
            return KsefApiService(company).generate_collective_identifier(invoices)
        except KSeFUnavailableError as e:
            return self._l10n_pl_edi_get_ksef_numbers_payment_reference(bills, e)
        except UserError as e:
            raise UserError(self.env._("Could not generate the KSeF collective identifier of the payment: %s", e)) from e

    def _l10n_pl_edi_get_ksef_numbers_payment_reference(self, bills, reason):
        """ Return the memo of a payment whose collective identifier could not be generated: the KSeF
        numbers of its bills, as long as they fit in a transfer title.
        """
        memo = ', '.join(bills.mapped('l10n_pl_edi_number'))
        payment_reference_max_length = 140
        if len(memo) > payment_reference_max_length:
            raise UserError(self.env._(
                "The KSeF collective identifier of the payment could not be generated: %(reason)s\n"
                "Without it, the KSeF numbers of the bills do not fit in the %(size)s characters of a transfer title. "
                "Pay fewer bills at once, or try again later.",
                reason=reason,
                size=payment_reference_max_length,
            ))
        return memo
