"""Extend the private commercial evidence protocol to versioned studies."""
from odoo import api, models, _
from odoo.exceptions import AccessError
from odoo.fields import Domain


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _mg_commercial_source_bindings(self):
        return dict(super()._mg_commercial_source_bindings(), **{
            'mg.voyage.estimate': False,
            'mg.voyage.estimate.line': 'estimate_id',
            'mg.voyage.estimate.bunker': 'estimate_id',
        })


class VoyageEstimate(models.Model):
    _inherit = 'mg.voyage.estimate'

    def _mg_commercial_evidence_domain(self):
        self.ensure_one()
        return Domain.OR([
            Domain('res_model', '=', self._name) & Domain('res_id', '=', self.id),
            Domain('res_model', '=', 'mg.voyage.estimate.line') & Domain('res_id', 'in', self.line_ids.ids),
            Domain('res_model', '=', 'mg.voyage.estimate.bunker') & Domain('res_id', 'in', self.fuel_ids.ids),
        ])

    def _mg_commercial_bound_evidence(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['ir.attachment'].search(self._mg_commercial_evidence_domain()).sorted('id')

    def _approval_material_payload(self):
        payload = super()._approval_material_payload()
        payload['commercial_evidence'] = self._mg_commercial_bound_evidence()._mg_commercial_evidence_payload()
        return payload

    def _submit_approval(self, *args, **kwargs):
        result = super()._submit_approval(*args, **kwargs)
        for study in self:
            study._mg_commercial_bound_evidence()._mg_freeze_commercial_evidence(study)
        return result


class EstimateLine(models.Model):
    _inherit = 'mg.voyage.estimate.line'

    def unlink(self):
        self.check_access('unlink')
        self.estimate_id.check_access('write')
        self.estimate_id.lock_for_update()
        # Existence-only metadata preserves immutable evidence's source links;
        # no source deletion or attachment content is authorized via sudo.
        if self.env['ir.attachment'].sudo().search_count([
                ('res_model', '=', self._name), ('res_id', 'in', self.ids),
                ('mg_commercial_evidence_frozen', '=', True)], limit=1):
            raise AccessError(_('Assumptions with submitted evidence cannot be deleted.'))
        return super().unlink()


class EstimateBunker(models.Model):
    _inherit = 'mg.voyage.estimate.bunker'

    def unlink(self):
        self.check_access('unlink')
        self.estimate_id.check_access('write')
        self.estimate_id.lock_for_update()
        if self.env['ir.attachment'].sudo().search_count([
                ('res_model', '=', self._name), ('res_id', 'in', self.ids),
                ('mg_commercial_evidence_frozen', '=', True)], limit=1):
            raise AccessError(_('Fuel assumptions with submitted evidence cannot be deleted.'))
        return super().unlink()
