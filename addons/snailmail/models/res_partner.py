
# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.addons.snailmail.country_utils import SNAILMAIL_COUNTRIES


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        letter_address_vals = {}
        address_fields = ['street', 'street2', 'city', 'zip', 'state_id', 'country_id']
        for field in address_fields:
            if field in vals:
                letter_address_vals[field] = vals[field]

        if letter_address_vals:
            letters = self.env['snailmail.letter'].search([
                ('state', 'in', ['pending', 'error']),
                ('partner_id', 'in', self.ids),
            ])
            letters.write(letter_address_vals)

        return super(ResPartner, self).write(vals)

    @property
    def country_name(self):
        # when sending a letter, thus rendering the report with the snailmail_layout,
        # we need to override the country name to its english version following the
        # dictionary imported in country_utils.py
        if self.env.context.get('snailmail_layout'):
            code = self.country_id.code
            if code in SNAILMAIL_COUNTRIES:
                return SNAILMAIL_COUNTRIES[code]
        return super().country_name

    @api.model
    def _get_address_format(self):
        if self.env.context.get('snailmail_layout') and self.country_id.code == 'DE':
            # Germany requires specific address formatting for Pingen
            result = "%(street)s"
            if self.street2:
                result += " // %(street2)s"
            return result + "\n%(zip)s %(city)s\n%(country_name)s"
        return super()._get_address_format()

    def _prepare_display_address(self, without_name=False, without_country=False):
        address_format, args = super()._prepare_display_address(without_name=without_name, without_country=without_country)
        # When sending a letter, the fields 'street' and 'street2' should be on a single line to fit in the address area
        if self.env.context.get('snailmail_layout') and self.street2 and self.country_id.code != 'DE':
            args['street'] = ', '.join(filter(None, [self.street, self.street2]))
            args['street2'] = ''
        return address_format, args
