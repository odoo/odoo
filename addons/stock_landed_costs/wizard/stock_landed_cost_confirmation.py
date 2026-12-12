from odoo import fields, models


class StockLandedCostConfirmation(models.TransientModel):
    _name = 'stock.landed.cost.confirmation'
    _description = 'Confirmation before splitting stock landed cost'

    warning_msg = fields.Text('Warning message')
    landed_cost_ids = fields.Many2many('stock.landed.cost')

    def action_confirm(self):
        self.ensure_one()
        if self.env.context.get('origin') == 'button_validate':
            return self.landed_cost_ids.with_context(bypass_check_compute=True).button_validate()
        if self.env.context.get('origin') == 'compute_landed_cost':
            return self.landed_cost_ids.with_context(bypass_check_compute=True).compute_landed_cost()
        return True
