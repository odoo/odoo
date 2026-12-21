from odoo import models


class AccountWithholdingLine(models.AbstractModel):
    _inherit = 'account.withholding.line'

    def _prepare_base_line_for_taxes_computation(self):
        """ Label the withheld tax line with the tax name, so the TDS section is visible. """
        base_line = super()._prepare_base_line_for_taxes_computation()
        if self.country_code == 'IN':
            base_line['manual_tax_line_name'] = self.tax_id.name
        return base_line
