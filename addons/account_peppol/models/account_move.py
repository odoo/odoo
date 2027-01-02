# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.addons.account.models.company import PEPPOL_MAILING_COUNTRIES


class AccountMove(models.Model):
    _inherit = 'account.move'

    peppol_message_uuid = fields.Char(
        string='PEPPOL message ID',
        index='btree_not_null',
        copy=False,
    )
    peppol_move_state = fields.Selection(
        selection=[
            ('ready', 'Ready to send'),
            ('to_send', 'Queued'),
            ('skipped', 'Skipped'),  # TODO remove this state in master, we now put a regular error.
            ('processing', 'Pending Reception'),
            ('done', 'Done'),
            ('error', 'Error'),
        ],
        compute='_compute_peppol_move_state', store=True,
        string='PEPPOL status',
        copy=False,
    )
    peppol_is_sent = fields.Boolean(compute='_compute_peppol_is_sent')

    def action_cancel_peppol_documents(self):
        # if the peppol_move_state is processing/done/has been replied to
        # then it means it has been already sent to peppol proxy and we can't cancel
        if sent_move := self.filtered('peppol_is_sent')[:1]:
            raise UserError(_(
                "Cannot cancel an entry that has already been sent via %(network_name)s",
                network_name=sent_move.company_id._get_einvoicing_network_name(),
            ))
        self.peppol_move_state = False
        self.sending_data = False

    @api.ondelete(at_uninstall=False)
    def _unlink_except_peppol_sent(self):
        if not self._context.get('force_delete') and any(move.peppol_is_sent for move in self):
            raise UserError(_("You cannot delete an entry that has already been sent via Electronic Invoicing."))

    @api.depends('state')
    def _compute_peppol_move_state(self):
        can_send = self.env['account_edi_proxy_client.user']._get_can_send_domain()
        for move in self:
            if all([
                move.company_id.account_peppol_proxy_state in can_send,
                move.commercial_partner_id.peppol_verification_state == 'valid',
                move.state == 'posted',
                move.is_sale_document(include_receipts=True),
                not move.peppol_move_state,
            ]):
                move.peppol_move_state = 'ready'
            elif (
                move.state == 'draft'
                and move.is_sale_document(include_receipts=True)
                and not move.peppol_is_sent
            ):
                move.peppol_move_state = False
            else:
                move.peppol_move_state = move.peppol_move_state

    @api.depends('peppol_move_state')
    def _compute_peppol_is_sent(self):
        for move in self:
            move.peppol_is_sent = move.peppol_move_state not in {False, 'ready', 'to_send', 'error', 'skipped'}

    def _notify_by_email_prepare_rendering_context(self, message, msg_vals=False, model_description=False,
                                                   force_email_company=False, force_email_lang=False):
        render_context = super()._notify_by_email_prepare_rendering_context(
            message, msg_vals=msg_vals, model_description=model_description,
            force_email_company=force_email_company, force_email_lang=force_email_lang
        )
        invoice = render_context['record']
        invoice_country = invoice.commercial_partner_id.country_code
        company_country = invoice.company_id.country_code
        can_send = self.env['account_edi_proxy_client.user']._get_can_send_domain()
        company_on_peppol = invoice.company_id.account_peppol_proxy_state in can_send
        if company_on_peppol and company_country in PEPPOL_MAILING_COUNTRIES and invoice_country in PEPPOL_MAILING_COUNTRIES:
            render_context['peppol_info'] = {
                'peppol_country': invoice_country,
                'is_peppol_sent': invoice.peppol_is_sent,
                'is_partner_b2c': len(invoice.commercial_partner_id.vat or '') <= 1,
                'partner_on_peppol': invoice.commercial_partner_id.peppol_verification_state in ('valid', 'not_valid_format'),
                'network_name': invoice.company_id._get_einvoicing_network_name(),
            }
        return render_context

    def _get_edi_decoder(self, file_data, new=False):
        # EXTENDS account
        # The sender identifier of the Peppol envelope, if any, so that the decoders can use it.
        # TODO master: pass it explicitly through `_extend_with_attachments` instead of the context.
        if sender_identifier := self.env.context.get('peppol_sender_identifier'):
            file_data['peppol_sender_identifier'] = sender_identifier
        return super()._get_edi_decoder(file_data, new=new)

    def _is_peppol_tax_reported(self):
        """ Return whether the tax authority must receive the data of the invoice, even if it cannot be delivered. """
        self.ensure_one()
        return False

    def _is_peppol_report_only(self):
        """ Return whether the invoice cannot be delivered to the customer and is only reported to the tax authority. """
        self.ensure_one()
        partner = self.commercial_partner_id.with_company(self.company_id)
        return partner.peppol_verification_state == 'not_valid' and self._is_peppol_tax_reported()
