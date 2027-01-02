from odoo import models


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _render_qweb_pdf_prepare_streams(self, report_ref, data, res_ids=None):
        if self._get_report(report_ref).report_name == 'stock.report_deliveryslip':
            # By each transfer's company, not the active one. A transfer that is no transport document prints as usual.
            pickings = self.env['stock.picking'].browse(res_ids).filtered(
                lambda p: p.country_code == 'PT' and p.l10n_pt_document_type,
            )
            if pickings:
                # Signs the issued transfers, or refuses to print them unsigned.
                pickings._l10n_pt_check_printable()
                for picking in pickings.filtered('l10n_pt_document_number'):
                    picking._l10n_pt_verify_prerequisites_qr_code()
        return super()._render_qweb_pdf_prepare_streams(report_ref, data, res_ids)

    def _render_qweb_html(self, report_ref, docids, data=None):
        # An HTML render does not go through `_render_qweb_pdf_prepare_streams`, which signs a PDF's transfers.
        if self._get_report(report_ref).report_name == 'stock.report_deliveryslip':
            self.env['stock.picking'].browse(docids).filtered(lambda p: p.country_code == 'PT')._l10n_pt_sign_unsigned()
        return super()._render_qweb_html(report_ref, docids, data=data)

    def _l10n_pt_templates_with_print_version(self):
        return super()._l10n_pt_templates_with_print_version() + ['stock.report_deliveryslip']
