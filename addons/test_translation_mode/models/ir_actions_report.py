from typing import Literal

from odoo import api, models
from odoo.tools.safe_eval import safe_eval, time

from odoo.addons.test_translation_mode.tools.mode import (
    MARKING_CONTEXT_KEY,
    in_translate_mode,
    with_marking,
    without_markers,
)
from odoo.addons.test_translation_mode.tools.record_terms import mark_record_value


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _without_marking(self):
        """Return the reports without the marking context key, for documents leaving Odoo.

        ``without_markers`` stops the marking of translations and field values. The views, templates and
        field descriptions are cached under the marking context key, so they need it off too.
        """
        return self.with_context(**{MARKING_CONTEXT_KEY: False})

    def _render_qweb_html(self, report_ref, docids, data=None):
        # The HTML version of reports, shown in the web client in translate mode (see report_handler.js),
        # is marked like the pages of the website.
        if (data or {}).get('report_type', 'html') == 'html':
            return super(IrActionsReport, with_marking(self))._render_qweb_html(report_ref, docids, data=data)
        # Rendered for a PDF or text document, e.g. by Studio's report editor.
        with without_markers():
            return super(IrActionsReport, self._without_marking())._render_qweb_html(report_ref, docids, data=data)

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        # PDF documents leave Odoo (downloads, emails, attachments), so they are never marked, even in translate mode.
        with without_markers():
            return super(IrActionsReport, self._without_marking())._render_qweb_pdf(
                report_ref, res_ids=res_ids, data=data,
            )

    def _pre_render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        # The same, as some code calls it directly, e.g. l10n_ar_stock.
        with without_markers():
            return super(IrActionsReport, self._without_marking())._pre_render_qweb_pdf(
                report_ref, res_ids=res_ids, data=data,
            )

    def _render_qweb_text(self, report_ref, docids, data=None):
        # Text documents leave Odoo too.
        with without_markers():
            return super(IrActionsReport, self._without_marking())._render_qweb_text(report_ref, docids, data=data)

    @api.model
    @api.readonly
    def get_translate_mode_file_name(self, report_name: str, res_ids: list[int]) -> str | Literal[False]:
        """Return the name of the PDF file of a report printed for ``res_ids``, as when downloading it.

        In translate mode, it is marked with the term it is translated from, the expression of print_report_name
        (see ``report_download``).

        :return: the file name, or False when the report names its files after the report itself
            (no print_report_name, or several records)
        """
        report = self._get_report_from_name(report_name)
        if not report or len(res_ids) != 1:
            return False
        # Without markers, so that only the whole name is marked, with its expression.
        # The values in it (e.g. object.name) are not.
        with without_markers():
            expression = report.print_report_name
            if not expression:
                return False
            record = self.env[report.model].browse(res_ids)
            # As in report_download, which renders the report first: only for records the user can read.
            record.check_access('read')
            file_name = f"{safe_eval(expression, {'object': record, 'time': time})}.pdf"
        if not in_translate_mode():
            return file_name
        return mark_record_value(report._fields['print_report_name'], report, file_name)
