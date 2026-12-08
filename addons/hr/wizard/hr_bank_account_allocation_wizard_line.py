from odoo import models, fields, api
from odoo.exceptions import UserError


class BankAccountAllocationLineWizard(models.TransientModel):
    _name = 'hr.bank.account.allocation.wizard.line'
    _description = 'Bank Account Allocation Line (Wizard)'
    _order = "sequence, id"

    wizard_id = fields.Many2one('hr.bank.account.allocation.wizard', required=True, ondelete="cascade")
    bank_account_id = fields.Many2one('res.partner.bank', required=True, readonly=True)

    account_number = fields.Char(related='bank_account_id.account_number', readonly=True)
    amount = fields.Float(string="Amount", readonly=False, decimal_places=2)
    amount_type = fields.Selection(selection='_get_amount_type_selection_vals', readonly=False)
    symbol = fields.Char(compute="_compute_symbol", readonly=True)
    trusted = fields.Boolean(string="Trusted")
    can_trust = fields.Boolean(compute="_compute_can_trust")
    sequence = fields.Integer(default=10)

    @api.depends('amount_type', 'bank_account_id.currency_symbol')
    def _compute_symbol(self):
        for line in self:
            if line.amount_type == 'fixed':
                line.symbol = line.bank_account_id.currency_symbol
            else:
                line.symbol = '%'

    @api.depends('bank_account_id')
    @api.depends_context('uid')
    def _compute_can_trust(self):
        for line in self:
            line.can_trust = bool(line.bank_account_id) and line.bank_account_id._user_can_trust()

    def _get_amount_type_selection_vals(self):
        return [('percentage', 'Percentage'), ('fixed', 'Fixed')]

    def write(self, vals):
        if (
            'trusted' in vals and
            any(
                line.trusted != vals['trusted'] and
                not line.bank_account_id._user_can_trust()
                for line in self
            )
        ):
            raise UserError(self.env._("You do not have the rights to trust or un-trust accounts."))
        return super().write(vals)
