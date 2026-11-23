import logging
import mimetypes

from psycopg2.errors import UniqueViolation

from odoo import api, models
from odoo.exceptions import ConcurrencyError, UserError, ValidationError

_logger = logging.getLogger(__name__)

PREVIEW_MIMETYPES = ('application/pdf', 'image/png', 'image/jpeg', 'image/gif')
EMBEDDED_MIMETYPES = ('application/xml', 'text/xml', 'message/rfc822', 'text/html')


def _embedded_mimetype(name, mimetype):
    # Odoo can serve XML and HTML as plain text. Use the filename for ambiguous
    # types when embedding the original, without changing how Odoo serves it.
    if mimetype not in EMBEDDED_MIMETYPES and mimetype not in ('text/plain', 'application/octet-stream', '', False):
        return False
    named_type = mimetypes.guess_type(name or '')[0]
    if named_type in EMBEDDED_MIMETYPES:
        return named_type
    return mimetype if mimetype in EMBEDDED_MIMETYPES else False


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    def write(self, vals):
        self._l10n_jp_check_evidence_change()
        res = super().write(vals)
        if 'res_model' in vals or 'res_id' in vals:
            # A file moved onto a bill is evidence too, e.g. a new version uploaded in the Documents app.
            self._l10n_jp_register_documents(notify_unsupported=False)
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_jp_evidence(self):
        self._l10n_jp_check_evidence_change()

    def _l10n_jp_check_evidence_change(self):
        # The files of a timestamped document are field attachments, which anyone allowed to edit
        # the document could otherwise change or delete directly. The document's own fields write
        # them as superuser; administrators keep access for storage maintenance (force_storage).
        if self.env.su or self.env.user._is_system():
            return
        if any(attachment.res_model == 'l10n_jp.account.document.version' and attachment.res_field for attachment in self.sudo()):
            raise UserError(self.env._('The files of a timestamped document cannot be changed or deleted.'))

    def _post_add_create(self, **kwargs):
        super()._post_add_create(**kwargs)
        self._l10n_jp_register_documents()

    def _l10n_jp_register_documents(self, from_email=False, notify_unsupported=True):
        # Incoming emails are processed as OdooBot (superuser): only they register with elevated
        # rights. Other users need Accounting rights.
        system_import = from_email and self.env.user._is_superuser()
        if not system_import and not self.env.user.has_group('account.group_account_invoice'):
            return
        # Callers may pass attachments the user cannot read (modules move attachments in sudo): select
        # them in sudo, then register with the user's own rights, which are checked on each bill below.
        candidates = self.sudo().filtered(
            lambda attachment: attachment.res_model == 'account.move' and attachment.res_id
            and attachment.type == 'binary' and not attachment.res_field
        )
        attachments = candidates.filtered(
            lambda attachment: attachment.mimetype in PREVIEW_MIMETYPES or _embedded_mimetype(attachment.name, attachment.mimetype)
        )
        if notify_unsupported:
            (candidates - attachments).sudo(system_import)._l10n_jp_notify_unsupported_documents()
        attachments = attachments.sudo(system_import)
        version = self.env['l10n_jp.account.document.version'].sudo(system_import).with_context(active_test=False)
        preserved = version.search([('source_attachment_id', 'in', attachments.ids)]).source_attachment_id
        # Every supported file attached to a Japanese bill is evidence: scans, uploads and emailed
        # originals alike. Files attached before installation are not registered.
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
                # Another transaction registered this attachment at the same time: retrying the
                # request then finds its document.
                raise ConcurrencyError('Concurrent Japan document registration') from error
            except ValidationError as error:
                # Keep the attachment on the bill and say why it is not evidence.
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
        for attachment in self:
            move = self.env['account.move'].browse(attachment.res_id)
            if move.company_id.country_id.code != 'JP' or not move.has_access('write'):
                continue
            move.message_post(
                body=self.env._(
                    'The file "%(name)s" is not timestamped: only PDF, PNG, JPEG, GIF, XML, EML and HTML files are supported '
                    'for Electronic Bookkeeping Act timestamps. The attachment was kept.',
                    name=attachment.name,
                ),
                subtype_xmlid='mail.mt_note',
            )
