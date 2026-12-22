# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ResCountryGroup(models.Model):
    _inherit = 'res.country.group'

    pricelist_ids = fields.Many2many(
        comodel_name='product.pricelist',
        relation='res_country_group_pricelist_rel',
        column1='res_country_group_id',
        column2='pricelist_id',
        string="Pricelists",
        groups="base.group_user")

    @api.model
    def _read_group_process_groupby(self, gb, query):
        # The groups of the fields are not checked by the ORM when grouping, which gives the
        # names of the pricelists
        if gb == 'pricelist_ids':
            self.check_field_access_rights('read', [gb])
        return super()._read_group_process_groupby(gb, query)
