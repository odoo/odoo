from odoo import fields, models


class StockLandedCostConfirmation(models.TransientModel):
    _name = 'stock.landed.cost.confirmation'
    _description = 'Confirmation before splitting stock landed cost'

    warning_msg = fields.Text('Warning message')
    landed_cost_ids = fields.Many2many('stock.landed.cost')

    def action_confirm(self):
        self.ensure_one()
        if self.env.context.get('stock_landed_cost_caller') == 'button_validate':
            return self.landed_cost_ids.with_context(stock_landed_cost_skip_check=True).button_validate()
        if self.env.context.get('stock_landed_cost_caller') == 'compute_landed_cost':
            return self.landed_cost_ids.with_context(stock_landed_cost_skip_check=True).compute_landed_cost()
        return True
