from odoo import models


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def get_valid_action_reports(self, model, record_ids):
        # EXTENDS base
        # Debit notes are customer invoices for the domain of the commercial invoice, but they already print the standard
        # invoice: the Print menu only shows it when a record is a Mushak invoice.
        valid_report_ids = super().get_valid_action_reports(model, record_ids)
        commercial_report = self.env.ref('l10n_bd.action_report_commercial_invoice', raise_if_not_found=False)
        if (
            commercial_report
            and commercial_report.id in valid_report_ids
            and not any(move._l10n_bd_is_mushak_invoice() for move in self.env[model].browse(record_ids))
        ):
            valid_report_ids.remove(commercial_report.id)
        return valid_report_ids
