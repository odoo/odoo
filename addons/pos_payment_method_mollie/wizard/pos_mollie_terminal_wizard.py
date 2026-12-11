from odoo import fields, models


class PosMollieTerminalWizard(models.TransientModel):
    _name = "pos.mollie.terminal.wizard"
    _description = "Select a Mollie Terminal to connect"

    electronic_payment_id = fields.Many2one("pos.electronic.payment", required=True)
    line_ids = fields.One2many("pos.mollie.terminal.wizard.line", "wizard_id")
    terminal_line_id = fields.Many2one("pos.mollie.terminal.wizard.line", string="Terminal", ui_domain="[('wizard_id', '=', id)]")

    def action_confirm(self):
        self.ensure_one()
        self.electronic_payment_id.mollie_terminal_id = self.terminal_line_id.terminal_id


class PosMollieTerminalWizardLine(models.TransientModel):
    _name = "pos.mollie.terminal.wizard.line"
    _description = "Detected Mollie Terminals"

    wizard_id = fields.Many2one("pos.mollie.terminal.wizard", required=True, ondelete="cascade")
    name = fields.Char(required=True)
    terminal_id = fields.Char("Terminal ID", required=True)
