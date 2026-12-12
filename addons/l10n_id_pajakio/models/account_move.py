from odoo import models
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = "account.move"

    def _l10n_id_pajakio_check_eligibility(self):
        """
        Check if invoice is eligible to be sent to Pajak.io. Returns a list of error messages if any
        """

        err_messages = self._check_efaktur_eligibility()

        if not self.company_id.city:
            err_messages.append(self.env._("Your company's city hasn't been configured yet."))

        if self.currency_id != self.env.ref('base.IDR'):
            err_messages.append(self.env._("Invoice %(invoice)s must be in IDR to be sent to Pajak.io", invoice=self.name))

        for line in self.invoice_line_ids.filtered('tax_ids'):
            if line.currency_id.compare_amounts(line.price_subtotal, 0) < 0:
                err_messages.append(self.env._("Line %(line)s of invoice %(invoice)s has a negative amount", line=line.name, invoice=self.name))

        return err_messages

    def _l10n_id_pajakio_prepare_invoice_payload(self):
        """ Prepare the JSON data that will be used when sending invoice data to Pajak.io """
        self.ensure_one()

        if not self.l10n_id_coretax_document:
            self.l10n_id_coretax_document = self.env['l10n_id_efaktur_coretax.document'].create({
                'invoice_ids': self.ids,
                'company_id': self.company_id.id,
                'document_type': 'pajakio',
            })

        return self.l10n_id_coretax_document._prepare_invoice_payload_pajakio()

    def button_request_cancel(self):
        # EXTENDS 'account'
        if self.l10n_id_coretax_document.l10n_id_pajakio_status in ('draft', 'waiting'):
            raise UserError(self.env._("Invoice %s is still being processed by DJP", self.name))
        if self._need_cancel_request() and self.l10n_id_coretax_document.l10n_id_pajakio_status == 'approved':
            return {
                'name': self.env._('Cancel Pajak.io Invoice'),
                'type': 'ir.actions.act_window',
                'res_model': 'l10n_id_pajakio.invoice.cancel',
                'view_type': 'form',
                'view_mode': 'form',
                'target': 'new',
                'context': {
                    'default_invoice_id': self.id,
                },
            }
        return super().button_request_cancel()

    def _need_cancel_request(self):
        # EXTENDS 'account'
        return super()._need_cancel_request() or self.l10n_id_coretax_document.l10n_id_pajakio_status in ('draft', 'waiting', 'approved')
