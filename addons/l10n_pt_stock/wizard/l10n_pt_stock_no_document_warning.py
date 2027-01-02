from odoo import api, fields, models


class L10nPtStockNoDocumentWarning(models.TransientModel):
    """Asked on Validate when transfers need a transport document their operation type has no AT series for."""
    _name = 'l10n_pt.stock.no.document.warning'
    _description = "Warning before validating transfers without a transport document"

    picking_ids = fields.Many2many('stock.picking', string="Transfers", readonly=True)
    message = fields.Text(compute='_compute_message')

    @api.depends('picking_ids')
    def _compute_message(self):
        for wizard in self:
            wizard.message = self.env._(
                "%(transfers)s would travel with a transport document, but its operation type (%(operation_types)s) "
                "has no AT series to issue it in. Validated, the goods leave without a transport document, and "
                "the transfer keeps a note of it.",
                transfers=wizard.picking_ids.mapped('name'),
                operation_types=wizard.picking_ids.picking_type_id.mapped('display_name'),
            )

    def action_open_operation_types(self):
        self.ensure_one()
        return self.picking_ids.picking_type_id._get_records_action(name=self.env._("Operation Types"), context={})

    def action_validate(self):
        """Run the original Validate again, without asking."""
        self.ensure_one()
        pickings = self.env['stock.picking'].browse(self.env.context.get('button_validate_picking_ids'))
        return pickings.with_context(l10n_pt_skip_no_document_warning=True).button_validate()
