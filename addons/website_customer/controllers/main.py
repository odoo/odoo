# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import werkzeug.urls

from odoo import http
from odoo.addons.website.controllers.main import QueryURL
from odoo.addons.website.models.ir_http import sitemap_qs2dom
from odoo.addons.website_google_map.controllers.main import GoogleMap
from odoo.tools.translate import _, LazyTranslate
from odoo.http import request

_lt = LazyTranslate(__name__)


class WebsiteCustomer(GoogleMap):
    _references_per_page = 20

    def _get_gmap_domains(self, **kw):
        if kw.get('dom', '') != "website_customer.customers":
            return super()._get_gmap_domains(**kw)

        current_industry = kw.get('current_industry')
        current_country = kw.get('current_country')

        domain = [('assigned_partner_id', '!=', False)]

        if current_country and current_country != '0':
            domain += [('country_id', '=', int(current_country))]

        if current_industry and current_industry != '0':
            domain += [('industry_id', '=', int(current_industry))]

        return domain

    def sitemap_industry(env, rule, qs):
        if not qs or qs.lower() in '/customers':
            yield {'loc': '/customers'}

        Industry = env['res.partner.industry']
        dom = sitemap_qs2dom(qs, '/customers/industry', Industry._rec_name)
        for industry in Industry.search(dom):
            loc = '/customers/industry/%s' % env['ir.http']._slug(industry)
            if not qs or qs.lower() in loc:
                yield {'loc': loc}

        dom = [('website_published', '=', True), ('assigned_partner_id', '!=', False), ('country_id', '!=', False)]
        dom += sitemap_qs2dom(qs, '/customers/country')
        countries = env['res.partner'].sudo()._read_group(dom, ['country_id'])
        for [country] in countries:
            loc = '/customers/country/%s' % env['ir.http']._slug(country)
            if not qs or qs.lower() in loc:
                yield {'loc': loc}

    @http.route([
        '/customers',
        '/customers/page/<int:page>',
        '/customers/country/<model("res.country"):country>',
        '/customers/country/<model("res.country"):country>/page/<int:page>',
        '/customers/industry/<model("res.partner.industry"):industry>',
        '/customers/industry/<model("res.partner.industry"):industry>/page/<int:page>',
        '/customers/industry/<model("res.partner.industry"):industry>/country/<model("res.country"):country>',
        '/customers/industry/<model("res.partner.industry"):industry>/country/<model("res.country"):country>/page/<int:page>',
    ], type='http', auth="public", website=True, sitemap=sitemap_industry, list_as_website_content=_lt("Customers"), replica=True)
    def customers(self, country=None, industry=None, page=0, **post):
        Tag = request.env['res.partner.tag']
        Partner = request.env['res.partner']
        search_value = post.get('search', '')

        tag_id = post.get('tag_id')
        if tag_id:
            tag_id = request.env['ir.http']._unslug(tag_id)[1] or 0

        def get_groups(search_term, groupby, **filters):
            options = self._get_customer_search_options(
                tag_id=tag_id, no_fuzzy=post.get('noFuzzy'), **filters)
            detail = self.env.website._search_get_details('customers', order=None, options=options)[0]
            domain = Partner._search_build_domain(
                detail['base_domain'], search_term, detail['search_fields'], detail.get('search_extra'))
            return Partner.sudo()._read_group(domain, [groupby], ["__count"], order=groupby)

        def search_customers(country):
            options = self._get_customer_search_options(
                country=country, industry=industry, tag_id=tag_id, no_fuzzy=post.get('noFuzzy'))
            # No offset: with one, the count would only cover the fetched customers.
            return self.env.website._search_with_fuzzy(
                'customers', search_value, offset=0, limit=max(page, 1) * self._references_per_page,
                order=None, options=options)

        # The fallback below only lasts for this search: the next one starts
        # again from the selected country.
        selected_country = country
        partner_count, details, fuzzy_search = search_customers(country)
        # Fallback on all countries if no customer found for the country, even
        # for a corrected term, like the search bar suggests them.
        fallback_all_countries = bool(country and not partner_count)
        if fallback_all_countries:
            country = None
            partner_count, details, fuzzy_search = search_customers(country)
        search_term = fuzzy_search or search_value

        # group by country, based on customers found with the search
        country_groups = get_groups(search_term, 'country_id', industry=industry)

        # group by industry, based on customers found with the search
        industry_groups = get_groups(search_term, 'industry_id')

        if industry:
            if not any(ind.id == industry.id for ind, __ in industry_groups) and industry.exists():
                industry_groups.append((industry, 0))
                industry_groups = sorted(industry_groups, key=lambda group: group[0].name or '')

        industries = [{
            'industry_id_count': sum(count for __, count, in industry_groups),
            'industry_id': (0, _("All Industries")),
        }]
        for g_industry, count in industry_groups:
            industries.append({
                'industry_id_count': count,
                'industry_id': g_industry and (g_industry.id, g_industry.display_name),
            })

        countries = [{
            'country_id_count': sum(count for __, count in country_groups),
            'country_id': (0, _("All Countries")),
        }]
        for g_country, count in country_groups:
            countries.append({
                'country_id_count': count,
                'country_id': g_country and (g_country.id, g_country.sudo().display_name),
            })

        # pager
        keep = QueryURL('/customers', ['industry', 'country'], industry=industry)
        pager = self.env.website.pager(
            url=keep(country=country), total=partner_count, page=page, step=self._references_per_page,
            scope=7, url_args=post
        )

        partners = details[0].get('results', Partner)
        partners = partners[pager['offset']:pager['offset'] + self._references_per_page]
        google_maps_api_key = self.env.website.google_maps_api_key

        tags = Tag.search([('website_published', '=', True), ('partner_ids', 'in', partners.ids)], order='classname, name ASC')
        tag = tag_id and Tag.browse(tag_id) or False

        values = {
            'countries': countries,
            'current_country_id': country.id if country and partners else 0,
            'current_country': country if partners and country else False,
            'industries': industries,
            'current_industry_id': industry.id if industry else 0,
            'current_industry': industry or False,
            'partners': partners,
            'pager': pager,
            # Like the request URL, without the page.
            'customers_url': keep(country=selected_country),
            'post': post,
            'search_path': "?%s" % werkzeug.urls.url_encode(post),
            'search': search_value,
            'search_count': partner_count,
            'fuzzy_search': fuzzy_search,
            'tag': tag,
            'tags': tags,
            'google_maps_api_key': google_maps_api_key,
            'fallback_all_countries': fallback_all_countries,
        }
        return request.render("website_customer.index", values, status=200 if partners else 404)

    def _get_customer_search_options(self, country=None, industry=None, tag_id=None, no_fuzzy=False):
        """ Return the options of the `customers` search type for the current filters. """
        return {
            'searchType': 'customers',
            'allowFuzzy': not no_fuzzy,
            'country': str(country.id) if country else None,
            'industry': str(industry.id) if industry else None,
            'tag_id': str(tag_id) if tag_id else None,
        }

    # Do not use semantic controller due to SUPERUSER_ID
    @http.route(['/customers/<partner_id>'], type='http', auth="public", website=True, replica=True)
    def customers_detail(self, partner_id, **post):
        current_slug = partner_id
        _, partner_id = request.env['ir.http']._unslug(partner_id)
        if partner_id:
            partner = request.env['res.partner'].sudo().browse(partner_id)
            if partner.exists() and partner.website_published:
                if request.env['ir.http']._slug(partner) != current_slug:
                    return request.redirect('/customers/%s' % request.env['ir.http']._slug(partner))
                values = {}
                values['main_object'] = values['partner'] = partner
                return request.render("website_customer.details", values)
        raise request.not_found()
