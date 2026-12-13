from odoo import api, models, _
from odoo.exceptions import AccessError


class NativeReportLayout(models.Model):
    _inherit = 'ir.actions.report'

    def _get_layout(self):
        # Exact report identity, never a caller-supplied context switch. Keep
        # native report preparation/rendering with a self-contained layout so
        # changing web assets cannot change approved legal content or styling.
        if len(self) == 1 and self.report_name == 'mg_maritime_documents.document_pdf':
            return self.env.ref('mg_maritime_documents.artifact_layout')
        return super()._get_layout()


class DocumentReport(models.AbstractModel):
    _name = 'report.mg_maritime_documents.document_pdf'
    _description = 'One-time Native Controlled Document Renderer'

    @api.model
    def _get_report_values(self, docids, data=None):
        documents = self.env['mg.maritime.document'].browse(docids).exists()
        documents.check_access('read')
        if not documents or any(not d.rendering or d.state != 'approved' for d in documents):
            raise AccessError(_('Download the stored issued artifact; fresh rendering is restricted to native issuance.'))
        for document in documents:
            document._require_approved()
            if self.env.user not in document.type_id.issuer_ids or self.env.user == document.create_uid:
                raise AccessError(_('An independent configured issuer is required.'))
        return {'doc_ids': documents.ids, 'doc_model': 'mg.maritime.document', 'docs': documents}
