# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import fields, models

KEYWORD_SEPARATORS = re.compile(r'[,，、\n]')


class WebsiteSaleSearchAddProducts(models.TransientModel):
    _name = 'website.sale.search.add.products'
    _description = "Add a Search Without Results to Products"

    search_id = fields.Many2one(
        'website.sale.search.no.result', required=True, readonly=True, ondelete='cascade',
    )
    term = fields.Char(related='search_id.term')
    website_id = fields.Many2one(related='search_id.website_id')
    product_tmpl_ids = fields.Many2many(
        'product.template',
        string="Products",
        ui_domain="[('is_published', '=', True), ('website_id', 'in', [False, website_id])]",
    )

    def action_add(self):
        """Append the term to the search keywords of the products and archive the search."""
        self.ensure_one()
        term = self.term
        for product in self.product_tmpl_ids:
            keywords = (product.website_search_keywords or '').strip().rstrip(',，、').strip()
            existing = {kw.strip().lower() for kw in KEYWORD_SEPARATORS.split(keywords)}
            if term not in existing:
                product.website_search_keywords = f'{keywords}, {term}' if keywords else term
        self.search_id.action_archive()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': self.env._(
                    '"%(term)s" added to the search keywords of the selected products.', term=term,
                ),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
