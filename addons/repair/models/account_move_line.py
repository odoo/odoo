from odoo import models, fields, api


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    repair_order_id = fields.Many2one(related='move_id.repair_order_id')
    repair_service_line_id = fields.Many2one('repair.service.line', check_company=True, copy=False, index='btree_not_null')

    @api.depends('repair_service_line_id.description')
    def _compute_name(self):
        super()._compute_name()
        for line in self:
            if line.repair_service_line_id and line.repair_service_line_id.description:
                line.name = line.repair_service_line_id.description
            elif line.stock_move_id.repair_id and line.stock_move_id.description_picking_manual:
                line.name = line.stock_move_id.description_picking

    def _compute_cogs_move_ids(self):
        super()._compute_cogs_move_ids()
        for aml in self:
            # a repair part is consumed rather than delivered, so it is not among the delivered moves
            sale_lines = aml.cogs_origin_id.sale_line_ids if aml.cogs_origin_id else aml.sale_line_ids
            aml.cogs_move_ids |= sale_lines.move_ids.filtered(lambda m: m.repair_line_type == 'add' and m.is_valued)

    def _use_inventory_valuation(self):
        moves = self.cogs_move_ids | self.stock_move_id
        already_accounted = any(m.repair_id and m.account_move_id for m in moves.filtered(lambda m: m.repair_line_type == 'add'))
        return super()._use_inventory_valuation() and not already_accounted
