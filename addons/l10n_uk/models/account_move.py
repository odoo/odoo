# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _get_alerts(self):
        alerts = super()._get_alerts()
        if self.state == 'draft' and (error := self._l10n_uk_get_frs_capital_goods_error()):
            alerts['l10n_uk_frs_capital_goods'] = {
                'level': 'danger',
                'message': error,
            }
        return alerts

    def _post(self, soft=True):
        for move in self:
            if error := move._l10n_uk_get_frs_capital_goods_error():
                raise UserError(self.env._("%(move)s cannot be confirmed. %(error)s", move=move.display_name, error=error))
        return super()._post(soft=soft)

    def _l10n_uk_get_frs_capital_goods_error(self):
        """ Returns why this bill cannot reclaim the VAT of the lines using the Flat Rate Scheme capital goods tax, if it can't. """
        self.ensure_one()
        if (
            self.move_type not in ('in_invoice', 'in_receipt')
            or not (frs_tax := self.env['account.chart.template'].with_company(self.company_id).ref('PT_20_FRS', raise_if_not_found=False))
            or not (frs_lines := self.invoice_line_ids.filtered(lambda line: frs_tax in line.tax_ids._origin))
        ):
            return None
        # Goods bought from one supplier at one time count as one purchase (VAT Notice 733, section 15.3)
        if not any(line.product_id and line.product_id.type != 'consu' for line in frs_lines):
            gbp = self.env.ref('base.GBP')
            amount = self.currency_id._convert(sum(frs_lines.mapped('price_total')), gbp, self.company_id, self.invoice_date or self.date)
            if gbp.compare_amounts(amount, 2000) >= 0:
                return None
        return self.env._(
            "Under the Flat Rate Scheme, VAT can only be reclaimed on a single purchase of capital goods "
            "costing £2,000 or more, including VAT. Use an irrecoverable tax instead of %(tax_name)s.",
            tax_name=frs_tax.name,
        )
