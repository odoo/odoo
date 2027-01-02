# Part of Odoo. See LICENSE file for full copyright and licensing details.
import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg2
from stdnum.kr import brn

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_repr, float_round, split_every

from odoo.addons.l10n_kr_edi_barobill.models.account_move import (
    L10N_KR_EDI_ACTIVE_STATES,
    L10N_KR_EDI_FULL_CANCELLATION_AMENDMENT_CODES,
)
from odoo.addons.l10n_kr_edi_barobill.utils import call_barobill_api

_logger = logging.getLogger(__name__)

L10N_KR_EDI_BAROBILL_CANCELLED_STATES = (5013, 5023, 5031)
L10N_KR_EDI_BAROBILL_STATES_BATCH_SIZE = 1000
L10N_KR_EDI_BAROBILL_PRINT_MAX_DOCUMENTS = 50
L10N_KR_EDI_NTS_SEND_STATES = {
    2: 'sent',
    3: 'sent',
    4: 'success',
    5: 'error',
}
L10N_KR_EDI_CASH_RECEIPT_STATES = {
    2500: 'sent',
    3000: 'success',
    4000: 'error',
    7000: 'canceled',
}
L10N_KR_EDI_CASH_RECEIPT_MAX_AMOUNT = 999999999
L10N_KR_EDI_MOBILE_PHONE_REGEX = re.compile(r'01[016789]\d{7,8}')
L10N_KR_EDI_CASH_RECEIPT_SELF_ISSUANCE_NUMBER = '0100001234'
L10N_KR_EDI_CASH_RECEIPT_TRADE_METHODS = {
    'brn': '4',
    'mobile_phone': '5',
}
L10N_KR_EDI_BRN_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)
L10N_KR_EDI_TAX_TYPES = {
    'tax_group_vat': 1,
    'tax_group_zero_rate': 2,
    'tax_group_exempt': 3,
}


