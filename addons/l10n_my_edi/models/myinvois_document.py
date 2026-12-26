# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import datetime
import json
import logging
import random
import re
import time
from collections import defaultdict
from zoneinfo import ZoneInfo

import dateutil
import werkzeug
from dateutil.relativedelta import relativedelta
from lxml import etree

from odoo import SUPERUSER_ID, Command, api, fields, models, modules
from odoo.exceptions import RedirectWarning, UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import BinaryBytes, SQL, config, date_utils, split_every
from odoo.tools.image import image_data_uri
from odoo.tools.misc import formatLang

from odoo.addons.account.tools import dict_to_xml

_logger = logging.getLogger(__name__)

# Holds the maximum amount of records that can be sent in a single submission.
SUBMISSION_MAX_SIZE = 100
MAX_SUBMISSION_UPDATE = 25
CANCELLED_STATES = {'invalid', 'cancelled'}
# Self-billed documents (11 to 14) received by a company are issued by its customers: they are sales, not bills.
RECEIVED_DOCUMENT_MOVE_TYPES = {
    '01': 'in_invoice',
    '02': 'in_refund',
    '03': 'in_invoice',
    '04': 'in_refund',
}
MALAYSIA_TIMEZONE = ZoneInfo('Asia/Kuala_Lumpur')
# Suppliers can cancel a document for 72 hours: the last days are always synced again.
RECEIVED_SYNC_OVERLAP = datetime.timedelta(days=4)
# MyInvois refuses searches over more than 31 days.
RECEIVED_SYNC_WINDOW = datetime.timedelta(days=30)


