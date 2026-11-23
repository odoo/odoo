from datetime import UTC
from io import BytesIO
import uuid

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import pdf
from odoo.tools.binary import BinaryBytes
from odoo.tools.mimetypes import split_stem_and_extension
from odoo.tools.pdf.signature import PdfSigner
from odoo.tools.pdf.timestamp import check_document_timestamp, check_timestamp_token, complete_document_timestamp

from .ir_attachment import PREVIEW_MIMETYPES, _embedded_mimetype

# PDF/A-3 is the PDF/A part that allows embedded files of any type. Producer and creator tool
# match the document information that convert_to_pdfa sets.
PDFA_3B_METADATA = b'''<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"
    xmlns:pdf="http://ns.adobe.com/pdf/1.3/" xmlns:xmp="http://ns.adobe.com/xap/1.0/">
<pdfaid:part>3</pdfaid:part>
<pdfaid:conformance>B</pdfaid:conformance>
<pdf:Producer>Odoo</pdf:Producer>
<xmp:CreatorTool>Odoo</xmp:CreatorTool>
</rdf:Description>
</rdf:RDF>
</x:xmpmeta>'''


def _hex_serial(number):
    # Hex of whole bytes, as `openssl ts -reply -text` prints it (0x0923...), for auditors to compare.
    return '0x' + number.to_bytes((number.bit_length() + 7) // 8 or 1).hex().upper()


def _naive_utc(value):
    return value.astimezone(UTC).replace(tzinfo=None)


class L10nJpAccountDocumentVersion(models.Model):
    _name = 'l10n_jp.account.document.version'
    _description = 'Japan Timestamped Document'
    _order = 'id desc'

    name = fields.Char(
        string='Document',
        compute='_compute_source_document',
        store=True,
        readonly=False,
        precompute=True,
        compute_sudo=False,
        required=True,
    )
    active = fields.Boolean(default=True)
    move_id = fields.Many2one(
        'account.move',
        string='Accounting Entry',
        required=True,
        ondelete='restrict',
        index=True,
    )
    company_id = fields.Many2one(
        related='move_id.company_id',
        store=True,
        precompute=True,
        compute_sudo=False,
        required=True,
        index=True,
    )
    # The document keeps its own copy of the original: deleting the bill's attachment, as the
    # Documents app does when its trash is emptied, only removes the link.
    source_attachment_id = fields.Many2one(
        'ir.attachment',
        string='Existing Attachment',
        ondelete='set null',
    )
    previous_version_id = fields.Many2one('l10n_jp.account.document.version', ondelete='restrict')
    source_file = fields.Binary(
        string='Original File',
        compute='_compute_source_document',
        store=True,
        readonly=False,
        precompute=True,
        compute_sudo=False,
        required=True,
    )
    embedded_mimetype = fields.Char(compute='_compute_embedded_mimetype', store=True, compute_sudo=False)
    source_checksum = fields.Char(
        string='Original SHA-256',
        compute='_compute_source_checksum',
        store=True,
        compute_sudo=False,
    )
    received_at = fields.Datetime(string='Company Receipt Time')
    state = fields.Selection(
        selection=[
            ('uploaded', 'Uploaded'),
            ('prepared', 'Prepared'),
            ('to_send', 'To Send'),
            ('in_progress', 'In Progress'),
            ('done', 'Done'),
            ('error', 'Error'),
            ('unverified', 'Not Verified'),
        ],
        default='uploaded',
        required=True,
        readonly=True,
        copy=False,
    )
    prepared_file = fields.Binary(readonly=True, copy=False)
    prepared_checksum = fields.Char(string='Prepared PDF SHA-256', readonly=True, copy=False)
    last_error = fields.Text(string='Action Required', readonly=True, copy=False)
    retry_at = fields.Datetime(string='Next Retry', readonly=True, copy=False)
    # The prepared PDF with the empty timestamp field: the bytes the token covers, until it is embedded.
    timestamp_revision = fields.Binary(readonly=True, copy=False)
    timestamp_nonce = fields.Char(readonly=True, copy=False)
    timestamp_digest = fields.Char(readonly=True, copy=False)
    timestamp_mode = fields.Selection(
        selection=[('test', 'Test'), ('production', 'Production')],
        readonly=True,
        copy=False,
    )
    timestamp_account_token = fields.Char(readonly=True, copy=False, groups='base.group_system')
    timestamp_file = fields.Binary(string='Timestamped PDF', readonly=True, copy=False)
    timestamp_filename = fields.Char(compute='_compute_timestamp_filename')
    timestamped_at = fields.Datetime(readonly=True, copy=False)
    # The RFC 3161 token received from IAP, kept as a .tsr file an auditor can check with OpenSSL.
    timestamp_token = fields.Binary(string='Timestamp Token', readonly=True, copy=False)
    timestamp_token_filename = fields.Char(compute='_compute_timestamp_filename')
    # What the authority states in the token, shown for audits. The TSA name (it shows the
    # authority is accredited) and the serial number (quoted in an inquiry to the authority)
    # are stored to be searchable; the other details are read from the token when displayed.
    timestamp_tsa_name = fields.Char(string='Timestamp Authority', readonly=True, copy=False)
    timestamp_serial = fields.Char(string='Timestamp Serial Number', readonly=True, copy=False)
    timestamp_policy = fields.Char(compute='_compute_timestamp_details')
    timestamp_hash_algorithm = fields.Char(string='Hash Algorithm', compute='_compute_timestamp_details')
    timestamp_accuracy = fields.Char(string='Accuracy', compute='_compute_timestamp_details')
    timestamp_certificate_subject = fields.Char(string='TSA Certificate', compute='_compute_timestamp_details')
    timestamp_certificate_issuer = fields.Char(string='TSA Certificate Issuer', compute='_compute_timestamp_details')
    timestamp_certificate_serial = fields.Char(string='TSA Certificate Serial Number', compute='_compute_timestamp_details')
    timestamp_valid_from = fields.Datetime(string='TSA Certificate Valid From', compute='_compute_timestamp_details')
    timestamp_valid_until = fields.Datetime(string='TSA Certificate Valid Until', compute='_compute_timestamp_details')

    _source_attachment_uniq = models.Constraint(
        'UNIQUE(source_attachment_id)',
        'This attachment already has a preserved document. Upload a new attachment for a replacement.',
    )

    @api.depends('name')
    def _compute_timestamp_filename(self):
        for document in self:
            stem = split_stem_and_extension(document.name or 'document')[0]
            document.timestamp_filename = stem + '-timestamped.pdf'
            document.timestamp_token_filename = stem + '-timestamp.tsr'

    @api.depends('timestamp_token', 'timestamp_digest', 'timestamp_nonce')
    def _compute_timestamp_details(self):
        for document in self:
            details = {}
            if document.timestamp_token and document.timestamp_digest and document.timestamp_nonce:
                try:
                    details = check_timestamp_token(
                        document.timestamp_token.content, bytes.fromhex(document.timestamp_digest), int(document.timestamp_nonce, 16),
                    )
                except ValueError:
                    pass  # Leave the details empty: Check Integrity reports a token that no longer matches.
            accuracy = details.get('accuracy')
            certificate = details.get('certificate')
            document.timestamp_policy = details.get('policy_oid', False)
            document.timestamp_hash_algorithm = details.get('hash_algorithm', False)
            document.timestamp_accuracy = f'{accuracy.total_seconds():g} s' if accuracy else False
            document.timestamp_certificate_subject = certificate['subject'] if certificate else False
            document.timestamp_certificate_issuer = certificate['issuer'] if certificate else False
            document.timestamp_certificate_serial = _hex_serial(certificate['serial_number']) if certificate else False
            document.timestamp_valid_from = _naive_utc(certificate['valid_from']) if certificate else False
            document.timestamp_valid_until = _naive_utc(certificate['valid_until']) if certificate else False

    @api.depends('source_attachment_id')
    def _compute_source_document(self):
        # Not depending on the attachment's content: editing the attachment later must not change the evidence.
        for document in self:
            if document.source_attachment_id:
                document.name = document.source_attachment_id.name
                document.source_file = BinaryBytes(document.source_attachment_id.raw.content)
            else:
                document.name = document.name or False
                document.source_file = document.source_file or False

    @api.depends('name', 'source_file')
    def _compute_embedded_mimetype(self):
        for document in self:
            mimetype = document.source_attachment_id.mimetype or (document.source_file and document.source_file.mimetype)
            document.embedded_mimetype = _embedded_mimetype(document.name, mimetype)

    @api.depends('source_file')
    def _compute_source_checksum(self):
        for document in self:
            document.source_checksum = BinaryBytes(document.source_file.content).checksum if document.source_file else False

    @api.constrains('move_id', 'company_id', 'source_attachment_id', 'previous_version_id')
    def _check_document_links(self):
        for document in self:
            move = document.move_id
            move.check_access('write')
            if move.company_id.country_id.code != 'JP' or document.company_id != move.company_id:
                raise ValidationError(self.env._('Select an entry belonging to a Japanese company.'))
            attachment = document.source_attachment_id
            if attachment and (attachment.res_model != 'account.move' or attachment.res_id != move.id or attachment.type != 'binary'):
                raise ValidationError(self.env._('Select a binary attachment on this accounting entry.'))
            if document.previous_version_id:
                document.previous_version_id.check_access('read')
                if document.previous_version_id.move_id != move:
                    raise ValidationError(self.env._('The previous version must belong to this entry.'))

    @api.constrains('source_file', 'source_checksum', 'name')
    def _check_source_file(self):
        for document in self:
            if not document.source_file or (not document.embedded_mimetype and document.source_file.mimetype not in PREVIEW_MIMETYPES):
                raise ValidationError(self.env._('Upload a PDF, PNG, JPEG, GIF, XML, EML or HTML file.'))
            if document.source_checksum != BinaryBytes(document.source_file.content).checksum:
                raise ValidationError(self.env._('The original document fingerprint does not match.'))

    @api.model_create_multi
    def create(self, vals_list):
        user_fields = {'name', 'active', 'move_id', 'source_attachment_id', 'previous_version_id', 'source_file', 'received_at'}
        for vals in vals_list:
            if set(vals) - user_fields:
                raise UserError(self.env._('Document preparation fields cannot be supplied manually.'))
            if attachment_id := vals.get('source_attachment_id'):
                attachment = self.env['ir.attachment'].browse(attachment_id)
                attachment.check_access('read')
                vals.update({
                    'name': attachment.name,
                    'source_file': BinaryBytes(attachment.raw.content),
                })
            vals.update({
                'state': 'uploaded',
                'prepared_file': False,
                'prepared_checksum': False,
                'last_error': False,
                'retry_at': False,
            })
        return super().create(vals_list)

    def write(self, vals):
        if any(field_name != 'active' for field_name in vals):
            raise UserError(self.env._('Create a replacement document instead of editing preserved evidence.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_uninstall(self):
        raise UserError(self.env._('Archive the document instead of deleting it.'))

    def action_prepare_document(self):
        self.ensure_one()
        self.check_access('write')
        document = self.try_lock_for_update()
        if not document or document.state not in ('uploaded', 'error') or document.prepared_checksum:
            raise UserError(self.env._('Only a document without a prepared PDF can be prepared or retried.'))
        document._prepare_document()
        return True

    def _check_document_fingerprints(self):
        self.ensure_one()
        source = self.prepared_file or self.source_file
        if (not self.source_file or not source or not self.prepared_checksum
                or BinaryBytes(self.source_file.content).checksum != self.source_checksum
                or BinaryBytes(source.content).checksum != self.prepared_checksum):
            raise ValueError(self.env._('The preserved original or prepared PDF changed.'))
        revision = self.timestamp_revision or self.timestamp_file
        if revision and not revision.content.startswith(source.content):
            raise ValueError(self.env._('The timestamp revision does not contain the preserved prepared PDF.'))

    def _verify_timestamp(self):
        self.ensure_one()
        self._check_document_fingerprints()
        if not self.timestamped_at:
            raise ValueError(self.env._('The recorded timestamp issuance time is missing.'))
        digest, nonce = bytes.fromhex(self.timestamp_digest), int(self.timestamp_nonce, 16)
        not_before = self.create_date.replace(tzinfo=UTC)
        metadata = check_document_timestamp(self.timestamp_file.content, digest, nonce, not_before=not_before)
        if metadata['generated_at'].replace(tzinfo=None, microsecond=0) != self.timestamped_at.replace(microsecond=0):
            raise ValueError(self.env._('The recorded issuance time does not match the timestamp token.'))
        if (self.timestamp_serial and self.timestamp_serial != _hex_serial(metadata['serial_number'])) or (
            self.timestamp_token
            and check_timestamp_token(self.timestamp_token.content, digest, nonce, not_before=not_before) != metadata
        ):
            raise ValueError(self.env._('The stored timestamp token or serial number does not match the timestamped PDF.'))
        return metadata

    def action_check_integrity(self):
        self.ensure_one()
        self.check_access('write')
        document = self.try_lock_for_update()
        if not document or not document.prepared_checksum:
            raise UserError(self.env._('Prepare the PDF before checking its integrity.'))
        if document.timestamp_file:
            try:
                document._verify_timestamp()
            except ValueError as error:
                super(L10nJpAccountDocumentVersion, document).write({'state': 'unverified', 'last_error': str(error)})
                return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                    'title': self.env._('Timestamp Verification Failed'),
                    'message': str(error), 'type': 'danger', 'sticky': True,
                    'next': {'type': 'ir.actions.client', 'tag': 'reload'},
                }}
            super(L10nJpAccountDocumentVersion, document).write({'state': 'done', 'last_error': False})
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                'title': self.env._('Timestamp Verified'),
                'message': self.env._('The timestamped PDF still matches the preserved document and its timestamp request.'),
                'type': 'success',
            }}
        try:
            document._check_document_fingerprints()
        except ValueError:
            error = self.env._('The stored files do not match their recorded fingerprints. Preserve them and investigate before adding a replacement.')
            super(L10nJpAccountDocumentVersion, document).write({'state': 'unverified', 'last_error': error})
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                'title': self.env._('Document Integrity'),
                'message': error, 'type': 'danger', 'sticky': True,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            }}
        if not document.timestamp_nonce:
            super(L10nJpAccountDocumentVersion, document).write({'state': 'prepared', 'last_error': False})
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': self.env._('Document Integrity'),
            'message': self.env._('Stored files match their fingerprints. This is not TSA timestamp verification.'),
            'type': 'success',
            'next': {'type': 'ir.actions.client', 'tag': 'reload'},
        }}

    def action_set_main_document(self):
        self.ensure_one()
        self.check_access('write')
        self.move_id.check_access('write')
        if not self.move_id.is_invoice(include_receipts=True):
            raise UserError(self.env._('Select a bill or invoice for the main document.'))
        attachment = self.source_attachment_id
        if not attachment:
            attachment = self.env['ir.attachment'].create({
                'name': self.name,
                'raw': self.source_file,
                'res_model': 'account.move',
                'res_id': self.move_id.id,
            })
            super().write({'source_attachment_id': attachment.id})
        attachment.check_access('read')
        if not attachment.raw or BinaryBytes(attachment.raw.content).checksum != self.source_checksum:
            raise UserError(self.env._('The original attachment changed after evidence registration.'))
        self.move_id._message_set_main_attachment_id(attachment, force=True)
        return True

    def action_create_replacement(self):
        self.ensure_one()
        self.check_access('read')
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Replace Document'),
            'res_model': self._name,
            'view_mode': 'form',
            'views': [(self.env.ref('l10n_jp_account_timestamp.l10n_jp_account_document_version_view_form_replacement').id, 'form')],
            'target': 'new',
            'context': {'default_move_id': self.move_id.id, 'default_previous_version_id': self.id},
        }

    def _get_pdf_stream(self):
        self.ensure_one()
        if self.embedded_mimetype:
            # The NTA accepts a timestamp on a PDF that carries the unchanged original (e-bookkeeping
            # Q&A, Q63): one blank A4 page (in points) with the original embedded, kept as PDF/A.
            blank = pdf.OdooPdfFileWriter()
            blank.add_blank_page(width=595, height=842)
            blank_stream = BytesIO()
            blank.write(blank_stream)
            writer = pdf.OdooPdfFileWriter()
            writer.clone_reader_document_root(pdf.OdooPdfFileReader(blank_stream))
            writer.add_attachment(self.name, self.source_file.content, subtype=self.embedded_mimetype)
            writer.convert_to_pdfa()
            writer.add_file_metadata(PDFA_3B_METADATA)
            stream = BytesIO()
            writer.write(stream)
            stream.seek(0)
            return stream

        # Convert the preserved bytes: the source attachment may have been edited since.
        attachment = self.env['ir.attachment'].new({
            'name': self.name,
            'raw': self.source_file,
            'mimetype': self.source_file.mimetype,
            'type': 'binary',
        })
        return pdf.to_pdf_stream(attachment)

    def _prepare_document(self):
        self.ensure_one()
        # TODO: scan requirements (200 dpi, colour, paper size) are not checked. Waiting for the PO
        # to decide whether Odoo checks or records them, or leaves them to the customer.
        try:
            self._check_source_file()
            stream = self._get_pdf_stream()
            if stream is None:
                raise ValidationError(self.env._('The document could not be converted to PDF.'))
            with stream:
                if not pdf.PdfFileReader(stream, strict=False).pages:
                    raise ValidationError(self.env._('The prepared PDF must contain at least one page.'))
                prepared_pdf = BinaryBytes(stream.getvalue())
        except (UserError, OSError, ValueError, pdf.PdfReadError) as error:
            super().write({
                'state': 'error',
                'last_error': str(error),
                # Retry I/O failures (an OSError with an errno) in a minute; an undecodable file stays as it is.
                'retry_at': fields.Datetime.add(fields.Datetime.now(), minutes=1) if isinstance(error, OSError) and error.errno else False,
            })
            return
        super().write({
            'state': 'prepared',
            'prepared_file': prepared_pdf if self.embedded_mimetype or self.source_file.mimetype != 'application/pdf' else False,
            'prepared_checksum': prepared_pdf.checksum,
            'last_error': False,
            'retry_at': False,
        })

    def _timestamp_configuration(self):
        # sudo: system parameters, set by administrators in the Accounting settings.
        parameters = self.env['ir.config_parameter'].sudo()
        return {
            'enabled': parameters.get_bool('l10n_jp_account_timestamp.timestamp_enabled'),
            'mode': parameters.get_str('l10n_jp_account_timestamp.timestamp_mode', 'test'),
        }

    def action_queue_timestamp(self):
        # Also a list action, to retry many documents at once: after the monthly limit resets,
        # or after a provider outage.
        self.check_access('write')
        locked = self.try_lock_for_update()
        # Re-read after locking: the cron may have changed a document meanwhile.
        locked.invalidate_recordset()
        documents = locked.filtered(
            lambda document: document.prepared_checksum
            and document.state in ('prepared', 'error') and not document.timestamp_file
        )
        if not documents:
            raise UserError(self.env._('Only documents that need attention can be retried. The others are timestamped automatically.'))
        for document in documents:
            document._queue_timestamp()
        return True

    def _queue_timestamp(self):
        self.ensure_one()
        configuration = self._timestamp_configuration()
        if not all(configuration.values()):
            raise UserError(self.env._('Enable E-Bookkeeping Act timestamps in the Accounting settings.'))
        try:
            self._check_document_fingerprints()
        except ValueError as error:
            raise UserError(self.env._('The prepared document changed. Preserve it and investigate before timestamping.')) from error
        source = self.prepared_file or self.source_file
        if self.timestamp_revision:
            if not self.timestamp_mode:
                raise UserError(self.env._('The existing timestamp request has no mode. Review it before retrying.'))
            # A retry keeps its nonce, PDF revision and account, so IAP finds the same request.
            super().write({'state': 'to_send', 'last_error': False, 'retry_at': False})
            return
        nonce = uuid.uuid4().hex
        prepared = PdfSigner(source.content).write_document_timestamp_placeholder(field_name='Japan timestamp ' + nonce)
        if not prepared:
            raise UserError(self.env._('This PDF cannot contain a document timestamp.'))
        account = self.env['iap.account'].with_company(self.company_id).get('l10n_jp_timestamp_proxy')
        # sudo: timestamp_account_token is restricted to administrators. The account token is
        # kept on the document so that retries reach the same IAP request even if the account changes.
        super(L10nJpAccountDocumentVersion, self.sudo()).write({
            'timestamp_revision': BinaryBytes(bytes(prepared.pdf_data)),
            'timestamp_digest': prepared.digest.hex(),
            'timestamp_nonce': nonce,
            'timestamp_mode': configuration['mode'],
            'timestamp_account_token': account.sudo().account_token,
            'state': 'to_send',
            'last_error': False,
            'retry_at': False,
        })

    def action_retry_timestamp_verification(self):
        self.ensure_one()
        self.check_access('write')
        document = self.try_lock_for_update()
        if not document or document.state != 'unverified' or not document.timestamp_token or document.timestamp_file:
            raise UserError(self.env._('Only a received timestamp awaiting verification can be retried.'))
        super(L10nJpAccountDocumentVersion, document).write({
            'state': 'in_progress', 'last_error': False, 'retry_at': False,
        })
        return True

    def _finalize_timestamp(self):
        self.ensure_one()
        self._check_document_fingerprints()
        # IAP already verified the authority's signature, certificate chain and revocation status;
        # this checks that the token belongs to this revision, then embeds it.
        final_pdf, metadata = complete_document_timestamp(
            self.timestamp_revision.content, self.timestamp_token.content,
            bytes.fromhex(self.timestamp_digest), int(self.timestamp_nonce, 16),
            not_before=self.create_date.replace(tzinfo=UTC),
        )
        certificate = metadata['certificate']
        super(L10nJpAccountDocumentVersion, self.sudo()).write({
            'timestamp_file': BinaryBytes(final_pdf),
            'timestamped_at': metadata['generated_at'].replace(tzinfo=None),
            # The TSA name is optional in a token: then its signer certificate names the authority.
            'timestamp_tsa_name': metadata['tsa_name'] or (certificate and certificate['common_name']) or False,
            'timestamp_serial': _hex_serial(metadata['serial_number']),
            'timestamp_revision': False,
            'timestamp_account_token': False,
            'state': 'done',
            'last_error': False,
            'retry_at': False,
        })

    @api.model
    def _timestamp_error_message(self, code):
        subscription_unverified = self.env._('Odoo could not verify an active subscription for this database. Try again later or contact Odoo support.')
        outcome_unknown = self.env._('The timestamp provider did not confirm the timestamp. Click Retry Timestamp: Odoo sends the same request again and the document still gets a single timestamp.')
        messages = {
            'monthly_limit_reached': self.env._('This database reached its monthly limit of production timestamps. Click Retry Timestamp next month.'),
            'not_enterprise': self.env._('Production timestamps require an active Odoo Enterprise subscription.'),
            'not_prod_env': self.env._('Production timestamps are only available on a production database. Use Test mode on this database.'),
            'dbuuid_not_exist': subscription_unverified,
            'not_active_db': subscription_unverified,
            'error_subscription': subscription_unverified,
            'service_not_configured': self.env._('The timestamp service is not configured for the selected mode. Contact the IAP administrator.'),
            'invalid_service_configuration': self.env._('The timestamp service configuration is invalid. Contact the IAP administrator.'),
            'provider_authentication_failed': self.env._('The timestamp provider rejected the service credentials. Contact the IAP administrator.'),
            'invalid_provider_token': self.env._('Odoo could not verify the timestamp issued by the provider. Click Retry Timestamp later, or contact Odoo support if it happens again.'),
            'provider_outcome_unknown': outcome_unknown,
            'invalid_provider_response': outcome_unknown,
            'interrupted_external_call': outcome_unknown,
            'too_many_requests': self.env._('The IAP request limit was reached. Odoo will check the existing request again.'),
            'iap_outcome_unknown': self.env._('The IAP response was lost. Odoo will check the existing request before retrying.'),
            'invalid_iap_response': self.env._('The IAP response could not be read. Odoo will check the existing request again.'),
        }
        return messages.get(code, self.env._('The timestamp request needs administrator review. Check its service configuration and existing outcome before retrying.'))

    def _process_timestamp(self):
        self.ensure_one()
        # Own cursor: each step is committed before the next IAP call, so a request already
        # sent is never forgotten if the worker stops.
        with self.env.registry.cursor() as cr:
            # Without the cron progress keys, _commit_progress() only commits this cursor and leaves
            # the progress row to the outer cron transaction, which updates it after each document.
            context = {key: value for key, value in self.env.context.items() if key not in ('cron_id', 'ir_cron_progress_id')}
            env = api.Environment(cr, self.env.uid, dict(context, allowed_company_ids=self.company_id.ids))
            document = env[self._name].browse(self.id).try_lock_for_update()
            if not document or document.timestamp_file or (document.retry_at and document.retry_at > fields.Datetime.now()):
                return
            if document.state not in ('prepared', 'to_send', 'in_progress'):
                return
            configuration = document._timestamp_configuration()
            if document.state in ('to_send', 'in_progress') and not document.timestamp_mode and not document.timestamp_token:
                super(L10nJpAccountDocumentVersion, document).write({
                    'state': 'error',
                    'last_error': env._('The existing timestamp request has no mode. Review it before retrying.'),
                    'retry_at': False,
                })
                return
            try:
                if document.state == 'prepared':
                    if not document.active or not configuration['enabled']:
                        return
                    document._queue_timestamp()
                    if not env['ir.cron']._commit_progress():
                        return
                if document.state not in ('to_send', 'in_progress'):
                    return
                if not document.timestamp_token:
                    submitting = document.state == 'to_send'
                    if submitting and (not document.active or not configuration['enabled']):
                        return
                    super(L10nJpAccountDocumentVersion, document).write({
                        'state': 'in_progress',
                        'retry_at': fields.Datetime.add(fields.Datetime.now(), minutes=1),
                    })
                    if not env['ir.cron']._commit_progress():
                        return
                    client = env['iap.account'].with_company(document.company_id)
                    # sudo: timestamp_account_token is restricted to administrators.
                    token = document.sudo().timestamp_account_token
                    if not token:
                        super(L10nJpAccountDocumentVersion, document).write({
                            'state': 'error',
                            'last_error': env._('The timestamp request account identity is missing.'),
                            'retry_at': False,
                        })
                        return
                    if submitting:
                        response = client._l10n_jp_request_timestamp(
                            document.timestamp_digest, document.timestamp_nonce,
                            account_token=token, mode=document.timestamp_mode,
                        )
                    else:
                        response = client._l10n_jp_timestamp_status(document.timestamp_nonce, account_token=token, mode=document.timestamp_mode)
                        if response.get('status') == 'not_found':
                            if not document.active or not configuration['enabled']:
                                # IAP never received it and timestamping is now off (archived
                                # document or disabled setting): wait in To Send instead of polling.
                                super(L10nJpAccountDocumentVersion, document).write({
                                    'state': 'to_send',
                                    'retry_at': False,
                                    'last_error': False,
                                })
                                return
                            # The request never reached IAP: send it again with the same nonce.
                            response = client._l10n_jp_request_timestamp(
                                document.timestamp_digest, document.timestamp_nonce,
                                account_token=token, mode=document.timestamp_mode,
                            )
                    if response.get('status') == 'done':
                        super(L10nJpAccountDocumentVersion, document.sudo()).write({
                            'timestamp_token': BinaryBytes(response['token']),
                            'timestamp_account_token': False,
                        })
                        if not env['ir.cron']._commit_progress():
                            return
                    elif response.get('error'):
                        values = {'last_error': document._timestamp_error_message(response['error'])}
                        if response['error'] not in ('iap_outcome_unknown', 'invalid_iap_response', 'too_many_requests'):
                            values.update({'state': 'error', 'retry_at': False})
                        super(L10nJpAccountDocumentVersion, document).write(values)
                if document.timestamp_token:
                    try:
                        document._finalize_timestamp()
                    except ValueError as error:
                        super(L10nJpAccountDocumentVersion, document).write({
                            'state': 'unverified',
                            'last_error': str(error),
                            'retry_at': False,
                        })
            except (UserError, ValueError) as error:
                super(L10nJpAccountDocumentVersion, document).write({'state': 'error', 'last_error': str(error), 'retry_at': False})

    @api.model
    def _cron_process_document_timestamps(self):
        configuration = self._timestamp_configuration()
        domain = fields.Domain('state', '=', 'in_progress')
        if configuration['enabled']:
            domain |= fields.Domain('active', '=', True) & fields.Domain('state', 'in', ['prepared', 'to_send'])
        domain &= fields.Domain('retry_at', '=', False) | fields.Domain('retry_at', '<=', fields.Datetime.now())
        cron = self.env['ir.cron']
        if not cron._commit_progress(remaining=self.with_context(active_test=False).search_count(domain)):
            return
        for document in self.with_context(active_test=False).search(domain, order='create_date, id', limit=20):
            document._process_timestamp()
            if not cron._commit_progress(1):
                break

    @api.model
    def _cron_prepare_documents(self):
        """Convert new documents to PDF and retry the I/O failures that are due.

        Timestamps are requested by :meth:`_cron_process_document_timestamps`.
        """
        domain = fields.Domain('active', '=', True) & (
            fields.Domain('state', '=', 'uploaded')
            | (
                fields.Domain('state', '=', 'error')
                & fields.Domain('retry_at', '!=', False)
                & fields.Domain('retry_at', '<=', fields.Datetime.now())
            )
        )
        if self.env.context.get('cron_id'):
            self.env['ir.cron']._commit_progress(remaining=self.search_count(domain))
        documents = self.search(
            domain,
            limit=20,
            order='retry_at ASC NULLS FIRST, create_date, id',
        )
        for document in documents:
            document = document.try_lock_for_update().filtered_domain(domain)
            if document:
                document._prepare_document()
                if self.env.context.get('cron_id') and not self.env['ir.cron']._commit_progress(1):
                    break
