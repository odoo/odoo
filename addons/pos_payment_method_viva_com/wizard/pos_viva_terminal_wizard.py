# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.exceptions import UserError


class PosVivaTerminalWizard(models.TransientModel):
    _name = "pos.viva.terminal.wizard"
    _description = "Select a Viva Terminal to connect"

    electronic_payment_id = fields.Many2one("pos.electronic.payment", required=True)
    line_ids = fields.One2many("pos.viva.terminal.wizard.line", "wizard_id")
    terminal_line_id = fields.Many2one("pos.viva.terminal.wizard.line", string="Terminal", ui_domain="[('wizard_id', '=', id)]")

    def action_confirm(self):
        self.ensure_one()
        if self.terminal_line_id not in self.line_ids:
            raise UserError(self.env._("Select one of the discovered terminals."))
        self.electronic_payment_id.viva_com_terminal_id = self.terminal_line_id.name


class PosVivaTerminalWizardLine(models.TransientModel):
    _name = "pos.viva.terminal.wizard.line"
    _description = "Detected Viva Terminal"

    wizard_id = fields.Many2one("pos.viva.terminal.wizard", required=True, ondelete="cascade")
    name = fields.Char("Terminal ID", required=True)
