from odoo import fields, models, _
from odoo.exceptions import ValidationError


class VesselAgreementAmendment(models.TransientModel):
    _name = 'mg.vessel.agreement.amendment'
    _description = 'Create a Controlled Vessel Agreement Amendment'

    agreement_id = fields.Many2one('mg.vessel.agreement', required=True, ondelete='cascade')
    effective_from = fields.Date(required=True)
    effective_until = fields.Date()
    reason = fields.Text(required=True)

    def action_create(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise ValidationError(_('Describe the reason for the contract amendment.'))
        amended = self.agreement_id._create_amendment(self.effective_from, self.effective_until, self.reason)
        return {'type': 'ir.actions.act_window', 'name': _('Agreement Amendment'),
            'res_model': 'mg.vessel.agreement', 'res_id': amended.id,
            'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current'}
