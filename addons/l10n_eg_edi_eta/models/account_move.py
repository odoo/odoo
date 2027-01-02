import json
import logging
import time
from collections import defaultdict
from datetime import timedelta

from werkzeug.urls import url_encode
from odoo import Command, api, models, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tools import BinaryBytes, float_is_zero, float_compare
from odoo.tools.float_utils import json_float_round
from odoo.addons.l10n_eg_edi_eta.lib.eta_client import ETAClient
from odoo.addons.l10n_eg_edi_eta.models.eta_submission import ETA_SUBMISSION_STATES

_logger = logging.getLogger(__name__)


ETA_SEARCH_DOCUMENTS_DELAY = 2  # seconds
# The API accepts 2 requests per second, and answers 429 to the ones over that rate.
ETA_RAW_DOCUMENT_DELAY = 0.5  # seconds
ETA_RATE_LIMIT_RETRY_DELAY = 1  # seconds

ETA_INVOICE_SUBMISSION_STATES = ETA_SUBMISSION_STATES + [('to_send', 'To Send')]

ETA_DUMMY_SUBMISSION_ID = "TZRKK8MFZ CPSTW9XC YWBMKME10A BC123160 2681697"

ETA_INVOICE_DUMMY_RESPONSE = {
    'uuid': 'TZRKK8MFZCPSTW9XCYWBMKME11',
    'longId': 'TZRKK8MFZ CPSTW9XC YWBMKME10A BC123160 2681697',
}


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_eg_long_id = fields.Char(string="ETA Long ID", compute='_compute_eta_long_id')
    l10n_eg_qr_code = fields.Char(string="ETA QR Code", compute='_compute_eta_qr_code_str')
    l10n_eg_uuid = fields.Char(
        string="Document UUID",
        compute='_compute_l10n_eg_edi_uuid',
        store=True,
        copy=False,
        init_storage=lambda model: None,
    )
    l10n_eg_eta_json_doc_file = fields.Binary(
        string="ETA JSON Document",
        attachment=True,
        copy=False,
    )
    l10n_eg_eta_submission_ids = fields.One2many(
        string="ETA Submissions",
        comodel_name='l10n_eg_edi.eta.submission',
        inverse_name='move_id',
        copy=False,
    )
    l10n_eg_edi_api_mode = fields.Selection(related='company_id.l10n_eg_edi_api_mode', string='ETA Mode')
    l10n_eg_edi_submission_state = fields.Selection(
        selection=ETA_INVOICE_SUBMISSION_STATES,
        string="ETA State",
        compute='_compute_l10n_eg_edi_submission_values',
        store=True,
    )
    l10n_eg_signing_time = fields.Datetime(string="Signing Time", copy=False)
    l10n_eg_is_signed = fields.Boolean(string="Is Signed", copy=False)
    l10n_eg_eta_received_uuid = fields.Char(
        string="ETA Received Document UUID",
        copy=False,
        readonly=True,
        index='btree_not_null',
    )

    @api.depends('l10n_eg_uuid', 'l10n_eg_long_id')
    def _compute_eta_qr_code_str(self):
        for move in self:
            if move.l10n_eg_uuid and move.l10n_eg_long_id and move.l10n_eg_edi_api_mode != 'demo':
                is_production = move.l10n_eg_edi_api_mode == 'production'
                client = ETAClient(is_production=is_production)
                move.l10n_eg_qr_code = client.get_invoice_url(move.l10n_eg_uuid, move.l10n_eg_long_id)
            else:
                move.l10n_eg_qr_code = ''

    @api.depends('l10n_eg_eta_submission_ids')
    def _compute_eta_long_id(self):
        for move in self:
            last_submission = move.l10n_eg_eta_submission_ids[-1:]
            move.l10n_eg_long_id = last_submission.eta_document_longid if last_submission else False

    @api.depends('l10n_eg_eta_submission_ids', 'state', 'move_type')
    def _compute_l10n_eg_edi_submission_values(self):
        for move in self:
            if last_submission := move.l10n_eg_eta_submission_ids[-1:]:
                move.l10n_eg_edi_submission_state = last_submission.state
            else:
                move.l10n_eg_edi_submission_state = move.state == 'posted' and move.is_sale_document() and 'to_send' or False

    @api.depends('l10n_eg_eta_submission_ids')
    def _compute_l10n_eg_edi_uuid(self):
        for move in self:
            move.l10n_eg_uuid = move.l10n_eg_eta_submission_ids[-1:].eta_document_uuid

    @api.depends('l10n_eg_eta_submission_ids')
    def _compute_show_reset_to_draft_button(self):
        super()._compute_show_reset_to_draft_button()
        for move in self:
            if (
                move.country_code == 'EG'
                and move.is_sale_document()
                and move.state == 'posted'
                and move.l10n_eg_edi_api_mode == 'production'
                and move.l10n_eg_eta_submission_ids
                and move.l10n_eg_edi_submission_state != 'rejected'
            ):
                move.show_reset_to_draft_button = False

    def button_draft(self):
        self.l10n_eg_is_signed = False
        return super().button_draft()

    def action_l10n_eg_cancel_invoice(self):
        eg_moves = self.filtered(lambda inv: (
            inv.country_code == "EG"
            and inv.is_sale_document()
            and inv.l10n_eg_edi_submission_state in {"accepted", "test"}
            and inv.state == "posted"
        ))
        if not eg_moves:
            self.env.user._bus_send('simple_notification', {
                "type": "warning",
                "message": self.env._("No valid Egyptian invoices found for cancellation."),
                "sticky": True,
            })
            return

        return self.env['l10n_eg_edi.cancel.wizard'].with_context(default_move_ids=eg_moves.ids)._get_records_action(
            name=self.env._("ETA Cancel"),
            target='new',
        )

    def _action_get_eta_invoice_pdf(self):
        """ This is a pdf with the structure from the government. While we can use our own format,
        some clients appreciate this to verify that all the data is there in case of confusion."""
        eg_moves = self.filtered(lambda inv:
            inv.country_code == 'EG'
            and inv.state == 'posted'
            and inv.l10n_eg_edi_submission_state in {'accepted', 'test'},
        )
        if not eg_moves:
            self.env.user._bus_send('simple_notification', {
                "type": "info",
                "message": self.env._("No valid Egyptian invoices found for fetching PDFs."),
                "sticky": True,
            })
            return

        if eg_moves.company_id.filtered(lambda c: c.l10n_eg_edi_api_mode == 'demo'):
            raise UserError(self.env._("Cannot fetch PDF if the invoice company's ETA API mode is in Demo."))

        moves_failed_to_fetch = self.env['account.move']
        for move in eg_moves:
            access_token = move._l10n_eg_edi_get_access_token()
            if not move._l10n_eg_get_eta_invoice_pdf(access_token):
                moves_failed_to_fetch |= move

        action_to_return = {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': (
                    moves_failed_to_fetch and self.env._("Failed to fetch PDFs for some invoice(s)")
                    or self.env._("PDFs fetched successfully from ETA.")
                ),
                'type': moves_failed_to_fetch and 'warning' or 'success',
                'sticky': True,
            },
        }
        if moves_failed_to_fetch:
            action_to_return['params'].update(
                {'next': moves_failed_to_fetch._get_records_action(name=self.env._("PDFs not fetched"))},
            )
        return action_to_return

    def action_post_sign_invoices(self):
        invoices = self.filtered(lambda inv: (
            inv.country_code == 'EG'
            and inv.state == 'posted'
            and inv.l10n_eg_edi_submission_state not in {'test', 'accepted'}
        ))
        if not invoices:
            return

        # since the middleware accepts only one drive at a time, we have to limit signing to one company at a time.
        company = invoices.company_id
        if len(company.ids) > 1:
            raise UserError(self.env._("Please only sign invoices from one company at a time."))

        drive_id = self.env['l10n_eg_edi.thumb.drive'].search(
            domain=[
                ('user_id', '=', self.env.user.id),
                ('company_id', '=', company.id),
            ],
            limit=1,
        )

        if not drive_id and company.l10n_eg_edi_api_mode != 'demo':
            raise ValidationError(self.env._("Please setup a personal drive for company %s", company.name))

        if not drive_id.certificate and company.l10n_eg_edi_api_mode != 'demo':
            raise ValidationError(self.env._("Please setup the certificate on the thumb drive menu"))

        signing_time = fields.Datetime.now()
        invoices.l10n_eg_signing_time = signing_time

        is_demo = company.l10n_eg_edi_api_mode == 'demo'
        attachments_to_create = []
        invoices_to_sign = {}
        for invoice in invoices:
            einvoice_json = invoice._generate_l10n_eg_edi_json(is_demo)
            attachments_to_create.append({
                'name': self.env._("ETA_INVOICE_DOC_%s", invoice.name),
                'res_id': invoice.id,
                'res_model': invoice._name,
                'res_field': 'l10n_eg_eta_json_doc_file',
                'raw': json.dumps(dict(request=einvoice_json)).encode(),
                'mimetype': 'application/json',
            })
            if not is_demo:
                invoices_to_sign[invoice.id] = {'invoice': einvoice_json, 'signing_time': signing_time}
            else:
                invoice.l10n_eg_is_signed = True
                invoice.message_post(body=self.env._("Success: Invoice signed for ETA"))

        self.env['ir.attachment'].create(attachments_to_create)

        if invoices_to_sign:
            return drive_id.action_sign_invoices(invoices_to_sign)

    def _get_fields_to_detach(self):
        fields_list = super()._get_fields_to_detach()
        fields_list.append('l10n_eg_eta_json_doc_file')
        return fields_list

    def _l10n_eg_eta_qr_code(self):
        if self.l10n_eg_edi_submission_state in {'test', 'accepted'}:
            url_params = url_encode({
                'barcode_type': 'QR',
                'value': self.l10n_eg_qr_code or '',
                'width': 130,
                'height': 130,
                'quiet': 0,
            })
            return f'/report/barcode/?{url_params}'

    def l10n_eg_log_on_sign_failure(self):
        """Method called from client side when signing with thumb drive fails."""
        self.message_post(
            body=self.env._("Error: Invoice could not be signed.\nCannot connect to the middleware"),
        )

    # ===================================================
    # Account move send validations
    # ===================================================

    def _get_l10n_eg_edi_alerts(self, check_signed=True):
        alerts = {}

        if companies := self.company_id.filtered(
            lambda c: (
                c.l10n_eg_edi_api_mode != "demo"
                and (not c.l10n_eg_client_identifier or not c.l10n_eg_client_secret)
            ),
        ):
            alerts.update({
                'eg_eta_edi_no_client_id_secret': {
                    'level': 'danger',
                    'message': self.env._(
                        "Please configure Client ID and Secret Key for the Company(s)."
                    ),
                    'action_text': self.env._("View Company(s)"),
                    'action': companies._get_records_action(),
                },
            })

        if missing_branch_details := self.journal_id.l10n_eg_branch_id.filtered(
            lambda p: p._check_l10n_eg_missing_address_data(issuer=True),
        ):
            alerts.update({
                'eg_eta_edi_missing_company_address': {
                    'level': 'danger',
                    'message': self.env._("Please fill in the address details for the following Journal Branches"),
                    'action_text': self.env._("View branches"),
                    'action': missing_branch_details._get_records_action(),
                },
            })

        if missing_partner_address := self.partner_id.filtered(lambda p: p._check_l10n_eg_missing_address_data()):
            alerts.update({
                'eg_eta_edi_missing_partner_address': {
                    'level': 'danger',
                    'message': self.env._("Please fill in the address details for the following partners."),
                    'action_text': self.env._("View Partners"),
                    'action': missing_partner_address._get_records_action(),
                },
            })

        if moves_without_journal_config := self.filtered(
            lambda inv: not (
                inv.journal_id.l10n_eg_branch_id
                and inv.journal_id.l10n_eg_activity_type_id
                and inv.journal_id.l10n_eg_branch_identifier
            ),
        ):
            alerts.update({
                'eg_eta_edi_journal_not_configured': {
                    'level': 'danger',
                    'message': self.env._("Please configure Egyptian ETA Settings on the Journal(s)."),
                    'action_text': self.env._("View Journals"),
                    'action': moves_without_journal_config.journal_id._get_records_action(),
                },
            })

        if moves_with_future_date := self.filtered(
            lambda inv: inv.invoice_date > fields.Datetime.now().date(),
        ):
            alerts.update({
                'eg_eta_edi_moves_with_future_dates': {
                    'level': 'danger',
                    'message': self.env._("Please set the invoice date to be either less than or equal to today."),
                    'action_text': self.env._("View Invoices"),
                    'action': moves_with_future_date._get_records_action(),
                },
            })

        amls_to_check = self.invoice_line_ids.filtered(
            lambda line: line.display_type not in {'line_section', 'line_subsection', 'line_note'},
        )

        if amls_without_tax := amls_to_check.filtered(lambda line: not line.tax_ids):
            alerts.update({
                'eg_eta_edi_no_tax_lines': {
                    'level': 'danger',
                    'message': self.env._("Please make sure that there is tax in each invoice lines."),
                    'action_text': self.env._("View Invoices"),
                    'action': amls_without_tax._get_records_action(),
                },
            })

        # Negative lines are not sent as invoice lines, so they need no product, ETA code or weight.
        amls_sent_as_lines = amls_to_check.filtered(
            lambda line: line.currency_id.compare_amounts(line.price_subtotal, 0.0) >= 0,
        )

        lines_without_product = self.env['account.move.line']
        invalid_line_names = self.env['account.move.line']
        products_without_code = self.env['product.product']
        for line in amls_sent_as_lines:
            if not line.product_id:
                lines_without_product |= line
            elif not (line.product_id.l10n_eg_eta_code or line.product_id.barcode):
                products_without_code |= line.product_id
            if len(line.name or '') > 500:
                invalid_line_names |= line

        if lines_without_product:
            alerts.update({
                'eg_eta_edi_lines_without_product': {
                    'level': 'danger',
                    'message': self.env._("Please make sure that following invoice lines have a product in them."),
                    'action_text': self.env._("View Invoices"),
                    'action': lines_without_product.move_id._get_records_action(),
                },
            })

        if invalid_line_names:
            alerts.update({
                'eg_eta_edi_lines_with_invalid_name': {
                    'level': 'danger',
                    'message': self.env._("""
                        The product description exceeds the ETA limit of 500 characters (including spaces) for some
                        invoice lines. Please shorten the description and try again.
                    """),
                    'action_text': self.env._("View Products"),
                    'action': invalid_line_names._get_records_action(),
                },
            })

        if products_without_code:
            alerts.update({
                'eg_eta_edi_lines_without_product': {
                    'level': 'danger',
                    'message': self.env._(
                        "Please make sure that following products have barcode or ETA Item code set on them.",
                    ),
                    'action_text': self.env._("View Products"),
                    'action': products_without_code._get_records_action(),
                },
            })

        def has_negative_line_left_with_taxes(move):
            _base_lines, negative_base_lines = move._l10n_eg_edi_get_base_lines()
            return any(
                not move.company_currency_id.is_zero(
                    base_line['tax_details']['total_included'] - base_line['tax_details']['total_excluded'],
                )
                for base_line in negative_base_lines
            )

        # extraDiscountAmount is applied after taxes: a negative line left there with VAT would not lower the VAT sent.
        if moves_with_taxed_negative_lines := self.filtered(has_negative_line_left_with_taxes):
            alerts.update({
                'eg_eta_edi_negative_lines_with_taxes': {
                    'level': 'danger',
                    'message': self.env._(
                        "A negative line with taxes could not be deducted from the other lines, because no other "
                        "line carries the same taxes or because it exceeds their total. Please align the taxes of "
                        "these invoices.",
                    ),
                    'action_text': self.env._("View Invoices"),
                    'action': moves_with_taxed_negative_lines._get_records_action(),
                },
            })

        if check_signed and (unsigned_moves := self.filtered(lambda inv: not inv.l10n_eg_is_signed)):
            alerts.update({
                'eg_eta_edi_moves_not_signed': {
                    'level': 'danger',
                    'message': self.env._("Invoice needs to be signed before ETA submission."),
                    'action_text': self.env._("View Invoices"),
                    'action': unsigned_moves._get_records_action(),
                },
            })

        export_moves = self.filtered(lambda m: m._l10n_eg_eta_is_export())

        if products_with_invalid_weight := amls_sent_as_lines.filtered(
            lambda line: line.move_id in export_moves
        ).product_id.filtered(lambda p: p.type == 'consu' and p.weight <= 0):
            message = self.env._(
                "All product weights must be greater than 0 for export invoices, as required by the Egyptian Tax Authority (ETA). "
                "Please update the weight on the product form to proceed."
            )
            if not self.env.user.has_group('uom.group_uom'):
                message += self.env._(
                    " Make sure to enable the use of Units of Measure in the accounting settings in order to display the weight on products."
                )
            alerts.update({
                'eg_eta_edi_export_products_with_invalid_weight': {
                    'level': 'danger',
                    'message': message,
                    'action_text': self.env._("View Products"),
                    'action': products_with_invalid_weight.product_tmpl_id._get_records_action(),
                },
            })

        if moves_without_delivery_date := export_moves.filtered(lambda m: not m.delivery_date):
            alerts.update({
                'eg_eta_edi_export_no_delivery_date': {
                    'level': 'danger',
                    'message': self.env._("Please set the delivery date."),
                    'action_text': self.env._("View Invoices"),
                    'action': moves_without_delivery_date._get_records_action(),
                },
            })

        export_notes = self.filtered(lambda m: m._get_l10n_eg_eta_document_type() in ('ec', 'ed'))

        if notes_without_origin := export_notes.filtered(lambda m: not m._l10n_eg_eta_get_origin_move()):
            alerts.update({
                'eg_eta_edi_export_note_without_origin': {
                    'level': 'danger',
                    'message': self.env._("Please create this export credit/debit note from the original export invoice."),
                    'action_text': self.env._("View Invoices"),
                    'action': notes_without_origin._get_records_action(),
                },
            })

        notes_with_origin = export_notes.filtered(lambda m: m._l10n_eg_eta_get_origin_move())
        if unsent_origins := notes_with_origin.filtered(lambda o: not o.l10n_eg_uuid):
            alerts.update({
                'eg_eta_edi_export_origin_not_sent': {
                    'level': 'danger',
                    'message': self.env._("Please send the original export invoices to the ETA first."),
                    'action_text': self.env._("View Invoices"),
                    'action': unsent_origins._get_records_action(),
                },
            })

        return alerts

    # ===================================================
    #   EDI Helper Methods
    # ===================================================

    def _l10n_eg_edi_exchange_currency_rate(self):
        """ Calculate the rate based on the balance and amount_currency, so we recuperate the one used at the time"""
        self.ensure_one()
        from_currency = self.currency_id
        to_currency = self.company_id.currency_id
        if from_currency != to_currency and self.invoice_line_ids:
            first_product_line = self.invoice_line_ids.filtered(lambda line: line.display_type == "product")[:1]
            amount_currency = first_product_line.amount_currency
            if not float_is_zero(amount_currency, precision_rounding=from_currency.rounding):
                # The `balance` on an invoice line is a rounded value, calculated using the invoice_currency_rate.
                # To avoid rounding discrepancies, the rate is recalculated from this final rounded balance instead of
                # directly using invoice_currency_rate.
                return abs(first_product_line.balance / amount_currency)
        return 1.0

    @api.model
    def _l10n_eg_edi_round(self, amount, precision_digits=5):
        """
            This method is call for rounding.
            If anything is wrong with rounding then we quick fix in method
        """
        return json_float_round(amount, precision_digits)

    def _is_l10n_eg_edi_applicable(self, mode):
        self.ensure_one()
        return (
            self.company_id.l10n_eg_edi_api_mode == mode
            and self.country_code == 'EG'
            and self.state == 'posted'
            and self.l10n_eg_edi_submission_state in {'to_send', 'rejected'}
        )

    def _get_l10n_eg_eta_document_type(self):
        document_type = {
            'out_invoice': 'd' if self._fields.get('debit_origin_id') and self.debit_origin_id else 'i',
            'out_refund': 'c',
            'in_refund': 'd',
        }.get(self.move_type, '')
        if self._l10n_eg_eta_is_export() and document_type:
            document_type = f"e{document_type}"  # For export type (ei / ec / ed)
        return document_type

    def _l10n_eg_eta_is_export(self):
        return self.partner_id.commercial_partner_id.country_code != 'EG'

    def _l10n_eg_eta_get_origin_move(self):
        return self.reversed_entry_id or (self._fields.get('debit_origin_id') and self.debit_origin_id)  # noqa: OLS03028

    def _generate_l10n_eg_edi_json(self, is_demo=False):

        def grouping_function_base_line(base_line, tax_data):
            """Tax amounts per line."""
            if not tax_data:
                return None
            tax = tax_data['tax']
            code_split = tax.l10n_eg_eta_code.split('_')
            return {
                'rate': abs(tax.amount) if tax.amount_type != 'fixed' else 0,
                'tax_type': code_split[0].upper(),
                'sub_type': code_split[1].upper(),
            }

        def grouping_function_global(base_line, tax_data):
            """Tax amounts for the whole document."""
            if not tax_data:
                return None
            tax = tax_data['tax']
            code_split = tax.l10n_eg_eta_code.split('_')
            return {
                'tax_type': code_split[0].upper(),
            }

        def grouping_function_total_amount(base_line, tax_data):
            return True if tax_data else None

        self.ensure_one()
        AccountTax = self.env['account.tax']
        base_lines, negative_base_lines = self._l10n_eg_edi_get_base_lines()
        # The alerts block negative lines left over with VAT, so these lines have none.
        extra_discount_amount = -sum(base_line['tax_details']['total_included'] for base_line in negative_base_lines)

        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function_base_line)
        invoice_line_data, totals = self._l10n_eg_eta_prepare_invoice_lines_data(base_lines_aggregated_values)

        base_lines_aggregated_values_total_amount = AccountTax._aggregate_base_lines_tax_details(
            base_lines, grouping_function_total_amount,
        )
        values_per_grouping_key_total_amount = AccountTax._aggregate_base_lines_aggregated_values(
            base_lines_aggregated_values_total_amount,
        )

        base_lines_aggregated_values = AccountTax._aggregate_base_lines_tax_details(base_lines, grouping_function_global)
        values_per_grouping_key = AccountTax._aggregate_base_lines_aggregated_values(base_lines_aggregated_values)

        date_string = self.invoice_date.strftime('%Y-%m-%dT%H:%M:%SZ')
        document_type = self._get_l10n_eg_eta_document_type()
        eta_invoice = {
            'issuer': self._l10n_eg_eta_prepare_address_data(self.journal_id.l10n_eg_branch_id, issuer=True),
            'receiver': self._l10n_eg_eta_prepare_address_data(self.partner_id),
            'documentType': document_type,
            'documentTypeVersion': '1.0',
            'dateTimeIssued': date_string,
            'taxpayerActivityCode': self.journal_id.l10n_eg_activity_type_id.code,
            'internalID': self.name,
            'invoiceLines': invoice_line_data,
            'taxTotals': [
                {
                    'taxType': grouping_key['tax_type'],
                    'amount': self._l10n_eg_edi_round(abs(tax_values['tax_amount'])),
                }
                for grouping_key, tax_values in values_per_grouping_key.items()
                if grouping_key
            ],
            'totalDiscountAmount': self._l10n_eg_edi_round(totals['discount_total']),
            'totalSalesAmount': self._l10n_eg_edi_round(totals['total_price_subtotal_before_discount']),
            'netAmount': self._l10n_eg_edi_round(sum(x['base_amount'] for x in values_per_grouping_key_total_amount.values())),
            'totalAmount': self._l10n_eg_edi_round(
                sum(x['base_amount'] + x['tax_amount'] for x in values_per_grouping_key_total_amount.values())
                - extra_discount_amount,
            ),
            'extraDiscountAmount': self._l10n_eg_edi_round(extra_discount_amount),
            'totalItemsDiscountAmount': 0.0,
        }
        if self.ref:
            eta_invoice['purchaseOrderReference'] = self.ref
        if self.invoice_origin:
            eta_invoice['salesOrderReference'] = self.invoice_origin
        if document_type in ['ec', 'ed'] and (origin := self._l10n_eg_eta_get_origin_move()):
            eta_invoice['references'] = [origin.l10n_eg_uuid]
        if document_type in ['i', 'ei', 'ec', 'ed'] and self.delivery_date:
            eta_invoice['serviceDeliveryDate'] = self.delivery_date.strftime('%Y-%m-%d')
        # If the invoice is being generated in test mode, append a dummy signature to it
        if is_demo:
            eta_invoice['signatures'] = [{'i': 'i'}]
        return eta_invoice

    def _l10n_eg_edi_get_base_lines(self):
        """ :return: The base lines sent as invoice lines, and the negative lines that could not be placed on them. """
        self.ensure_one()
        AccountTax = self.env['account.tax']
        base_amls = self.line_ids.filtered(lambda line: line.display_type == 'product')
        base_lines = [self._prepare_product_base_line_for_taxes_computation(aml) for aml in base_amls]
        tax_amls = self.line_ids.filtered('tax_repartition_line_id')
        tax_lines = [self._prepare_tax_line_for_taxes_computation(aml) for aml in tax_amls]
        AccountTax._add_tax_details_in_base_lines(base_lines, self.company_id)
        AccountTax._round_base_lines_tax_details(base_lines, self.company_id, tax_lines=tax_lines)
        return self._l10n_eg_edi_dispatch_negative_lines(base_lines)

    def _l10n_eg_edi_dispatch_negative_lines(self, base_lines):
        """ ETA only accepts positive invoice lines. Each negative line, down payment deductions included, is placed on
        the positive lines before taxes, so the VAT is lowered too, which extraDiscountAmount cannot do:
        1. A negative quantity lowers the quantity of a line with the same product, price, discount and taxes.
        2. Else, it is split as a discount over the lines with the same product and taxes, the lines it discounts.
        3. Else, it is split as a discount over the lines with the same taxes.

        :param base_lines: The base lines of the invoice, with their tax details.
        :return: The positive base lines, and the negative lines that could not be placed.
        """
        self.ensure_one()
        AccountTax = self.env['account.tax']
        index_per_line = {base_line['record']: index for index, base_line in enumerate(base_lines)}

        def is_negative(base_line):
            return self.currency_id.compare_amounts(base_line['tax_details']['raw_total_excluded_currency'], 0.0) < 0

        def dispatch(lines_to_group, grouping_function):
            base_lines_per_key = defaultdict(list)
            for base_line in lines_to_group:
                base_lines_per_key[grouping_function(base_line)].append(base_line)

            new_base_lines = []
            for group_base_lines in base_lines_per_key.values():
                has_negative_line = any(is_negative(base_line) for base_line in group_base_lines)
                group_total = sum(
                    base_line['tax_details']['raw_total_excluded_currency'] for base_line in group_base_lines
                )
                # Negative lines larger than the positive ones would leave a negative line once split: keep them whole.
                if not has_negative_line or self.currency_id.compare_amounts(group_total, 0.0) < 0:
                    new_base_lines += group_base_lines
                    continue
                group_base_lines = AccountTax._dispatch_global_discount_lines(group_base_lines, self.company_id)
                AccountTax._squash_global_discount_lines(group_base_lines, self.company_id)
                new_base_lines += group_base_lines
            return new_base_lines

        base_lines = AccountTax._dispatch_return_of_merchandise_lines(base_lines, self.company_id)
        AccountTax._squash_return_of_merchandise_lines(base_lines, self.company_id)
        # Marked after the returns, so the excess of a return larger than its line is split too. As in l10n_mx_edi, a
        # negative down payment is a discount, while a sale discount line is positive on a credit note and stays a line.
        for base_line in base_lines:
            base_line['special_type'] = 'global_discount' if is_negative(base_line) else False
        base_lines = dispatch(base_lines, lambda base_line: (base_line['product_id'], base_line['tax_ids']))
        base_lines = dispatch(base_lines, lambda base_line: base_line['tax_ids'])
        # The dispatch regroups the lines: send them in the invoice order.
        base_lines.sort(key=lambda base_line: index_per_line[base_line['record']])
        positive_base_lines = []
        negative_base_lines = []
        for base_line in base_lines:
            if is_negative(base_line):
                negative_base_lines.append(base_line)
            elif (
                base_line['return_of_merchandise_base_lines']
                and base_line['product_uom_id'].is_zero(base_line['quantity'])
            ):
                # Nothing is left to declare on a line whose whole quantity was returned.
                continue
            else:
                positive_base_lines.append(base_line)
        return positive_base_lines, negative_base_lines

    def _l10n_eg_eta_prepare_invoice_lines_data(self, base_lines_aggregated_values):
        self.ensure_one()
        lines = []
        totals = {
            'discount_total': 0.0,
            'total_price_subtotal_before_discount': 0.0,
        }
        weight_uom = self.env['product.template']._get_weight_uom_id_from_ir_config_parameter()
        for base_line, aggregated_values in base_lines_aggregated_values:
            line = base_line['record']
            tax_details = base_line['tax_details']
            has_full_line_discount = float_compare(line.discount, 100.00, precision_digits=2) == 0
            # ETA needs positive quantities and prices: -1 x -10 is sent as 1 x 10.
            quantity = abs(base_line['quantity'])
            # The tax details also hold the split discounts, so the amount sold starts from the line, minus its returns.
            sold_balance = abs(line.balance) + sum(
                sub_base_line['tax_details']['total_excluded'] + sub_base_line['tax_details']['delta_total_excluded']
                for sub_base_line in base_line['return_of_merchandise_base_lines']
            )
            price_unit = (
                (line.quantity and not has_full_line_discount)
                and self._l10n_eg_edi_round(abs((line.balance / line.quantity) / (1 - (line.discount / 100.0))))
                or abs(line.price_unit)
            )
            price_subtotal_before_discount = (
                not has_full_line_discount
                and self._l10n_eg_edi_round(sold_balance / (1 - (line.discount / 100)))
                or self._l10n_eg_edi_round(price_unit * quantity)
            )
            # The tax details include the discounts split on this line, unlike line.balance.
            net_total = self._l10n_eg_edi_round(tax_details['total_excluded'] + tax_details['delta_total_excluded'])
            discount_amount = self._l10n_eg_edi_round(price_subtotal_before_discount - net_total)
            item_code = line.product_id.l10n_eg_eta_code or line.product_id.barcode or ''
            lines.append({
                'description': line.with_context(display_default_code=False).label,
                'itemType': item_code.startswith('EG') and 'EGS' or 'GS1',
                'itemCode': item_code,
                'unitType': line.product_uom_id.l10n_eg_unit_code_id.code,
                'quantity': quantity,
                'internalCode': line.product_id.default_code or '',
                'valueDifference': 0.0,
                'totalTaxableFees': 0.0,
                'itemsDiscount': 0.0,
                'unitValue': {
                    'currencySold': self.currency_id.name,
                    'amountEGP': price_unit,
                },
                'discount': {
                    # ETA skips the rate * salesTotal check at rate 0, so the amount can include the split lines.
                    'rate': 0.0 if base_line.get('discount_base_lines') else self._l10n_eg_edi_round(line.discount),
                    'amount': discount_amount,
                },
                'taxableItems': [
                    {
                        'taxType': grouping_key['tax_type'],
                        'amount': self._l10n_eg_edi_round(abs(tax_values['tax_amount'])),
                        'subType': grouping_key['sub_type'],
                        'rate': grouping_key['rate'],
                    }
                    for grouping_key, tax_values in aggregated_values.items()
                    if grouping_key
                ],
                'salesTotal': price_subtotal_before_discount,
                'netTotal': net_total,
                'total': self._l10n_eg_edi_round(tax_details['total_included']),
            })
            totals['discount_total'] += discount_amount
            totals['total_price_subtotal_before_discount'] += price_subtotal_before_discount
            if self.currency_id != self.env.ref('base.EGP'):
                lines[-1]['unitValue']['currencyExchangeRate'] = self._l10n_eg_edi_round(self._l10n_eg_edi_exchange_currency_rate())
                lines[-1]['unitValue']['amountSold'] = abs(line.price_unit)
            if self._l10n_eg_eta_is_export():
                quantity = line.product_uom_id._compute_quantity(quantity, line.product_id.uom_id, round=False)
                weight_quantity = 0.01 if line.product_id.type != 'consu' else line.product_id.weight * quantity
                lines[-1]['weightUnitType'] = {
                    self.env.ref('uom.product_uom_kgm'): 'KGM',
                    self.env.ref('uom.product_uom_lb'): 'LB',
                }.get(weight_uom)
                lines[-1]['weightQuantity'] = self._l10n_eg_edi_round(weight_quantity)
        return lines, totals

    def _l10n_eg_eta_prepare_address_data(self, partner, issuer=False):
        self.ensure_one()
        address = {
            'address': {
                'country': partner.country_id.code,
                'governate': partner.state_id.name or '',
                'regionCity': partner.city or '',
                'street': ' '.join(s for s in [partner.street, partner.street2] if s),
                'buildingNumber': partner.l10n_eg_building_no or '',
                'postalCode': partner.zip or '',
            },
            'name': partner.name,
        }
        if issuer:
            address['address']['branchID'] = self.journal_id.l10n_eg_branch_identifier or ''
        individual_type = partner._l10n_eg_get_partner_tax_type(issuer)
        address['type'] = individual_type or ''
        if individual_type != 'P':
            address['id'] = partner.vat or ''
        return address

    def _l10n_eg_edi_send_invoices_in_batch(self, notify=False):
        """
        ETA Supports sending multiple invoices to it and they send back a response containing results
        for all the invoices sent to it.
        So we send multiple invoices to ETA in a fix batch size and process their responses, grouped by company, since
        the client id and secret will be different for each company.
        The access token is stored on the company and reused until it is about to expire.
        """
        for invoices in self.grouped('company_id').values():
            if error := invoices._l10n_eg_eta_send_invoice(notify=notify):
                return error

    def _l10n_eg_eta_send_invoice(self, notify=False):
        """Submit the invoices to ETA and process the response. Returns the error payload, if any."""
        access_token, error_message = self.company_id._l10n_eg_edi_eta_get_access_token()
        if error_message:
            return {'error': error_message}
        request_invoices = {
            inv.id: json.loads(inv.l10n_eg_eta_json_doc_file.content)['request']
            for inv in self
        }
        body = json.dumps(
            {'documents': list(request_invoices.values())},
            ensure_ascii=False,
            indent=4,
        ).encode('utf-8')
        headers = self._l10n_eg_edi_prepare_headers(access_token)
        client = ETAClient(
            is_production=self.company_id.l10n_eg_edi_api_mode == 'production'
        )

        content = client.submit_invoices(
            body=body,
            headers=headers,
        )

        data = json.loads(content)
        if data.get('error'):
            return data
        submission_id = data.get('submissionId')
        accepted_docs = data.get('acceptedDocuments', [])
        rejected_docs = data.get('rejectedDocuments', [])
        for invoice in self:
            if accepted_inv := next((doc for doc in accepted_docs if doc.get('internalId') == invoice.name), None):
                invoice._l10n_eg_log_and_update_attachment(accepted_inv, submission_id, success=True, notify=notify)
            elif rejected_inv := next((doc for doc in rejected_docs if doc.get('internalId') == invoice.name), None):
                invoice._l10n_eg_log_and_update_attachment(rejected_inv, submission_id, success=False, notify=notify)

    def _l10n_eg_log_and_update_attachment(self, response, submission_id, success, notify=False):
        """Log the response from ETA and update the attachment with the submission details."""
        self.ensure_one()
        attachment_name = f'eta_request_response_json_{self.name}'
        submission_values = {
            'move_id': self.id,
            'eta_submission_id': submission_id,
        }
        if not success:
            response_message = self.env._("""
                    Error: Invoice rejected by ETA\n
                    [%(code)s] %(message)s %(details)s
                """,
                code=response['error']['code'],
                message=response['error']['message'],
                details=response['error'].get('details', ''),
            )
            submission_values.update({
                'state': 'rejected',
                'message': response_message,
            })
            self.l10n_eg_edi_submission_state = 'rejected'
            self.l10n_eg_is_signed = False
        else:
            submission_values.update({
                'state': 'test' if self.l10n_eg_edi_api_mode != 'production' else 'accepted',
                'message': self.env._("Success: Invoice accepted by ETA."),
                'eta_document_uuid': response.get('uuid'),
                'eta_document_longid': response.get('longId'),
                'eta_json_filename': attachment_name,
            })
            self.l10n_eg_edi_submission_state = 'test' if self.l10n_eg_edi_api_mode != 'production' else 'accepted'

        invoice_json = json.loads(self.l10n_eg_eta_json_doc_file.content)
        invoice_json['response'] = response
        self.l10n_eg_eta_json_doc_file = BinaryBytes(json.dumps(invoice_json).encode())
        if success:
            # If the submission is successful, store the JSON in attachments
            self.env['ir.attachment'].create({
                'name': attachment_name,
                'description': "ETA Request-Response JSON not to be deleted",
                'res_id': self.id,
                'res_model': self._name,
                'raw': json.dumps(dict(request=invoice_json)).encode(),
                'mimetype': 'application/json',
            })
        self.env['l10n_eg_edi.eta.submission'].create([submission_values])
        if notify:
            self.env.user._bus_send('simple_notification', {
                'type': 'success' if success else 'danger',
                'message': (
                    self.env._("Document successfully accepted!")
                    if success
                    else self.env._("Document is rejected. Please check it and try again.")
                ),
            })

    def _l10n_eg_get_eta_invoice_pdf(self, access_token):
        """This method fetches the PDF Invoice as per the format set by ETA."""
        self.ensure_one()
        headers = self._l10n_eg_edi_prepare_headers(access_token)
        client = ETAClient(
            is_production=self.l10n_eg_edi_api_mode == 'production',
        )

        pdf_content = client.get_invoice_pdf(
            uuid=self.l10n_eg_uuid,
            headers=headers,
        )
        if not pdf_content:
            return False
        attachment = self.env['ir.attachment'].create({
            'name': self.env._('ETA_INVOICE_PDF_%s', self.name),
            'res_id': self.id,
            'res_model': self._name,
            'type': 'binary',
            'raw': pdf_content,
            'mimetype': 'application/pdf',
            'description': self.env._("Egyptian Tax authority PDF invoice generated for %s.", self.name),
        })
        self.message_post(
            body=self.env._("PDF Invoice fetched successfully from ETA."),
            attachment_ids=attachment.ids,
        )
        return True

    def _l10n_eg_edi_cancel_invoices(self, cancel_reason, notify=False):
        """
        Called from the Cancel wizard to cancel single / multiple invoices.
        If the company is in demo mode, it will skip the API call and create a cancel log directly.
        """
        eg_moves = self.filtered(lambda inv: (
            inv.country_code == 'EG'
            and inv.is_sale_document()
            and inv.l10n_eg_edi_submission_state in ['test', 'accepted']
        ))
        if not eg_moves:
            self.env.user._bus_send('simple_notification', {
                'type': 'warning',
                'message': self.env._("The selected invoices are not yet valid to be cancelled on ETA."),
            })
            return
        for move in eg_moves:
            if move.l10n_eg_edi_api_mode == 'demo':
                move._l10n_eg_edi_post_cancel(cancel_reason, notify)
                continue
            access_token = move._l10n_eg_edi_get_access_token()
            move._l10n_eg_edi_process_cancel_invoice(cancel_reason, access_token, notify)

    def _l10n_eg_edi_process_cancel_invoice(self, cancel_reason, access_token, notify=False):
        self.ensure_one()
        if self.l10n_eg_edi_submission_state == 'cancel':
            raise UserError(self.env._("Cannot cancel an invoice which is already cancelled !"))

        headers = self._l10n_eg_edi_prepare_headers(access_token)
        body = json.dumps({'status': 'cancelled', 'reason': cancel_reason}).encode()

        client = ETAClient(
            is_production=self.l10n_eg_edi_api_mode == 'production',
        )

        content = client.cancel_invoice(
            uuid=self.l10n_eg_uuid,
            body=body,
            headers=headers,
        )

        data = json.loads(content or "{}")
        if isinstance(data, dict) and data.get('error'):
            error = data.get('error', {})
            raise UserError(self.env._(
                "Error occured when trying to cancel invoice: [%(code)s] %(message)s",
                code=error.get('code'),
                message=error.get('message'),
            ))
        # Create log for document cancellation.
        self._l10n_eg_edi_post_cancel(cancel_reason, notify=notify)

    def _l10n_eg_edi_post_cancel(self, cancel_reason, notify=False):
        self.env['l10n_eg_edi.eta.submission'].create({
            'move_id': self.id,
            'state': 'cancel',
            'message': self.env._("Invoice cancelled on ETA: \n%s", cancel_reason),
        })
        if notify:
            self.env.user._bus_send('simple_notification', {
                'type': 'info',
                'message': self.env._("Document is cancelled."),
            })

    def _l10n_eg_edi_simulate_send_invoices(self, notify=False):
        for move in self:
            move._l10n_eg_log_and_update_attachment(
                ETA_INVOICE_DUMMY_RESPONSE,
                ETA_DUMMY_SUBMISSION_ID,
                success=True,
                notify=notify,
            )

    # ===================================================
    # EDI API Methods
    # ===================================================

    def _l10n_eg_edi_get_access_token(self):
        """Return the ETA access token of the invoice's company, raising a UserError if it can't be obtained."""
        self.ensure_one()
        access_token, error_message = self.company_id._l10n_eg_edi_eta_get_access_token()
        if error_message:
            raise UserError(self.env._(
                "Error occurred while fetching the ETA access token: %s",
                error_message,
            ))
        return access_token

    @api.model
    def _l10n_eg_edi_prepare_headers(self, bearer_token):
        return {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {bearer_token}',
        }

    # ===================================================
    # Fetch received bills
    # ===================================================

    @api.model
    def _l10n_eg_eta_fetch_received_bills(self, journal):
        """ Create draft vendor bills in `journal` for the documents received on the ETA portal
        during the last 30 days, skipping the ones already imported in the current company.

        :return: the newly created bills.
        """
        company = self.env.company
        client = ETAClient(is_production=company.l10n_eg_edi_api_mode == 'production')
        headers = self._l10n_eg_edi_prepare_headers(self._l10n_eg_eta_get_fetch_access_token(client))

        documents = self._l10n_eg_eta_get_received_documents(client, headers)
        known_uuids = set(self.search_fetch(
            [
                ('l10n_eg_eta_received_uuid', 'in', list(documents)),
                *self._check_company_domain(company),
            ],
            ['l10n_eg_eta_received_uuid'],
        ).mapped('l10n_eg_eta_received_uuid'))

        bills_vals = []
        for uuid, document in documents.items():
            if uuid in known_uuids:
                continue
            if bills_vals:  # a raw document was just downloaded
                time.sleep(ETA_RAW_DOCUMENT_DELAY)
            raw_document = self._l10n_eg_eta_parse_fetch_response(
                self._l10n_eg_eta_send_fetch_request(client.get_document_raw, uuid, headers),
                f'raw document {uuid}',
            )
            bills_vals.append(self._l10n_eg_eta_prepare_received_bill_vals(journal, document, raw_document))

        bills = self.create(bills_vals)
        for bill in bills:
            bill.message_post(body=self.env._("This bill was fetched from the ETA portal."))
        return bills

    @api.model
    def _l10n_eg_eta_get_fetch_access_token(self, client):
        company_sudo = self.env.company.sudo()
        if not (company_sudo.l10n_eg_client_identifier and company_sudo.l10n_eg_client_secret):
            raise UserError(self._l10n_eg_eta_fetch_error_message('auth'))

        status_code, content = client.get_access_token_with_status(
            body={
                'grant_type': 'client_credentials',
                'client_id': company_sudo.l10n_eg_client_identifier,
                'client_secret': company_sudo.l10n_eg_client_secret,
            },
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
        )
        request = 'access token'
        if status_code is None:
            self._l10n_eg_eta_raise_fetch_error('unreachable', request, status_code, content)
        if status_code >= 500:
            self._l10n_eg_eta_raise_fetch_error('other', request, status_code, content)
        try:
            data = json.loads(content)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self._l10n_eg_eta_raise_fetch_error('other', request, status_code, content)
        if status_code in (400, 401) or data.get('error') or not data.get('access_token'):
            self._l10n_eg_eta_raise_fetch_error('auth', request, status_code, content)
        return data['access_token']

    @api.model
    def _l10n_eg_eta_get_received_documents(self, client, headers):
        """ Page through the documents received during the last 30 days (Search Documents API).

        :return: a dict {uuid: document} of the documents, whatever their status, in the order given by ETA.
        """
        now = fields.Datetime.now()
        params = {
            'direction': 'Received',
            'pageSize': 100,
            'submissionDateFrom': (now - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%S'),
            'submissionDateTo': now.strftime('%Y-%m-%dT%H:%M:%S'),
        }
        documents = {}
        while True:
            data = self._l10n_eg_eta_parse_fetch_response(
                self._l10n_eg_eta_send_fetch_request(client.search_documents, dict(params), headers),
                'search documents',
            )
            for document in data.get('result') or []:
                if isinstance(document, dict) and document.get('uuid'):
                    documents.setdefault(document['uuid'], document)
            token = (data.get('metadata') or {}).get('continuationToken')
            if not data.get('result') or not token or token == 'EndofResultSet':
                return documents
            params['continuationToken'] = token
            # The API accepts one search request every 2 seconds per taxpayer.
            time.sleep(ETA_SEARCH_DOCUMENTS_DELAY)

    @api.model
    def _l10n_eg_eta_send_fetch_request(self, send_request, *args):
        """ Return `send_request(*args)`, sent a second time if ETA refused it for exceeding its rate limit."""
        response = send_request(*args)
        if response[0] == 429:
            time.sleep(ETA_RATE_LIMIT_RETRY_DELAY)
            response = send_request(*args)
        return response

    @api.model
    def _l10n_eg_eta_parse_fetch_response(self, response, request):
        """ Decode a `(status_code, content)` response of the ETA API, raising the matching UserError if it failed.

        :param request: a description of the request, for the log.
        """
        status_code, content = response
        if status_code is None:
            self._l10n_eg_eta_raise_fetch_error('unreachable', request, status_code, content)
        if status_code in (401, 403):
            self._l10n_eg_eta_raise_fetch_error('auth', request, status_code, content)
        if status_code == 429:
            self._l10n_eg_eta_raise_fetch_error('rate_limit', request, status_code, content)
        if not 200 <= status_code < 300:
            self._l10n_eg_eta_raise_fetch_error('other', request, status_code, content)
        try:
            data = json.loads(content)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self._l10n_eg_eta_raise_fetch_error('other', request, status_code, content)
        return data

    @api.model
    def _l10n_eg_eta_raise_fetch_error(self, error_type, request, status_code=None, content=b''):
        """ Log what the ETA portal answered, the error shown to the user being generic, then raise it."""
        if isinstance(content, bytes):
            content = content[:500].decode(errors='replace')
        _logger.warning(
            "ETA fetch of received bills: %s request failed (status %s): %s",
            request, status_code, (content or '')[:500],
        )
        raise UserError(self._l10n_eg_eta_fetch_error_message(error_type))

    @api.model
    def _l10n_eg_eta_fetch_error_message(self, error_type):
        return {
            'unreachable': self.env._("Unable to reach the ETA portal. Please check your connection or try again later."),
            'auth': self.env._("ETA authentication failed. Please verify your Client ID, Client Secret, and environment in the settings."),
            'rate_limit': self.env._("The ETA portal received too many requests. Please try again in a minute."),
            'other': self.env._("The ETA portal returned an error. Please try again later."),
        }[error_type]

    @api.model
    def _l10n_eg_eta_prepare_received_bill_vals(self, journal, document, raw_document):
        eta_document = raw_document.get('document') or {}
        if isinstance(eta_document, str):
            try:
                eta_document = json.loads(eta_document)
            except ValueError:
                pass
        if not isinstance(eta_document, dict):
            self._l10n_eg_eta_raise_fetch_error(
                'other', f"raw document {document['uuid']}", content=str(raw_document.get('document')),
            )

        partner = self.env['res.partner']
        if issuer_vat := document.get('issuerId'):
            partner = partner.search([
                ('vat', '=', issuer_vat),
                *partner._check_company_domain(self.env.company),
            ], limit=1)

        lines_vals = []
        for line in eta_document.get('invoiceLines') or []:
            taxes = self._l10n_eg_eta_get_purchase_taxes(line.get('taxableItems'))
            lines_vals.append(Command.create({
                'name': line.get('description'),
                'quantity': line.get('quantity') or 0.0,
                'price_unit': (line.get('unitValue') or {}).get('amountEGP') or 0.0,
                'discount': (line.get('discount') or {}).get('rate') or 0.0,
                # Always set the taxes explicitly so that the default taxes of the account are not applied.
                'tax_ids': [Command.set(taxes.ids)],
            }))

        document_type = document.get('typeName') or raw_document.get('typeName') or eta_document.get('documentType')
        return {
            'move_type': 'in_refund' if str(document_type or '').lower() in ('c', 'ec') else 'in_invoice',
            'journal_id': journal.id,
            'currency_id': self.env.company.currency_id.id,
            'partner_id': partner.id,
            'ref': document.get('internalId'),
            'invoice_date': (document.get('dateTimeIssued') or '')[:10] or False,
            'l10n_eg_eta_received_uuid': document['uuid'],
            'invoice_line_ids': lines_vals,
            'l10n_eg_eta_submission_ids': [Command.create({
                'eta_document_uuid': document['uuid'],
                'eta_document_longid': document.get('longId'),
                'eta_submission_id': document.get('submissionUUID'),
                'state': self._l10n_eg_eta_get_received_document_state(document.get('status')),
            })],
        }

    @api.model
    def _l10n_eg_eta_get_received_document_state(self, eta_status):
        status = str(eta_status or '').lower()
        if status == 'cancelled':
            return 'cancel'
        if status in ('rejected', 'invalid'):
            return 'rejected'
        return 'test' if self.env.company.l10n_eg_edi_api_mode != 'production' else 'accepted'

    @api.model
    def _l10n_eg_eta_get_purchase_taxes(self, taxable_items):
        """ Match the `taxableItems` of an ETA invoice line with the purchase taxes of the current company,
        based on the ETA code and the rate. Items without matching tax are ignored.
        """
        items = []
        for item in taxable_items or []:
            if not isinstance(item, dict) or not item.get('taxType') or not item.get('subType'):
                continue
            rate = item.get('rate') or 0.0
            if isinstance(rate, (int, float)):
                items.append((f"{item['taxType']}_{item['subType']}".lower(), rate))

        AccountTax = self.env['account.tax']
        if not items:
            return AccountTax
        candidate_taxes = AccountTax.search([
            ('type_tax_use', '=', 'purchase'),
            ('l10n_eg_eta_code', 'in', [code for code, _rate in items]),
            *AccountTax._check_company_domain(self.env.company),
        ])
        taxes = AccountTax
        for code, rate in items:
            taxes |= candidate_taxes.filtered(
                lambda tax: tax.l10n_eg_eta_code == code and float_compare(abs(tax.amount), rate, precision_digits=4) == 0,
            )[:1]
        return taxes
