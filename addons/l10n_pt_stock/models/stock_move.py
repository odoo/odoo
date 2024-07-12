from odoo import api, models
from odoo.exceptions import UserError

from odoo.addons.l10n_pt_stock.models.stock_picking import _l10n_pt_refuse_issued_change

# What a transport document states of its goods (RBC art. 4(2)(d)), frozen once issued (Despacho 8632/2014 1.11).
L10N_PT_ISSUED_MOVE_FIELDS = {
    'product_id', 'product_uom_qty', 'quantity', 'product_uom', 'picking_id',
    'description_picking', 'description_picking_manual',
}
L10N_PT_ISSUED_MOVE_LINE_FIELDS = {'product_id', 'quantity', 'product_uom_id', 'move_id', 'picking_id'}


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.model_create_multi
    def create(self, vals_list):
        self.env['stock.picking'].browse(
            vals['picking_id'] for vals in vals_list if vals.get('picking_id')
        )._l10n_pt_raise_if_issued(self.env._("goods"))
        return super().create(vals_list)

    def _action_cancel(self):
        # The goods of an issued document are cancelled only with their transfer (`stock.picking.action_cancel`).
        issued = self.picking_id._l10n_pt_issued_not_done()
        issued._l10n_pt_check_annullable()
        if unexplained := issued.filtered(lambda p: not p.l10n_pt_cancel_reason):
            raise UserError(self.env._(
                "%(documents)s was issued as a transport document: cancel its transfer from its form, with "
                "the reason it is annulled.",
                documents=unexplained.mapped('l10n_pt_document_number'),
            ))
        return super()._action_cancel()

    def _compute_description_picking(self):
        # EXTENDS stock
        # PT transfers use the products' name on Portuguese documents, whichever company is active, and so do
        # their reprints (Despacho 8632/2014 2.2.15): the description is not stored.
        pt_moves = self.filtered(lambda move: move.company_id.account_fiscal_country_id.code == 'PT')
        super(StockMove, (self - pt_moves).with_context(l10n_pt_frozen_product_name=False))._compute_description_picking()
        super(StockMove, pt_moves.with_context(l10n_pt_frozen_product_name=True))._compute_description_picking()

    def write(self, vals):
        if L10N_PT_ISSUED_MOVE_FIELDS & vals.keys():
            target = self.env['stock.picking'].browse(vals.get('picking_id'))
            _l10n_pt_refuse_issued_change(self, vals, L10N_PT_ISSUED_MOVE_FIELDS, target)
        return super().write(vals)


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    @api.model_create_multi
    def create(self, vals_list):
        pickings = self.env['stock.picking'].browse(vals['picking_id'] for vals in vals_list if vals.get('picking_id'))
        moves = self.env['stock.move'].browse(vals['move_id'] for vals in vals_list if vals.get('move_id'))
        (pickings | moves.picking_id)._l10n_pt_raise_if_issued(self.env._("goods"))
        return super().create(vals_list)

    def write(self, vals):
        if L10N_PT_ISSUED_MOVE_LINE_FIELDS & vals.keys():
            target = self.env['stock.picking'].browse(vals.get('picking_id')) | self.env['stock.move'].browse(vals.get('move_id')).picking_id
            _l10n_pt_refuse_issued_change(self, vals, L10N_PT_ISSUED_MOVE_LINE_FIELDS, target)
        return super().write(vals)
