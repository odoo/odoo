from odoo import fields, models
from odoo.exceptions import UserError


class L10nPtCancelWizard(models.TransientModel):
    _name = "l10n_pt.cancel"
    _description = "Wizard to allow the cancellation of documents"

    l10n_pt_cancel_reason = fields.Char(
        string="Cancel Reason",
        required=True,
        help="Reason to cancel this document.",
    )

    def button_cancel(self):
        self.ensure_one()
        model = self.env.context.get('active_model')
        signed_models = self.env.registry.descendants(['l10n_pt.hashed.document.mixin'], '_inherit')
        if model not in {'account.move', 'account.payment', *signed_models}:
            raise UserError(self.env._("Only invoices and receipts can be cancelled with this wizard."))
        documents = self.env[model].browse(self.env.context.get('active_ids'))
        # An annulled document keeps the reason it was annulled for.
        to_annul = documents.filtered(lambda document: not document.l10n_pt_cancel_date)
        reason = self.l10n_pt_cancel_reason.strip()
        if model in signed_models:
            # The reason comes first: without one, these models refuse to annul an issued document.
            to_annul._l10n_pt_documents_to_annul()._l10n_pt_unlocked().l10n_pt_cancel_reason = reason
            return documents.action_cancel()
        res = documents.button_cancel() if model == 'account.move' else documents.action_cancel()
        to_annul._l10n_pt_unlocked().l10n_pt_cancel_reason = reason
        return res
