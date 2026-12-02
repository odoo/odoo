# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Command
from odoo.exceptions import UserError


class MrpProductionSerials(models.TransientModel):
    _name = 'mrp.production.serials'
    _description = 'Assign serial numbers to production order'

    production_id = fields.Many2one('mrp.production', 'Production')

    workorder_id = fields.Many2one('mrp.workorder', 'Workorder')
    qty_produced = fields.Float('Quantity Produced')

    lot_name = fields.Char('First SN', compute="_compute_lot_name", store=True, readonly=False)
    lot_quantity = fields.Integer('Number of SN', compute="_compute_lot_quantity", store=True, readonly=False)

    serial_numbers = fields.Text('Produced Serial Numbers', compute="_compute_lot_name", store=True, readonly=False)

    @api.depends('production_id')
    def _compute_lot_name(self):
        for wizard in self:
            wizard.serial_numbers = '\n'.join(wizard.production_id.lot_producing_ids.mapped('name'))
            if wizard.lot_name:
                continue
            wizard.lot_name = wizard.production_id.lot_producing_ids[:1].name
            if not wizard.lot_name:
                sequence = wizard.production_id.product_id.lot_sequence_id
                wizard.lot_name = sequence.get_next_char(sequence.number_next_actual) if sequence \
                                 else wizard.production_id.product_id.serial_prefix_format + wizard.production_id.product_id.next_serial

    @api.depends('production_id')
    def _compute_lot_quantity(self):
        for wizard in self:
            wizard.lot_quantity = wizard.production_id.product_qty

    @api.onchange('serial_numbers')
    def _onchange_serial_numbers(self):
        lot_names = list(filter(lambda s: len(s.strip()) > 0, self.serial_numbers.split('\n'))) if self.serial_numbers else []
        self.serial_numbers = '\n'.join(list(dict.fromkeys(lot_names)))  # remove duplicate lot names

    def action_generate_serial_numbers(self):
        self.ensure_one()
        if self.lot_name and self.lot_quantity:
            lots = self.env['stock.lot'].generate_lot_names(self.lot_name, self.lot_quantity, self.production_id.product_id.lot_sequence_id)
            self.serial_numbers = '\n'.join([lot['lot_name'] for lot in lots])
            self._onchange_serial_numbers()
        action = self.env["ir.actions.actions"]._for_xml_id("mrp.action_assign_serial_numbers")
        action['res_id'] = self.id
        return action

    def action_split_and_assign_serials(self):
        self.ensure_one()
        if self.qty_produced != self.workorder_id.qty_produced:
            self.workorder_id.with_context(allow_qty_change=True).qty_produced = self.qty_produced
        lots, new_lots = self._parse_serial_numbers()
        production = self.production_id
        if production.qty_producing:
            production.qty_producing = 0
            moves_to_reassign = production.move_raw_ids.filtered(
                lambda m: m.product_id.with_context(location=m.location_id.id).free_qty < 0)
            moves_to_reassign._do_unreserve()
            moves_to_reassign._action_assign()
        split_amounts = {production: [1] * len(lots)}
        mos = production._split_productions(amounts=split_amounts)
        for mo, serial in zip(mos, lots):
            mo.lot_producing_ids = [Command.set([serial.id])]
        if new_lots and production.picking_type_id.auto_print_generated_mrp_lot:
            print_action = production._autoprint_generated_lots(new_lots)
            print_action['close_on_report_download'] = True
            return print_action
        return True

    def action_apply(self):
        self.ensure_one()
        if self.qty_produced != self.workorder_id.qty_produced:
            self.workorder_id.qty_produced = self.qty_produced
        lots, new_lots = self._parse_serial_numbers()
        self.production_id.lot_producing_ids = lots
        if self.production_id.qty_producing != len(self.production_id.lot_producing_ids):
            self.production_id.qty_producing = len(self.production_id.lot_producing_ids)
        (self.workorder_id or self.production_id).set_qty_producing()
        if new_lots and self.production_id.picking_type_id.auto_print_generated_mrp_lot:
            print_action = self.production_id._autoprint_generated_lots(new_lots)
            print_action['close_on_report_download'] = True
            return print_action
        return True

    def _parse_serial_numbers(self):
        self.ensure_one()
        if not self.serial_numbers:
            raise UserError(self.env._("There is no serial numbers to apply."))
        lots = list(filter(lambda serial_number: len(serial_number.strip()) > 0, self.serial_numbers.split('\n'))) if self.serial_numbers else []
        if not lots:
            raise UserError(self.env._("No valid serial numbers provided."))
        existing_lots = self.env['stock.lot'].search([
            '|', ('company_id', '=', False), ('company_id', '=', self.production_id.company_id.id),
            ('product_id', '=', self.production_id.product_id.id),
            ('name', 'in', lots),
        ])
        existing_lot_names = existing_lots.mapped('name')
        new_lots_vals = []
        sequence = self.production_id.product_id.lot_sequence_id
        for lot_name in sorted(lots):
            if lot_name in existing_lot_names:
                continue
            if sequence and lot_name == sequence.get_next_char(sequence.number_next_actual):
                sequence.sudo().number_next_actual += 1
            new_lots_vals.append({
                'name': lot_name,
                'product_id': self.production_id.product_id.id,
            })
        new_lots = self.env['stock.lot'].create(new_lots_vals)
        return existing_lots + new_lots, new_lots
