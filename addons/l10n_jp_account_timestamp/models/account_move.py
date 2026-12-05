from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_jp_document_version_ids = fields.One2many(
        'l10n_jp.account.document.version',
        'move_id',
        string='Timestamped Documents',
        groups='account.group_account_invoice,account.group_account_readonly',
    )

    def _extend_with_attachments(self, files_data, new=False):
        self.ensure_one()
        # The bill-upload importer links files before calling this decoder hook.
        # Preserve original bytes before a decoder can transform the attachments.
        attachments = self._from_files_data(files_data).filtered(
            lambda attachment: attachment.res_model == self._name and attachment.res_id == self.id
        )
        attachments._l10n_jp_register_documents(from_email=self.env.context.get('l10n_jp_from_email', False))
        return super()._extend_with_attachments(files_data, new=new)

    def _message_post_after_hook(self, new_message):
        from_email = new_message.message_type == 'email'
        # A bill created from an email decodes its files inside this hook.
        res = super(AccountMove, self.with_context(l10n_jp_from_email=from_email))._message_post_after_hook(new_message)
        if from_email:
            # Incoming email attachments skip both the upload hook and, when OdooBot
            # processes them on an existing bill, the decoder hook above.
            new_message.attachment_ids.filtered(
                lambda attachment: attachment.res_model == self._name and attachment.res_id in self.ids
            )._l10n_jp_register_documents(from_email=True)
        return res

    def action_l10n_jp_attach_documents(self, attachment_ids=None):
        """Called by the Attach Document button once its files are attached to this entry."""
        self.ensure_one()
        self.check_access('write')
        # The upload route already registers them and notes unsupported files; this only
        # covers a file it skipped.
        self.env['ir.attachment'].browse(attachment_ids or []).filtered(
            lambda attachment: attachment.res_model == self._name and attachment.res_id == self.id,
        )._l10n_jp_register_documents(notify_unsupported=False)
        return True
