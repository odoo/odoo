# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _inverse_delivery_date(self):
        # EXTENDS 'account'
        super()._inverse_delivery_date()
        for move in self.filtered(lambda m: m.country_code == 'SK'):
            move.taxable_supply_date = move.delivery_date or move.invoice_date

    @api.depends('country_code', 'invoice_date')
    def _compute_taxable_supply_date(self):
        super()._compute_taxable_supply_date()
        for move in self.filtered(lambda m: m.country_code == 'SK'):
            move.taxable_supply_date = move.delivery_date or move.invoice_date

    @api.depends('country_code')
    def _compute_show_taxable_supply_date(self):
        super()._compute_show_taxable_supply_date()
        for move in self.filtered(lambda m: m.country_code == 'SK'):
            move.show_taxable_supply_date = True

    @api.depends('country_code', 'move_type')
    def _compute_show_delivery_date(self):
        # EXTENDS 'account'
        super()._compute_show_delivery_date()
        for move in self.filtered(lambda m: m.country_code == 'SK' and m.is_purchase_document()):
            move.show_delivery_date = True

    def _refunds_origin_required(self):
        # EXTENDS 'account'
        if self.country_code == 'SK':
            return True
        return super()._refunds_origin_required()

    def _generate_qr_code(self, silent_errors=False):
        """ Forward the due date to the QR-code generation.

        The PAY by square data model carries the payment due date, which the
        generic QR-code generation signature does not provide.
        """
        # EXTENDS account
        self.ensure_one()
        return super(
            AccountMove,
            self.with_context(invoice_date_due=self.invoice_date_due),
        )._generate_qr_code(silent_errors)
