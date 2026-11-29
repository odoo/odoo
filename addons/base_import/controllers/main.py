# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo import http
from odoo.http import request
from odoo.tools import BinaryBytes


class ImportController(http.Controller):

    @http.route('/base_import/set_file', methods=['POST'])
    # pylint: disable=redefined-builtin
    def set_file(self, id, ufile, model=None):
        file = ufile
        written = request.env['base_import.import'].browse(int(id)).write({
            'file': BinaryBytes(file.read()),
            'file_name': file.filename,
            'file_type': file.content_type,
        })

        return json.dumps({'result': written})

    @http.route('/base_import/upload_files', methods=['POST'])
    # pylint: disable=redefined-builtin
    def upload_files(self, id, reset=False, **kwargs):
        """ Store local files named in the imported file (e.g. images) as
        attachments of the import, see ``Base_ImportImport._get_uploaded_files``.

        :param reset: remove the files uploaded before, if truthy
        :return: JSON list with the ID, name and size of each uploaded attachment
        """
        import_wizard = request.env['base_import.import'].search([('id', '=', int(id))])
        if not import_wizard:
            raise request.not_found()
        if reset and reset != '0':
            import_wizard._get_uploaded_files().unlink()
        # keep the files as they are, e.g. don't resize big images
        Attachment = request.env['ir.attachment'].with_context(image_no_postprocess=True)
        uploaded = []
        for ufile in request.httprequest.files.getlist('ufile'):
            attachment = Attachment._upload_file(ufile, {
                'name': ufile.filename,
                'res_model': import_wizard._name,
                'res_id': import_wizard.id,
            })
            uploaded.append({'id': attachment.id, 'name': attachment.name, 'size': attachment.file_size})
        return request.make_json_response(uploaded)
