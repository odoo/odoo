"""Preserve the retained shipment document identity and one canonical PDF."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


class ShipmentDocument(models.Model):
    _inherit = 'mg.shipment.document'

    controlled_document_id = fields.Many2one('mg.maritime.document', readonly=True, copy=False,
        check_company=True, ondelete='restrict', index=True)
    _controlled_unique = models.Constraint('UNIQUE(controlled_document_id)', 'A controlled version has one shipment document projection.')

    @api.model_create_multi
    def create(self, vals_list):
        if 'default_controlled_document_id' in self.env.context or any('controlled_document_id' in v for v in vals_list):
            raise AccessError(_('The shipment projection is created only by controlled issuance.'))
        return super().create(vals_list)

    @api.model
    def _capture_controlled(self, source, artifact):
        source.ensure_one(); source.check_access('write'); source.shipment_id.check_access('write')
        if source._name != 'mg.maritime.document' or not source.rendering or source.state != 'approved':
            raise AccessError(_('A controlled shipment projection requires the active issuance action.'))
        kinds = dict(self._fields['document_type'].selection)
        kind = source.type_id.kind if source.type_id.kind in kinds else 'other'
        context = {key: value for key, value in self.env.context.items() if not key.startswith('default_')}
        return super(ShipmentDocument, self.with_context(context)).create({
            'shipment_id': source.shipment_id.id, 'name': source.name, 'document_type': kind,
            'revision': source.revision, 'attachment_id': artifact.id, 'controlled_document_id': source.id})

    @api.constrains('attachment_id', 'shipment_id', 'controlled_document_id')
    def _check_attachment(self):
        for record in self:
            if not record.controlled_document_id:
                super(ShipmentDocument, record)._check_attachment()
                continue
            source = record.controlled_document_id
            source.check_access('read'); record.attachment_id.check_access('read')
            if (source.shipment_id != record.shipment_id or record.attachment_id.public
                    or record.attachment_id.res_model != source._name or record.attachment_id.res_id != source.id):
                raise ValidationError(_('The shipment projection must use the single private controlled source artifact.'))

    def write(self, vals):
        if 'controlled_document_id' in vals or (any(self.mapped('controlled_document_id')) and vals):
            raise AccessError(_('Controlled shipment projections are permanent.'))
        return super().write(vals)
