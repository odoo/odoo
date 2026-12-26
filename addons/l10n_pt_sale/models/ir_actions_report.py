from odoo import models

SALE_ORDER_TEMPLATES = ('sale.report_saleorder', 'sale.report_saleorder_raw')


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _l10n_pt_sale_report_compliance(self, report_ref, res_ids):
        if self._is_sale_order_report(report_ref):
            # By each order's company, not the active one. An order without document type, cancelled before it
            # was issued, prints as in any other country.
            orders = self.env['sale.order'].browse(res_ids).filtered(
                lambda o: o.country_code == 'PT' and o.l10n_pt_document_type,
            )
            orders._l10n_pt_issue()
            for order in orders:
                order._l10n_pt_verify_prerequisites_qr_code()

    def _render_qweb_pdf_prepare_streams(self, report_ref, data, res_ids=None):
        self._l10n_pt_sale_report_compliance(report_ref, res_ids)
        return super()._render_qweb_pdf_prepare_streams(report_ref, data, res_ids)

    def _render_qweb_html(self, report_ref, docids, data=None):
        # The portal's HTML view shows the issued order.
        self._l10n_pt_sale_report_compliance(report_ref, docids)
        return super()._render_qweb_html(report_ref, docids, data=data)

    def _l10n_pt_templates_with_print_version(self):
        return super()._l10n_pt_templates_with_print_version() + list(SALE_ORDER_TEMPLATES)

    def _render_template(self, template, values=None):
        # Keep a PT order's print under one template in `l10n_pt.attachment`, whichever renders it.
        if template in SALE_ORDER_TEMPLATES and any(
            order.country_code == 'PT' for order in (values or {}).get('docs') or ()
        ):
            template = SALE_ORDER_TEMPLATES[0]
        return super()._render_template(template, values)