class MyInvoisDocument(models.Model):
    """
    Represents a single document on the MyInvois platform.

    In Odoo, a document represent either an invoice, or a group of PoS order.
    """
    _name = 'myinvois.document'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'sequence.mixin']
    _description = "MyInvois Document"
    _order = "myinvois_issuance_date desc, id desc"
    _check_company_auto = True
    _sequence_date_field = "myinvois_issuance_date"

    # ------------------
    # Fields declaration
    # ------------------

    name = fields.Char(
        compute='_compute_name',
        store=True,
        copy=False,
        index='trigram',
    )
    active = fields.Boolean(
        string="Active",
        default=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        required=True,
        readonly=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        required=True,
    )
    company_currency_id = fields.Many2one(
        string='Company Currency',
        related='company_id.currency_id',
    )
    myinvois_issuance_date = fields.Date(
        string="Issuance Date",
        readonly=True,
        copy=False,
    )
    # File fields
    myinvois_file = fields.Binary(
        string='MyInvois XML File',
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    # Odoo Implementation fields
    myinvois_state = fields.Selection(
        string='MyInvois State',
        help='State of this document on the MyInvois portal.\nA document awaiting validation will be automatically updated once the validation status is available.',
        selection=[
            ('in_progress', 'Validation In Progress'),
            ('valid', 'Valid'),
            ('rejected', 'Rejected'),  # Technically not a state on MyInvois, but having it here helps with managing bills.
            ('invalid', 'Invalid'),
            ('cancelled', 'Cancelled'),
            ('received', 'Received'),  # Technically not a state on MyInvois: a valid document a supplier issued to this company.
        ],
        copy=False,
        readonly=True,
        tracking=True,
    )
    is_superseded = fields.Boolean(
        help="Whether the linked invoice was reset to draft after this document reached a terminal state on the "
             "platform. Superseded documents are excluded when computing the invoice's current MyInvois status.",
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    myinvois_error_document_hash = fields.Char(
        string="Document Hash",
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    myinvois_retry_at = fields.Char(
        string="Document Retry At",
        copy=False,
        readonly=True,
        export_string_translation=False,
    )
    myinvois_exemption_reason = fields.Char(
        string="Tax Exemption Reason",
        help="Buyer’s sales tax exemption certificate number, special exemption as per gazette orders, etc.\n"
             "Only applicable if you are using a tax with a type 'Exempt'.",
    )
    myinvois_custom_form_reference = fields.Char(
        string="Customs Form Reference Number",
        help="Reference Number of Customs Form No.1, 9, etc.",
    )
    # API information fields
    myinvois_submission_uid = fields.Char(
        string='Submission UID',
        help="Unique ID assigned to a batch of documents when sent to MyInvois.",
        copy=False,
        readonly=True,
    )
    myinvois_external_uuid = fields.Char(
        string="MyInvois ID",
        help="Unique ID assigned to a specific document when sent to MyInvois.",
        copy=False,
        index=True,
        readonly=True,
    )
    myinvois_validation_time = fields.Datetime(
        string='Validation Time',
        copy=False,
        readonly=True,
    )
    myinvois_document_long_id = fields.Char(
        string="MyInvois Long ID",
        copy=False,
        readonly=True,
    )
    invoice_ids = fields.Many2many(
        name="Invoices",
        comodel_name="account.move",
        relation="myinvois_document_invoice_rel",
        column1="document_id",
        column2="invoice_id",
        check_company=True,
    )
    linked_invoice_count = fields.Integer(
        compute='_compute_linked_invoice_count',
    )
    is_consolidated_invoice = fields.Boolean(
        help='Set to true when a document is created through the consolidation wizard. Affects the sequence and way of generating the xml data.'
    )
    # These fields relate to the first invoice in invoice_ids. Due to the logic, the journal and type will always match for all invoices in a single document.
    # They are here to help with sequence calculation.
    move_type = fields.Selection(
        selection=[
            ('out_invoice', 'Customer Invoice'),
            ('out_refund', 'Customer Credit Note'),
            ('in_invoice', 'Vendor Bill'),
            ('in_refund', 'Vendor Credit Note'),
        ],
        string='Type',
        readonly=True,
        index=True,
        required=True,
    )
    journal_id = fields.Many2one(
        comodel_name='account.journal',
        string='Journal',
        readonly=True,
        check_company=True,
        index=True,
        required=True,
    )
    is_debit_note = fields.Boolean(
        readonly=True,
    )
    is_received_document = fields.Boolean(
        help="Set on documents issued by a supplier to this company, synced from MyInvois.",
        copy=False,
        readonly=True,
    )
    myinvois_document_type = fields.Selection(
        string="Document Type",
        selection=[
            ('01', 'Invoice'),
            ('02', 'Credit Note'),
            ('03', 'Debit Note'),
            ('04', 'Refund Note'),
        ],
        help="Type of the document on MyInvois. Only set on received documents.",
        copy=False,
        readonly=True,
    )
    myinvois_amount_total = fields.Monetary(
        string="Received Total",
        help="Total of the document on MyInvois. Only set on received documents.",
        currency_field='currency_id',
        copy=False,
        readonly=True,
    )
    myinvois_supplier_tin = fields.Char(
        string="Supplier TIN",
        copy=False,
        readonly=True,
    )
    myinvois_supplier_name = fields.Char(
        string="Supplier",
        copy=False,
        readonly=True,
    )
    is_bill_requested = fields.Boolean(
        help="Set on received documents whose bill will be created in the background.",
        copy=False,
        readonly=True,
    )

    _received_document_uuid_unique = models.UniqueIndex(
        "(myinvois_external_uuid) WHERE is_received_document",
        "This document was already received from MyInvois.",
    )

    def init(self):
        super().init()
        self.env.cr.execute("""
        CREATE INDEX IF NOT EXISTS myinvois_document__is_debit_note_index
               ON myinvois_document (is_debit_note)
            WHERE is_debit_note IS TRUE
        """)

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.depends('myinvois_issuance_date')
    def _compute_name(self):
        """ Compute the name by using the sequence mixin. """

        """
        If there is only one document, we should skip this computation entirely.
        """

        # Received documents keep the number given by their supplier.
        dated_documents = self.filtered(lambda d: d.myinvois_issuance_date and not d.is_received_document)
        for document in dated_documents.sorted(key=lambda d: (d.myinvois_issuance_date, d._origin.id)):
            document_has_name = document.name and document.name != '/'
            if document_has_name:
                if not document._sequence_matches_date():
                    document.name = False
                    continue
            if document.myinvois_issuance_date and not document_has_name:
                document._set_next_sequence()

        self.filtered(lambda m: not m.name).name = '/'

    @api.depends('name')
    def _compute_display_name(self):
        for document in self:
            document.display_name = document.name if document.name != '/' else document.env._('Draft')

    @api.depends('invoice_ids')
    def _compute_linked_invoice_count(self):
        for consolidated_invoice in self:
            consolidated_invoice.linked_invoice_count = len(consolidated_invoice.invoice_ids)

    # ----------------------------
    # Onchange, Constraint methods
    # ----------------------------

    @api.constrains('invoice_ids')
    def _check_move_type(self):
        for record in self:
            if record.invoice_ids and record.move_type and set(record.invoice_ids.mapped('move_type')) != {record.move_type}:
                raise ValidationError(record.env._('All invoices linked to a same MyInvois Document must have the same move_type.'))

    # -----------------------
    # CRUD, inherited methods
    # -----------------------

    def _must_check_constrains_date_sequence(self):
        return not self.is_received_document and super()._must_check_constrains_date_sequence()

    def _get_starting_sequence(self):
        """ Defines the default sequence to use by MyInvois Documents. """
        self.ensure_one()
        if self.move_type in ('out_refund', 'in_refund'):
            if not self.is_debit_note and self.journal_id.refund_sequence:
                return "CR%s/%s/00000" % (self.journal_id.code, self.myinvois_issuance_date.year)
        if self.is_debit_note and self.journal_id.debit_sequence and self.move_type in ("in_invoice", "out_invoice"):
            return "CD%s/%s/00000" % (self.journal_id.code, self.myinvois_issuance_date.year)

        return "C%s/%s/00000" % (self.journal_id.code, self.myinvois_issuance_date.year)

    def _get_last_sequence_domain(self, relaxed=False):
        """ Returns the SQL WHERE statement to use when fetching the latest record with the same sequence, and its params. """
        self.ensure_one()
        if not self.myinvois_issuance_date:
            return SQL("FALSE")
        condition = SQL("journal_id = %s AND name != '/' AND is_received_document IS NOT TRUE", self.journal_id.id)

        if not relaxed:
            domain = [('id', '!=', self.id or self._origin.id), ('name', 'not in', ('/', '', False)), ('journal_id', '=', self.journal_id.id), ('is_consolidated_invoice', '=', self.is_consolidated_invoice)]
            domain += [('is_received_document', '=', False)]
            if self.journal_id.refund_sequence:
                refund_types = ('out_refund', 'in_refund')
                domain += [('move_type', 'in' if self.move_type in refund_types else 'not in', refund_types)]
            if self._myinvois_is_debit_sequence_used():
                domain += [('is_debit_note', '=', self.is_debit_note)]
            reference_name = self.sudo().search(domain + [('myinvois_issuance_date', '<=', self.myinvois_issuance_date)], limit=1).name
            if not reference_name:
                reference_name = self.sudo().search(domain, order='myinvois_issuance_date asc', limit=1).name
            sequence_number_reset = self._deduce_sequence_number_reset(reference_name)
            date_start, date_end, *_ = self._get_sequence_date_range(sequence_number_reset)
            condition = SQL(
                "%s AND myinvois_issuance_date BETWEEN %s AND %s",
                condition, date_start, date_end)
            if sequence_number_reset in ('year', 'year_range'):
                anti_regex = re.sub(r"\?P<\w+>", "?:", self._sequence_monthly_regex.split('(?P<seq>')[0]) + '$'
            elif sequence_number_reset == 'never':
                anti_regex = re.sub(r"\?P<\w+>", "?:", self._sequence_yearly_regex.split('(?P<seq>')[0]) + '$'
            else:
                anti_regex = None

            if anti_regex:
                condition = SQL("%s AND sequence_prefix !~ %s", condition, anti_regex)

        if self.journal_id.refund_sequence:
            if self.move_type in ("out_refund", "in_refund"):
                condition = SQL("%s AND move_type IN ('out_refund', 'in_refund')", condition)
            else:
                condition = SQL("%s AND move_type NOT IN ('out_refund', 'in_refund')", condition)

        if self._myinvois_is_debit_sequence_used():
            condition = SQL("%s AND is_debit_note IS %s", condition, SQL("TRUE") if self.is_debit_note else SQL("NOT TRUE"))

        if self.is_consolidated_invoice:
            condition = SQL("%s AND is_consolidated_invoice", condition)

        return condition

    def _get_sequence_date_range(self, reset):
        """ Make sure that the sequence date range follows the company's fiscal year """
        if reset == 'year_range':
            company = self.company_id
            date_start, date_end = date_utils.get_fiscal_year(
                self.myinvois_issuance_date,
                day=company.fiscalyear_last_day,
                month=int(company.fiscalyear_last_month),
            )
            return (date_start, date_end) + (None, None)
        return super()._get_sequence_date_range(reset)

    @api.ondelete(at_uninstall=False)
    def _unlink_check(self):
        for document in self:
            if document.is_received_document:
                raise UserError(document.env._("You cannot delete a received MyInvois document. Archive it instead."))
            if document.myinvois_state in ["in_progress", "valid", "rejected"]:
                raise UserError(document.env._('You cannot delete a document that is active on MyInvois.\nYou must cancel it first.'))

    # --------------
    # Action methods
    # --------------

    def action_submit_to_myinvois(self, allow_raising=True):
        """
        Submit all new documents in self to MyInvois.
        This can also be used on invalid documents to re-submit them after correcting the error.
        """
        documents = self.filtered(lambda d: d.myinvois_state in [False, 'invalid'])
        if not documents:
            return

        # Documents linked to an invoice, and whose invoice is cancelled or draft, shouldn't be sent.
        invalid_documents = documents.filtered(lambda d: d.invoice_ids and any(invoice.state in ('draft', 'cancel') for invoice in d.invoice_ids))
        if invalid_documents and allow_raising:
            raise UserError(self.env._('You cannot send this document to MyInvois because the related invoice(s) %s are in draft or canceled state.', ','.join(invalid_documents.mapped('name'))))

        # Required for the file, this is the exact date at which the consolidated invoice was sent to MyInvois.
        documents.filtered(lambda d: not d.myinvois_issuance_date).myinvois_issuance_date = fields.Date.context_today(documents)
        # Submitting a document puts it back in play, whether the submission succeeds or not; it is the current
        # document of its invoice again.
        documents.is_superseded = False
        documents._submit_to_myinvois(allow_raising=allow_raising)

    def action_update_submission_status(self):
        """
        Fetches the status of all the documents in self.
        Note that the endpoint reached to do so will differ based on the amount of documents in the recordset.
        """
        # The state of received documents is updated when syncing them again.
        documents = self.filtered(lambda d: not d.is_received_document)
        if len(documents) == 1:
            documents._myinvois_single_status_update()
        elif documents:
            documents._myinvois_submission_statuses_update()

    def action_generate_xml_file(self, allow_raising=True):
        """
        Generate a xml file for each of the MyInvois documents in self.
        If the document already as a file, the previous file's name is updated to include an (old) tag to avoid confusion in the attachment list.
        """
        errored_doc_messages = {}
        for document in self:
            if document.is_received_document:
                continue
            if myinvois_file := document.myinvois_file:
                self.env['ir.attachment'].browse(myinvois_file.attachment_id).write({
                    'name': f"{myinvois_file.filename} (old)",
                    'res_field': False,  # Remove the link between the old attachment and the record's field
                })

            xml_data, errors = document._myinvois_generate_xml_file()
            if errors:
                # make log on portal in case of public user e.g pos ticket validation
                if not allow_raising:
                    document._myinvois_post_message_to_public(
                        self.env._(
                            "MyInvois could not validate the details provided. "
                            "To finalize e-invoice issuance, please contact us directly.",
                        ),
                    )
                    continue
                errored_doc_messages[document.id] = list(errors)
                continue

            document.sudo().myinvois_file = BinaryBytes(
                xml_data,
                filename=f'{document.name.replace("/", "_")}_myinvois.xml' if document.name != "/" else "myinvois.xml",
            )

        errored_docs = self.env['myinvois.document'].browse(errored_doc_messages)
        if errored_docs and allow_raising:
            # Log on the invoices in a separate transaction so the messages persist
            # even though the current transaction is about to be rolled back by the
            # raised error.
            invoice_bodies = {
                invoice.id: self.env['account.move.send']._format_error_html({
                    'error_title': self.env._("Error when processing E-Invoice."),
                    'errors': errored_doc_messages[doc.id],
                })
                for doc in errored_docs
                for invoice in doc.invoice_ids
            }
            if invoice_bodies:
                with self.env.registry.cursor() as log_cr:
                    log_env = self.env(cr=log_cr, user=SUPERUSER_ID)
                    log_env['account.move'].browse(invoice_bodies)._message_log_batch(bodies=invoice_bodies)
            if len(self) == 1:
                raise UserError(self.env['account.move.send']._format_error_text({
                    'error_title': self.env._("Error when processing E-Invoice."),
                    'errors': errored_doc_messages[errored_docs.id],
                }))
            errored_invoices = errored_docs.invoice_ids
            raise RedirectWarning(
                message=self.env._(
                    "You selected %(total)s invoices for submission.\n\n"
                    "%(count)s invoices contain incomplete details or incorrect formatting required for LHDN e-Invoicing.\n\n"
                    "Please click \"View Invoices\" below to review and update the information for these specific invoices.",
                    total=len(self),
                    count=len(errored_docs),
                ),
                action=errored_invoices._get_records_action(name=self.env._("Invoices Requiring Attention")),
                button_text=self.env._("View Invoices"),
            )

    def action_cancel_submission(self):
        """ Cancel the document on the platform. """
        self.ensure_one()
        return self._action_myinvois_update_document(new_status='cancelled')

    def action_open_consolidate_invoice_wizard(self):
        """
        Open the wizard, and set a default date_from/date_to based on the current date as well as already existing
        consolidated invoices.
        """
        default_consolidation_type = self.env.context.get('default_consolidation_type', 'pos')

        domain = Domain([
            ('company_id', '=', self.env.company.id),
            ('myinvois_state', 'in', ['in_progress', 'valid']),
        ])
        if default_consolidation_type == 'pos':
            domain &= Domain('pos_order_ids', '!=', False)
        else:
            domain &= Domain('invoice_ids', '!=', False)

        latest_consolidated_invoice = self.env['myinvois.document'].search(domain, limit=1)
        if latest_consolidated_invoice:
            default_date_from = latest_consolidated_invoice.myinvois_issuance_date + relativedelta(days=1)
        else:
            default_date_from = date_utils.start_of(fields.Date.context_today(self) - relativedelta(months=1), 'month')
        default_date_to = date_utils.end_of(default_date_from, 'month')

        return {
            'name': self.env._('Create Consolidated Invoice'),
            'res_model': 'myinvois.consolidate.invoice.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'default_date_from': default_date_from,
                'default_date_to': default_date_to,
                'default_consolidation_type': default_consolidation_type,
            },
            'type': 'ir.actions.act_window',
        }

    def action_open_document_sync_wizard(self):
        """ Open the wizard, with the journal of the list it is opened from. """
        return {
            'name': self.env._('Sync with MyInvois'),
            'res_model': 'myinvois.document.sync.wizard',
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'default_journal_id': self.env.context.get('journal_id'),
            },
            'type': 'ir.actions.act_window',
        }

    def action_create_received_bills(self):
        """ Create the bills of the selected received documents: at once for one document, in the background for several. """
        documents = self.filtered(lambda d: d.myinvois_state == 'received' and not d.invoice_ids)
        if len(documents) > 1:
            documents.is_bill_requested = True
            self.env.ref('l10n_my_edi.ir_cron_myinvois_received_document_create_bills')._trigger()
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'type': 'info',
                    'message': self.env._("%(count)s bills are being created in the background.", count=len(documents)),
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        if documents:
            documents.lock_for_update()
            if error := documents._myinvois_create_received_bill():
                raise UserError(self._myinvois_map_error(error))
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_in_invoice_type')
        action.update({
            'name': self.env._("Received Bills"),
            'domain': [('id', 'in', self.invoice_ids.ids)],
        })
        return action

    def action_show_myinvois_documents(self):
        """ Open the documents in self in the correct view based on the amount of records. """
        consolidated_invoices = all(document.is_consolidated_invoice for document in self)
        if len(self) == 1:
            action_vals = {
                'type': 'ir.actions.act_window',
                'res_model': 'myinvois.document',
                'view_mode': 'form',
                'res_id': self.id,
                'views': [(self.env.ref('l10n_my_edi.myinvois_document_form_view').id, 'form')],
            }
        else:
            action_vals = {
                'name': self.env._("Consolidated Invoices") if consolidated_invoices else self.env._("MyInvois Documents"),
                'type': 'ir.actions.act_window',
                'res_model': 'myinvois.document',
                'view_mode': 'list,form',
                'views': [(self.env.ref('l10n_my_edi.myinvois_document_list_view').id, 'list'), (self.env.ref('l10n_my_edi.myinvois_document_form_view').id, 'form')],
                'domain': [('id', 'in', self.ids)],
            }
        return action_vals

    def action_view_linked_invoices(self):
        """ Return the action used to open the order(s) linked to the selected consolidated invoice. """
        self.ensure_one()
        # Once consolidated, invoices should not be sent to MyInvois individually anymore; disabling the
        # toolbar here hides the "Action" button from the invoices list view.
        return self.invoice_ids._get_records_action(
            name=self.env._("Invoice(s)"),
            context={**self.env.context, 'disable_toolbar': True},
        )

    # ----------------
    # Business methods
    # ----------------

    # Most of the logic here is written to work regardless of the linked document;

    def _myinvois_get_proxy_user(self):
        """
        Models implementing the mixin should define the logic to get the record's proxy user here.
        Typically, the one linked to the record's company.
        :return: The proxy user that should be used to send the record to MyInvois.
        """
        self.ensure_one()
        company = self.company_id or self.env.company

        proxy_user = company.sudo().l10n_my_edi_proxy_user_id
        if not proxy_user:
            raise UserError(self.env._("Please register for the E-Invoicing service in the settings first."))

        return proxy_user

    def _myinvois_post_message_to_public(self, message=None):
        """
        Small helper to use when posting message for the public users.
        """
        if message:
            for invoice in self.invoice_ids:
                invoice.message_post(
                    body=message,
                    message_type="comment",
                    subtype_xmlid="mail.mt_comment",
                )

    def _myinvois_log_message(self, message=None, bodies=None):
        """
        Small helper to use when logging in the chatter to automatically broadcast the message to the invoice.

        Supports receiving a simple message string, or a dict of bodies targeted to self.
        """
        if message:
            self._message_log_batch(bodies={document.id: message for document in self})
            if self.invoice_ids:
                self.invoice_ids._message_log_batch(bodies={move.id: message for move in self.invoice_ids})

        documents_per_id = self.grouped('id')
        if bodies:
            self._message_log_batch(bodies=bodies)
            if self.invoice_ids:
                invoice_bodies = {}
                for document_id, message in bodies.items():
                    invoice_bodies.update({invoice.id: message for invoice in documents_per_id[document_id].invoice_ids})
                self.invoice_ids._message_log_batch(bodies=invoice_bodies)

    @api.model
    def _myinvois_map_error(self, error):
        """ This helper will take in an error code coming from the proxy, and return a translatable error message. """
        error_data = error.get('data') if isinstance(error.get('data'), dict) else {}
        error_map = {
            # These errors should be returned when we send malformed request to the EDI, ... tldr; this should never happen unless we have bugs.
            "internal_server_error": self.env._(
                "Server error; If the problem persists, please contact the Odoo support.\n"
                "Details: %(details)s\n",
                details=error_data.get('details') or self.env._('Unknown'),
            ),
            "myinvois_error": self.env._(
                "%(details)s\n",
                details=error_data.get('details') or self.env._('Please try again later.'),
            ),
            # The proxy user credentials are either incorrect, or Odoo does not have the permission to invoice on their behalf.
            "invalid_tin": self.env._(
                "Please make sure that your company TIN is correct, and that you gave Odoo sufficient permissions on the MyInvois platform.",
            ),
            # The api rate limit has been reached. If this happens, we need to ask the user to wait. This is also handled proxy side to be safe
            "rate_limit_exceeded": self.env._(
                "The api request limit has been reached. Please wait until %(limit_reset_datetime)s to try again.",
                limit_reset_datetime=error.get("data"),
            ),  # Note, should be UTC. The TZ name is present in the formatted date.
            "hash_resubmitted": self.env._(
                "This document has already been submitted and was deemed invalid.\n"
                "Please correct the document based on the previous error, or wait before retrying.",
            ),
            # This happens when the MyInvois TIN validator cannot validate the TIN of the user using the provided identification type and number.
            "document_tin_not_found": self.env._(
                "MyInvois could not match your TIN with the identification information you provided on the company.",
            ),
            # This happens when the TIN of the supplier doesn't match with the TIN registered on the Proxy. Data contains the TIN.
            "document_tin_mismatch": self.env._(
                "The TIN number of the supplier in the invoices does not match with the one provided at the time of registering for the e-invoice service.\n"
                "If the TIN of the supplier's record changed after that, you will need to archive your EDI Proxy User and re-register.\n"
                "The TIN found in the document is %(tin_number)s",
                tin_number=error.get("data"),
            ),
            # This happens when a batch of invoices contains multiple different identifier for the supplier. Data contains the invoice.
            "multiple_documents_id": self.env._(
                "Multiple different supplier identification information were found in the invoices.\n"
                "If the company identification information changed, you may need to delete your invoice attachments and regenerate them.",
            ),
            # Same as the previous error, but with the supplier TIN
            "multiple_documents_tin": self.env._(
                "Multiple different supplier TIN were found in the invoices.\n"
                "If the company TIN changed, you may need to delete your invoice attachments and regenerate them.",
            ),
            # You cannot cancel an invoice that has been rejected or that is invalid
            "update_incorrect_state": self.env._(
                "You can only update the status of invoices in the valid state.",
            ),
            "update_period_over": self.env._(
                "It has been more than 72h since the invoice validation, you can no longer update it.\n"
                "Instead, you should issue or request a debit or credit note.",
            ),
            "update_active_documents": self.env._(
                "You cannot update this invoice, has it has been referenced by a debit or credit note.\n"
                "If you still want to update it, you must first update the debit/credit note.",
            ),
            "update_forbidden": self.env._("You do not have the permission to update this invoice."),
            "search_date_invalid": self.env._("The search params are invalid."),  # Should never happen
            "search_too_frequent": self.env._("Only one search every 15 seconds is allowed per company. Please try again in a few seconds."),
            'document_not_found': self.env._('The document provided in the request does not exist.'),  # Should never happen
            'submission_too_large': self.env._('The submission is too large, try to send fewer invoices at once.'),
            'action_forbidden': self.env._('Permission to do this action has not been granted. Please ensure that Odoo has sufficient permissions on the MyInvois platform.'),
            # The signed document exceeds the size accepted by MyInvois. Data contains its size and the maximum size, in KB.
            'document_too_large': self.env._(
                'This document is too large to be sent to MyInvois (%(size)s KB, the maximum is %(max_size)s KB). Please reduce its number of lines.',
                size=error_data.get('size'),
                max_size=error_data.get('max_size'),
            ),
            'multiple_tin_found': self.env._("For the given ID Number and ID Type, multiple TINs were found.\nPlease check the identification information."),
            'invalid_search_parameters': self.env._("Either ID Number or ID Type is missing.\nPlease check the identification information and try again."),
            'tin_not_found': self.env._("No TIN found for the ID Number and ID Type.\nPlease check the identification information."),
        }

        if error.get('target'):
            # When validating a part of the invoice, they give random numerical codes with no explanation whatsoever.
            # So instead of trying to guess what they mean, we just give a generic "this is not valid" error and hope for the best.
            # For future bugfixer => To avoid issues as much as possible, please add additional checks in the UBL python file to avoid these.
            return self.env._('An error occurred while validating the invoice: "%(property_name)s" is invalid.', property_name=error['target'])

        return error_map.get(error['reference'], self.env._("An unexpected error has occurred."))

    @api.model
    def _is_myinvois_side_error(self, error):
        """ Whether this error genuinely comes from MyInvois's own platform (a validation issue, rate limiting, a
        technical difficulty, ...), as opposed to anything else (our own pre-submission checks, an unexpected error, ...). """
        return bool(error.get('target')) or error.get('reference') in {
            'myinvois_error', 'document_tin_not_found', 'submission_too_large', 'action_forbidden', 'rate_limit_exceeded',
        }

    @staticmethod
    def _can_commit():
        """ Helper to know if we can commit the current transaction or not.

        :returns: True if commit is acceptable, False otherwise.
        """
        return not config['test_enable'] and not modules.module.current_test

    def _get_mail_thread_data_attachments(self):
        res = super()._get_mail_thread_data_attachments()
        if myinvois_file := self.myinvois_file:
            # else, attachments with 'res_field' get excluded
            res |= self.env['ir.attachment'].browse(myinvois_file.attachment_id)
        return res

    def _get_active_myinvois_document(self, including_in_progress=False, including_received=False):
        """
        Returns the first document in self that is considered active on the platform.
        An active document is a document that has been successfully sent, but no cancelled.

        There are no flows at the moment where we intend to have more than one active document at a time
        for a specific record.

        :param including_in_progress: if set to true, invoices of state in_progress will be included.
        :param including_received: if set to true, the documents received from suppliers will be included.
        """
        active_states = ['valid', 'rejected'] + (['in_progress'] if including_in_progress else []) + (['received'] if including_received else [])
        return self.filtered(lambda d: d.myinvois_state in active_states)[:1]

    def _generate_myinvois_qr_code(self):
        """ Generate the qr code for which can be used to access this document. """
        self.ensure_one()

        if not self.myinvois_document_long_id:  # Only valid invoices have a long id
            return None

        # We need to add the portal url to the qr
        proxy_user = self._myinvois_get_proxy_user()
        if proxy_user.edi_mode == 'prod':
            portal_url = "myinvois.hasil.gov.my"
        else:
            portal_url = "preprod.myinvois.hasil.gov.my"

        try:
            qr_code = self.env['ir.actions.report'].barcode(
                barcode_type='QR',
                width=128,
                height=128,
                humanreadable=1,
                value=f'https://{portal_url}/{self.myinvois_external_uuid}/share/{self.myinvois_document_long_id}',
            )
        except (ValueError, AttributeError):
            raise werkzeug.exceptions.HTTPException(description='Cannot convert into QR Code.')

        return image_data_uri(qr_code)

    def _is_refund_document(self):
        """
        :return: True if this document is linked to a single refund invoice.
        """
        has_single_document = self.invoice_ids and len(self.invoice_ids) == 1
        return has_single_document and self.invoice_ids[0].is_refund()

    def _get_rounded_base_lines(self):
        """
        The base lines used when exporting the document will highly differ based on whether this is
        or not a consolidated invoice, as well as whether this is for PoS.

        :return: The rounded base lines to be used when exporting the document.
        """
        self.ensure_one()
        # Refunds of consolidated invoices are treated as regular invoice besides for the fixed customer.
        if self._is_consolidated_invoice():
            AccountTax = self.env['account.tax']
            grouped_records = self._split_consolidated_invoice_record_in_lines()

            tax_data_fields = (
                "raw_base_amount_currency",
                "raw_base_amount",
                "raw_tax_amount_currency",
                "raw_tax_amount",
                "base_amount_currency",
                "base_amount",
                "tax_amount_currency",
                "tax_amount",
            )
            consolidated_base_lines = []
            for index, records in enumerate(grouped_records):
                base_lines = []
                for record in records:
                    base_lines += self._get_record_rounded_base_lines(record)

                # Aggregate the base lines into one.
                new_tax_details = {
                    "raw_total_excluded_currency": 0.0,
                    "total_excluded_currency": 0.0,
                    "raw_total_excluded": 0.0,
                    "total_excluded": 0.0,
                    "raw_total_included_currency": 0.0,
                    "total_included_currency": 0.0,
                    "raw_total_included": 0.0,
                    "total_included": 0.0,
                    "delta_total_excluded_currency": 0.0,
                    "delta_total_excluded": 0.0,
                }
                new_taxes_data_map = {}

                taxes = self.env["account.tax"]
                for base_line in base_lines:
                    tax_details = base_line["tax_details"]
                    sign = -1 if self._base_line_should_be_negated(base_line) else 1
                    for key in new_tax_details:
                        new_tax_details[key] += sign * tax_details[key]
                    for tax_data in tax_details["taxes_data"]:
                        tax = tax_data["tax"]
                        taxes |= tax
                        if tax in new_taxes_data_map:
                            for key in tax_data_fields:
                                new_taxes_data_map[tax][key] += sign * tax_data[key]
                        else:
                            new_taxes_data_map[tax] = dict(tax_data)
                            for key in tax_data_fields:
                                new_taxes_data_map[tax][key] = sign * tax_data[key]

                total_amount_discounted = new_tax_details["total_excluded"] + new_tax_details["delta_total_excluded"]
                total_amount_discounted_currency = new_tax_details["total_excluded_currency"] + new_tax_details["delta_total_excluded_currency"]
                total_amount = total_amount_currency = 0.0
                for base_line in base_lines:
                    sign = -1 if self._base_line_should_be_negated(base_line) else 1
                    total_amount += sign * (
                        (base_line["price_unit"] / base_line["rate"])
                        * base_line["quantity"]
                    )
                    total_amount_currency += sign * (
                        base_line["price_unit"] * base_line["quantity"]
                    )

                # Only compute discount if any base_line has an actual discount percentage
                has_discount = any(base_line['discount'] for base_line in base_lines)
                discount_amount = (total_amount - total_amount_discounted) if has_discount else 0.0
                discount_amount_currency = (total_amount_currency - total_amount_discounted_currency) if has_discount else 0.0

                # for the line name, when consolidating, we want to show first sequence - last sequence
                sequenced_records = records.sorted(key=lambda r: (r.sequence_number))
                new_base_line = AccountTax._prepare_base_line_for_taxes_computation(
                    {},
                    tax_ids=taxes,
                    price_unit=total_amount_currency,
                    discount_amount=discount_amount,
                    discount_amount_currency=discount_amount_currency,
                    quantity=1.0,
                    currency_id=self.currency_id,
                    tax_details={
                        **new_tax_details,
                        "taxes_data": list(new_taxes_data_map.values()),
                    },
                    line_name=f"{sequenced_records[0].name}-{sequenced_records[-1].name}" if len(sequenced_records) > 1 else sequenced_records[0].name,
                )
                consolidated_base_lines.append(new_base_line)

            base_lines = consolidated_base_lines
        else:
            invoice = self.invoice_ids[0]
            base_lines, _tax_lines = invoice._get_rounded_base_and_tax_lines()
        # In any cases, we'll provide a reference to the document in the base lines.
        # This will help later on when it is time to handle tax grouping as we may need to get the
        # tax exemption info.
        for base_line in base_lines:
            base_line['myinvois_document'] = self

        return base_lines

    # Consolidated invoices helpers.

    def _is_consolidated_invoice(self):
        """
        In a few flows, we need to know if we're dealing with a consolidated invoice in order to set
        the correct customer for example.
        This method is here for that; in practice we will be dealing with a consolidated invoice when:
        - The document is linked to multiple records or;
        - The document is a refund/credit note of another document linked to multiple records.

        :return: True if this invoice is a consolidated invoice or the refund of one.
        """
        self.ensure_one()

        if len(self.invoice_ids) > 1:
            return True

        if len(self.invoice_ids) == 1:
            if self.name == self.invoice_ids.name:
                # When creating the document from the invoice itself, we never want it to be considered as consolidated invoice.
                # In this case, it won't use the consolidated invoice sequence but copy the invoice one instead.
                return False

            commercial_partner = self.invoice_ids.commercial_partner_id
            domain = self._myinvois_get_consolidated_invoice_partner_domain()
            if commercial_partner.filtered_domain(domain):
                return True

        return False

    def _is_consolidated_invoice_refund(self):
        """
        :return: True if this document is a refund specifically for a consolidated invoice.
        """
        is_consolidated_invoice_refund = False
        if self._is_refund_document():
            refunded_invoice = self.invoice_ids.reversed_entry_id
            refunded_document = refunded_invoice.l10n_my_edi_document_ids._get_active_myinvois_document(including_in_progress=True)
            is_consolidated_invoice_refund = len(refunded_document.invoice_ids) > 1
        return is_consolidated_invoice_refund

    def _split_consolidated_invoice_record_in_lines(self):
        """
        When dealing with consolidated invoices, all continuous records are grouped in a single line,
        with a split happening only when the continuity is broken (a document was sent individually,...)

        The role of this method is to handle this grouping so that it can be used later when preparing the
        base lines for export.

        :return: a list of recordset containing the related records split into one recordset per line.
        """
        if not self._is_consolidated_invoice() or not self.invoice_ids:
            return []

        lines_per_journal_prefix = self._split_invoices_in_lines(self.invoice_ids)
        # We create separate documents per journal/prefix
        return next(iter(lines_per_journal_prefix.values()))

    @api.model
    def _split_invoices_in_lines(self, invoices):
        """
        Separate the given invoices into lines as represented in a consolidated invoice, taking care of splitting when
        needed.

        :param invoice_ids: The invoices to separate.
        :return: A dict of invoices per journal, for each journal having a list of recordset each representing a single line in the xml.
        """
        lines_per_journal_prefix = {}
        for (journal, prefix), moves in invoices.grouped(lambda m: (m.journal_id, m.sequence_prefix)).items():
            journal_prefix_lines = []
            continuous_invoice_ids = set()
            # Split whenever the immediate predecessor is not part of the selected invoices.
            # This guarantees that any gap in the selected sequence creates a dedicated consolidated line.
            previous_numbers = set(moves.mapped('sequence_number'))
            for move in moves.sorted('sequence_number'):
                if move.sequence_number > 1 and (move.sequence_number - 1) not in previous_numbers:
                    if continuous_invoice_ids:
                        journal_prefix_lines.append(self.env["account.move"].browse(continuous_invoice_ids))
                    continuous_invoice_ids = {move.id}  # Start a new line starting with the current move.
                else:
                    continuous_invoice_ids.add(move.id)
            if continuous_invoice_ids:
                journal_prefix_lines.append(self.env["account.move"].browse(continuous_invoice_ids))
            lines_per_journal_prefix[journal, prefix] = journal_prefix_lines

        return lines_per_journal_prefix

    def _get_record_rounded_base_lines(self, record):
        """
        Little helper to return the rounded base line for a record.
        It is extracted in order to allow extending the logic to support other business models.
        :param record: The record from which to get the base lines.
        :return: The rounder base line for the provided record.
        """
        self.ensure_one()
        record.ensure_one()
        base_lines = []
        if record and record._name == 'account.move':
            base_lines, _tax_lines = record._get_rounded_base_and_tax_lines()
        return base_lines

    def _base_line_should_be_negated(self, base_line):
        """
        Helpers that returns True if the base line amount should be negated when preparing the lines for generating
        the xml of a consolidated invoice.
        In some business models, we will merge refunds and their original documents in a single line, in which case the
        refund should reduce the amounts.
        In other business models where we issue refunds separately as a consolidated refund document, we want them to
        be positive.
        """
        return False

    # Submission

    def _myinvois_submit_documents(self, submissions_content):
        """
        Contact our IAP service in order to send the current document's xml to the MyInvois API.
        Only records in self having a xml_file_content in xml_contents will be sent.

        Please mind that the logic will commit for each batch being sent to the platform.

        :param submissions_content: A dict of the format {record: {'name': '', 'xml': ''}}
        :return: a dict of potential errors in the format {record: errors_list}
        """
        def _format_error_messages(errors):
            AccountMoveSend = self.env['account.move.send']
            if errors and all(self._is_myinvois_side_error(error) for error in errors):
                title = self.env._("MyInvois returned the following response(s):")
            else:
                title = self.env._("This document could not be sent for the following reason(s):")
            error_data = {
                'error_title': title,
                'errors': [self._myinvois_map_error(error) for error in errors],
            }
            return {
                'html_error': AccountMoveSend._format_error_html(error_data),
                'plain_text_error': AccountMoveSend._format_error_text(error_data),
            }

        records_to_send = self.filtered(lambda record: record in submissions_content)
        if not records_to_send:
            return None

        # Ensure to lock the records that will be sent, to avoid risking sending them twice.
        self.env['res.company']._with_locked_records(records_to_send)

        error_messages = {}
        success_messages = {}
        invoice_to_cancel = self.env['account.move']

        # We will group per proxy_user, then batch the records in batches of SUBMISSION_MAX_SIZE
        records_per_proxy_users = records_to_send.grouped(lambda r: r._myinvois_get_proxy_user())

        # MyInvois only supports up to 100 document per submission. To avoid timing out on big batches, we split it client side.
        for proxy_user, records_to_send in records_per_proxy_users.items():
            for batch in split_every(SUBMISSION_MAX_SIZE, records_to_send.ids, self.env['myinvois.document'].browse):
                batch_result = proxy_user._l10n_my_edi_contact_proxy(
                    endpoint='api/l10n_my_edi/1/submit_invoices',
                    params={
                        'documents': [{
                            'move_id': record.id,
                            'move_name': submissions_content[record]['name'],
                            'error_document_hash': record.myinvois_error_document_hash,
                            'retry_at': record.myinvois_retry_at,
                            'data': base64.b64encode(submissions_content[record]['xml'].encode()).decode(),
                        } for record in batch],
                    },
                )
                # If an error is present in the result itself (and not per document), it means that the whole submission failed.
                # We don't add to the result but instead directly in the errors.
                if 'error' in batch_result:
                    error_messages.update({record.id: _format_error_messages([batch_result['error']]) for record in batch})
                else:
                    records_per_id = batch.grouped('id')
                    for document_result in batch_result['documents']:
                        record = records_per_id[document_result['move_id']]
                        success = document_result['success']

                        updated_values = {
                            'myinvois_external_uuid': document_result.get('uuid'),  # rejected documents do not have an uuid.
                            'myinvois_submission_uid': batch_result['submission_uid'],
                            'myinvois_state': 'in_progress' if success else 'invalid',
                        }

                        if success:
                            # Ids are logged for future references. An invalid document may be reset to resend it after correction, which would be a new submission/uuid.
                            success_messages[record.id] = self.env._('The document has been sent to MyInvois with uuid "%(uuid)s" and submission id "%(submission_id)s".\nValidation results will be available shortly.',
                                                                     uuid=document_result['uuid'], submission_id=batch_result['submission_uid'])
                        else:
                            # When we raise a "hash_resubmitted" error, we don't resend the same hash/retry at and don't want to rewrite.
                            if 'error_document_hash' in document_result:
                                updated_values.update({
                                    'myinvois_error_document_hash': document_result['error_document_hash'],
                                    'myinvois_retry_at': document_result['retry_at'],
                                })
                            error_messages[record.id] = _format_error_messages(document_result['errors'])
                            if record.invoice_ids:
                                invoice_to_cancel |= record.invoice_ids

                        record.write(updated_values)

                if self._can_commit():
                    self.env.cr.commit()

        if success_messages:
            successful_records = self.browse(list(success_messages.keys()))
            successful_records._myinvois_log_message(
                bodies=success_messages,
            )
        if error_messages:
            unsuccessful_records = self.browse(list(error_messages.keys()))
            unsuccessful_records._myinvois_log_message(
                bodies={rid: msg['html_error'] for rid, msg in error_messages.items()},
            )

        if invoice_to_cancel:
            # Invalid moves should be considered as cancelled; they need to be reset to draft, corrected and sent again.
            invoice_to_cancel._l10n_my_edi_cancel_moves()

        return error_messages

    def _myinvois_get_submission_status(self):
        """
        Fetches the status of the submissions in self.

        :return: A dict of the format: {submission_uid: {'error': '', 'statuses': {record: document_statuses}}}
        """
        def _make_deep_default_dict():
            return defaultdict(_make_deep_default_dict)

        if not self:
            return None

        results = _make_deep_default_dict()
        for proxy_user, records in self.grouped(lambda r: r._myinvois_get_proxy_user()).items():
            if not proxy_user:
                continue

            for submission_uid, submission_records in records.grouped('myinvois_submission_uid').items():
                # Filter the submission records to skip batches that we don't want to fetch yet.
                submission_records.filtered(lambda r: not r.myinvois_retry_at or fields.Datetime.from_string(r.myinvois_retry_at) <= datetime.datetime.now())

                if not submission_uid or not submission_records:
                    continue

                self.env["res.company"]._with_locked_records(submission_records)

                records_per_uuid = submission_records.grouped('myinvois_external_uuid')

                result = proxy_user._l10n_my_edi_contact_proxy(
                    endpoint='api/l10n_my_edi/1/get_submission_statuses',
                    params={
                        'submission_uid': submission_uid,
                        'page': 1,
                    },
                )
                if 'error' in result:
                    results[submission_uid]['error'] = self._myinvois_map_error(result['error'])
                else:
                    # While unlikely, if we end up with too many documents we will start by getting all the info.
                    if result['document_count'] > 100:
                        for page in range(2, (result['document_count'] // 100) + 1):
                            if self._can_commit():  # avoid the sleep in tests.
                                time.sleep(0.3)
                            page_result = proxy_user._l10n_my_edi_contact_proxy(
                                endpoint='api/l10n_my_edi/1/get_submission_statuses',
                                params={
                                    'submission_uid': submission_uid,
                                    'page': page,
                                },
                            )
                            result['statuses'].update(page_result['statuses'])

                    for uuid, status in result['statuses'].items():
                        record = records_per_uuid.get(uuid)
                        if record:
                            results[submission_uid]['statuses'][record] = status

                if self._can_commit():  # avoid the sleep in tests.
                    time.sleep(0.3)
        return results

    def _myinvois_submission_statuses_update(self, with_commit=True):
        """
        Fetches and update the status of a group of documents.

        :param with_commit: If True, we will commit after retrieving the status if we can.
        """
        statuses = self._myinvois_get_submission_status()
        for submission_uid, results in statuses.items():
            records = self.browse(list(results['statuses'].keys()))

            if results['error']:
                message = self.env["account.move.send"]._format_error_html({
                    "error_title": self.env._("The status update failed with the following errors:"),
                    "errors": results['error'],
                })
                records._myinvois_log_message(bodies={document.id: message for document in self})
                if with_commit and self._can_commit():
                    self.env.cr.commit()
                continue

            for record, status in results['statuses'].items():
                # For valid documents, we always want to update the try time; it's pointless to fetch too often.
                if record.myinvois_state == 'valid' or status['status'] == 'valid':
                    record.myinvois_retry_at = fields.Datetime.now() + datetime.timedelta(hours=1)

                # If the status did not change, we do not need to do anything more.
                if record.myinvois_state == status['status']:
                    if with_commit and self._can_commit():
                        self.env.cr.commit()
                    continue

                # Invalid documents may not all have a reason, but we still want to log something.
                # We will have a reason when documents are cancelled/rejected though, and we want to log that too.
                message = None
                if status.get('reason') or status['status'] == 'invalid':
                    if status.get('reason'):
                        message = record.env._('The MyInvois platform returned a "%(status)s" status for this document for reason: %(reason)s', status=status['status'], reason=status['reason'])
                    else:
                        message = record.env._('MyInvois did not return a specific reason for the invalidation. Please check the MyInvois portal for the exact reason.')

                record._myinvois_set_state(status["status"], message)
                record._myinvois_set_validation_fields(status)

            if with_commit and self._can_commit():
                self.env.cr.commit()

    def _validate_taxes(self):
        """ Makes use of account.edi.xml.ubl_myinvois_my to validate the taxes for the records in self."""
        if self.invoice_ids:
            self.env["account.edi.xml.ubl_myinvois_my"]._validate_taxes(self.invoice_ids.invoice_line_ids.tax_ids)

    def _myinvois_generate_xml_file(self):
        """ Generate the xml file representing this record(s) attached to this document. """
        self.ensure_one()
        builder = self.env['account.edi.xml.ubl_myinvois_my']
        # 1. Validate the structure of the taxes
        self._validate_taxes()
        # 2. Export the file data
        vals = {'myinvois_document': self.with_context(lang=self.env.company.partner_id.lang)}
        document_node = builder._get_myinvois_document_node(vals)
        vals['document_node'] = document_node
        # 3. Check for any issue with the data
        errors = [constraint for constraint in builder._export_myinvois_document_constraints(vals).values() if constraint]
        # 4. Generate the xml file
        template = builder._get_document_template(vals)
        nsmap = builder._get_document_nsmap(vals)
        xml_content = dict_to_xml(document_node, nsmap=nsmap, template=template)
        return etree.tostring(xml_content, xml_declaration=True, encoding='UTF-8'), set(errors)

    def _submit_to_myinvois(self, allow_raising=True):
        """
        Submit the documents in self to MyInvois.
        This action will re-generate a new XML file, in order to ensure that we always send an up-to-date version.
        """
        # Check that every document's company is registered on MyInvois before generating any file.
        for document in self:
            document._myinvois_get_proxy_user()

        # Make sure that all documents in self have a file ready to be sent.
        self.action_generate_xml_file(allow_raising=allow_raising)

        valid_docs = self.filtered(lambda d: d.myinvois_file)
        if not valid_docs:
            return

        # Submit the documents to the API
        errors = self._myinvois_submit_documents({
            document: {
                'name': document.name,
                'xml': document.myinvois_file.decode('utf-8'),
            } for document in valid_docs
        })

        # When sending an individual document, we can raise once we are sure we logged the errors.
        if len(self) == 1 and errors:
            if self._can_commit():
                self.env.cr.commit()  # Save the error logged in the chatter.
            if not allow_raising:
                self._myinvois_post_message_to_public(
                        self.env._(
                            "MyInvois could not validate the details provided. "
                            "To finalize e-invoice issuance, please contact us directly.",
                        ),
                    )
            else:
                raise UserError(errors[self.id]['plain_text_error'])

        # Try and get the status, up to three time, stopping if all documents have a status already.
        for _i in range(3):
            self._myinvois_submission_statuses_update()
            if not any(document.myinvois_state == 'in_progress' for document in valid_docs):
                break
            if self._can_commit():  # avoid the sleep in tests.
                time.sleep(1)

        # If status is still in_progress than just make log for public users.
        if not allow_raising:
            for doc in (docs for docs in valid_docs if valid_docs.myinvois_state == 'in_progress'):
                doc._myinvois_post_message_to_public(
                self.env._(
                    "Your input has been submitted. "
                    "Please save this link and refresh later to view the final status.",
                ),
            )

    def _myinvois_check_can_update_status(self):
        """ The document status can only be updated (for rejection, or cancellation) up to 72h after the validation time.
        After that, any update will be rejected by the platform, as you are expected to issue a debit/credit note.

        This helper will raise if the status cannot be updated.
        """
        self.ensure_one()
        if not self.myinvois_validation_time:
            return

        time_difference = datetime.datetime.now() - self.myinvois_validation_time
        if time_difference >= datetime.timedelta(days=3):
            raise UserError(self.env._('It has been more than 72h since the document validation, you can no longer cancel it.\n'
                                       'Instead, you should issue a debit or credit note.'))
        if self.myinvois_state not in ['valid', 'rejected']:
            raise UserError(self.env._('You can only change the state of a document in the valid or rejected states.'))

    def _action_myinvois_update_document(self, new_status='cancelled'):
        """
        Returns the action to open the status updated wizard for the mode passed in params.

        Valid values for new status are 'cancelled' and 'rejected'.
        """
        self._myinvois_check_can_update_status()
        return {
            "name": self.env._("Cancel Document"),
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "myinvois.document.status.update.wizard",
            "target": "new",
            "context": {
                "default_document_id": self.id,
                "default_new_status": new_status,
            },
        }

    def _myinvois_update_document(self, status, reason):
        """
        This method will try to update the status of a document on the platform, and if needed also the status in Odoo.

        There is no "Rejected" status on the platform. The document stays as 'valid' until action is taken by the vendor.
        At that point, the invoice will be cancelled if need be by the call to _myinvois_set_state.
        """
        self.ensure_one()
        self.env['res.company']._with_locked_records(self)
        proxy_user = self._myinvois_get_proxy_user()

        # While we do this check before opening the wizard (to avoid filling the wizard for nothing), it is safer to
        # recheck here in case we exceeded the limit in the meantime or if this is called from elsewhere.
        self._myinvois_check_can_update_status()

        successfully_updated_documents = self.env['myinvois.document']
        for document in self:
            result = proxy_user._l10n_my_edi_contact_proxy(
                endpoint='api/l10n_my_edi/1/update_status',
                params={
                    'status_values': {
                        'uuid': document.myinvois_external_uuid,
                        'reason': reason,
                        'status': status,
                    },
                },
            )

            # If it is not a success, it will have raised an error.
            if 'error' in result:
                document._myinvois_log_message(message=self._myinvois_map_error(result['error']))
            else:
                successfully_updated_documents |= document

        if status in self._fields['myinvois_state'].get_values(self.env):
            successfully_updated_documents._myinvois_set_state(
                state=status,
                message=self.env._('This document has been %(status)s for reason: %(reason)s', status=status, reason=reason),
            )

        if self._can_commit():
            self.env.cr.commit()

    def _myinvois_set_state(self, state, message=None):
        """
        Helper to call when the state of one or more documents change.
        It will handle logging a message if needed, updating the state, cancelling the move when required, and update
        essential fields that should not be forgotten.
        """
        if message:
            self._myinvois_log_message(message)

        # Case handling for invalid status responses from MyInvois.
        if self.env.user.is_public:
            if state in CANCELLED_STATES:
                self._myinvois_post_message_to_public(
                    self.env._(
                        "MyInvois could not validate the details provided. "
                        "To finalize e-invoice issuance, please contact us directly.",
                    ),
                )

        self.myinvois_state = state

        # Once invalid, an invoice is not acceptable by the platform.
        # An invalid invoice will never be visible by a customer and should, from my understanding, be considered void.
        # In Odoo, the best way to represent that is by cancelling the invoice.
        if state in CANCELLED_STATES and self.invoice_ids:
            self.invoice_ids._l10n_my_edi_cancel_moves()

    def _myinvois_set_validation_fields(self, validation_result):
        self.ensure_one()
        if self.myinvois_state != 'valid':
            return

        # We receive a timezone_aware datetime, but it should always be in UTC.
        # Odoo expect a timezone unaware datetime in UTC, so we can safely remove the info without any more work needed.
        utc_tz_aware_datetime = dateutil.parser.isoparse(validation_result['valid_datetime'])
        self.write({
            'myinvois_validation_time': utc_tz_aware_datetime.replace(tzinfo=None),
            'myinvois_document_long_id': validation_result['long_id'],
        })

    def _myinvois_single_status_update(self):
        """
        Fetches and update the status of a single document.
        More efficient than using the submission status endpoint.
        """
        self.ensure_one()
        proxy_user = self._myinvois_get_proxy_user()

        self.env['res.company']._with_locked_records(self)

        result = proxy_user._l10n_my_edi_contact_proxy(
            endpoint='api/l10n_my_edi/1/get_status',
            params={
                'document_uuid': self.myinvois_external_uuid,
            },
        )

        if 'error' in result:
            raise UserError(self._myinvois_map_error(result['error']))

        if result['status'] == self.myinvois_state:
            return

        message = None
        if 'validation_errors' in result:
            message = self.env['account.move.send']._format_error_html({
                'error_title': self.env._('The validation failed with the following errors:'),
                'errors': result['validation_errors'],
            })
        elif result.get('status_reason'):
            message = self.env._('This document has been %(status)s for reason: %(reason)s', status=result['status'], reason=result['status_reason'])

        self._myinvois_set_state(result['status'], message)
        self._myinvois_set_validation_fields(result)

    @api.model
    def _myinvois_statuses_update_cron(self):
        """
        This cron is based on the recommended method to fetch the status of the documents according to their doc.
        MAX_SUBMISSION_UPDATE defines how many submissions to process in a single cron run.
        """
        # First step is to get the documents for which the status is not yet final.
        # A document whose status will not change anymore is: (cancelled or invalid) or has been validated more than 74h ago.
        # /!\ when a document validation is pending, myinvois_validation_time is still None. These also need to be updated.
        datetime_threshold = datetime.datetime.now() - datetime.timedelta(hours=74)
        # We always want to fetch in_progress document, it's very likely that their status is already there.
        domain = Domain('myinvois_state', 'in', ('in_progress', False))
        # For valid document, we want them if their myinvois_validation_time is less than 74h ago, and if their myinvois_retry_at in the past.
        domain |= Domain([
            ('myinvois_state', '=', 'valid'),
            ('myinvois_validation_time', '>', datetime_threshold),
            '|',
            ('myinvois_retry_at', '<=', datetime.datetime.now()),
            ('myinvois_retry_at', '=', False),
        ])
        grouped_documents = self.env['myinvois.document']._read_group(
            domain,
            groupby=['myinvois_submission_uid'],
            aggregates=['id:recordset'],
            limit=MAX_SUBMISSION_UPDATE,
        )
        document_count = self.search_count(domain)  # Count the total amount of documents to process.

        processed_documents = 0
        for index, (submission_uid, documents) in enumerate(grouped_documents):
            # Update the status for that one submission. In case of errors, we log it and continue.
            # Errors are quite unlikely in this flow.
            documents._myinvois_submission_statuses_update(with_commit=False)  # We handle the commit after notifying of progress.

            processed_documents += len(documents)
            # Commit if we can, in case an issue arises later.
            if self._can_commit():
                self.env['ir.cron']._commit_progress(processed=processed_documents, remaining=document_count - processed_documents)

                # Avoid sleeping on the last loop and in tests (due to the commit check)
                if index != (len(grouped_documents) - 1):
                    time.sleep(0.3)  # There is a limit of how many calls we can do, so we spread them out a bit.
        if self._can_commit():
            self.env['ir.cron']._commit_progress(processed=processed_documents, remaining=document_count - processed_documents)

    @api.model
    def _myinvois_get_companies_to_sync(self):
        """ The companies whose received documents were not synced yet today, or only in part. """
        today = datetime.datetime.now(MALAYSIA_TIMEZONE).date()
        return self.env['res.company'].search([
            ('l10n_my_edi_received_sync_date', '!=', False),
            ('l10n_my_edi_default_import_journal_id', '!=', False),
            '|',
            ('l10n_my_edi_received_sync_date', '!=', today - RECEIVED_SYNC_OVERLAP),
            ('l10n_my_edi_received_sync_page', '>', 1),
        ], order='l10n_my_edi_received_sync_date, id').filtered(lambda company: company._l10n_my_edi_enabled())

    @api.model
    def _myinvois_spread_received_documents_cron(self):
        """ Move the daily sync to a random time of the day when the first company of the database starts syncing.

        The searches of all databases share one limit on MyInvois. By default the cron runs at the time the module was
        installed or upgraded, which many databases have in common: they would all search at once and be refused.
        """
        if not self.env['res.company'].sudo().search_count([('l10n_my_edi_received_sync_date', '!=', False)], limit=1):
            self.env.ref('l10n_my_edi.ir_cron_myinvois_received_document_sync').sudo().nextcall = (
                fields.Datetime.now() + datetime.timedelta(hours=random.randrange(24))
            )

    @api.model
    def _myinvois_sync_received_documents_cron(self):
        """ Sync the next page of the documents received by each company, as the proxy refuses two searches of a company
        within 15 seconds.
        """
        synced_companies = self.env['res.company']
        for company in self._myinvois_get_companies_to_sync():
            try:
                result = self._myinvois_search_received_documents(company)
            except UserError as error:
                result = {'error': {'reference': 'proxy_error', 'data': str(error)}}

            if 'error' in result:
                _logger.warning("Could not sync the documents received on MyInvois by company %s: %s", company.id, result['error'])
                if result['error']['reference'] == 'rate_limit_exceeded':
                    self._myinvois_retry_cron_later('l10n_my_edi.ir_cron_myinvois_received_document_sync', random.randint(10, 30))
                    return
                continue

            self._myinvois_process_received_documents(company, result)
            synced_companies |= company
            if self._can_commit():
                self.env['ir.cron']._commit_progress(1)
        if synced_companies & self._myinvois_get_companies_to_sync():
            self._myinvois_continue_sync()

    @api.model
    def _myinvois_continue_sync(self):
        """ Sync the next page once the proxy accepts another search of the same company. """
        self.env.ref('l10n_my_edi.ir_cron_myinvois_received_document_sync')._trigger(
            at=fields.Datetime.now() + datetime.timedelta(minutes=1),
        )

    @api.model
    def _myinvois_search_received_documents(self, company):
        """ Search the next page of the documents received by the company.

        :return: the documents of the page and the number of pages, or an error, as returned by the proxy.
        """
        now = datetime.datetime.now(datetime.UTC)
        # MyInvois refuses searches from more than 2 years ago, to the second.
        oldest_date = now.astimezone(MALAYSIA_TIMEZONE).date() - relativedelta(years=2, days=-1)
        date_from = datetime.datetime.combine(
            max(company.l10n_my_edi_received_sync_date, oldest_date), datetime.time.min, tzinfo=MALAYSIA_TIMEZONE,
        )
        date_to = min(date_from + RECEIVED_SYNC_WINDOW, now)
        return company.sudo().l10n_my_edi_proxy_user_id._l10n_my_edi_contact_proxy(
            endpoint='api/l10n_my_edi/1/search_received_documents',
            params={
                'date_from': date_from.isoformat(),
                'date_to': date_to.isoformat(),
                'page': company.l10n_my_edi_received_sync_page,
            },
        )

    @api.model
    def _myinvois_process_received_documents(self, company, result):
        """ Import the page returned by _myinvois_search_received_documents, and move the company to the next one.

        :return: the new documents, and the ones the suppliers cancelled since the last sync.
        """
        documents = self._myinvois_import_received_documents(result['documents'], company.l10n_my_edi_default_import_journal_id)
        company = company.sudo()
        now = datetime.datetime.now(MALAYSIA_TIMEZONE)
        date_from = company.l10n_my_edi_received_sync_date
        if company.l10n_my_edi_received_sync_page < result['page_count']:
            company.l10n_my_edi_received_sync_page += 1
        else:
            is_last_window = now.date() < date_from + RECEIVED_SYNC_WINDOW
            company.write({
                'l10n_my_edi_received_sync_date': now.date() - RECEIVED_SYNC_OVERLAP if is_last_window else date_from + RECEIVED_SYNC_WINDOW,
                'l10n_my_edi_received_sync_page': 1,
            })
        return documents

    @api.model
    def _myinvois_import_received_documents(self, documents_data, journal):
        """
        Create a received document for each valid document of documents_data that is not in Odoo yet. The documents
        already synced are updated instead, as the supplier may have cancelled them.

        :param documents_data: the documents as returned by the proxy.
        :param journal: the purchase journal of the new bills.
        :return: the new documents, and the ones the suppliers cancelled since the last sync.
        """
        company = journal.company_id
        # A document can come back on two pages if MyInvois receives new ones while we page through the results.
        documents_data = list({
            data['uuid']: data
            for data in documents_data
            if data['document_type'] in RECEIVED_DOCUMENT_MOVE_TYPES
        }.values())
        # Branches share the TIN of their parent company, so they receive the same documents. The user may not have
        # access to the company that already imported them.
        # Archived documents were imported all the same.
        existing_documents = self.sudo().with_context(active_test=False).search([
            ('is_received_document', '=', True),
            ('myinvois_external_uuid', 'in', [data['uuid'] for data in documents_data]),
        ])
        documents_per_uuid = existing_documents.grouped('myinvois_external_uuid')

        cancelled_documents = self.env['myinvois.document']
        new_documents_data = []
        for data in documents_data:
            document = documents_per_uuid.get(data['uuid'])
            if not document:
                if data['status'] == 'valid':
                    new_documents_data.append(data)
            elif document.company_id == company and document.myinvois_state == 'received' and data['status'] == 'cancelled':
                cancelled_documents |= document.sudo(False)
        if cancelled_documents:
            cancelled_documents._myinvois_log_message(self.env._("The supplier cancelled this document on MyInvois."))
            cancelled_documents.myinvois_state = 'cancelled'
            # A posted bill may already be paid: cancelling it would silently undo its reconciliation.
            cancelled_documents.invoice_ids.filtered(lambda bill: bill.state == 'draft').button_cancel()

        if not new_documents_data:
            return self.env['myinvois.document'], cancelled_documents

        currencies = self.env['res.currency'].with_context(active_test=False).search([
            ('name', 'in', [data.get('currency', 'MYR') for data in new_documents_data]),
        ]).grouped('name')
        documents = self.create([
            {
                'name': data['internal_id'],
                'company_id': company.id,
                'currency_id': currencies[data.get('currency', 'MYR')].id,
                'journal_id': journal.id,
                'move_type': RECEIVED_DOCUMENT_MOVE_TYPES[data['document_type']],
                'is_debit_note': data['document_type'] == '03',
                'is_received_document': True,
                'myinvois_document_type': data['document_type'],
                'myinvois_amount_total': data['total'],
                'myinvois_supplier_tin': data['supplier_tin'],
                'myinvois_supplier_name': data['supplier_name'],
                'myinvois_state': 'received',
                'myinvois_issuance_date': dateutil.parser.isoparse(data['issuance_datetime']).astimezone(MALAYSIA_TIMEZONE).date(),
                'myinvois_external_uuid': data['uuid'],
                'myinvois_submission_uid': data['submission_uid'],
                'myinvois_document_long_id': data['long_id'],
                'myinvois_validation_time': data['validation_datetime'] and dateutil.parser.isoparse(data['validation_datetime']).replace(tzinfo=None),
            }
            for data in new_documents_data
        ])
        documents._myinvois_log_message(bodies={
            document.id: self.env._(
                "Received from MyInvois with UUID %(uuid)s and submission UID %(submission_uid)s. "
                "Supplier reference: %(reference)s, total: %(total)s.",
                uuid=document.myinvois_external_uuid,
                submission_uid=document.myinvois_submission_uid,
                reference=document.name,
                total=formatLang(self.env, document.myinvois_amount_total, currency_obj=document.currency_id),
            )
            for document in documents
        })
        return documents, cancelled_documents

    @api.model
    def _myinvois_create_received_bills_cron(self):
        """ Create the requested bills one by one, as each one has to be fetched from MyInvois. """
        domain = [('is_bill_requested', '=', True), ('myinvois_state', '=', 'received'), ('invoice_ids', '=', False)]
        failed_companies = self.env['res.company']
        for document in self.search(domain, order='myinvois_issuance_date, id'):
            if document.company_id in failed_companies:
                continue
            # The user may be creating this bill from the form of the document.
            if not document.try_lock_for_update().filtered_domain(domain):
                continue
            try:
                error = document._myinvois_create_received_bill()
            except UserError as e:
                _logger.warning("Could not create the bills of the MyInvois documents of company %s: %s", document.company_id.id, e)
                failed_companies |= document.company_id
                continue

            if error and error['reference'] == 'rate_limit_exceeded':
                self._myinvois_retry_cron_later('l10n_my_edi.ir_cron_myinvois_received_document_create_bills', random.randint(1, 5))
                return
            if error:
                document.is_bill_requested = False
                document._myinvois_log_message(self.env._("The bill could not be created: %(error)s", error=self._myinvois_map_error(error)))
            if self._can_commit():
                remaining = self.search_count([*domain, ('company_id', 'not in', failed_companies.ids)])
                if not self.env['ir.cron']._commit_progress(1, remaining=remaining):
                    return

    @api.model
    def _myinvois_retry_cron_later(self, cron_xmlid, minutes):
        """ Stop the running cron and try again later. The minutes should be random: databases refused together must not
        all come back together.
        """
        self.env.ref(cron_xmlid)._trigger(at=fields.Datetime.now() + datetime.timedelta(minutes=minutes))
        if self._can_commit():
            self.env['ir.cron']._commit_progress(remaining=0)

    def _myinvois_create_received_bill(self):
        """
        Give a bill to the received document self: the bill of the same supplier and reference if the user entered it
        already, or else a new draft bill imported from the document validated by MyInvois.

        :return: the error returned by the proxy, if any.
        """
        self.ensure_one()
        # The user may have entered the bill already, from the document the supplier sent them.
        ResPartner = self.env['res.partner']
        supplier_values = {'vat': self.myinvois_supplier_tin}
        ResPartner._import_retrieve_customer(
            search_plan=[ResPartner._import_retrieve_customer_from_malaysian_tin, ResPartner._import_retrieve_customer_from_vat],
            company=self.company_id,
            customer_values_list=[supplier_values],
        )
        supplier = supplier_values.get('customer')
        bill = supplier and supplier._l10n_my_edi_get_tin_for_myinvois() == self.myinvois_supplier_tin and self.env['account.move'].search([
            ('company_id', '=', self.company_id.id),
            ('move_type', '=', self.move_type),
            ('commercial_partner_id', '=', supplier.commercial_partner_id.id),
            ('ref', '=', self.name),
            ('state', '!=', 'cancel'),
            ('l10n_my_edi_document_ids', 'not any', [('is_received_document', '=', True)]),
        ], limit=1)
        if bill:
            self.write({'invoice_ids': [Command.link(bill.id)], 'is_bill_requested': False})
            return None

        result = self._myinvois_get_proxy_user()._l10n_my_edi_contact_proxy(
            endpoint='api/l10n_my_edi/1/get_document_file',
            params={'document_uuid': self.myinvois_external_uuid},
        )
        if 'error' in result:
            return result['error']
        file = result['document']
        if not file.lstrip().startswith('<'):
            file = self._myinvois_ubl_json_to_xml(file)
        attachment = self.env['ir.attachment'].create({
            'name': f'{self.name}.xml',
            'raw': file.encode(),
        })
        bill = self.env['account.move'].with_company(self.company_id).create({
            'move_type': self.move_type,
            'journal_id': self.journal_id.id,
        })
        # The import commits: without the link, the document could get a second bill.
        self.write({'invoice_ids': [Command.link(bill.id)], 'is_bill_requested': False})
        if 'is_in_extractable_state' in bill._fields:
            bill.is_in_extractable_state = False
        if bill._extend_with_attachments(bill._to_files_data(attachment), new=True):
            message = self.env._(
                "%(document_type)s imported from LHDN MyInvois. Official XML attached for reference.",
                document_type=dict(self._fields['myinvois_document_type']._description_selection(self.env))[self.myinvois_document_type],
            )
        else:
            message = self.env._("There was an error while importing the bill. Official XML from LHDN MyInvois attached for reference.")
        bill._message_log(body=message, attachment_ids=attachment.ids)
        return None

    @api.model
    def _myinvois_ubl_json_to_xml(self, document):
        """
        Convert a document submitted to MyInvois in JSON to the same UBL in XML. In the UBL JSON representation, each
        element is a list of objects: a basic component holds its value in "_" and its attributes, an aggregate holds
        its children. The signature in UBLExtensions is left out, as the import doesn't read it.

        :param document: the document as a JSON string.
        :return: the document as an XML string.
        """
        data = json.loads(document)
        aggregate_namespace, basic_namespace = data['_A'], data['_B']

        def add_children(element, children):
            for name, nodes in children.items():
                if name == 'UBLExtensions':
                    continue
                for node in nodes:
                    if '_' in node:
                        attributes = {key: str(value) for key, value in node.items() if key != '_'}
                        child = etree.SubElement(element, f'{{{basic_namespace}}}{name}', attributes)
                        # json.dumps writes the booleans of UBL as true/false.
                        child.text = node['_'] if isinstance(node['_'], str) else json.dumps(node['_'])
                    else:
                        add_children(etree.SubElement(element, f'{{{aggregate_namespace}}}{name}'), node)

        [(root_name, [root_children])] = [(key, value) for key, value in data.items() if not key.startswith('_')]
        root = etree.Element(
            f'{{{data["_D"]}}}{root_name}',
            nsmap={None: data['_D'], 'cac': aggregate_namespace, 'cbc': basic_namespace},
        )
        add_children(root, root_children)
        return etree.tostring(root, encoding='unicode', pretty_print=True)

    @api.model
    def _myinvois_get_consolidated_invoice_partner_domain(self):
        """
        Returns a Domain object that can be used to filter res.partner to the ones that are eligible for consolidation.
        Used both when finding invoices that can be consolidated and to determine if a MyInvois Document with a single
        invoice is a consolidated invoice or not.
        """
        return Domain('commercial_partner_id', 'any',
            Domain('vat', '=', 'EI00000000010')
            | Domain('l10n_my_edi_malaysian_tin', '=', 'EI00000000010')
            | (
                Domain('l10n_my_identification_number', '=', False)
                & Domain('vat', '=', False)
                & Domain('l10n_my_edi_malaysian_tin', '=', False)
            )
        )

    def _myinvois_is_debit_sequence_used(self):
        self.ensure_one()
        return self._myinvois_is_debit_notes_used() and self.journal_id.debit_sequence

    @api.model
    def _myinvois_is_debit_notes_used(self):
        return 'debit_origin_id' in self.env['account.move']._fields
