# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import urlencode

from odoo import api, models
from odoo.fields import Domain


class ResPartner(models.Model):
    _name = 'res.partner'
    _inherit = ['res.partner', 'website.searchable.mixin']

    @api.model
    def _search_get_option_id(self, options, key):
        """ Return the id of the record a search option holds, as a slug or as an id. """
        return self.env['ir.http']._unslug(str(options.get(key) or ''))[1]

    @api.model
    def _search_get_partners_domain(self, website, options):
        """ Return the domain of the partners listed on /partners for the given options. """
        domain = Domain.AND([
            Domain('grade_id', '!=', False),
            Domain('website_published', '=', True),
            Domain('grade_id.active', '=', True),
        ])
        if not self.env.user.has_group('website.group_website_restricted_editor'):
            domain &= Domain('grade_id.website_published', '=', True)
        if website.is_view_active('website_partnership.companies_only_setting'):
            domain &= Domain('is_company', '=', True)
        grade_id = self._search_get_option_id(options, 'grade')
        if grade_id and website.is_view_active('website_partnership.categories_setting'):
            domain &= Domain('grade_id', '=', grade_id)
        return domain

    @api.model
    def _search_get_detail(self, website, order, options):
        if options.get('searchType') != 'partners':
            return super()._search_get_detail(website, order, options)

        def search_in_state_country(env, search_term):
            # Match the state and country names, which are part of the shown location.
            return Domain('id', 'in', env['res.partner'].sudo()._search(
                Domain('state_id.name', 'ilike', search_term)
                | Domain('country_id.name', 'ilike', search_term),
            ))

        search_fields = ['name', 'website_description']
        search_extra = None
        mapping = {'name': {'name': 'name', 'type': 'text', 'match': True}}
        # Only search the address when the partner page shows it.
        if website.is_view_active('website_partnership.contact_details'):
            search_fields += ['street', 'street2', 'city', 'zip']
            search_extra = search_in_state_country
            # Before the description, so that a matching address is shown instead.
            mapping['partner_location'] = {'name': 'partner_location', 'type': 'text', 'match': True}
        mapping.update({
            'website_url': {'name': 'website_url', 'type': 'text', 'truncate': False},
            'description': {
                'name': 'website_description',
                'type': 'text',
                'html': True,
                'match': True,
            },
            'image_url': {'name': 'image_url', 'type': 'html'},
        })
        return {
            'model': 'res.partner',
            'partner_search_type': 'partners',
            'base_domain': [self._search_get_partners_domain(website, options)],
            'requires_sudo': True,
            'search_fields': search_fields,
            'search_extra': search_extra,
            'fetch_fields': ['name', 'website_description'],
            'mapping': mapping,
            'icon': 'handshake',
            'group_name': self.env._("Partners"),
            'order': 'complete_name ASC, id ASC',
        }

    @api.model
    def _search_fetch(self, search_detail, search, offset, limit, order):
        results, count = super()._search_fetch(search_detail, search, offset, limit, order)
        return results.with_context(website_partner_search_type=search_detail.get('partner_search_type')), count

    def _search_render_results(self, fetch_fields, mapping, icon, limit):
        results_data = super()._search_render_results(fetch_fields, mapping, icon, limit)
        search_type = self.env.context.get('website_partner_search_type')
        if not search_type:
            return results_data
        link_to_page = (
            search_type == 'partners'
            and self.env.website.is_view_active('website_partnership.linked_partner_page_setting')
        )
        for partner, data in zip(self, results_data):
            data['image_url'] = f'/web/image/res.partner/{partner.id}/avatar_128'
            if search_type == 'partners':
                # Without partner pages, lead to the partners list showing that partner.
                data['website_url'] = (
                    partner.website_url if link_to_page
                    else f"/partners?{urlencode({'search': partner.name})}"
                )
                if 'partner_location' in mapping:
                    data['partner_location'] = ", ".join(filter(None, [
                        partner.street,
                        partner.street2,
                        " ".join(filter(None, [partner.zip, partner.city])),
                        partner.state_id.name,
                        partner.country_id.name,
                    ]))
        return results_data
