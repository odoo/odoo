import base64

from psycopg2.errors import UniqueViolation

from odoo import fields, models
from odoo.exceptions import ConcurrencyError

# Exactly as `report_template.xml` renders them: a stored print is relabelled by replacing them.
PRINT_VERSION_ORIGINAL = '<span id="l10n_pt_print_version">Original</span>'
PRINT_VERSION_REPRINT = '<span id="l10n_pt_print_version">2ª Via</span>'
CANCELLED_MARK = '<span id="l10n_pt_cancelled" class="text-danger"> - Documento Cancelado</span>'


class L10nPtAttachment(models.Model):
    """The first prints of Portuguese documents, which their reprints serve again."""
    _name = 'l10n_pt.attachment'
    _description = "Report Binaries for Portugal"
    _check_company_auto = True

    res_model = fields.Char(string="Model", required=True)
    res_id = fields.Many2oneReference(string="Record id", model_field='res_model', required=True)
    company_id = fields.Many2one('res.company', 'Company', readonly=True)
    report_name = fields.Char(string="Report", required=True)
    report_binary = fields.Binary(string="File Binary", required=True)

    _report_res_id_uniq = models.Constraint(
        'unique(res_model, res_id, report_name)',
        "This report already exists for this record and model.",
    )

    def _l10n_pt_get_report_html(self, doc, template, values):
        """
        The report of a PT document, as it was first printed.

        A reprint keeps the content of the original and says it is not one (Despacho 8632/2014 2.2.15). The version is
        per document, not per report: its first print is the "Original", any later one a "2ª Via", marked once the
        document is cancelled (FAQ 2764). An HTML preview (no ``l10n_pt_print``) is not a print: it stores nothing.
        """
        is_print = self.env.context.get('l10n_pt_print')
        # sudo: access to the document was already checked, and its stored print must be found whichever companies are
        # active (a cron, a branch), or the first print would collide on `_report_res_id_uniq`.
        attachment_sudo = self.sudo()
        attachment = attachment_sudo.search([
            ('res_id', '=', doc.id),
            ('res_model', '=', values['doc_model']),
            ('report_name', '=', template),
        ])
        if attachment:
            html = base64.b64decode(attachment.report_binary).decode()
        else:
            html = self.env['ir.actions.report'].with_context(l10n_pt_ignore_versioning=True)._render_template(template, values).decode()
            if is_print:
                try:
                    with self.env.cr.savepoint():
                        attachment_sudo.create({
                            'res_id': doc.id,
                            'res_model': values['doc_model'],
                            'report_name': template,
                            'company_id': doc.company_id.id,
                            'report_binary': base64.b64encode(html.encode()),
                        })
                except UniqueViolation as e:
                    # A concurrent first print was committed after this transaction's snapshot. Retrying the request
                    # sees it and renders a reprint.
                    raise ConcurrencyError(
                        f"Concurrent first print of {template} for {values['doc_model']}({doc.id})",
                    ) from e
        # The stored report always reads "Original": relabel it for this print.
        if doc._l10n_pt_is_cancelled() and 'id="l10n_pt_cancelled"' not in html:
            html = html.replace(PRINT_VERSION_ORIGINAL, PRINT_VERSION_ORIGINAL + CANCELLED_MARK)
        if doc.l10n_pt_print_version:
            html = html.replace(PRINT_VERSION_ORIGINAL, PRINT_VERSION_REPRINT)
        elif is_print and (labels := doc._l10n_pt_get_first_print_copy_labels()) != ['Original']:
            # Several copies, e.g. the three exemplars of a transport document.
            html = ''.join(
                html.replace(PRINT_VERSION_ORIGINAL, f'<span id="l10n_pt_print_version">{label}</span>')
                for label in labels
            )
        if is_print:
            doc._l10n_pt_update_print_version()
        return html.encode()
