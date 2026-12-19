from odoo import models


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report = self._get_report(report_ref)
        if report.model == "sale.order" and res_ids:
            orders = self.env["sale.order"].browse(res_ids).exists()
            orders._check_discount_approval_before_customer_action()
        return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)
