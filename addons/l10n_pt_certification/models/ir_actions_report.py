from odoo import models
from odoo.exceptions import UserError

from odoo.addons.l10n_pt_certification.const import PT_CERTIFICATION_NUMBER


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _pre_render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        # As core, accept a single id.
        if isinstance(res_ids, int):
            res_ids = [res_ids]
        if res_ids and len(res_ids) > 1:
            # Mixing PT and non-PT companies in one print may leave out template elements.
            report = self._get_report(report_ref)
            individual_company_reports = self._l10n_pt_templates_with_print_version()
            # Rendered as separate documents: no such issue.
            individual_company_reports.remove('account.report_invoice_with_payments')
            if report.report_name in individual_company_reports:
                companies = self.env[report.model].browse(res_ids).company_id
                pt_companies = companies.filtered(lambda c: c.country_code == 'PT')
                if pt_companies and pt_companies != companies:
                    raise UserError(self.env._("It is not possible to print documents with the template %s for Portuguese and "
                                               "non-Portuguese companies at the same time.", report.name))
        # Every print goes through here, an HTML preview does not: only a print counts as "Original" or "2ª Via".
        return super(IrActionsReport, self.with_context(l10n_pt_print=True))._pre_render_qweb_pdf(
            report_ref, res_ids=res_ids, data=data,
        )

    def _l10n_pt_invoice_report_compliance(self, report_ref, res_ids, data=None):
        """Rendering any invoice report (a partner's, a Studio copy) issues the invoices; a pro-forma does not."""
        if not self._is_invoice_report(report_ref):
            return
        invoices = self.env['account.move'].browse(res_ids)
        if (data or {}).get('proforma') or self.env.context.get('proforma_invoice'):
            # Those already issued are rendered as the invoice they are, see `_get_rendering_context`.
            invoices = invoices._l10n_pt_issued()
        invoices._l10n_pt_issue()
        for invoice in invoices:
            invoice._l10n_pt_verify_prerequisites_qr_code()

    def _l10n_pt_payment_receipt_compliance(self, report_ref, res_ids):
        """
        Refuse to print a receipt (RG) that is not issued: a document may not be printed before its completion (Despacho
        8632/2014 1.10), and its first print is kept as its Original. An invoice-receipt (FR) is the receipt of its
        payment, which has none to print.
        """
        if self._get_report(report_ref).report_name != 'account.report_payment_receipt':
            return
        unnumbered = self.env['account.payment'].browse(res_ids).filtered(
            lambda p: p.country_code == 'PT' and not p.l10n_pt_document_number,
        )
        if not_issued := unnumbered.filtered(lambda p: p._l10n_pt_country_ok()):
            raise UserError(self.env._(
                "A receipt can only be printed once it is issued, when its payment is confirmed: %(payments)s.",
                payments=not_issued.mapped('display_name'),
            ))
        payments = unnumbered.filtered(lambda p: p.l10n_pt_receipted_by_invoice or p._l10n_pt_pays_invoice_receipt())
        if payments and not payments.invoice_ids:
            raise UserError(self.env._(
                "This payment has no receipt of its own: the invoices handed out for it are its receipt.",
            ))
        if payments:
            raise UserError(self.env._(
                "An invoice-receipt is the receipt of its payment: print %(invoices)s instead.",
                invoices=payments.invoice_ids.mapped('name'),
            ))

    def _l10n_pt_hash_integrity_report_compliance(self, report_ref):
        """Sign the invoices still missing a hash before core checks them; the report's docids are companies."""
        if self._get_report(report_ref).report_name == 'account.report_hash_integrity':
            self.env['account.move']._l10n_pt_compute_missing_hashes()

    def _render_qweb_pdf_prepare_streams(self, report_ref, data, res_ids=None):
        self._l10n_pt_hash_integrity_report_compliance(report_ref)
        self._l10n_pt_invoice_report_compliance(report_ref, res_ids, data)
        self._l10n_pt_payment_receipt_compliance(report_ref, res_ids)
        return super()._render_qweb_pdf_prepare_streams(report_ref, data, res_ids)

    def _render_qweb_html(self, report_ref, docids, data=None):
        self._l10n_pt_hash_integrity_report_compliance(report_ref)
        self._l10n_pt_invoice_report_compliance(report_ref, docids, data)
        self._l10n_pt_payment_receipt_compliance(report_ref, docids)
        return super()._render_qweb_html(report_ref, docids, data=data)

    def _get_rendering_context(self, report, docids, data):
        data = super()._get_rendering_context(report, docids, data)
        data['l10n_pt_certification_number'] = PT_CERTIFICATION_NUMBER
        if data.get('proforma') and self._is_invoice_report(report):
            # Core falls back on a pro-forma for an invoice without a stored PDF (portal, failed sending). Once issued,
            # a PT invoice is the legal document: it must not say that it does not serve as an invoice.
            invoices = self.env['account.move'].browse(docids)
            if invoices and invoices == invoices._l10n_pt_issued():
                data['proforma'] = False
        return data

    def _render_template(self, template, values=None):
        """
        EXTENDS base. PT documents go through `l10n_pt.attachment`, which keeps their first print: a reprint must say it
        is one and keep the original content, whatever changed since. A pro-forma is not a print of the document: it is
        neither stored nor counted as one.
        """
        docs = (values or {}).get('docs')
        if (
                not self.env.context.get('l10n_pt_ignore_versioning')
                and not (values or {}).get('proforma')
                and template in self._l10n_pt_templates_with_print_version()
                and docs and docs.filtered(lambda d: d._l10n_pt_country_ok())
        ):
            htmls = []
            for doc in docs:
                # One by one: each PT document has its own stored print and version. Received documents (vendor bills,
                # outbound payments) print as they are.
                values['docs'] = doc
                values['doc_ids'] = doc.ids
                if doc._l10n_pt_country_ok():
                    html = self.env['l10n_pt.attachment']._l10n_pt_get_report_html(doc, template, values)
                else:
                    html = super()._render_template(template, values)
                htmls.append(html)
            return b''.join(htmls)
        return super()._render_template(template, values)

    def _l10n_pt_templates_with_print_version(self):
        """The templates showing the print version of Portuguese documents."""
        return ['account.report_invoice', 'account.report_invoice_with_payments', 'account.report_payment_receipt']