class L10n_Kr_EdiDocument(models.Model):
    _name = 'l10n_kr_edi.document'
    _description = "Korean e-Tax Invoice or Cash Receipt issued through Barobill"
    _order = 'id desc'

    move_id = fields.Many2one(comodel_name='account.move', required=True, readonly=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(related='move_id.company_id', store=True)
    document_type = fields.Selection(
        selection=[
            ('tax_invoice', "e-Tax Invoice"),
            ('tax_exempt_invoice', "e-Tax-exempt Invoice"),
            ('cash_receipt', "Cash Receipt"),
        ],
        string="Document Type",
        required=True,
        readonly=True,
    )
    mgt_num = fields.Char(string="Barobill Management Number", required=True, readonly=True)
    issuer_id = fields.Many2one(comodel_name='res.users', string="Issued by", readonly=True)
    status = fields.Selection(
        selection=[
            ('issued', "Issued"),
            ('sent', "Sent to NTS"),
            ('success', "NTS Success"),
            ('error', "NTS Error"),
            ('canceled', "Canceled"),
        ],
        string="Status",
        help="Empty: Odoo tried to issue it but Barobill did not confirm it. Sending the invoice again checks it on Barobill first.\n"
             "Issued: issued on Barobill but not sent to the NTS yet. It can still be cancelled.\n"
             "Sent to NTS: waiting to be sent or being sent to the NTS. The NTS can still reject it.\n"
             "NTS Success: accepted by the NTS.\n"
             "NTS Error: rejected by the NTS. The reason is logged in the chatter. Reset the invoice to draft to fix it and issue it again.\n"
             "Canceled: cancelled on Barobill before it reached the NTS.",
        readonly=True,
    )
    nts_send_date = fields.Datetime(string="NTS Submission Date", readonly=True)

    def action_refresh_status(self):
        """ Fetch the latest status of the documents from Barobill.

        Cash receipts are fetched apart from tax and tax-exempt invoices, because they are served by a different
        Barobill service.
        """
        for service_documents in self.grouped(lambda document: (document.company_id, document.document_type == 'cash_receipt')).values():
            for batch in split_every(L10N_KR_EDI_BAROBILL_STATES_BATCH_SIZE, service_documents.ids, self.browse):
                if error := batch._refresh_status():
                    raise UserError(error)

    def action_cancel(self):
        """ Cancel an e-Tax Invoice on Barobill, which is only possible before it is sent to the NTS.

        The status is fetched first, so a document already cancelled or rejected on Barobill is only updated, and a
        document already sent to the NTS raises an error pointing to a credit note instead.
        """
        self.ensure_one()
        status, error = self._fetch_status()
        if error:
            raise UserError(error)
        self._update_status(status)
        if self.status in ('error', 'canceled'):
            return
        if self.status != 'issued':
            raise UserError(self.env._(
                "This e-Tax Invoice was already sent to the NTS, so it can no longer be cancelled. "
                "Issue a credit note with an amendment reason and send it instead."
            ))
        _result, error = call_barobill_api(
            self.company_id,
            'TI',
            'ProcTaxInvoice',
            MgtKey=self.mgt_num,
            ProcType='ISSUE_CANCEL',
            Memo='',
        )
        if error:
            raise UserError(error)
        self.status = 'canceled'

    def action_print(self):
        if len(self.company_id) != 1:
            raise UserError(self.env._("Documents of different companies cannot be printed together."))
        if len(self) > L10N_KR_EDI_BAROBILL_PRINT_MAX_DOCUMENTS:
            raise UserError(self.env._(
                "Barobill can print at most %(max_documents)s documents at once.",
                max_documents=L10N_KR_EDI_BAROBILL_PRINT_MAX_DOCUMENTS,
            ))
        company = self.company_id
        mgt_nums = self.mapped('mgt_num')
        if self[0].document_type == 'cash_receipt':
            url, error = call_barobill_api(
                company,
                'CASHBILL',
                'GetCashBillsPrintURL',
                UserID=company.sudo().l10n_kr_edi_barobill_id,
                MgtKeyList={'string': mgt_nums},
            )
        else:
            url, error = call_barobill_api(
                company,
                'TI',
                'GetTaxInvoicesPrintURL',
                MgtKeyList={'string': mgt_nums},
                ID=company.sudo().l10n_kr_edi_barobill_id,
            )
        if error:
            raise UserError(error)
        return {'type': 'ir.actions.act_url', 'url': url, 'target': 'new'}

    @api.model
    def _cron_refresh_status(self):
        """ Fetch the latest status of the documents not yet final on Barobill.

        Cash receipts are fetched apart from tax invoices, as in action_refresh_status. A batch that fails is logged
        and skipped, so the other batches are still refreshed.
        """
        documents = self.search([('status', 'in', ('issued', 'sent'))])
        self.env['ir.cron']._commit_progress(remaining=len(documents))
        for service_documents in documents.grouped(lambda document: (document.company_id, document.document_type == 'cash_receipt')).values():
            for batch in split_every(L10N_KR_EDI_BAROBILL_STATES_BATCH_SIZE, service_documents.ids, self.browse):
                try:
                    if error := batch._refresh_status():
                        _logger.warning("Could not refresh the Barobill status of %s: %s", batch, error)
                except (AttributeError, psycopg2.Error):
                    self.env['ir.cron']._rollback_progress()
                    _logger.exception("Could not refresh the Barobill status of %s", batch)
                if not self.env['ir.cron']._commit_progress(len(batch)):
                    return

    def _get_barobill_id(self):
        """ Return the Barobill ID to issue this document with: the issuer's, or the company's when they have none. """
        self.ensure_one()
        company = self.company_id
        return self.issuer_id.with_company(company).l10n_kr_edi_barobill_id or company.sudo().l10n_kr_edi_barobill_id or ''

    @api.model
    def _fetch_barobill_statuses(self, company, document_type, mgt_nums):
        """ Ask Barobill for the status of documents of one type. Nothing is saved.

        :return: a tuple (dict of the Barobill status by management number, error message)
        """
        if document_type == 'cash_receipt':
            result, error = call_barobill_api(
                company,
                'CASHBILL',
                'GetCashBillStates',
                UserID=company.sudo().l10n_kr_edi_barobill_id,
                MgtKeyList={'string': mgt_nums},
            )
        else:
            result, error = call_barobill_api(company, 'TI', 'GetTaxInvoiceStatesEX', MgtKeyList={'string': mgt_nums})
        if error:
            return {}, error
        if len(result or []) != len(mgt_nums):
            return {}, self.env._("Barobill returned an unexpected number of statuses.")
        return dict(zip(mgt_nums, result)), None

    def _refresh_status(self):
        """ Fetch the Barobill status of these documents in one call and save it on each document Barobill knows.

        Used for batches, by the refresh button and the cron. The documents must be either all cash receipts or all
        tax and tax-exempt invoices, because the two are served by different Barobill services.

        :return: an error message, or None
        """
        assert len(set(self.mapped(lambda document: document.document_type == 'cash_receipt'))) == 1, "Cash receipts and tax invoices cannot be refreshed together."
        statuses, error = self._fetch_barobill_statuses(self.company_id, self[0].document_type, self.mapped('mgt_num'))
        if error:
            return error
        for document in self:
            status = statuses[document.mgt_num]
            if status.BarobillState > 0:
                document._update_status(status)
        return None

    def _fetch_status(self):
        """ Fetch the Barobill status of this document without saving it.

        A document that Barobill does not know is returned as an error.

        :return: a tuple (Barobill status, error message)
        """
        self.ensure_one()
        statuses, error = self._fetch_barobill_statuses(self.company_id, self.document_type, [self.mgt_num])
        if error:
            return None, error
        status = statuses[self.mgt_num]
        if status.BarobillState < 0:
            return status, self.env._("This document was not found on Barobill.")
        return status, None

    def _update_status(self, status):
        """ Save a Barobill status, as returned by _fetch_status or _fetch_barobill_statuses, on this document.

        Barobill is not called. The Barobill codes are mapped to the document status, the NTS submission date is
        stored, the NTS approval number is set on the invoice, and the rejection reason is logged in the chatter when
        the NTS rejects the document.
        """
        self.ensure_one()
        if self.document_type == 'cash_receipt':
            values = {'status': L10N_KR_EDI_CASH_RECEIPT_STATES.get(status.BarobillState, 'issued')}
            edocument_number = status.NTSConfirmNum
            error_reason = status.NTSConfirmMessage
        else:
            if status.BarobillState in L10N_KR_EDI_BAROBILL_CANCELLED_STATES:
                values = {'status': 'canceled'}
            else:
                values = {'status': L10N_KR_EDI_NTS_SEND_STATES.get(status.NTSSendState, 'issued')}
            edocument_number = status.NTSSendKey
            error_reason = self._get_nts_send_result_message(status.NTSSendResult)
        values['nts_send_date'] = self._parse_barobill_datetime(status.NTSSendDT)
        if (
            edocument_number
            and values['status'] in L10N_KR_EDI_ACTIVE_STATES
            and edocument_number != self.move_id.l10n_kr_edocument_number
        ):
            self.move_id.l10n_kr_edocument_number = edocument_number
        if values['status'] == self.status:
            return
        self.write(values)
        if self.status == 'error':
            self.move_id.message_post(body=self.env._("The NTS rejected this document: %(reason)s", reason=error_reason))

    @api.model
    def _get_nts_send_result_message(self, code):
        # Barobill does not provide NTS submission result code <-> message mapping table in their API.
        # Source: https://dev.barobill.co.kr/docs/references/%EC%84%B8%EA%B8%88%EA%B3%84%EC%82%B0%EC%84%9C-API#%EA%B5%AD%EC%84%B8%EC%B2%AD-%EC%A0%84%EC%86%A1%EA%B2%B0%EA%B3%BC-%ED%85%8C%EC%9D%B4%EB%B8%94
        messages = {
            'SYN002': self.env._("The electronic signature of the supplier or trustee is not valid."),
            'SYN003': self.env._("The NTS approval number format is not valid."),
            'SYN004': self.env._("The e-Tax Invoice structure is not valid."),
            'ERR001': self.env._("The supplier's business registration number is not registered with the NTS."),
            'ERR002': self.env._("The customer's business registration number is not registered with the NTS."),
            'ERR003': self.env._("The trustee's business registration number is not registered with the NTS."),
            'ERR004': self.env._("The document was not sent to the NTS on the day it was issued."),
            'ERR005': self.env._("The issue date is not valid or is after the submission date."),
            'ERR006': self.env._("The invoice date is not valid, is after the issue date, or is outside the tax period."),
            'ERR007': self.env._("The supply value and the tax have different signs, or a returned goods or cancelled contract amendment has a positive amount."),
            'ERR008': self.env._("The tax invoice type, the customer identification type or the amendment reason is not valid."),
            'ERR009': self.env._("The supplier or trustee issued the document after closing their business."),
            'ERR010': self.env._("The NTS registration number of the issuing and sending systems do not match."),
            'ERR011': self.env._("The original NTS approval number is missing or does not belong to the supplier, or is set on a non-amended e-Tax Invoice."),
            'ERR999': self.env._("Other error."),
        }
        return self.env._("%(code)s: %(message)s", code=code, message=messages[code]) if code in messages else code

    @api.model
    def _parse_barobill_datetime(self, value):
        if not value:
            return False
        local_datetime = datetime.strptime(value, '%Y%m%d%H%M%S').replace(tzinfo=ZoneInfo('Asia/Seoul'))
        return local_datetime.astimezone(UTC).replace(tzinfo=None)

    @api.model
    def _issue_tax_invoice(self, move):
        """ Issue an e-Tax Invoice or tax-exempt invoice for the move.

        A replacement invoice (error in details or local L/C opened afterwards) cannot be issued on its own: the
        credit note that cancels its original invoice must be issued first. When that credit note is not issued yet,
        it is issued here as well, and the replacement invoice only once the credit note is active on Barobill. Both
        are checked before anything is sent, so neither is issued when one of them has errors.

        :return: a list of error messages
        """
        cancelling_credit_note = move.l10n_kr_edi_reversal_move_id.filtered(
            lambda credit_note: credit_note.l10n_kr_edi_status not in L10N_KR_EDI_ACTIVE_STATES
        )
        errors = self._get_tax_invoice_errors(move)
        if cancelling_credit_note:
            errors += [
                self.env._("%(move)s: %(error)s", move=cancelling_credit_note.name, error=error)
                for error in self._get_tax_invoice_errors(cancelling_credit_note)
            ]
        if errors:
            return errors
        if cancelling_credit_note:
            credit_note_errors = self._issue_tax_invoice(cancelling_credit_note)
            if cancelling_credit_note.l10n_kr_edi_status not in L10N_KR_EDI_ACTIVE_STATES:
                return [
                    self.env._("%(move)s: %(error)s", move=cancelling_credit_note.name, error=error)
                    for error in credit_note_errors
                ]
        document, error = self._get_pending_document(move)
        if error:
            return [error]
        invoice_values = document._prepare_tax_invoice_values()
        document._store_sent_values('RegistAndIssueTaxInvoice', {'Invoice': invoice_values})
        _result, error = call_barobill_api(
            move.company_id,
            'TI',
            'RegistAndIssueTaxInvoice',
            Invoice=invoice_values,
            SendSMS=False,
            ForceIssue=True,
            MailTitle='',
        )
        if error:
            return [error]
        move.l10n_kr_issuance_type = document.document_type
        document._mark_issued()
        return []

    @api.model
    def _issue_cash_receipt(self, move):
        """ Issue a cash receipt for the invoice, or cancel the original cash receipt for a credit note.

        A credit note for the full amount cancels the whole cash receipt, any other amount cancels part of it.

        :return: a list of error messages
        """
        if errors := self._get_cash_receipt_errors(move):
            return errors
        document, error = self._get_pending_document(move)
        if error:
            return [error]
        if move.move_type == 'out_refund':
            origin = move.reversed_entry_id
            operation, values = 'CancelCashBillEx', {
                'MgtKey': origin._l10n_kr_edi_get_document().mgt_num,
                'CancelMgtKey': document.mgt_num,
            }
            if move.currency_id.compare_amounts(move.amount_total, origin.amount_total):
                operation = 'CancelCashBillPartialEx'
                values.update({
                    'CancelAmount': float_repr(abs(move.amount_untaxed_signed), 0),
                    'CancelTax': float_repr(abs(move.amount_tax_signed), 0),
                    'CancelServiceCharge': '0',
                })
        else:
            operation, values = 'RegistAndIssueCashBill', {'Invoice': document._prepare_cash_receipt_values()}
        document._store_sent_values(operation, values)
        _result, error = call_barobill_api(
            move.company_id,
            'CASHBILL',
            operation,
            UserID=document._get_barobill_id(),
            SMSSendYN=False,
            MailTitle='',
            **values,
        )
        if error:
            return [error]
        document._mark_issued()
        return []

    @api.model
    def _get_pending_document(self, move):
        """ Return the document to issue the move with, creating it when needed.

        An active document means the move was already issued, which is returned as an error. A document without a
        status is left from a call whose result is unknown: it is checked on Barobill and reused with the same
        management number when Barobill does not have it, so a retry cannot issue the move twice.

        :return: a tuple (document, error message)
        """
        document_type = move._l10n_kr_edi_get_document_type()
        if document := move._l10n_kr_edi_get_document():
            return document, self.env._("This invoice was already issued on Barobill.")
        document = move.l10n_kr_edi_document_ids.filtered(lambda document: not document.status)[:1]
        if not document:
            return self.create({
                'move_id': move.id,
                'document_type': document_type,
                'mgt_num': uuid.uuid4().hex[:24],
                'issuer_id': self.env.user.id,
            }), None
        statuses, error = self._fetch_barobill_statuses(move.company_id, document.document_type, [document.mgt_num])
        if error:
            return document, error
        status = statuses[document.mgt_num]
        if status.BarobillState > 0:
            document._update_status(status)
            return document, self.env._("This invoice was already issued on Barobill. Its status has been updated.")
        document.write({'document_type': document_type, 'issuer_id': self.env.user.id})
        return document, None

    def _store_sent_values(self, operation, values):
        """ Attach the data sent to Barobill to the invoice and log the sending in the chatter.

        Every sending gets its own attachment, including a retry of the same document, so the history of all the
        data sent is kept. The file is named after the invoice and the sending time in UTC, so the latest one is easy
        to find.
        """
        self.ensure_one()
        raw = json.dumps({'operation': operation, **values}, ensure_ascii=False, indent=2).encode()
        sent_at = fields.Datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        self.env['ir.attachment'].create({
            'name': f"{self.move_id.name.replace('/', '_')}_{sent_at}_UTC.json",
            'raw': raw,
            'mimetype': 'application/json',
            'res_model': self.move_id._name,
            'res_id': self.move_id.id,
        })
        document_types = dict(self._fields['document_type']._description_selection(self.env))
        self.move_id.message_post(body=self.env._("The %(document_type)s data was sent to Barobill.", document_type=document_types[self.document_type]))

    def _mark_issued(self):
        self.ensure_one()
        self.status = 'issued'
        status, error = self._fetch_status()
        if not error:
            self._update_status(status)

    def _prepare_party_values(self, partner, contact):
        return {
            'MgtNum': '',
            'CorpNum': partner._l10n_kr_edi_get_corp_num(),
            'TaxRegID': contact._l10n_kr_edi_get_sub_business_number(),
            'CorpName': (partner.name or '').replace('㈜', '(주)'),
            'CEOName': partner.l10n_kr_representative_name or '',
            'Addr': ' '.join(filter(None, [partner.state_id.name, partner.city, partner.street, partner.street2])),
            'BizType': partner.industry_id.name or '',
            'BizClass': '',
            'ContactID': '',
            'ContactName': contact.name or '',
            'TEL': contact.phone or partner.phone or '',
            'HP': '',
            'Email': contact.email or partner.email or '',
        }

    @api.model
    def _get_common_errors(self, move):
        errors = []
        if move.company_id.currency_id.name != 'KRW':
            errors.append(self.env._("Your company currency must be KRW to issue documents through Barobill."))
        elif float_compare(move.company_id.currency_id.rounding, 1.0, precision_digits=6):
            errors.append(self.env._("The KRW currency must be configured without decimals (rounding factor 1) to issue documents through Barobill."))
        if not move.invoice_line_ids.filtered(lambda line: line.display_type == 'product'):
            errors.append(self.env._("The invoice has no product lines."))
        return errors

    # -------------------------------------------------------------------------
    # BAROBILL TAX INVOICE
    # -------------------------------------------------------------------------

    def _prepare_tax_invoice_values(self):
        self.ensure_one()
        move = self.move_id
        company_partner = move.company_id.partner_id
        invoicer = self._prepare_party_values(company_partner, company_partner)
        invoicer.update({
            'MgtNum': self.mgt_num,
            'ContactID': self._get_barobill_id(),
            'ContactName': self.issuer_id.name,
        })
        invoicee = self._prepare_party_values(move.commercial_partner_id, move.partner_id)
        origin = move.l10n_kr_edi_origin_move_id
        return {
            'InvoicerParty': invoicer,
            'InvoiceeParty': invoicee,
            'IssueDirection': 1,
            'TaxInvoiceType': 2 if move.l10n_kr_issuance_type == 'tax_exempt_invoice' else 1,
            'TaxType': self._get_tax_type(move) or 1,
            'TaxCalcType': 1,
            'PurposeType': 1 if move._l10n_kr_edi_is_fully_paid() else 2,
            'ModifyCode': (origin and move.l10n_kr_edi_amendment_code) or '',
            'WriteDate': move.invoice_date.strftime('%Y%m%d'),
            'AmountTotal': float_repr(move.amount_untaxed_signed, 0),
            'TaxTotal': float_repr(move.amount_tax_signed, 0),
            'TotalAmount': float_repr(move.amount_total_signed, 0),
            'Cash': '',
            'ChkBill': '',
            'Note': '',
            'Credit': '',
            'Remark1': origin.l10n_kr_edocument_number or '',
            'Remark2': self.env._("Original invoice date: %(date)s", date=origin.invoice_date.strftime('%Y-%m-%d')) if origin else '',
            'Remark3': '',
            'Kwon': '',
            'Ho': '',
            'SerialNum': move.name[:27],
            'TaxInvoiceTradeLineItems': {
                'TaxInvoiceTradeLineItem': self._prepare_line_values(),
            },
        }

    def _prepare_line_values(self):
        """ Prepare the trade lines of the e-Tax Invoice.

        Amounts and taxes come from the base lines rounded against the invoice's tax journal items, so each line
        carries the tax actually booked, while the unit price comes from the raw amount, which is not rounded.
        """
        self.ensure_one()
        move = self.move_id
        AccountTax = self.env['account.tax']
        sign = -1 if move.move_type == 'out_refund' else 1
        base_lines, _tax_lines = move._get_rounded_base_and_tax_lines()
        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, lambda base_line, tax_data: True)
        show_uom = self.env.user.has_group('uom.group_uom')
        lines = []
        for base_line, aggregated_values in base_lines_aggregated_values:
            line = base_line['record']
            if line.display_type != 'product':
                continue
            values = aggregated_values[True]
            amount = values['base_amount']
            quantity = line.quantity
            raw_amount = base_line['tax_details']['raw_total_excluded']
            if line.product_id:
                name, description = line.product_id.name, line.name or ''
            else:
                name, _sep, description = (line.name or '').partition('\n')
            lines.append({
                'PurchaseExpiry': line.l10n_kr_edi_supply_date.strftime('%Y%m%d') if line.l10n_kr_edi_supply_date else '',
                'Name': name,
                'Information': (show_uom and line.product_uom_id.name) or '',
                'ChargeableUnit': float_repr(float_round(sign * quantity, precision_digits=2), 2),
                'UnitPrice': float_repr(float_round(raw_amount / quantity if quantity else 0.0, precision_digits=2), 2),
                'Amount': float_repr(sign * amount, 0),
                'Tax': float_repr(sign * values['tax_amount'], 0),
                'Description': description,
            })
        return lines

    @api.model
    def _get_tax_type(self, move):
        """ Return the Barobill tax type shared by all the taxes of the invoice lines, or False if they differ. """
        ChartTemplate = self.env['account.chart.template'].with_company(move.company_id)
        tax_type_by_group = {
            tax_group: tax_type
            for xmlid, tax_type in L10N_KR_EDI_TAX_TYPES.items()
            if (tax_group := ChartTemplate.ref(xmlid, raise_if_not_found=False))
        }
        tax_types = {
            tax_type_by_group.get(tax.tax_group_id, False)
            for tax in move.invoice_line_ids.filtered(lambda line: line.display_type == 'product').tax_ids
        }
        return tax_types.pop() if len(tax_types) == 1 else False

    @api.model
    def _get_tax_invoice_errors(self, move):
        errors = self._get_common_errors(move)
        company_partner = move.company_id.partner_id
        partner = move.commercial_partner_id
        product_lines = move.invoice_line_ids.filtered(lambda line: line.display_type == 'product')

        if not move.l10n_kr_issuance_type and (lock_dates := move.company_id._get_lock_date_violations(
            move.date, fiscalyear=False, sale=False, purchase=False, tax=True, hard=True,
        )):
            errors.append(self.env._(
                "This invoice has no proof of issuance, and it cannot be set because the invoice is in a period locked for taxes. "
                "Change the following lock dates to issue it: %(lock_dates)s.",
                lock_dates=self.env['res.company']._format_lock_dates(lock_dates),
            ))
        if len(product_lines) > 99:
            errors.append(self.env._("An e-Tax Invoice can have at most 99 lines."))
        if any(
            line.l10n_kr_edi_supply_date
            and line.l10n_kr_edi_supply_date.replace(day=1) != move.invoice_date.replace(day=1)
            for line in product_lines
        ):
            errors.append(self.env._("The supply date of every line must be in the same month as the invoice date."))
        if company_partner.country_code != 'KR' or not company_partner.has_vat:
            errors.append(self.env._("Your company must be located in South Korea and have a business registration number."))
        if not partner.has_vat:
            errors.append(self.env._("The customer must have a business registration number."))
        for party, label in ((company_partner, self.env._("Your company")), (partner, self.env._("The customer"))):
            if not party.l10n_kr_representative_name:
                errors.append(self.env._("%(party)s must have a representative name.", party=label))
            if not party.street:
                errors.append(self.env._("%(party)s must have an address.", party=label))
        if not company_partner.email:
            errors.append(self.env._("Your company must have an email address."))

        tax_type = self._get_tax_type(move)
        if any(not line.tax_ids for line in product_lines):
            errors.append(self.env._("Every line must have a tax."))
        elif not tax_type:
            errors.append(self.env._("All lines must use taxes of the same type: either 10%, 0% or exempt."))
        elif move.l10n_kr_issuance_type == 'tax_exempt_invoice' and tax_type != L10N_KR_EDI_TAX_TYPES['tax_group_exempt']:
            errors.append(self.env._("A tax-exempt invoice can only contain exempt taxes."))
        elif move.l10n_kr_issuance_type != 'tax_exempt_invoice' and tax_type == L10N_KR_EDI_TAX_TYPES['tax_group_exempt']:
            errors.append(self.env._("Exempt taxes must be issued as a tax-exempt invoice."))

        if origin := move.l10n_kr_edi_origin_move_id:
            code = move.l10n_kr_edi_amendment_code
            if not code:
                errors.append(self.env._("An amendment reason is required to issue an amended e-Tax Invoice."))
            elif move.debit_origin_id and code != '2':
                errors.append(self.env._("A debit note can only be issued for a change in supply value."))
            elif (
                move.move_type == 'out_refund'
                and code in L10N_KR_EDI_FULL_CANCELLATION_AMENDMENT_CODES
                and move.company_id.currency_id.compare_amounts(abs(move.amount_total_signed), abs(origin.amount_total_signed))
            ):
                errors.append(self.env._("This amendment reason requires the credit note to cancel the full original invoice."))
            elif move.move_type == 'out_invoice' and code == '5' and tax_type != L10N_KR_EDI_TAX_TYPES['tax_group_zero_rate']:
                errors.append(self.env._("The new invoice for a local L/C opened afterwards must only contain 0% taxes."))
            if not origin.l10n_kr_edocument_number:
                errors.append(self.env._("The original invoice has no NTS approval number yet."))
        return errors

    # -------------------------------------------------------------------------
    # BAROBILL CASH RECEIPT
    # -------------------------------------------------------------------------

    def _prepare_cash_receipt_values(self):
        self.ensure_one()
        move = self.move_id
        company_partner = move.company_id.partner_id
        franchise = self._prepare_party_values(company_partner, company_partner)
        trade_method, identity_number = self._get_cash_receipt_identity(move)
        product_lines = move.invoice_line_ids.filtered(lambda line: line.display_type == 'product')
        item_name = product_lines[0].product_id.name or product_lines[0].name or ''
        if len(product_lines) > 1:
            item_name = self.env._("%(item)s and %(count)s more", item=item_name, count=len(product_lines) - 1)
        amount, tax = self._get_cash_receipt_amounts(move)
        return {
            'MgtKey': self.mgt_num,
            'NTSConfirmNum': '',
            'FranchiseCorpNum': franchise['CorpNum'],
            'FranchiseMemberID': self._get_barobill_id(),
            'FranchiseCorpName': franchise['CorpName'],
            'FranchiseCEOName': franchise['CEOName'],
            'FranchiseAddr': franchise['Addr'],
            'FranchiseTel': franchise['TEL'],
            'IdentityNum': identity_number,
            'HP': '',
            'Fax': '',
            'Email': move.partner_id.email or '',
            'TradeDate': self._get_cash_receipt_trade_date(move).strftime('%Y%m%d'),
            'TradeType': 'N',
            # 1: Income deduction (소득공제), 2: Proof of expenditure (지출증빙)
            'TradeUsage': '2' if trade_method == L10N_KR_EDI_CASH_RECEIPT_TRADE_METHODS['brn'] else '1',
            'TradeDeductionType': '',
            'TradeMethod': trade_method,
            'ItemName': item_name[:70],
            'Amount': float_repr(amount, 0),
            'Tax': float_repr(tax, 0),
            'ServiceCharge': '0',
        }

    @api.model
    def _get_cash_receipt_identity(self, move):
        """ Return the trade method and the identity number to issue the cash receipt for.

        A customer with a business registration number is identified by it, and others by their mobile phone
        number. A customer with neither gets a self-issued cash receipt with the number set by the NTS.

        :return: a tuple (trade method, identity number), or (False, False) when the number is not valid
        """
        partner = move.commercial_partner_id
        if partner.has_vat:
            return (L10N_KR_EDI_CASH_RECEIPT_TRADE_METHODS['brn'], brn.compact(partner.vat)) if self._is_valid_brn(partner.vat) else (False, False)
        if not move.partner_id.phone:
            return (L10N_KR_EDI_CASH_RECEIPT_TRADE_METHODS['mobile_phone'], L10N_KR_EDI_CASH_RECEIPT_SELF_ISSUANCE_NUMBER)
        phone = ''.join(filter(str.isdigit, move.partner_id.phone))
        if phone.startswith('82'):
            phone = '0' + phone[2:].lstrip('0')
        return (L10N_KR_EDI_CASH_RECEIPT_TRADE_METHODS['mobile_phone'], phone) if L10N_KR_EDI_MOBILE_PHONE_REGEX.fullmatch(phone) else (False, False)

    @api.model
    def _get_cash_receipt_trade_date(self, move):
        """ Return the date of the latest payment or bank transaction of the invoice, or False if there is none.

        Payments without a journal entry are never reconciled with the invoice, so they are read from the matched
        payments instead.
        """
        payment_lines = move._get_reconciled_amls().filtered(lambda line: line.move_id.origin_payment_id or line.move_id.statement_line_id)
        unreconciled_payments = move.matched_payment_ids.filtered(lambda payment: not payment.move_id and payment.state == 'paid')
        return max(payment_lines.mapped('date') + unreconciled_payments.mapped('date'), default=False)

    @api.model
    def _get_cash_receipt_discount_lines(self, move):
        """ Return the early payment discount lines booked on the payments and bank transactions of the invoice.

        The base discount is booked on the cash discount loss account, and the tax discount on the tax lines of the
        invoice taxes.
        """
        payment_moves = move._get_reconciled_amls().move_id.filtered(lambda payment_move: payment_move.origin_payment_id or payment_move.statement_line_id)
        discount_account = move.fiscal_position_id.map_account(move.company_id.account_journal_early_pay_discount_loss_account_id)
        invoice_taxes = move.invoice_line_ids.tax_ids
        return payment_moves.line_ids.filtered(lambda line: (
            line.tax_repartition_line_id.tax_id in invoice_taxes
            if line.tax_repartition_line_id
            else discount_account and line.account_id == discount_account
        ))

    @api.model
    def _is_paid_with_unbooked_early_payment_discount(self, move):
        """ Return whether the invoice was paid with an early payment discount by payments that have no journal entry.

        The customer paid the full discounted amount, but the cash receipt cannot be issued yet: its amount is net of
        the discount, which is read from the discount lines booked when the payment is reconciled with the invoice.
        A payment without journal entry books no such lines until it is reconciled with its bank transaction, so the
        cash receipt amount cannot be computed before then.
        """
        if move._l10n_kr_edi_is_fully_paid():
            return False
        unreconciled_payments = move.matched_payment_ids.filtered(lambda payment: not payment.move_id and payment.state == 'paid')
        if not unreconciled_payments or not all(
            move._is_eligible_for_early_payment_discount(payment.currency_id, payment.date)
            for payment in unreconciled_payments
        ):
            return False
        discounted_amount = abs(sum(move.line_ids.filtered(lambda line: line.display_type == 'payment_term').mapped('discount_amount_currency')))
        return move.currency_id.compare_amounts(sum(unreconciled_payments.mapped('amount')), discounted_amount) >= 0

    @api.model
    def _get_cash_receipt_amounts(self, move):
        """ Return the amount and tax of the cash receipt, net of the early payment discount granted at payment.

        :return: a tuple (amount, tax)
        """
        amount, tax = abs(move.amount_untaxed_signed), abs(move.amount_tax_signed)
        if move.move_type == 'out_invoice':
            discount_lines = self._get_cash_receipt_discount_lines(move)
            amount -= sum(discount_lines.filtered(lambda line: not line.tax_repartition_line_id).mapped('balance'))
            tax -= sum(discount_lines.filtered('tax_repartition_line_id').mapped('balance'))
        return amount, tax

    @api.model
    def _is_valid_brn(self, number):
        if not brn.is_valid(number or ''):
            return False
        digits = [int(digit) for digit in brn.compact(number)]
        total = sum(digit * weight for digit, weight in zip(digits, L10N_KR_EDI_BRN_WEIGHTS)) + digits[8] * 5 // 10
        return (10 - total % 10) % 10 == digits[9]

    @api.model
    def _get_cash_receipt_errors(self, move):
        errors = self._get_common_errors(move)
        # Unlike e-tax invoice the cancellation of cash receipt does not require us to build EDI
        if move.move_type == 'out_refund':
            return errors
        company_partner = move.company_id.partner_id
        partner = move.commercial_partner_id

        if company_partner.country_code != 'KR' or not self._is_valid_brn(company_partner.vat):
            errors.append(self.env._("Your company must be located in South Korea and have a valid business registration number."))
        if not company_partner.l10n_kr_representative_name:
            errors.append(self.env._("Your company must have a representative name."))
        if not company_partner.street:
            errors.append(self.env._("Your company must have an address."))
        if not company_partner.phone:
            errors.append(self.env._("Your company must have a phone number."))

        trade_method, _identity_number = self._get_cash_receipt_identity(move)
        if not trade_method:
            if partner.has_vat:
                errors.append(self.env._("The customer's business registration number is not valid."))
            else:
                errors.append(self.env._("The customer's phone number must be a South Korean mobile phone number to issue a cash receipt."))

        trade_date = self._get_cash_receipt_trade_date(move)
        if self._is_paid_with_unbooked_early_payment_discount(move):
            errors.append(self.env._("This invoice was paid with an early payment discount, which is only booked once the payment is reconciled with its bank transaction. Reconcile it to issue a cash receipt."))
        elif not move._l10n_kr_edi_is_fully_paid():
            errors.append(self.env._("A cash receipt can only be issued once the invoice is fully paid."))
        elif not trade_date:
            errors.append(self.env._("A cash receipt can only be issued for an invoice paid by a registered payment or a bank transaction."))
        elif trade_date < datetime.now(ZoneInfo('Asia/Seoul')).date() - timedelta(days=1):
            errors.append(self.env._("A cash receipt can only be issued for payments made today or yesterday."))
        if max(self._get_cash_receipt_amounts(move)) > L10N_KR_EDI_CASH_RECEIPT_MAX_AMOUNT:
            errors.append(self.env._("A cash receipt cannot exceed 999,999,999 KRW."))
        discount_moves = self._get_cash_receipt_discount_lines(move).move_id
        if discount_moves._get_reconciled_amls().move_id.filtered(lambda other: other != move and other.is_invoice(include_receipts=True)):
            errors.append(self.env._("The early payment discount was granted on a payment covering several invoices. Register a separate payment for this invoice to issue a cash receipt."))
        return errors
