# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models, _


class Website(models.Model):
    _inherit = "website"

    def get_suggested_controllers(self):
        suggested_controllers = super(Website, self).get_suggested_controllers()
        suggested_controllers.append((_('References'), self.env['ir.http']._url_for('/customers'), 'website_customer'))
        return suggested_controllers

    def _search_get_details(self, search_type, order, options):
        result = super()._search_get_details(search_type, order, options)
        # Only the customers page and its search bar ask for customers, which
        # keeps them out of the generic search page.
        if search_type == 'customers' and options.get('searchType') == search_type:
            result.append(self.env['res.partner']._search_get_detail(self, order, options))
        return result
