# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, models
from odoo.tools import format_amount


class EventQuestionAnswer(models.Model):
    _inherit = 'event.question.answer'

    def _get_website_label(self):
        """ Return the answer name, followed by the price of its product on the current
        website (pricelist, taxes and currency included) when there is one. """
        self.ensure_one()
        if not self.product_id:
            return self.name
        combination_info = self.product_id.sudo()._get_combination_info_variant()
        currency = combination_info['currency']
        if currency.is_zero(combination_info['price']):
            return self.name
        return _(
            "%(answer)s (+%(price)s)",
            answer=self.name,
            price=format_amount(self.env, combination_info['price'], currency),
        )
