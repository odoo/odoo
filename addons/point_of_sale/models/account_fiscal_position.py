from odoo import api, models
from odoo.fields import Domain


class AccountFiscalPosition(models.Model):
    _name = 'account.fiscal.position'
    _inherit = ['account.fiscal.position', 'pos.load.mixin']

    @api.model
    def _load_pos_data_domain(self, data):
        config = data['pos.config']
        # A partner's fiscal position can be any fiscal position of the company (set manually,
        # applied automatically, or returned by a localization override of _get_fiscal_position).
        # Loading them all is cheap, whereas computing fiscal_position_id on every loaded partner
        # costs one query per partner.
        return Domain.OR([
            [('id', 'in', config.fiscal_position_ids.ids + data['pos.preset'].fiscal_position_id.ids)],
            self._check_company_domain(config.company_id),
        ])

    @api.model
    def _load_pos_data_dependencies(self):
        return ['res.partner', 'pos.preset']

    @api.model
    def _load_pos_data_fields(self, config):
        return ['id', 'name', 'display_name', 'tax_map', 'tax_ids']

    def action_archive(self):
        configs = self.env['pos.config'].search([('default_fiscal_position_id', 'in', self.ids)])
        configs.default_fiscal_position_id = False
        return super().action_archive()
