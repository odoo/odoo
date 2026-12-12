# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    l10n_in_refund_sequence_id = fields.Many2one(
        'ir.sequence',
        string='Refund Sequence',
        readonly=True,
        copy=False,
        check_company=True,
    )

    def _is_quantities_set(self):
        return self.company_id.l10n_in_gst_registration_type or super()._is_quantities_set()

    def _create_sequences(self):
        super()._create_sequences()
        self._l10n_in_create_refund_sequence()

    def _l10n_in_create_refund_sequence(self):
        for config in self:
            if config.company_id.country_code == 'IN' and not config.l10n_in_refund_sequence_id:
                config.l10n_in_refund_sequence_id = self.env['ir.sequence'].sudo().create({
                    'name': self.env._('IN PoS refunds - %s', config.name),
                    'padding': 0,
                    'implementation': 'no_gap',
                    'company_id': config.company_id.id,
                })

    @api.model
    def _l10n_in_setup_sequences(self):
        self.with_context(active_test=False).search([
            ('company_id.partner_id.country_id.code', '=', 'IN'),
        ])._l10n_in_create_refund_sequence()

    def _l10n_in_format_b2c_invoice_number(self, sequence_number, is_refund=False):
        self.ensure_one()
        return f"{'R' if is_refund else ''}{self.id}/{sequence_number}"
