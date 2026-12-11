# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
import werkzeug

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from odoo.http import request

import logging
_logger = logging.getLogger(__name__)


class WebsiteRoute(models.Model):
    _name = 'website.route'
    _rec_name = 'path'
    _description = "All Website Route"
    _order = 'path'

    path = fields.Char('Route')

    @api.model
    @api.readonly
    def name_search(self, name='', domain=None, operator='ilike', limit=100):
        result = super().name_search(name, domain=domain, operator=operator, limit=limit)
        if not result:
            self._refresh()
            result = super().name_search(name, domain=domain, operator=operator, limit=limit)
        return result

    def _refresh(self):
        _logger.debug("Refreshing website.route")
        ir_http = self.env['ir.http']
        tocreate = []
        paths = {rec.path: rec for rec in self.search([])}
        for url, endpoint in ir_http._generate_routing_rules(self.pool._init_modules, converters=ir_http._get_converters()):
            if 'GET' in (endpoint.routing.get('methods') or ['GET']):
                if paths.get(url):
                    paths.pop(url)
                else:
                    tocreate.append({'path': url})

        if tocreate:
            _logger.info("Add %d website.route" % len(tocreate))
            self.create(tocreate)

        if paths:
            find = self.search([('path', 'in', list(paths.keys()))])
            _logger.info("Delete %d website.route" % len(find))
            find.unlink()


class WebsiteRewrite(models.Model):
    _name = 'website.rewrite'
    _description = "Website rewrite"

    name = fields.Char('Name')
    website_id = fields.Many2one('website', string="Website", ondelete='cascade', index=True)
    active = fields.Boolean(default=True)
    url_from = fields.Char('URL from', index=True, required=True)
    route_id = fields.Many2one('website.route')
    url_to = fields.Char("URL to")
    redirect_type = fields.Selection([
        ('404', '404 Not Found'),
        ('301', '301 Moved permanently'),
        ('302', '302 Moved temporarily'),
        ('308', '308 Redirect / Rewrite'),
    ], string='Action', default="301", required=True,
        help='''Type of redirect/Rewrite:\n
        301 Moved permanently: The browser will keep in cache the new url.
        302 Moved temporarily: The browser will not keep in cache the new url and ask again the next time the new url.
        404 Not Found: If you want remove a specific page/controller (e.g. Ecommerce is installed, but you don't want /shop on a specific website)
        308 Redirect / Rewrite: If you want rename a controller with a new url. (Eg: /shop -> /garden - Both url will be accessible but /shop will automatically be redirected to /garden)
    ''')
    is_url_from_exist = fields.Boolean(compute='_compute_is_url_from_exist', default=False)

    sequence = fields.Integer()

    @api.depends('url_from', 'redirect_type', 'website_id')
    def _compute_is_url_from_exist(self):
<<<<<<< 3899fb2c5ab7abcba8518bdba342e32b4e138753
        all_websites = self.env['website'].search([])
        self.is_url_from_exist = False
        # The redirection is served as a fallback when the visitors end up in a
        # 404 or a 403 (e.g. missing or unpublished record), so the url is
        # checked as the visitors of each website of the redirection.
        url_by_rewrite = {
            rewrite: rewrite.url_from.split('?')[0].rstrip('/') or '/'
            for rewrite in self
            if rewrite.redirect_type in ('301', '302') and rewrite.url_from
        }
        for website in all_websites:
            rewrites = [
                rewrite for rewrite in url_by_rewrite
                if website in (rewrite.website_id or all_websites)
            ]
            if not rewrites:
                continue
            served_urls = website.with_user(website.user_id)._get_served_urls(
                {url_by_rewrite[rewrite] for rewrite in rewrites}, only_published=True,
            )
            for rewrite in rewrites:
                if url_by_rewrite[rewrite] in served_urls:
                    rewrite.is_url_from_exist = True
                    del url_by_rewrite[rewrite]
||||||| 370206b888c1433ac1e49cd5f8b9e9f79c9a4c39
        for rewrite in self:
            exists = False
            if rewrite.url_from and rewrite.redirect_type in ['301', '302']:
                url = rewrite.url_from.rstrip('/')
                exists = self.env['website.page'].search_count([('url', '=', rewrite.url_from)], limit=1) > 0
                if not exists:
                    try:
                        self.env['ir.http']._match(url)
                        exists = True
                    except werkzeug.exceptions.NotFound:
                        exists = False

            rewrite.is_url_from_exist = exists
