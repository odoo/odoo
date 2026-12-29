# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class PeppolCbeRetryWizard(models.TransientModel):
    _name = 'peppol.cbe.retry.wizard'
    _description = "Peppol BCE/KBO Retry Wizard"

    company_id = fields.Many2one(
        comodel_name='res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    error_type = fields.Selection(
        selection=[
            ('timeout', 'Timeout'),
            ('error', 'Error'),
            ('rate_limited', 'Rate Limited'),
            ('invalid_enterprise', 'Invalid Enterprise'),
        ],
        required=True,
        default='error',
    )
    error_message = fields.Char(readonly=True)
    kyc_url = fields.Char(readonly=True)
    retry_failed = fields.Boolean(default=False)
    peppol_cbe_next_retry = fields.Datetime(related='company_id.peppol_cbe_next_retry', readonly=True)

    def action_retry(self):
        self.ensure_one()
        return self.env['peppol.registration']._peppol_handle_can_connect(
            self.company_id,
            retry_wizard=self,
        )

    def action_manual_verification(self):
        self.ensure_one()
        if not self.kyc_url:
            return {'type': 'ir.actions.act_window_close'}
        return {'type': 'ir.actions.act_url', 'url': self.kyc_url, 'target': 'self'}

    def action_close(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window_close'}
