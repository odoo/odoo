from odoo import models, _
from odoo.exceptions import AccessError


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    def _mg_is_document_evidence(self):
        # Narrow elevated read: users without shipment document access must not be
        # able to overwrite or publish evidence referenced by a document revision.
        # Only an existence boolean over the caller's explicit attachment IDs is
        # returned, and no attachment content or shipment data is elevated.
        return bool(self.env['mg.shipment.document'].sudo().search_count([
            ('attachment_id', 'in', self.ids)], limit=1))

    def _mg_lock_document_evidence(self):
        self.check_access('write')
        self.lock_for_update()
        self.invalidate_recordset(['public', 'res_model', 'res_id'])
        if any(attachment.public for attachment in self):
            raise AccessError(_('Public attachments cannot be registered as private document evidence.'))
        # Touch the attachment row so an older REPEATABLE READ snapshot cannot
        # miss a concurrently committed document reference when checking writes.
        super().write({'public': False})
        self.flush_recordset(['public', 'write_date'])

    def write(self, values):
        protected = {'name', 'datas', 'raw', 'db_datas', 'store_fname', 'checksum',
                     'file_size', 'res_model', 'res_id', 'res_field', 'public',
                     'access_token', 'company_id', 'mimetype', 'url', 'type'}
        if protected & values.keys():
            self.check_access('write')
            self.lock_for_update()
            if self._mg_is_document_evidence():
                raise AccessError(_('Document evidence is immutable. Upload a new attachment and document revision.'))
        return super().write(values)

    def unlink(self):
        self.check_access('unlink')
        self.lock_for_update()
        if self._mg_is_document_evidence():
            raise AccessError(_('Attachments referenced by shipment document revisions cannot be deleted.'))
        return super().unlink()