=======
        for rewrite in self:
            exists = False
            if rewrite.url_from and rewrite.redirect_type in ['301', '302']:
                url = rewrite.url_from.rstrip('/')
                exists = self.env['website.page'].search_count([('url', '=', rewrite.url_from)], limit=1) > 0
                # `_match` needs the HTTP request
                if not exists and request:
                    try:
                        self.env['ir.http']._match(url)
                        exists = True
                    except werkzeug.exceptions.NotFound:
                        exists = False

            rewrite.is_url_from_exist = exists
>>>>>>> ad4a782d3ccfe73e41d103f7e5251530fea6a1f3

    @api.onchange('route_id')
    def _onchange_route_id(self):
        self.url_from = self.route_id.path
        self.url_to = self.route_id.path

    @api.constrains('url_to', 'url_from', 'redirect_type')
    def _check_url_to(self):
        for rewrite in self:
            if rewrite.redirect_type in ['301', '302', '308']:
                if not rewrite.url_to:
                    raise ValidationError(_('"URL to" cannot be empty.'))
                if rewrite.url_to.startswith('#') or rewrite.url_from.startswith('#'):
                    raise ValidationError(_("URL must not start with '#'."))
                if rewrite.url_to.split('#')[0] == rewrite.url_from.split('#')[0]:
                    raise ValidationError(_("base URL of 'URL to' should not be same as 'URL from'."))

            if rewrite.redirect_type == '308':
                if not rewrite.url_to.startswith('/'):
                    raise ValidationError(_('"URL to" must start with a leading slash.'))
                for param in re.findall('/<.*?>', rewrite.url_from):
                    if param not in rewrite.url_to:
                        raise ValidationError(_('"URL to" must contain parameter %s used in "URL from".', param))
                for param in re.findall('/<.*?>', rewrite.url_to):
                    if param not in rewrite.url_from:
                        raise ValidationError(_('"URL to" cannot contain parameter %s which is not used in "URL from".', param))

                if rewrite.url_to == '/':
                    raise ValidationError(_('"URL to" cannot be set to "/". To change the homepage content, use the "Homepage URL" field in the website settings or the page properties on any custom page.'))

                if any(
                    rule for rule in self.env['ir.http'].routing_map().iter_rules()
                    # Odoo routes are normally always defined without trailing
                    # slashes + strict_slashes=False, but there are exceptions.
                    if rule.rule.rstrip('/') == rewrite.url_to.rstrip('/')
                ):
                    raise ValidationError(_('"URL to" cannot be set to an existing page.'))

                try:
                    converters = self.env['ir.http']._get_converters()
                    routing_map = werkzeug.routing.Map(strict_slashes=False, converters=converters)
                    rule = werkzeug.routing.Rule(rewrite.url_to)
                    routing_map.add(rule)
                except ValueError as e:
                    raise ValidationError(_('"URL to" is invalid: %s', e)) from e

    @api.depends('redirect_type')
    def _compute_display_name(self):
        for rewrite in self:
            rewrite.display_name = f"{rewrite.redirect_type} - {rewrite.name}"

    @staticmethod
    def _generate_name(url_from, url_to, redirect_type):
        if redirect_type == '404':
            return _('%(url)s not found', url=url_from)
        return _('%(url_from)s to %(url_to)s', url_from=url_from, url_to=url_to)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('redirect_type'):
                if not vals.get('url_to'):
                    vals['redirect_type'] = '404'
                else:
                    vals['redirect_type'] = '301'

            if not vals.get('name'):
                vals['name'] = self._generate_name(vals.get('url_from'), vals.get('url_to'), vals.get('redirect_type'))
        rewrites = super().create(vals_list)
        if set(rewrites.mapped('redirect_type')) & {'308', '404'}:
            self._invalidate_routing()
        return rewrites

    def write(self, vals):
        need_invalidate = set(self.mapped('redirect_type')) & {'308', '404'}
        res = super(WebsiteRewrite, self).write(vals)
        need_invalidate |= set(self.mapped('redirect_type')) & {'308', '404'}
        if need_invalidate:
            self._invalidate_routing()
        return res

    def unlink(self):
        need_invalidate = set(self.mapped('redirect_type')) & {'308', '404'}
        res = super(WebsiteRewrite, self).unlink()
        if need_invalidate:
            self._invalidate_routing()
        return res

    def _invalidate_routing(self):
        # Call invalidate_ormcache for routing on all workers to reload routing table.
        # Note that only 404 and 308 redirection alter the routing map:
        # - 404: remove entry from routing map
        # - 301/302: served as fallback later if path not found in routing map
        # - 308: add "alias" (`redirect_to`) in routing map
        self.env.transaction.invalidate_ormcache('routing')

    def refresh_routes(self):
        self.env['website.route']._refresh()

    @api.model
    def get_import_templates(self):
        return [{
            'label': _("Import Template for Redirects"),
            'template': '/website/static/xls/redirects_import_template.xlsx',
        }]
