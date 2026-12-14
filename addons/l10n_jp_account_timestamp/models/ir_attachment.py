import logging

from psycopg2.errors import UniqueViolation

from odoo import models
from odoo.exceptions import ConcurrencyError, ValidationError

_logger = logging.getLogger(__name__)

SUPPORTED_MIMETYPES = ('application/pdf', 'image/png', 'image/jpeg', 'image/gif')


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def _post_add_create(self, **kwargs):
        super()._post_add_create(**kwargs)
        self._l10n_jp_register_documents()

    def _l10n_jp_register_documents(self, from_email=False, notify_unsupported=True):
        # Incoming email runs as OdooBot; only that path registers with elevated rights.
        # Anyone else needs Accounting rights.
        system_import = from_email and self.env.user._is_superuser()
        if not system_import and not self.env.user.has_group('account.group_account_invoice'):
            return
        # The upload controller uses sudo; preserve evidence with the uploader's rights.
        candidates = self.sudo(system_import).filtered(
            lambda attachment: attachment.res_model == 'account.move' and attachment.res_id
            and attachment.type == 'binary' and not attachment.res_field
        )
        # TODO: Electronic originals can also be XML, HTML or CSV, which cannot hold an
        # embedded PDF timestamp. Waiting for the PO's list of file types.
        attachments = candidates.filtered(lambda attachment: attachment.mimetype in SUPPORTED_MIMETYPES)
        if notify_unsupported:
            (candidates - attachments)._l10n_jp_notify_unsupported_documents()
        version = self.env['l10n_jp.account.document.version'].sudo(system_import).with_context(active_test=False)
        preserved = version.search([('source_attachment_id', 'in', attachments.ids)]).source_attachment_id
        # The PO counts every file attached to a bill: scans, bulk uploads, emails and
        # electronic originals alike. Historical backfill stays out of scope for now.
        for attachment in attachments - preserved:
            move = self.env['account.move'].sudo(system_import).browse(attachment.res_id)
            if move.company_id.country_id.code != 'JP' or not move.has_access('write'):
                continue
            try:
                with self.env.cr.savepoint():
                    version.create({'move_id': move.id, 'source_attachment_id': attachment.id})
            except UniqueViolation as error:
                if error.diag.constraint_name != version._source_attachment_uniq.full_name(version):
                    raise
                # Retry with a fresh transaction snapshot to see the winner's evidence.
                raise ConcurrencyError('Concurrent Japan document registration') from error
            except ValidationError as error:
                # Keep the native upload even when its bytes cannot be timestamped.
                _logger.warning('Could not register e-bookkeeping evidence for attachment %s', attachment.id)
                move.message_post(
                    body=self.env._(
                        'The uploaded file "%(name)s" could not be registered as e-bookkeeping evidence: %(error)s. '
                        'The attachment was kept. Review it and upload a corrected file.',
                        name=attachment.name,
                        error=str(error),
                    ),
                    subtype_xmlid='mail.mt_note',
                )

    def _l10n_jp_notify_unsupported_documents(self):
        if not self or not self.env['l10n_jp.account.document.version']._timestamp_configuration()['enabled']:
            return
        # An incoming email registers its files twice in one transaction: once when the
        # bill decodes them, once after the post. Note each file once.
        noted = self.env.cr.cache.setdefault('l10n_jp_account_timestamp.unsupported_noted', set())
        for attachment in self:
            move = self.env['account.move'].browse(attachment.res_id)
            if attachment.id in noted or move.company_id.country_id.code != 'JP' or not move.has_access('write'):
                continue
            noted.add(attachment.id)
            move.message_post(
                body=self.env._(
                    'The file "%(name)s" is not timestamped: only PDF, PNG, JPEG and GIF files are supported '
                    'for Electronic Bookkeeping Act timestamps. The attachment was kept.',
                    name=attachment.name,
                ),
                subtype_xmlid='mail.mt_note',
            )
