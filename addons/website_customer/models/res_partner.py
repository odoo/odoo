# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.fields import Domain


class ResPartner(models.Model):
    _inherit = 'res.partner'

    website_tag_ids = fields.Many2many(
        'res.partner.tag',
        'res_partner_res_partner_tag_rel',
        'partner_id',
        'tag_id',
        string='Website tags',
        help="Filter published customers on the .../customers website page",
    )

    def get_backend_menu_id(self):
        return self.env.ref('contacts.menu_contacts').id

    @api.model
    def _search_get_detail(self, website, order, options):
        """ Return the search detail of the `customers` search type. """
        if options.get('searchType') != 'customers':
            return super()._search_get_detail(website, order, options)
        domain = Domain('website_published', '=', True) & Domain('assigned_partner_id', '!=', False)
        if tag_id := self._search_get_option_id(options, 'tag_id'):
            domain &= Domain('website_tag_ids', 'in', tag_id)
        if industry_id := self._search_get_option_id(options, 'industry'):
            domain &= Domain('industry_id', '=', industry_id)
        if country_id := self._search_get_option_id(options, 'country'):
            domain &= Domain('country_id', '=', country_id)

        def search_in_industry(env, search_term):
            return Domain('id', 'in', env['res.partner'].sudo()._search(
                Domain('industry_id.name', 'ilike', search_term)))

        return {
            'model': 'res.partner',
            'partner_search_type': 'customers',
            'base_domain': [domain],
            # Customers are listed with sudo; their domain enforces the publication.
            'requires_sudo': True,
            'search_fields': ['name', 'website_description'],
            'search_extra': search_in_industry,
            'fetch_fields': ['id', 'name', 'website_description'],
            'mapping': {
                'name': {'name': 'name', 'type': 'text', 'match': True},
                'website_url': {'name': 'website_url', 'type': 'text', 'truncate': False},
                'tags': {'name': 'industry', 'type': 'tags', 'match': True},
                'description': {
                    'name': 'website_description',
                    'type': 'text',
                    'html': True,
                    'match': True,
                },
                'image_url': {'name': 'image_url', 'type': 'html'},
            },
            'icon': 'business',
            'group_name': self.env._("Customers"),
            'order': 'complete_name ASC, id DESC',
        }

    def _search_render_results(self, fetch_fields, mapping, icon, limit):
        results_data = super()._search_render_results(fetch_fields, mapping, icon, limit)
        if self.env.context.get('website_partner_search_type') == 'customers':
            slug = self.env['ir.http']._slug
            for partner, data in zip(self, results_data):
                data['industry'] = partner.industry_id.read(['name'])
                data['website_url'] = f'/customers/{slug(partner)}'
        return results_data


class ResPartnerTag(models.Model):
    _name = 'res.partner.tag'

    _description = 'Partner Tags - These tags can be used on website to find customers by sector, or ...'
    _inherit = ['website.published.mixin']

    @api.model
    def get_selection_class(self):
        classname = ['info', 'primary', 'success', 'warning', 'danger']
        return [(x, str.title(x)) for x in classname]

    name = fields.Char('Category Name', required=True, translate=True)
    partner_ids = fields.Many2many('res.partner', 'res_partner_res_partner_tag_rel', 'tag_id', 'partner_id', string='Partners')
    classname = fields.Selection('get_selection_class', 'Class', default='info', help="Bootstrap class to customize the color", required=True)
    active = fields.Boolean('Active', default=True)

    def _default_is_published(self):
        return True
