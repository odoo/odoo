from markupsafe import Markup

from odoo import fields, models
from odoo.exceptions import UserError


class L10nPtReprintReason(models.TransientModel):
    """PT certification requires the reason of a reprint to be recorded: it goes in the document's chatter."""
    _name = 'l10n_pt.reprint.reason'
    _description = 'Reprint Reason Wizard'

    reason = fields.Char(string='Reason for reprinting the document', required=True)

    def _l10n_pt_reprint_models(self):
        """The models of the documents the wizard is opened for."""
        return {'account.move', 'account.payment', 'account.move.send.wizard'}

    def _get_report_action(self, model, documents):
        """The action that prints ``documents``, resumed once the reason is given."""
        documents = documents.with_context(l10n_pt_has_reprint_reason=True)
        if model == 'account.payment':
            return self.env.ref('account.action_report_payment_receipt').report_action(documents)
        if model == 'account.move.send.wizard':
            return documents.action_send_and_print()
        return documents.action_print_pdf()

    def action_log_and_print(self):
        active_ids = self.env.context.get('active_ids')
        model = self.env.context.get('active_model')
        # The model comes from the client's context: only those this wizard prints are accepted.
        if model not in self._l10n_pt_reprint_models():
            raise UserError(self.env._("These documents cannot be printed from here."))
        documents = self.env[model].browse(active_ids)

        if model == 'account.move.send.wizard':
            # The send wizard resumes the print, but the reason is posted on its invoices.
            wizard = documents
            documents = documents.move_id
        else:
            wizard = None

        # Of several documents printed at once, only the reprints get the reason.
        for document in documents.filtered(lambda d: d.l10n_pt_print_version):
            document.message_post(body=Markup("%s<br/>%s") % (
                self.env._("Reason for reprinting document %(name)s:", name=document.name),
                self.reason,
            ))

        report_action = self._get_report_action(model, wizard or documents)
        report_action['close_on_report_download'] = True
        return report_action
