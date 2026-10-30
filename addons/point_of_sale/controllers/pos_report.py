# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.http import Controller, request, route
from odoo.http.stream import content_disposition

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


class PosReportController(Controller):

    @route('/pos_reports', type='http', auth='user', methods=['POST'])
    def download_pos_report(self, report_id=None, model=None, export_format='pdf', options=None, **kwargs):
        """Download a POS report as a PDF or XLSX file, found by its id or its handler model."""
        if report_id:
            report = request.env['pos.report'].browse(int(report_id))
        else:
            report = request.env['pos.report'].search([('handler_model_name', '=', model)], limit=1)
        if not report.exists():
            return request.make_response(
                json.dumps({'error': 'Report not found'}),
                headers=[('Content-Type', 'application/json')],
                status=404,
            )

        options = json.loads(options) if options else {}
        if 'allowed_company_ids' in options:
            report = report.with_context(allowed_company_ids=options.pop('allowed_company_ids'))

        exporter, mime = (
            (report._export_to_xlsx, XLSX_MIME)
            if export_format == 'xlsx'
            else (report._export_to_pdf, 'application/pdf')
        )
        result = exporter(options)
        content = result['file_content']
        return request.make_response(content, headers=[
            ('Content-Type', mime),
            ('Content-Disposition', content_disposition(result['file_name'])),
            ('Content-Length', str(len(content))),
        ])
