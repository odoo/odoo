# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.


from odoo import _, api, models
from odoo.exceptions import AccessError
from odoo.osv import expression
from odoo.tools.misc import clean_context


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    @api.onchange('lot_name', 'lot_id')
    def _onchange_serial_number(self):
        current_location_id = self.location_id
        res = super()._onchange_serial_number()
        if res and not self.lot_name and current_location_id.is_subcontracting_location:
            # we want to avoid auto-updating source location in this case + change the warning message
            self.location_id = current_location_id
            res['warning']['message'] = res['warning']['message'].split("\n\n", 1)[0] + "\n\n" + \
                _("Make sure you validate or adapt the related resupply picking to your subcontractor in order to avoid inconsistencies in your stock.")
        return res

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.user._is_portal() or self.env.su:
            return super().create(vals_list)
        # Ignore the default values of the context as they are not checked
        clean_self = self.with_context(clean_context(self.env.context))
        move_lines = super(StockMoveLine, clean_self).create(vals_list).with_env(self.env)
        move_lines._check_access_if_subcontractor(set().union(*vals_list))
        return move_lines

    def write(self, vals):
        self._check_access_if_subcontractor(vals)
        for move_line in self:
            if vals.get('lot_id') and move_line.lot_id and move_line.move_id.is_subcontract and move_line.location_id.is_subcontracting_location:
                # Update related subcontracted production to keep consistency between production and reception.
                subcontracted_production = move_line.move_id._get_subcontract_production().filtered(lambda p: p.state not in ('done', 'cancel') and p.lot_producing_id == move_line.lot_id)
                if subcontracted_production:
                    subcontracted_production.lot_producing_id = vals['lot_id']
        res = super().write(vals)
        self._check_access_if_subcontractor(vals)
        return res

    def _get_writeable_fields_portal_user(self):
        return [
            'quantity', 'picked', 'date', 'company_id', 'product_id', 'product_uom_id', 'lot_id', 'owner_id',
            'package_id', 'result_package_id', 'location_id', 'location_dest_id', 'move_id', 'picking_id',
            'production_id', 'workorder_id',
        ]

    def _check_access_if_subcontractor(self, fnames):
        """ Ensure a subcontractor only modifies lines that are consistent with its own moves. """
        if not self.env.user._is_portal() or self.env.su:
            return
        unauthorized_fields = set(fnames) - set(self._get_writeable_fields_portal_user())
        if unauthorized_fields:
            raise AccessError(_("You cannot write on fields %s in stock.move.line.", ', '.join(sorted(unauthorized_fields))))
        self.move_id.check_access('write')
        if 'done' in self.move_id.mapped('state'):
            raise AccessError(_("Portal users cannot modify the operations of a stock move that is done."))
        for line in self.sudo():
            move = line.move_id
            is_consistent = (
                line.company_id == move.company_id
                and line.product_id == move.product_id
                and line.picking_id <= move.picking_id
                and line.production_id <= move.production_id | move.raw_material_production_id
                and line.workorder_id <= move.workorder_id
                and line.location_id._child_of(move.location_id)
                and line.location_dest_id._child_of(move.location_dest_id)
            )
            if is_consistent and {'owner_id', 'package_id', 'result_package_id'} & set(fnames):
                # Only the owners and packages available in the location of the move can be used
                quants = line.env['stock.quant'].search([
                    ('product_id', '=', line.product_id.id),
                    ('location_id', 'child_of', move.location_id.id),
                    ('quantity', '>', 0),
                ])
                is_consistent = (
                    line.owner_id <= quants.owner_id | self.env.user.partner_id
                    and line.package_id | line.result_package_id <= quants.package_id
                )
            if not is_consistent:
                raise AccessError(_("The operations of a portal user should be consistent with their stock move."))

    def _get_outdated_move_lines_domain(self, product_id, location_id, lot_id, package_id, owner_id, ml_ids_to_ignore):
        domain = super()._get_outdated_move_lines_domain(product_id, location_id, lot_id, package_id, owner_id, ml_ids_to_ignore)
        return expression.AND([domain, [('move_id', 'not any', [('is_subcontract', '=', True)])]])
