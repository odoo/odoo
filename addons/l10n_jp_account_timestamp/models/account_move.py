from odoo import api, fields, models
from odoo.exceptions import UserError

from .ir_attachment import _embedded_mimetype


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_jp_document_version_ids = fields.One2many(
        'l10n_jp.account.document.version',
        'move_id',
        string='Timestamped Documents',
        groups='account.group_account_invoice,account.group_account_readonly',
    )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_l10n_jp_evidence(self):
        # Received evidence is kept, even on an entry created by mistake. Without this, the
        # database refuses the deletion with a technical error (ondelete='restrict').
        # sudo: archived documents count too, whatever the user's access to them.
        if self.env['l10n_jp.account.document.version'].sudo().with_context(active_test=False).search_count(
            [('move_id', 'in', self.ids)], limit=1,
        ):
            raise UserError(self.env._(
                'This entry holds e-bookkeeping evidence, which must be kept. Cancel the entry instead of deleting it.'
            ))

    def _should_attach_to_record(self, attachment):
        # Keep these electronic originals on Japanese bills when posted in the chatter or by email.
        return super()._should_attach_to_record(attachment) or bool(
            attachment and not attachment.res_field and self.company_id.country_id.code == 'JP'
            and _embedded_mimetype(attachment.name, attachment.mimetype)
        )

    def _extend_with_attachments(self, files_data, new=False):
        self.ensure_one()
        # The importer links the files to the bill before this hook. Register them before the
        # decoders run, as a decoder may change an attachment: the evidence is the file as received.
        attachments = self._from_files_data(files_data).filtered(
            lambda attachment: attachment.res_model == self._name and attachment.res_id == self.id
        )
        # An email notes its unsupported files once, after the post (_message_post_after_hook).
        from_email = self.env.context.get('l10n_jp_from_email', False)
        attachments._l10n_jp_register_documents(from_email=from_email, notify_unsupported=not from_email)
        return super()._extend_with_attachments(files_data, new=new)

    def _message_post_after_hook(self, new_message):
        if new_message.message_type != 'email':
            return super()._message_post_after_hook(new_message)
        # Read before the hook, which may split them over new bills.
        attachments = new_message.attachment_ids
        # A bill created from an email decodes its files inside this hook: flag them as emailed.
        res = super(AccountMove, self.with_context(l10n_jp_from_email=True))._message_post_after_hook(new_message)
        # Email attachments do not reach the upload hook, and an existing bill does not always
        # decode them: register them here. Files the decoder hook registered only get their note.
        attachments.filtered(
            lambda attachment: attachment.res_model == self._name
        )._l10n_jp_register_documents(from_email=True)
        return res

    def action_l10n_jp_attach_documents(self, attachment_ids=None):
        """Called by the Attach Document button to reload the entry: the upload route has
        already registered its files (``ir.attachment._post_add_create``)."""
        return True
