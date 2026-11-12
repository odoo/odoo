from odoo import api, fields, models


class PosSumupReaderWizard(models.TransientModel):
    _name = "pos.sumup.reader.wizard"
    _description = "SumUp Reader Selection"

    electronic_payment_id = fields.Many2one("pos.electronic.payment", required=True)
    line_ids = fields.One2many("pos.sumup.reader.wizard.line", "wizard_id")
    line_id = fields.Many2one("pos.sumup.reader.wizard.line", string="Reader")

    def action_select(self):
        self.ensure_one()
        self.electronic_payment_id.sumup_terminal_id = self.line_id.reader_id
        return {"type": "ir.actions.act_window_close"}


class PosSumupReaderWizardLine(models.TransientModel):
    _name = "pos.sumup.reader.wizard.line"
    _description = "SumUp Reader"

    wizard_id = fields.Many2one("pos.sumup.reader.wizard", required=True, ondelete="cascade")
    reader_id = fields.Char(string="Reader ID", required=True)
    name = fields.Char()
    serial_number = fields.Char()

    @api.depends("name", "serial_number")
    def _compute_display_name(self):
        for line in self:
            line.display_name = f"{line.name} ({line.serial_number})"
