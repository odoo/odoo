from odoo import api, fields, models


class PosStripeReaderWizard(models.TransientModel):
    _name = 'pos.stripe.reader.wizard'
    _description = 'Stripe Terminal Selection'

    payment_method_id = fields.Many2one('pos.payment.method', required=True)
    line_ids = fields.One2many('pos.stripe.reader.wizard.line', 'wizard_id')
    line_id = fields.Many2one('pos.stripe.reader.wizard.line', string='Terminal')

    def action_select(self):
        self.ensure_one()
        self.payment_method_id.stripe_serial_number = self.line_id.serial_number
        return {'type': 'ir.actions.act_window_close'}


class PosStripeReaderWizardLine(models.TransientModel):
    _name = 'pos.stripe.reader.wizard.line'
    _description = 'Stripe Terminal'

    wizard_id = fields.Many2one('pos.stripe.reader.wizard', required=True, ondelete='cascade')
    serial_number = fields.Char(required=True)
    name = fields.Char()

    @api.depends('name', 'serial_number')
    def _compute_display_name(self):
        for line in self:
            line.display_name = f"{line.name} ({line.serial_number})" if line.name else line.serial_number
