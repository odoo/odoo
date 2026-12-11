# Part of Odoo. See LICENSE file for full copyright and licensing details.

import copy
import fnmatch
import functools
import hashlib
import inspect
import json
import logging
import re
import requests
import types
import unicodedata
import werkzeug.routing

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from lxml import etree, html
from markupsafe import Markup
from requests import RequestException
from urllib.parse import urlsplit
from werkzeug import urls

from odoo import api, fields, models, modules, tools, release
from odoo.addons.website.models.ir_http import sitemap_qs2dom
from odoo.addons.website.tools import (
    adapt_dark_palette_content,
    is_draft_active,
    root_view,
    similarity_score,
    text_from_html,
)
from odoo.addons.portal.controllers.portal import pager
from odoo.addons.iap.tools import iap_tools
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.fields import Domain
from odoo.http import request
from odoo.models import Query
from odoo.modules.module import get_manifest
from odoo.tools import BinaryBytes, BinaryValue, file_open, lazy
from odoo.tools.image import image_process
from odoo.tools.sql import SQL, escape_like_value
from odoo.tools.translate import _

logger = logging.getLogger(__name__)


DEFAULT_CDN_FILTERS = [
    "^/[^/]+/static/",
    "^/web/(css|js)/",
    "^/web/image",
    "^/web/content",
    "^/web/assets",
    # retrocompatibility
    "^/website/image/",
]

DEFAULT_WEBSITE_ENDPOINT = 'https://website.api.odoo.com'
DEFAULT_OLG_ENDPOINT = 'https://olg.api.odoo.com'
# Same website types than in configurator.js
WEBSITE_TYPE_MODULES = {
    'ecommerce': 'website_sale',
    'blog': 'website_blog',
    'event': 'website_event',
    'elearning': 'website_slides',
}

DEFAULT_BLOCKED_THIRD_PARTY_DOMAINS = '\n'.join([  # noqa: FLY002
    'youtu.be', 'youtube.com', 'youtube-nocookie.com',
    'instagram.com', 'instagr.am', 'ig.me',
    'vimeo.com',  # 'player.vimeo.com', 'vimeo.com',
    'dailymotion.com', 'dai.ly',
    'tudou.com',
    'facebook.com', 'facebook.net', 'fb.com', 'fb.me', 'fb.watch',
    'tiktok.com',
    'x.com', 'twitter.com', 't.co',
    # List from https://www.google.com/supported_domains
    'google.com', 'google.ad', 'google.ae', 'google.com.af', 'google.com.ag', 'google.al',
    'google.am', 'google.co.ao', 'google.com.ar', 'google.as', 'google.at', 'google.com.au',
    'google.az', 'google.ba', 'google.com.bd', 'google.be', 'google.bf', 'google.bg',
    'google.com.bh', 'google.bi', 'google.bj', 'google.com.bn', 'google.com.bo', 'google.com.br',
    'google.bs', 'google.bt', 'google.co.bw', 'google.by', 'google.com.bz', 'google.ca',
    'google.cd', 'google.cf', 'google.cg', 'google.ch', 'google.ci', 'google.co.ck', 'google.cl',
    'google.cm', 'google.cn', 'google.com.co', 'google.co.cr', 'google.com.cu', 'google.cv',
    'google.com.cy', 'google.cz', 'google.de', 'google.dj', 'google.dk', 'google.dm',
    'google.com.do', 'google.dz', 'google.com.ec', 'google.ee', 'google.com.eg', 'google.es',
    'google.com.et', 'google.fi', 'google.com.fj', 'google.fm', 'google.fr', 'google.ga',
    'google.ge', 'google.gg', 'google.com.gh', 'google.com.gi', 'google.gl', 'google.gm',
    'google.gr', 'google.com.gt', 'google.gy', 'google.com.hk', 'google.hn', 'google.hr',
    'google.ht', 'google.hu', 'google.co.id', 'google.ie', 'google.co.il', 'google.im',
    'google.co.in', 'google.iq', 'google.is', 'google.it', 'google.je', 'google.com.jm',
    'google.jo', 'google.co.jp', 'google.co.ke', 'google.com.kh', 'google.ki', 'google.kg',
    'google.co.kr', 'google.com.kw', 'google.kz', 'google.la', 'google.com.lb', 'google.li',
    'google.lk', 'google.co.ls', 'google.lt', 'google.lu', 'google.lv', 'google.com.ly',
    'google.co.ma', 'google.md', 'google.me', 'google.mg', 'google.mk', 'google.ml',
    'google.com.mm', 'google.mn', 'google.com.mt', 'google.mu', 'google.mv', 'google.mw',
    'google.com.mx', 'google.com.my', 'google.co.mz', 'google.com.na', 'google.com.ng',
    'google.com.ni', 'google.ne', 'google.nl', 'google.no', 'google.com.np', 'google.nr',
    'google.nu', 'google.co.nz', 'google.com.om', 'google.com.pa', 'google.com.pe', 'google.com.pg',
    'google.com.ph', 'google.com.pk', 'google.pl', 'google.pn', 'google.com.pr', 'google.ps',
    'google.pt', 'google.com.py', 'google.com.qa', 'google.ro', 'google.ru', 'google.rw',
    'google.com.sa', 'google.com.sb', 'google.sc', 'google.se', 'google.com.sg', 'google.sh',
    'google.si', 'google.sk', 'google.com.sl', 'google.sn', 'google.so', 'google.sm', 'google.sr',
    'google.st', 'google.com.sv', 'google.td', 'google.tg', 'google.co.th', 'google.com.tj',
    'google.tl', 'google.tm', 'google.tn', 'google.to', 'google.com.tr', 'google.tt',
    'google.com.tw', 'google.co.tz', 'google.com.ua', 'google.co.ug', 'google.co.uk',
    'google.com.uy', 'google.co.uz', 'google.com.vc', 'google.co.ve', 'google.co.vi',
    'google.com.vn', 'google.vu', 'google.ws', 'google.rs', 'google.co.za', 'google.co.zm',
    'google.co.zw', 'google.cat',
])

CTA_PRIORITY_DEFAULT = 10


class Website(models.CachedModel):
    _name = 'website'
    _inherit = ['website', 'website.structured_data.mixin']
    _description = "Website"
    _order = "sequence, id"

    def website_domain(self):
        return Domain('website_id', 'in', [False, *self.ids])

    def _active_languages(self):
        return self.env['res.lang'].search([]).ids

    def _default_language(self):
        lang_code = self.env['ir.default']._get('res.partner', 'lang')
        def_lang_id = self.env['res.lang']._get_data(code=lang_code).id
        return def_lang_id or self._active_languages()[0]

    language_ids = fields.Many2many(
        'res.lang', 'website_lang_rel', 'website_id', 'lang_id', string="Languages",
        default=_active_languages, ui_required=True)
    language_count = fields.Integer('Number of languages', compute='_compute_language_count')
    default_lang_id = fields.Many2one('res.lang', string="Default Language", default=_default_language, required=True)
    auto_redirect_lang = fields.Boolean('Autoredirect Language', default=True, help="Should users be redirected to their browser's language")
    cookies_bar = fields.Boolean('Cookies Bar', help="Display a customizable cookies bar on your website.")
    cookie_policy_id = fields.Many2one(
        'website.page',
        string="Cookie Policy Page",
        help="Page used as the Cookie Policy link in the cookies bar.",
        ondelete='restrict',
    )
    configurator_done = fields.Boolean(help='True if configurator has been completed or ignored')
    brief = fields.Text(string="Brief", help="A short description of what this website is about: industry, aim of the website, vibe. AI features read it to tailor their output.")
    block_third_party_domains = fields.Boolean(
        'Block 3rd-party domains',
        help="Block 3rd-party domains that may track users (YouTube, Google Maps, etc.).",
        default=True)
    custom_blocked_third_party_domains = fields.Text(
        'User list of blocked 3rd-party domains',
        groups='website.group_website_designer',
        translate=False)
    blocked_third_party_domains = fields.Text(
        'List of blocked 3rd-party domains',
        compute='_compute_blocked_third_party_domains')

    def _default_logo(self):
        with file_open('website/static/src/img/website_logo.svg', 'rb') as f:
            return BinaryBytes(f.read())

    logo = fields.Binary('Website Logo', default=_default_logo, help="Display this logo on the website.")
    social_default_image = fields.Binary(string="Default Social Share Image", help="If set, replaces the website logo as the default social share image.")
    has_social_default_image = fields.Boolean(compute='_compute_has_social_default_image', store=True)

    google_analytics_key = fields.Char('Google Analytics Key')
    google_search_console = fields.Char(help='Google key, or Enable to access first reply')

    google_maps_api_key = fields.Char('Google Maps API Key')

    plausible_shared_key = fields.Char()
    plausible_site = fields.Char()

    cdn_activated = fields.Boolean('Content Delivery Network (CDN)')
    cdn_url = fields.Char('CDN Base URL', default='')
    cdn_filters = fields.Text('CDN Filters', default=lambda s: '\n'.join(DEFAULT_CDN_FILTERS), help="URL matching those filters will be rewritten using the CDN Base URL")
    partner_id = fields.Many2one(related='user_id.partner_id', string='Public Partner', readonly=False)
    menu_id = fields.Many2one('website.menu', compute='_compute_menu', string='Main Menu')
    menu_draft = fields.Json(groups='website.group_website_designer', copy=False)
    homepage_url = fields.Char(help='E.g. /contactus or /shop')
    custom_code_head = fields.Html('Custom <head> code', sanitize=False)
    custom_code_footer = fields.Html('Custom end of <body> code', sanitize=False)

    robots_txt = fields.Html('Robots.txt', translate=False, groups='website.group_website_designer', sanitize=False)
    llms_txt = fields.Text('LLMs.txt', translate=False)

    header_search_type = fields.Char(
        string="Header Search Scope",
        help="Type of records the header search bar searches within.",
        default='all',
        required=True,
    )
    header_search_order_by = fields.Char(
        string="Header Search Sort",
        help="Order in which the header search bar sorts its results.",
        default='name asc',
        required=True,
    )
    header_search_limit = fields.Integer(
        string="Header Search Suggestions",
        help="Number of autocomplete suggestions of the header search bar, 0 to disable them.",
        default=30,
    )

    def _default_favicon(self):
        with file_open('web/static/img/favicon.ico', 'rb') as f:
            return BinaryBytes(f.read(), filename='favicon.ico')

    favicon = fields.Binary(string="Website Favicon", help="This field holds the image used to display a favicon on the website.", default=_default_favicon)
    theme_id = fields.Many2one('ir.module.module', help='Installed theme')

    specific_user_account = fields.Boolean('Specific User Account', help='If True, new accounts will be associated to the current website')
    auth_signup_uninvited = fields.Selection([
        ('b2b', 'On invitation'),
        ('b2c', 'Free sign up'),
    ], string='Customer Account', default='b2b')

    @api.onchange('language_ids')
    def _onchange_language_ids(self):
        language_ids = self.language_ids._origin
        if language_ids and self.default_lang_id not in language_ids:
            self.default_lang_id = language_ids[0]

    @api.depends('social_default_image')
    def _compute_has_social_default_image(self):
        for website in self:
            website.has_social_default_image = bool(website.social_default_image)

    @api.depends('language_ids')
    def _compute_language_count(self):
        for website in self:
            website.language_count = len(website.language_ids)

    @api.depends('menu_draft')
    @api.depends_context('draft_preview', 'website_version')
    def _compute_menu(self):
        # prefetch all accessible menus at once
        all_menus = self.env['website.menu'].search_fetch(Domain('website_id', 'in', self.ids))

        # use field parent_id (1 query) to determine field child_id (2 queries by level)
        children = dict.fromkeys(all_menus, ())
        for menu in all_menus:
            if menu.parent_id and menu.parent_id in all_menus:
                children[menu.parent_id] += (menu.id,)
        for menu, child_items in children.items():
            menu._fields['child_id']._update_cache(menu, child_items)

        for website in self:
            menus = all_menus.filtered(lambda m: m.website_id == website)

            # prefetch every website.page and ir.ui.view at once
            menus.mapped('is_visible')

            top_menus = menus.filtered(lambda m: not m.parent_id)
            website.menu_id = top_menus[:1].id
            if version_id := self.env.context.get('website_version'):
                overlay = self.env['website.version']._get_overlay(version_id).get('website', {})
                draft = website.id in overlay and website._get_menu_draft_to(overlay[website.id]['menus'])
            else:
                draft = self.env.context.get('draft_preview') and website.sudo().menu_draft
            if draft:
                website.menu_id = website._get_draft_menu(website.menu_id, draft)

    def _get_menu_snapshot(self):
        """ Return the values of the saved menus of the website. """
        self.ensure_one()
        Menu = self.env['website.menu']
        root = Menu.search([('website_id', '=', self.id), ('parent_id', '=', False)], limit=1)
        menus = Menu.search([('id', 'child_of', root.id)]) - root
        return [{
            'id': menu.id,
            'name': menu.name,
            'url': menu.url,
            'new_window': menu.new_window,
            'sequence': menu.sequence,
            'parent_id': menu.parent_id.id,
            'page_id': menu.page_id.id,
        } for menu in menus]

    def _get_menu_draft_to(self, snapshot):
        """ Return the draft changing the saved menus into the given snapshot
        of them, if they differ. """
        self.ensure_one()
        saved_menus = {menu['id']: menu for menu in self._get_menu_snapshot()}
        deleted_ids = {menu['id'] for menu in snapshot} - saved_menus.keys()
        page_ids = set(self.env['website.page'].browse(menu['page_id'] for menu in snapshot if menu['page_id']).exists().ids)

        def ref(menu_id):
            return f'restored-{menu_id}' if menu_id in deleted_ids else menu_id

        data = []
        for menu in snapshot:
            if menu != saved_menus.get(menu['id']):
                data.append({
                    **menu,
                    'id': ref(menu['id']),
                    'parent_id': ref(menu['parent_id']),
                    'page_id': menu['page_id'] in page_ids and menu['page_id'],
                })
        to_delete = sorted(saved_menus.keys() - {menu['id'] for menu in snapshot})
        return (data or to_delete) and {'data': data, 'to_delete': to_delete}

    def _website_version_capture(self):
        self.ensure_one()
        if not self.sudo().menu_draft:
            return []
        # The names are saved in the language of the user only.
        return [{'res_model': self._name, 'res_id': self.id, 'value': {'menus': self._get_menu_snapshot()}}]

    @api.model
    def _website_version_restore(self, lines):
        for line in lines:
            website = self.browse(line.res_id)
            website.sudo().menu_draft = website._get_menu_draft_to(line.value['menus'])

    def _has_draft(self):
        self.ensure_one()
        Assets = self.env['website.assets']
        return bool(
            self.sudo().menu_draft
            or any(self._get_draft_records())
            or Assets._get_draft_attachments(self.id)
            or Assets._get_draft_assets(self.id)
        )

    def get_draft_changes(self):
        """ Describe to the user what the draft changes. """
        self.ensure_one()
        Assets = self.env['website.assets']
        return self._describe_changes(
            *self._get_draft_records(),
            has_theme=bool(Assets._get_draft_attachments(self.id) or Assets._get_draft_assets(self.id)),
            has_menu=bool(self.sudo().menu_draft),
        )

    @api.model
    def _describe_changes(self, views, pages, has_theme, has_menu):
        """ Describe to the user a change of the given views and pages, of the
        theme and of the menu. """
        changes = {}

        def add(kind, name=None, url=None, key=None):
            changes.setdefault((kind, name), {'type': kind, 'name': name, 'url': url, 'key': key})

        for view in views:
            view = root_view(view)
            page = view.first_page_id
            if page:
                add('page', page.name, page.url, view.key)
            else:
                add('template', self.env._("Header and footer") if view.key == 'web.frontend_layout' else view.name, key=view.key)
        for page in pages:
            add('page', page.name, page.url, page.key)
        if has_theme:
            add('theme', self.env._("Theme"))
        if has_menu:
            add('menu', self.env._("Menu"))
        return list(changes.values())

    def _get_draft_menu(self, root, draft):
        """ Return ``root`` with the draft changes applied to its menus. """
        self.ensure_one()
        Menu = self.env['website.menu']
        saved_menus = Menu.search([('id', 'child_of', root.id)]) - root
        menus = {
            menu.id: {'id': menu.id, 'parent_id': menu.parent_id.id, 'sequence': menu.sequence}
            for menu in saved_menus if menu.id not in draft['to_delete']
        }
        for menu in draft['data']:
            if isinstance(menu['id'], str) or menu['id'] in menus:
                menus.setdefault(menu['id'], {}).update(menu)
        children = defaultdict(list)
        for menu in menus.values():
            children[menu['parent_id']].append(menu)

        def make(menu, origin):
            child_ids = Menu
            for child in sorted(children[menu['id']], key=lambda m: m['sequence']):
                child_ids |= make(child, saved_menus.browse(child['id']) if isinstance(child['id'], int) else None)
            values = {field: menu[field] for field in ('name', 'url', 'new_window', 'sequence') if field in menu}
            return Menu.new({**values, 'child_id': child_ids}, origin=origin, ref=menu['id'])

        return make({'id': root.id}, root)

    def _add_draft_menu(self, page_id):
        self.ensure_one()
        Menu = self.env['website.menu']
        page = self.env['website.page'].browse(page_id)
        top_menus = Menu.get_tree(self.id, draft=True)['children']
        Menu.save_draft(self.id, {'data': [{
            'id': f'menu_page_{page.id}',
            'name': page.name,
            'url': page.url,
            'page_id': page.id,
            'new_window': False,
            'sequence': max((node['fields']['sequence'] for node in top_menus), default=0) + 1,
            'parent_id': self.with_context(draft_preview=False).menu_id.id,
        }]})

    def _publish_menu_draft(self):
        """ Save the draft changes, skipping the menus that were deleted
        meanwhile, or whose parent or page was. """
        Menu = self.env['website.menu']
        for website in self.sudo().filtered('menu_draft'):
            draft = copy.deepcopy(website.menu_draft)
            saved_ids = Menu.browse({
                menu_id
                for menu in draft['data']
                for menu_id in (menu['id'], menu.get('parent_id'))
                if menu_id and isinstance(menu_id, int)
            } | set(draft['to_delete'])).exists().ids
            page_ids = self.env['website.page'].browse(
                {menu['page_id'] for menu in draft['data'] if menu.get('page_id')}
            ).exists().ids

            def is_saved(menu_id):
                return not menu_id or isinstance(menu_id, str) or menu_id in saved_ids

            Menu.save(website.id, {
                'data': [
                    menu for menu in draft['data']
                    if is_saved(menu['id']) and is_saved(menu.get('parent_id'))
                    and (not menu.get('page_id') or menu['page_id'] in page_ids)
                ],
                'to_delete': [menu_id for menu_id in draft['to_delete'] if menu_id in saved_ids],
            })
            website.menu_draft = False

    @api.depends('custom_blocked_third_party_domains')
    def _compute_blocked_third_party_domains(self):
        for website in self:
            custom_list = website.sudo().custom_blocked_third_party_domains

            full_list = DEFAULT_BLOCKED_THIRD_PARTY_DOMAINS
            if custom_list:
                # Note: each line of the custom list is already ensured to not
                # have leading or trailing whitespaces.
                lines = custom_list.splitlines()
                custom_domains = '\n'.join([line for line in lines if line[0] != '#'])
                if lines[0].startswith("#ignore_default"):
                    full_list = custom_domains
                else:
                    full_list += f"\n{custom_domains}"

            website.blocked_third_party_domains = full_list

    def _get_blocked_third_party_domains_list(self):
        return self.blocked_third_party_domains.split('\n')

    def _get_blocked_iframe_containers_classes(self):
        return {
            's_map',
            's_instagram_page',
            'o_facebook_page',
            'o_background_video',
            'media_iframe_video',
        }

    # self.env.uid for ir.rule groups on menu
    @api.ormcache('self.env.uid', 'self.id', cache='templates')
    def is_menu_cache_disabled(self):
        """
        Checks if the website menu contains a record like url.
        :return: True if the menu contains a record like url
        """
        return any(self.env['website.menu'].search_fetch(Domain('website_id', '=', self.id), ['url']).filtered(
            lambda menu: re.search(r"[/](([^/=?&]+-)?[0-9]+)([/]|$)", menu.url) or menu.sudo().group_ids
        ))

    @api.model
    def name_create(self, name):
        if 'import_file' in self.env.context:
            raise ValueError("Websites cannot be created from an import file.")
        return super().name_create(name)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._handle_create_write(vals)

            if 'default_lang_id' not in vals:
                vals['default_lang_id'] = self._default_language()
            if 'user_id' not in vals:
                company = self.env['res.company'].browse(vals.get('company_id'))
                vals['user_id'] = company._get_public_user().id if company else self.env.ref('base.public_user').id

        websites = super().create(vals_list)
        websites._ensure_logo_media_attachment()
        websites.company_id._compute_website_id()
        for website in websites:
            website._bootstrap_homepage()

        if not self.env.user.has_group('website.group_multi_website') and self.search_count([]) > 1:
            all_user_groups = 'base.group_portal,base.group_user,base.group_public'
            groups = self.env['res.groups'].concat(self.env.ref(it) for it in all_user_groups.split(','))
            groups.write({'implied_ids': [(4, self.env.ref('website.group_multi_website').id)]})

        self._ensure_default_website_consistency()

        return websites

    def write(self, vals):
        public_user_to_change_websites = self.env['website']
        original_company = self.company_id
        values = vals
        self._handle_create_write(values)

        if 'company_id' in values and 'user_id' not in values:
            public_user_to_change_websites = self.filtered(lambda w: w.sudo().user_id.company_id.id != values['company_id'])
            if public_user_to_change_websites:
                company = self.env['res.company'].browse(values['company_id'])
                super(Website, public_user_to_change_websites).write(dict(values, user_id=company and company._get_public_user().id))

        default_policy_pages_to_unlink = self.env['website.page']
        websites_to_write = self - public_user_to_change_websites
        result = True
        if 'cookies_bar' in values or ('cookie_policy_id' in values and not values['cookie_policy_id']):
            default_policy_pages = self.env['website.page'].search([
                ('website_id', 'in', self.ids),
                ('url', '=', '/cookie-policy'),
            ])
            for website in self:
                default_policy_page = default_policy_pages.filtered(lambda page: page.website_id == website)
                if not values.get('cookies_bar', website.cookies_bar):
                    default_policy_pages_to_unlink |= default_policy_page
                    values['cookie_policy_id'] = False
                elif not values.get('cookie_policy_id', website.cookie_policy_id):
                    cookies_view = self.env.ref('website.cookie_policy', raise_if_not_found=False)
                    if cookies_view:
                        cookies_view.with_context(website_id=website.id).write({'website_id': website.id})
                        specific_cook_view = website.with_context(website_id=website.id).viewref('website.cookie_policy')
                        if not default_policy_page:
                            default_policy_page = self.env['website.page'].create({
                                'is_published': True,
                                'website_indexed': False,
                                'url': '/cookie-policy',
                                'website_id': website.id,
                                'view_id': specific_cook_view.id,
                            })
                        super(Website, website).write({**values, 'cookie_policy_id': default_policy_page.id})
                        websites_to_write -= website

        if websites_to_write:
            result = super(Website, websites_to_write).write(values)
        default_policy_pages_to_unlink.unlink()

        if 'logo' in values:
            self._ensure_logo_media_attachment()

        if any(key in values for key in ["cdn_activated", "cdn_url", "cdn_filters", "domain"]):
            # invalidate the caches from static node at compile time
            if any(self._ids):
                self.env.transaction.invalidate_ormcache()

        # invalidate cache for `company.website_id` to be recomputed
        if 'sequence' in values or 'company_id' in values:
            (original_company | self.company_id)._compute_website_id()

        if 'sequence' in values:
            self._ensure_default_website_consistency()

        return result

    def _ensure_logo_media_attachment(self):
        """ Clone the bound logo as a media-library attachment so it shows up
        in the media manager, which hides res_field rows. """
        Attachment = self.env['ir.attachment']
        default_logo_checksum = Attachment._compute_checksum(self._default_logo())
        bounds = Attachment.search([
            ('res_model', '=', 'website'),
            ('res_field', '=', 'logo'),
            ('res_id', 'in', self.ids),
            ('checksum', '!=', default_logo_checksum),
        ])
        if not bounds:
            return
        mirrored = {
            (res_id, checksum)
            for res_id, checksum in Attachment._read_group(
                [
                    ('res_model', '=', 'website'),
                    ('res_field', '=', False),
                    ('res_id', 'in', self.ids),
                    ('checksum', 'in', bounds.mapped('checksum')),
                ],
                groupby=['res_id', 'checksum'],
            )
        }
        bounds.filtered(
            lambda b: (b.res_id, b.checksum) not in mirrored,
        ).copy({'res_field': False})

    def _website_xmlid(self, xmlid):
        module_name = 'website'
        if '.' in xmlid:
            module_name, xmlid = xmlid.split('.', 1)
        return f"{module_name}.{self.id}_{xmlid}"

    @api.model
    def _handle_create_write(self, vals):
        self._handle_favicon(vals)
        self._handle_domain(vals)
        self._handle_homepage_url(vals)

    @api.model
    def _handle_favicon(self, vals):
        if icon := vals.get('favicon'):
            icon = self._fields['favicon'].convert_to_cache(icon, self)
            filename = icon.filename if isinstance(icon, BinaryValue) else ''
            vals['favicon'] = BinaryBytes(image_process(icon, size=(256, 256), crop='center', output_format='ICO'), filename)

    @api.model
    def _handle_domain(self, vals):
        if 'domain' in vals and vals['domain']:
            vals['domain'] = self._normalize_domain_url(vals['domain'])

    def _normalize_domain_url(self, url):
        """
        This method:
        - Prefixes 'https://' if it doesn't start with 'http'
        - Strips any tailing '/'
        """
        normalized_url = url
        if not normalized_url.startswith('http'):
            normalized_url = 'https://%s' % normalized_url
        normalized_url = normalized_url.rstrip('/')
        return normalized_url

    @api.model
    def _handle_homepage_url(self, vals):
        homepage_url = vals.get('homepage_url')
        if homepage_url:
            vals['homepage_url'] = homepage_url.rstrip('/')

    @api.constrains('domain')
    def _check_domain(self):
        for record in self:
            if not record.domain_punycode:
                # not a valid domain name, refused by the constraint in base
                continue

            if tools.urls._contains_dot_segments(urlsplit(record.domain).path):
                raise ValidationError(_("The domain path cannot contain relative path segments like '/./' or '/../'."))

    @api.constrains('homepage_url')
    def _check_homepage_url(self):
        for website in self.filtered('homepage_url'):
            if not website.homepage_url.startswith('/'):
                raise ValidationError(_("The homepage URL should be relative and start with '/'."))

    @api.model
    def _ensure_default_website_consistency(self):
        """
        Ensure the base.default_website record
        points to the first website by sequence
        """
        first_website = self.sudo().search([], limit=1, order='sequence, id')
        default_website = self.env.ref("base.default_website", raise_if_not_found=False)
        if not first_website:
            return
        if not default_website:
            # Set the first website as default one
            self.env['ir.model.data'].create({
                'name': 'default_website',
                'module': 'base',
                'model': 'website',
                'res_id': first_website.id,
            })
            return

        if default_website.id != first_website.id:
            existing_settings = filter(lambda s: s in self._fields, self._get_settings_to_copy_onto_new_default_website())
            for s in existing_settings:
                if default_website[s] and not first_website[s]:
                    # If s is set in the old default website and not in the new
                    # default website, transfer it
                    first_website[s] = default_website[s]

            # Mark the first website as default
            self.env['ir.model.data']._update_xmlids([{
                'xml_id': 'base.default_website',
                'record': first_website,
                'noupdate': True,
            }])
            # TODO: remove the next line (`invalidate_model`) after
            # `_update_xmlids` has been fixed and proprely invalidates the cache
            self.env['ir.model.data'].invalidate_model()

            # Display a notification to inform the user
            self.env.user._bus_send("simple_notification", {
                'type': 'success',
                'message': _("Default website changed to %(default_website_name)s.",
                    default_website_name=first_website.name),
            })

    @api.ondelete(at_uninstall=True)
    def _unlink_recompute_companies(self):
        companies = self.company_id
        if not companies:
            return None

        def recompute_companies():
            companies.env.transaction.invalidate_ormcache()
            companies._compute_website_id()
        return recompute_companies

    @api.ondelete(at_uninstall=False)
    def _unlink_except_default_website(self):
        default_website = self.env.ref('base.default_website', raise_if_not_found=False)
        if default_website and default_website in self:
            raise UserError(_("You cannot delete default website %s. Try to change its settings instead", default_website.name))

    def _delete_extra(self):
        yield from super()._delete_extra()
        yield self._attachments_on_website_to_unlink()

    def _attachments_on_website_to_unlink(self):
        # Do not delete invoices, delete what's strictly necessary
        return self.env['ir.attachment'].search([
            ('website_id', 'in', self.ids),
            '|', '|',
            ('key', '!=', False),  # theme attachment
            ('url', '=like', '/_custom/%'),  # customized theme attachment
            ('url', 'ilike', '.assets\\_'),
        ])

    def create_and_redirect_configurator(self):
        self._force()
        configurator_action_todo = self.env.ref('website.website_configurator_todo')
        return configurator_action_todo.action_launch()

    def _is_indexable_url(self, url):
        """
        Returns True if the given url has to be indexed by search engines.
        It is considered that the website must be indexed if the domain name
        matches the URL. We check if they are equal while ignoring the www. and
        http(s). This is to index the site even if the user put the www. in the
        settings while he has a configuration that redirects the www. to the
        naked domain for example (same thing for http and https).

        :param url: the url to check
        :return: True if the url has to be indexed, False otherwise
        """
        try:
            domain = tools.urls.idna_encode(url)
        except ValueError:
            return False
        return domain.removeprefix('www.') == (self.domain_punycode or '').removeprefix('www.')

    # ----------------------------------------------------------
    # Configurator
    # ----------------------------------------------------------

    def _api_rpc(self, route, params, endpoint_param_name, default_endpoint, **kwargs):
        params['version'] = release.version
        IrConfigParameter = self.env['ir.config_parameter'].sudo()
        api_endpoint = IrConfigParameter.get_str(endpoint_param_name) or default_endpoint
        return iap_tools.iap_jsonrpc(api_endpoint + route, params=params, **kwargs)

    def _website_api_rpc(self, route, params):
        # For industries, theme suggestions, ...
        return self._api_rpc(route, params, 'website.website_api_endpoint', DEFAULT_WEBSITE_ENDPOINT)

    def _OLG_api_rpc(self, route, params, **kwargs):
        # For text content generation
        return self._api_rpc(route, params, 'website.olg_api_endpoint', DEFAULT_OLG_ENDPOINT, **kwargs)

    def _get_configurator_olg_endpoint(self):
        return DEFAULT_OLG_ENDPOINT

    def _configurator_olg_request(self, route, params):
        """Call an OLG configurator route, returning {} if it did not answer."""
        if modules.module.current_test:
            return {}
        params['database_id'] = self.env['ir.config_parameter'].sudo().get_str('database.uuid')
        params['version'] = release.version
        url = tools.urls.urljoin(self._get_configurator_olg_endpoint(), route)
        try:
            response = requests.post(url, json=params, timeout=(3, 25))
            response.raise_for_status()
            return response.json()
        except RequestException as e:
            logger.warning("OLG %s failed: %s", route, e)
            return {}

    @api.private
    def get_cta_data(self, website_type):
        """Resolve CTA button data using a priority-based approach.

        Each installed module contributes CTA candidates via
        `_get_cta_candidates()`. The candidate with the highest priority wins.

        :param str website_type: Type of the website
        :return: CTA configuration dictionary
        :rtype: dict
        """
        self.ensure_one()
        candidates = self.with_context(lang=self.default_lang_id.code)._get_cta_candidates(website_type)
        selected_cta = dict(max(candidates, key=lambda c: c[0])[1])
        selected_cta['shop_btn_href'] = '#'
        return selected_cta

    def _get_cta_candidates(self, website_type):
        """Return CTA candidates.

        Each candidate is a tuple containing a priority and a dictionary
        of CTA values.

        :param str website_type: Type of the website (e.g. blog, event)
        :return: List of (priority, values) tuples
        :rtype: list[tuple[int, dict]]
        """
        return [(
            CTA_PRIORITY_DEFAULT,
            {
                'cta_btn_text': False,
                'cta_btn_href': '/contactus',
            },
        )]

    def _get_snippet_defaults(self, snippet):
        """Retrieve the default configuration for a given dynamic snippet."""
        return {}

    def _get_snippet_view_key(self, snippet, page_code):
        if '.' not in snippet:
            snippet = 'website.' + snippet
        module, snippet = snippet.split('.')
        return f'{module}.configurator_{page_code}_{snippet}'

    def _preconfigure_snippet(self, snippet, el, customizations):
        """Apply default configuration values to a snippet element.

        This ensures that when a dynamic snippet is appended via the
        configurator, all of its required default classes/attributes
        are added to the DOM element before it is rendered.
        """
        def modify_class(target_classes, class_name, operation):
            """Add or remove a single class string from target_classes list."""
            if operation == 'remove' and class_name in target_classes:
                target_classes.remove(class_name)
            elif operation == 'add' and class_name not in target_classes:
                target_classes.append(class_name)

        default_settings = self._get_snippet_defaults(snippet)
        if not (customizations or default_settings):
            # Nothing to preconfigure on the given snippet
            return

        snippet_classes = el.get('class', '').split()

        filter_name = customizations.get('filter_xmlid') or default_settings.get('filter_xmlid')
        if filter_name:
            selected_filter = self.env.ref(filter_name)
            el.set('data-filter-id', str(selected_filter.id))
            el.set('data-number-of-records', str(selected_filter.limit))

        selected_template_key = customizations.get('template_key') or default_settings.get('template_key')
        if selected_template_key:
            el.set('data-template-key', selected_template_key)
            template_class = re.sub(r'.*\.dynamic_filter_template_', 's_', selected_template_key)
            if template_class not in snippet_classes:
                snippet_classes.append(template_class)

        # Add 'o_colored_level' to maintain correct color configuration.
        snippet_classes.append('o_colored_level')

        # Apply class modifications (add/remove) to the snippet or its children.
        # - If dict is found, apply to the first child matching the selector.
        # - Otherwise, treated as direct modification on the snippet element.
        class_modifications = [
            ('remove', customizations.get('remove_classes', []) or default_settings.get('remove_classes', [])),
            ('add', customizations.get('add_classes', []) or default_settings.get('add_classes', [])),
        ]

        for operation, items in class_modifications:
            for item in items:
                if isinstance(item, dict):
                    for selector, classes in item.items():
                        child_el = el.xpath(f"//*[hasclass('{selector}')]")
                        if child_el:
                            node = child_el[0]
                            child_classes = node.get('class', '').split()
                            modify_class(child_classes, classes, operation)
                            node.set('class', ' '.join(child_classes))
                else:
                    modify_class(snippet_classes, item, operation)

        data_attributes = {
            **default_settings.get('data_attributes', {}),
            **customizations.get('data_attributes', {}),
        }
        for key, value in data_attributes.items():
            el.set(f'data-{key}', value)

        el.set('class', ' '.join(snippet_classes))

        style = customizations.get('style', {}) or default_settings.get('style', {})
        if style:
            style_attr = ' '.join(f'{attr}: {value};' for attr, value in style.items())
            el.set('style', style_attr)

        # Apply theme-specific customizations to the dynamic snippets
        if 'background' in customizations:
            self._set_background_options(el, customizations['background'])

        return

    def _set_background_options(self, el, background_options):
        snippet_classes = el.get('class').split()
        snippet_style = (el.get('style') or '').split()

        if 'color' in background_options:
            snippet_classes = [c for c in snippet_classes if not c.startswith('o_cc')]
            snippet_classes.append('o_cc ' + background_options['color'])
        if 'image' in background_options:
            snippet_classes.append('oe_img_bg o_bg_img_center')
            snippet_style.append(background_options['image'])
        if 'shape' in background_options:
            el.set('data-oe-shape-data', background_options['shape']['data-oe-shape-data'])
            shape_el = html.fromstring(background_options['shape']['element'])
            el.insert(0, shape_el)

        el.set('class', ' '.join(snippet_classes))
        el.set('style', ' '.join(snippet_style))

    @api.model
    @api.private
    def get_theme_configurator_snippets(self, theme_name):
        """
        Prepare and return configurator_snippets by fetching theme snippets and
        inserting addon snippets at their intended positions.
        """
        configurator_snippets = {
            **get_manifest('website')['configurator_snippets'],
            **get_manifest(theme_name).get('configurator_snippets', {}),
        }
        configurator_snippets_addons = {
            **get_manifest(theme_name).get('configurator_snippets_addons', {}),
        }

        if not configurator_snippets_addons:
            return configurator_snippets

        installed_modules = self.env['ir.module.module']._installed()

        for module_name, module_addon in configurator_snippets_addons.items():
            if module_name not in installed_modules:
                continue
            for page, snippets_to_insert in module_addon.items():
                snippet_list = configurator_snippets.setdefault(page, [])
                for snippet_name, position, target in snippets_to_insert:
                    if snippet_name in snippet_list:
                        continue
                    try:
                        snippet_idx = snippet_list.index(target)
                        if position == 'replace':
                            snippet_list[snippet_idx] = snippet_name
                        else:
                            snippet_list.insert(snippet_idx + (position == 'after'), snippet_name)
                    except ValueError:
                        logger.error(
                            "Skipping snippet '%s' because the target snippet is misconfigured.",
                            snippet_name,
                        )

        return configurator_snippets

    def _check_configurator_access(self):
        if not self.env.user.has_group('website.group_website_designer'):
            raise AccessError(_("You don't have the necessary access rights to use the website configurator."))

    @api.private
    def configurator_set_menu_links(self, menu_company, module_data):
        menus = self.env['website.menu'].search([('url', 'in', list(module_data.keys())), ('website_id', '=', self.id)])
        for m in menus:
            m.sequence = module_data[m.url]['sequence']

    @api.private
    def configurator_get_footer_links(self):
        return [
            {'text': _("Privacy Policy"), 'href': '/privacy'},
        ]

    @api.model
    def configurator_init(self):
        self._check_configurator_access()
        r = dict()
        current_website = self.env.website or self.env.website.browse(self.env.context.get('host_id')) or self.env.ref('base.default_website')
        company = current_website.company_id
        r['logo'] = False
        if not company.uses_default_logo:
            r['logo'] = company.logo.to_base64()
        r['configurator_done'] = current_website.configurator_done
        try:
            result = self._website_api_rpc('/api/website/1/configurator/industries', {'lang': self.env.context.get('lang')})
            r['industries'] = result['industries']
        except RequestException as e:
            logger.warning(e.args[0])
            r['industries'] = []
        return r

    def _get_configurator_preview_urls(self):
        """Allow-list of the non-theme previews the preview route may render,
        filled by website_sale with the ``preview_url`` of its ``const.py``."""
        return set()

    def _get_configurator_theme_preview_url(self, theme_name):
        preview_path = f"{theme_name}/static/description/preview.html"
        try:
            with file_open(preview_path):
                return f'/{preview_path}'
        except FileNotFoundError:
            return None

    @api.model
    def configurator_recommended_themes(self, industry_id, result_nbr_max=6,
                                        industry_name='', website_type='', positioning='', skip_ai=False):
        self._check_configurator_access()
        Module = self.env['ir.module.module']
        domain = Module.get_themes_domain()
        domain = Domain.AND([[('name', '!=', 'theme_default')], domain])
        client_themes = Module.search(domain).mapped('name')
        manifests = {
            theme_name: manifest
            for theme_name in client_themes
            if (manifest := get_manifest(theme_name))
        }
        theme_catalog = {
            theme_name: manifest.get('description', '')
            for theme_name, manifest in manifests.items()
        }

        # Use AI to pick the best themes for this business
        ai_theme_names = []
        if not skip_ai:
            ai_theme_names = self._ai_recommend_themes(
                theme_catalog, industry_name, website_type, positioning, result_nbr_max
            )

        # Build the theme list: AI-recommended first, then fill with local themes.
        themes_suggested = []
        selected_theme_names = set()
        for name in ai_theme_names:
            if name in manifests and name not in selected_theme_names:
                themes_suggested.append(name)
                selected_theme_names.add(name)
        for theme_name in client_themes:
            if len(themes_suggested) >= result_nbr_max:
                break
            if theme_name in manifests and theme_name not in selected_theme_names:
                themes_suggested.append(theme_name)
                selected_theme_names.add(theme_name)

        themes_with_previews = []
        for theme_name in themes_suggested:
            if self._get_configurator_theme_preview_url(theme_name):
                themes_with_previews.append({'name': theme_name})
            if len(themes_with_previews) >= result_nbr_max:
                break
        return themes_with_previews

    def _ai_recommend_themes(self, theme_catalog, industry_name, website_type, positioning, limit):
        """Use OLG to pick the best themes for a given business context."""
        if not industry_name:
            return []
        response = self._configurator_olg_request('/api/olg/1/theme_recommendation', {
            'themes': theme_catalog,
            'industry': industry_name,
            'website_type': website_type,
            'positioning': positioning,
            'limit': limit,
        })
        return response.get('themes', [])

    @api.model
    def configurator_palette_recommendation(self, palettes, industry_name, website_type='', positioning=''):
        """Use OLG to pick the color palette fitting a business the best."""
        self._check_configurator_access()
        if not industry_name:
            return {}
        response = self._configurator_olg_request('/api/olg/1/palette_recommendation', {
            'palettes': palettes,
            'industry': industry_name,
            'website_type': website_type,
            'positioning': positioning,
            'lang': self.env['res.lang']._get_data(code=self.env.user.lang).name,
        })
        return response.get('palette', {})

    @api.model
    def configurator_closest_industry(self, unknown_industry):
        """Use OLG to match a typed industry against the known ones."""
        self._check_configurator_access()
        if not unknown_industry:
            return {}
        response = self._configurator_olg_request('/api/olg/1/closest_industry', {
            'unknown_industry': unknown_industry,
            'lang': self.env.user.lang or 'en_US',
        })
        return response.get('industry', {})

    @api.model
    def configurator_preview_headers(self, industry_name, website_type='', positioning='', limit=6):
        """Use OLG to suggest homepage hero titles for a given business context."""
        self._check_configurator_access()
        if not industry_name:
            return []
        response = self._configurator_olg_request('/api/olg/1/preview_headers', {
            'industry': industry_name,
            'website_type': website_type,
            'positioning': positioning,
            'limit': limit,
        })
        return response.get('headers', [])

    @api.model
    def configurator_positionings(self, industry_name, sentence='', limit=6):
        """Use OLG to suggest positionings for a given industry."""
        self._check_configurator_access()
        if not industry_name:
            return []
        response = self._configurator_olg_request('/api/olg/1/positioning', {
            'industry': industry_name,
            'sentence': sentence,
            'lang': self.env['res.lang']._get_data(code=self.env.user.lang).name,
            'limit': limit,
        })
        return response.get('positionings', [])

    @api.model
    def configurator_skip(self):
        self._check_configurator_access()
        website = self.env.website or self.env['website'].browse(self.env.context.get('host_id'))
        website.ensure_one()
        if website.configurator_done:
            return website.button_go_website()
        theme = self.env["ir.module.module"].search([("name", "=", "theme_default")])
        website.configurator_done = True
        return theme.with_context(website_id=website.id).button_choose_theme()

    @api.model
    def configurator_missing_industry(self, unknown_industry):
        self._check_configurator_access()
        try:
            self._website_api_rpc(
                '/api/website/unknown_industry',
                {
                    'unknown_industry': unknown_industry,
                    'lang': self.env.context.get('lang'),
                },
            )
        except RequestException as e:
            logger.warning(e.args[0])

    @api.model
    def configurator_get_custom_resources(self, industry_id, theme=''):
        self._check_configurator_access()
        if not industry_id or industry_id <= 0:
            return {}
        try:
            custom_resources = self._website_api_rpc(
                '/api/website/2/configurator/custom_resources/%s' % industry_id,
                {'theme': theme or '', 'lang': self.env.context.get('lang')},
            )
        except (AccessError, RequestException) as e:
            logger.warning(
                "Failed to fetch configurator resources for industry %s: %s",
                industry_id,
                e,
            )
            return {}
        if not isinstance(custom_resources, dict):
            return {}
        return custom_resources

    @api.model
    def configurator_get_images(self, industry_id, theme=''):
        return self.configurator_get_custom_resources(industry_id, theme).get('images', {})

    @api.model
    def configurator_apply(self, **kwargs):
        self._check_configurator_access()
        website = self.env.website or self.env.website.browse(self.env.context.get('host_id')) or self.env.ref('base.default_website')
        self = self.with_context(website_id=website.id)  # noqa: PLW0642
        skip_ai = kwargs.get('skip_ai')  # Used by design-themes tooling
        theme_name = kwargs['theme_name']
        theme = self.env['ir.module.module'].search([('name', '=', theme_name)])
        redirect_url = theme.with_context(
            is_dark_palette=kwargs.get('is_dark_palette'),
        ).button_choose_theme()

        module = self.env['ir.module.module'].search([
            ('name', '=', WEBSITE_TYPE_MODULES.get(kwargs.get('website_type'))),
            ('state', '=', 'uninstalled'),
        ])
        if module:
            module.button_immediate_install()

        # Refresh the environment of the website after module installs to use
        # addon overrides for the rest of the configurator.
        website = self.env['website'].browse(website.id)

        website.configurator_done = True

        website_aims = {
            'business': self.env._('present the business and get contacted'),
            'ecommerce': self.env._('sell products online'),
            'blog': self.env._('publish blog posts'),
            'event': self.env._('promote events and sell tickets'),
            'elearning': self.env._('sell and deliver online courses'),
        }
        brief_description = [self.env._('Industry: %s', kwargs['industry_name'])]
        if website_aim := website_aims.get(kwargs.get('website_type')):
            brief_description.append(self.env._('Website aim: %s', website_aim))
        if (website_purpose := kwargs.get('website_purpose')) and website_purpose != 'general':
            # Some users make a website purpose too long, we limit it here.
            brief_description.append(self.env._('Vibe: %s', website_purpose[:50]))
        website.brief = '\n'.join(brief_description)

        # Enable tour
        tour_asset_id = self.env.ref('website.configurator_tour')
        tour_asset_id.copy({'key': tour_asset_id.key, 'website_id': website.id, 'active': True})

        # Set logo from generated attachment or from company's logo
        logo_attachment_id = kwargs.get('logo_attachment_id')
        company = website.company_id
        attachment = self.env['ir.attachment'].browse(logo_attachment_id).exists() if logo_attachment_id else False
        if attachment:
            website.logo = BinaryBytes(attachment.raw)
            attachment.unlink()
        elif not company.uses_default_logo:
            website.logo = BinaryBytes(company.logo.content)

        # Configure the color palette
        selected_palette = kwargs.get('selected_palette')
        if selected_palette:
            Assets = self.env['website.assets']
            selected_palette_name = selected_palette if isinstance(selected_palette, str) else 'base-1'
            Assets.make_scss_customization(
                '/website/static/src/scss/options/user_values.scss',
                {'color-palettes-name': "'%s'" % selected_palette_name}
            )
            if isinstance(selected_palette, list):
                Assets.make_scss_customization(
                    '/website/static/src/scss/options/colors/user_color_palette.scss',
                    {f'o-color-{i}': color for i, color in enumerate(selected_palette, 1)}
                )

        # Update CTA
        cta_data = website.get_cta_data(kwargs.get('website_type'))
        if cta_data['cta_btn_text']:
            contactus_page = self.env.ref('website.contactus_page', raise_if_not_found=False)
            if contactus_page and cta_data['cta_btn_href'] != '/contactus':
                self.env['website.menu'].create({
                    'name': website.with_context(lang=website.default_lang_id.code).env._("Contact us"),
                    'url': '/contactus',
                    'page_id': contactus_page.id,
                    'parent_id': website.menu_id.id,
                    'website_id': website.id,
                    'sequence': 60,
                })
            xpath_view = 'website.snippets'
            parent_view = self.env['website'].with_context(website_id=website.id).viewref(xpath_view)
            self.env['ir.ui.view'].create({
                'name': parent_view.key + ' CTA',
                'key': parent_view.key + "_cta",
                'inherit_id': parent_view.id,
                'website_id': website.id,
                'type': 'qweb',
                'priority': 32,
                'arch_db': """
                    <data>
                        <xpath expr="//t[@t-set='cta_btn_href']" position="replace">
                            <t t-set="cta_btn_href">%s</t>
                        </xpath>
                        <xpath expr="//t[@t-set='cta_btn_text']" position="replace">
                            <t t-set="cta_btn_text">%s</t>
                        </xpath>
                    </data>
                """ % (cta_data['cta_btn_href'], cta_data['cta_btn_text'])
            })
            try:
                view_id = self.env['website'].viewref('website.header_call_to_action')
                if view_id:
                    el = etree.fromstring(view_id.arch_db)
                    btn_cta_el = el.xpath("//a[hasclass('btn_cta')]")
                    if btn_cta_el:
                        btn_cta_el[0].attrib['href'] = cta_data['cta_btn_href']
                        btn_cta_el[0].text = cta_data['cta_btn_text']
                    view_id.with_context(website_id=website.id).write({'arch_db': etree.tostring(el)})
            except ValueError as e:
                logger.warning(e)

        # Extension hook: allows installed modules to perform additional setup
        # steps on the generated website.
        website.configurator_addons_apply(**kwargs)

        # Update footers links after addon setup to go through module overrides
        # of `configurator_get_footer_links`.
        footer_links = website.configurator_get_footer_links()
        footer_ids = [
            'website.template_footer_contact', 'website.template_footer_headline',
            'website.footer_custom', 'website.template_footer_links',
            'website.template_footer_minimalist', 'website.template_footer_mega', 'website.template_footer_mega_columns', 'website.template_footer_mega_links',
            'website.template_footer_mega_cards', 'website.template_footer_descriptive', 'website.template_footer_centered', 'website.template_footer_call_to_action',
        ]
        for footer_id in footer_ids:
            view_id = self.env['website'].viewref(footer_id)
            if view_id:
                # Deliberately hardcode dynamic code inside the view arch,
                # it will be transformed into static nodes after a save/edit
                # thanks to the t-ignore in parents node.
                try:
                    arch_string = etree.fromstring(view_id.arch_db)
                except etree.XMLSyntaxError as e:
                    # The xml view could have been modified in the backend, we don't
                    # want the xpath error to break the configurator feature
                    logger.warning("Failed to update footer links in view %s: %s", footer_id, e)
                else:
                    el = arch_string.xpath("//t[@t-set='configurator_footer_links']")
                    if not el:
                        continue
                    el[0].attrib['t-value'] = json.dumps(footer_links)
                    view_id.with_context(website_id=website.id).write({'arch_db': etree.tostring(arch_string)})

        # Load suggestions from IAP.
        industry_id = kwargs['industry_id']
        images = {}
        # Keep the theme visuals untouched for unknown industries.
        if not skip_ai and industry_id > 0:
            images = self.configurator_get_images(industry_id, theme_name)

        # Generate text for the homepage.
        configurator_snippets = website.get_theme_configurator_snippets(theme_name)
        snippet_list = configurator_snippets.get('homepage', [])
        industry = kwargs['industry_name']

        IrQweb = self.env['ir.qweb'].with_context(website_id=website.id, lang=website.default_lang_id.code)
        text_generation_target_lang = website.default_lang_id.code
        # If the target language is not English, we need a good translation
        # coverage. But if the target lang is en_XX it's ok to have en_US text.
        text_must_be_translated_for_openai = not text_generation_target_lang.startswith('en_')

        # Initialize HTML processor with context chaining - similar to website.with_context() pattern
        html_text_processor = self.env['website.html.text.processor']._with_processing_context(
            IrQweb=IrQweb,
            cta_data=cta_data,
            text_generation_target_lang=text_generation_target_lang,
            text_must_be_translated_for_openai=text_must_be_translated_for_openai,
        )
        generated_content = {}
        translated_content = {}
        for snippet in snippet_list:
            snippet_key = website._get_snippet_view_key(snippet, 'homepage')
            html_text_processor, snippet_generated_content, snippet_translated_content = html_text_processor._get_snippet_content(snippet_key)
            generated_content.update(snippet_generated_content)
            translated_content.update(snippet_translated_content)

        # Extract placeholders from footers
        for footer_id in footer_ids:
            view_id = self.env['website'].viewref(footer_id, raise_if_not_found=False)
            if view_id and view_id.arch_db:
                html_text_processor, placeholders = html_text_processor._process_snippet(view_id.arch_db, view_id.arch_db)
                for placeholder in placeholders:
                    generated_content[placeholder] = ''

        if not skip_ai:
            translated_ratio = html_text_processor._calculate_translation_ratio(generated_content, translated_content)
            if translated_ratio > 0.7:
                try:
                    database_id = self.env['ir.config_parameter'].sudo().get_str('database.uuid')
                    response = self._OLG_api_rpc('/api/olg/1/generate_placeholder', {
                        'placeholders': list(generated_content.keys()),
                        'lang': website.default_lang_id.name,
                        'industry': industry,
                        'database_id': database_id,
                    }, timeout=30)
                    name_replace_parser = re.compile(r"XXXX", re.MULTILINE)
                    website_name = re.escape(website.name)
                    for key in generated_content:
                        if response.get(key):
                            generated_content[key] = (name_replace_parser.sub(website_name, response[key], 0))
                except RequestException:
                    # If IAP is broken continue normally (without generating text)
                    pass
            else:
                logger.info("Skip AI text generation because translation coverage is too low (%s%%)", translated_ratio * 100)

        # Configure the homepage.
        page_view_id = self.with_context(website_id=website.id).viewref('website.homepage')
        is_dark_palette = kwargs.get('is_dark_palette')
        rendered_snippets = []
        nb_snippets = len(snippet_list)
        for i, snippet in enumerate(snippet_list, start=1):
            try:
                snippet_key = website._get_snippet_view_key(snippet, 'homepage')
                el = html_text_processor._update_snippet_content(generated_content, snippet_key)

                # Add the data-snippet attribute to identify the snippet
                # for compatibility code
                el.attrib['data-snippet'] = snippet

                # Theme specific customizations for non-website snippets
                theme_customizations = get_manifest(theme_name).get('theme_customizations', {})
                customizations = theme_customizations.get(snippet, {})

                # Configure non-website snippet with defaults and theme-level customizations.
                website._preconfigure_snippet(snippet, el, customizations)

                if is_dark_palette:
                    adapt_dark_palette_content(el)

                # Remove the previews needed for the snippets dialog
                dialog_preview_els = el.find_class('s_dialog_preview')
                for preview_el in dialog_preview_els:
                    preview_el.getparent().remove(preview_el)

                # Tweak the shape of the first snippet to connect it
                # properly with the header color in some themes
                if i == 1:
                    shape_el = el.xpath("//*[hasclass('o_we_shape')]")
                    if shape_el:
                        shape_el[0].attrib['class'] += ' o_header_extra_shape_mapping'

                # Tweak the shape of the last snippet to connect it
                # properly with the footer color in some themes
                if i == nb_snippets:
                    shape_el = el.xpath("//*[hasclass('o_we_shape')]")
                    if shape_el:
                        shape_el[0].attrib['class'] += ' o_footer_extra_shape_mapping'
                rendered_snippet = etree.tostring(el, encoding='unicode')
                rendered_snippets.append(rendered_snippet)
            except ValueError as e:
                logger.warning(e)
        page_view_id.save(value=f'<div class="oe_structure">{"".join(rendered_snippets)}</div>',
                          xpath="(//div[hasclass('oe_structure')])[last()]")
        # Copy the configurator homepage to preserve the original untouched
        page_view_id.copy({
            'key': f"0_{page_view_id.key}_configurator_pages_about_us",
            'website_id': website.id,
        })

        # Configure the footers
        for key in footer_ids:
            generic_view = self.env['website'].viewref(key)
            current_website_footer_view = self.env['ir.ui.view'].with_context(active_test=False).search(
                [('key', '=', key), ('website_id', '=', website.id)], limit=1
            )
            # Use the website-specific view if exists, otherwise use the generic
            # view
            view_to_update = current_website_footer_view or generic_view
            if generic_view and view_to_update:
                el = html_text_processor._update_snippet_content(generated_content, key, view_to_update.arch_db)
                updated_view = etree.tostring(el, encoding='unicode')
                generic_view.with_context(website_id=website.id).write({'arch_db': updated_view})

        # Configure the images
        names = self.env['ir.model.data'].search([
            ('name', '=ilike', f'configurator\\_{website.id}\\_%'),
            ('module', '=', 'website'),
            ('model', '=', 'ir.attachment')
        ]).mapped('name')

        def get_attachment_identifier(name):
            return 'configurator_%s_%s' % (website.id, name.split('.')[1])

        def download_image(image_src):
            try:
                response = requests.get(image_src, timeout=3)
                response.raise_for_status()
            except Exception as e:
                logger.warning("Failed to download image: %s.\n%s", image_src, e)
                return None
            return response.content

        images_to_download = {
            name: image_src for name, image_src in images.items()
            if get_attachment_identifier(name) not in names
        }

        with ThreadPoolExecutor(max_workers=10) as executor:
            downloaded_images = dict(zip(
                images_to_download,
                executor.map(download_image, images_to_download.values()),
            ))

        for name, image_content in downloaded_images.items():
            if image_content is None:
                continue

            attachment = self.env['ir.attachment'].create({
                'name': name,
                'website_id': website.id,
                'key': name,
                'type': 'binary',
                'raw': image_content,
                'public': True,
            })
            self.env['ir.model.data'].create({
                'name': get_attachment_identifier(name),
                'module': 'website',
                'model': 'ir.attachment',
                'res_id': attachment.id,
                'noupdate': True,
            })

        def fallback_create_missing_industry_image(image_name, fallback_img_name):
            """ If an industry did not specify an image, this method allows that
            specific image to be using the same image as another fallback one.
            """
            image_name = f'website.{image_name}'
            if (
                image_name not in images.keys()
                and f'website.{fallback_img_name}' in images.keys()
            ):
                extn_identifier = 'configurator_%s_%s' % (website.id, image_name.split('.')[1])
                if extn_identifier not in names:
                    attachment = self.env['ir.attachment'].create({
                        'name': image_name,
                        'website_id': website.id,
                        'key': image_name,
                        'type': 'binary',
                        'raw': self.env.ref(f'website.configurator_{website.id}_{fallback_img_name}').raw,
                        'public': True,
                    })
                    self.env['ir.model.data'].create({
                        'name': extn_identifier,
                        'module': 'website',
                        'model': 'ir.attachment',
                        'res_id': attachment.id,
                        'noupdate': True,
                    })

        try:
            # TODO: Remove this try/except, safety net because it was merged
            #       to close to OXP.
            fallback_create_missing_industry_image('s_intro_pill_default_image', 'library_image_10')
            fallback_create_missing_industry_image('s_intro_pill_default_image_2', 'library_image_14')
            fallback_create_missing_industry_image('s_banner_default_image_2', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_banner_default_image_3', 's_product_list_default_image_1')
            fallback_create_missing_industry_image('s_striped_top_default_image', 's_picture_default_image')
            fallback_create_missing_industry_image('s_text_cover_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_showcase_default_image', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_image_hexagonal_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_image_hexagonal_default_image_1', 's_company_team_image_1')
            fallback_create_missing_industry_image('s_accordion_image_default_image', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_pricelist_boxed_default_background', 's_product_catalog_default_image')
            fallback_create_missing_industry_image('s_image_title_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_key_images_default_image_1', 's_media_list_default_image_1')
            fallback_create_missing_industry_image('s_key_images_default_image_2', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_key_images_default_image_3', 's_media_list_default_image_2')
            fallback_create_missing_industry_image('s_key_images_default_image_4', 's_text_image_default_image')
            fallback_create_missing_industry_image('s_kickoff_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_quadrant_default_image_1', 'library_image_03')
            fallback_create_missing_industry_image('s_quadrant_default_image_2', 'library_image_10')
            fallback_create_missing_industry_image('s_quadrant_default_image_3', 'library_image_13')
            fallback_create_missing_industry_image('s_quadrant_default_image_4', 'library_image_05')
            fallback_create_missing_industry_image('s_sidegrid_default_image_1', 'library_image_03')
            fallback_create_missing_industry_image('s_sidegrid_default_image_2', 'library_image_10')
            fallback_create_missing_industry_image('s_sidegrid_default_image_3', 'library_image_13')
            fallback_create_missing_industry_image('s_sidegrid_default_image_4', 'library_image_05')
            fallback_create_missing_industry_image('s_cta_box_default_image', 'library_image_02')
            fallback_create_missing_industry_image('s_image_punchy_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_image_frame_default_image', 's_carousel_default_image_2')
            fallback_create_missing_industry_image('s_carousel_intro_default_image_1', 's_cover_default_image')
            fallback_create_missing_industry_image('s_carousel_intro_default_image_2', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_carousel_intro_default_image_3', 's_text_image_default_image')
            fallback_create_missing_industry_image('s_website_form_overlay_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_website_form_cover_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_split_intro_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_framed_intro_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_splash_intro_default_image', 's_cover_default_image')
            fallback_create_missing_industry_image('s_wavy_grid_default_image_1', 's_cover_default_image')
            fallback_create_missing_industry_image('s_wavy_grid_default_image_2', 's_image_text_default_image')
            fallback_create_missing_industry_image('s_wavy_grid_default_image_3', 's_text_image_default_image')
            fallback_create_missing_industry_image('s_wavy_grid_default_image_4', 's_carousel_default_image_1')
            fallback_create_missing_industry_image('s_timeline_images_default_image_1', 's_media_list_default_image_1')
            fallback_create_missing_industry_image('s_timeline_images_default_image_2', 's_media_list_default_image_2')
            fallback_create_missing_industry_image('s_carousel_cards_default_image_1', 's_carousel_default_image_1')
            fallback_create_missing_industry_image('s_carousel_cards_default_image_2', 's_carousel_default_image_2')
            fallback_create_missing_industry_image('s_carousel_cards_default_image_3', 's_carousel_default_image_3')
            fallback_create_missing_industry_image('s_banner_connected_default_image', 's_cover_default_image')

        except Exception:
            pass

        return {'url': redirect_url, 'website_id': website.id}

    # Extension hook: allows installed modules (e.g. website_sale, website_blog, ...) to perform
    # additional setup steps on the generated website. This acts as an entry point for modules to
    # customize the website.
    @api.private
    def configurator_addons_apply(self, industry_name=None, **kwargs):
        pass

    # ----------------------------------------------------------
    # Page Management
    # ----------------------------------------------------------
    def _bootstrap_homepage(self):
        Page = self.env['website.page']
        standard_homepage = self.env.ref('website.homepage', raise_if_not_found=False)
        if not standard_homepage:
            return

        # keep strange indentation in python file, to get it correctly in database
        new_homepage_view = '''<t name="Homepage" t-name="website.homepage">
    <t t-call="website.layout" pageName.f="homepage">
        <div id="wrap" class="oe_structure oe_empty"/>
    </t>
</t>'''
        standard_homepage.with_context(website_id=self.id).arch_db = new_homepage_view

        homepage_page = Page.search([
            ('website_id', '=', self.id),
            ('key', '=', standard_homepage.key),
        ], limit=1)
        if not homepage_page:
            homepage_page = Page.create({
                'website_published': True,
                'url': '/',
                'view_id': self.with_context(website_id=self.id).viewref('website.homepage').id,
            })
        # prevent /-1 as homepage URL
        homepage_page.url = '/'

        # Bootstrap default menu hierarchy, create a new minimalist one if no default
        if not self.menu_id and (default_menu := self.env.ref('website.main_menu', raise_if_not_found=False)):
            default_menu._copy_menu_hierarchy(self)
        home_menu = self.env['website.menu'].search([('website_id', '=', self.id), ('url', '=', '/')])
        home_menu.page_id = homepage_page

    @tools.conditional(
        'xml' not in tools.config['dev_mode'],
        api.ormcache(
            'self.id',
            "tuple(sorted(self.env['ir.asset']._get_asset_params().items()))",
            cache='assets',
        ),
    )
    def _get_scss_exports(self):
        """Return the CSS of the export bundle, which prints the scss values the
        server needs to build the <head> as custom properties."""
        try:
            bundle = self.env['ir.qweb']._get_asset_bundle(
                'website.font_urls_export',
                js=False,
                css=True,
                assets_params=self.env['ir.asset']._get_asset_params(),
            )
            return bundle.preprocess_css()
        except Exception as e:
            logger.warning("Scss export bundle compilation failed: %s", e)
            raise

    def _get_font_urls(self):
        """Return the list of font URLs to emit as <link> tags in <head>."""
        return re.findall(r'--o-font-url-\d+:\s*"([^"]*)"', self._get_scss_exports())

    def _get_icon_font_family(self):
        """Return the icon font the website renders with, empty if the default
        one is used."""
        match = re.search(r'--o-icon-font-family:\s*"([^"]*)"', self._get_scss_exports())
        return match[1] if match else ''

    def _get_customize_data(self, keys, is_view_data=True):
        """Return the views (or assets) of the given keys as this website sees them,
        archived ones included, so the builder options can read and toggle them.

        :param keys: list of views/assets keys
        :param is_view_data: True = "ir.ui.view", False = "ir.asset"
        """
        self.ensure_one()
        model = 'ir.ui.view' if is_view_data else 'ir.asset'
        Model = self.env[model].with_context(active_test=False, website_id=self.id)
        domain = Domain('key', 'in', keys) & self.website_domain()
        return Model.search(domain).filter_duplicate()

    def _toggle_customize_data(
        self, enable=None, disable=None, is_view_data=True, reset_view_arch=False, draft=False,
    ):
        """Enable and/or disable views/assets on this website, as the builder options do.

        :param enable: list of views/assets keys to enable
        :param disable: list of views/assets keys to disable
        :param is_view_data: True = "ir.ui.view", False = "ir.asset"
        :param reset_view_arch: restore the default template after disabling
        :param draft: if True, defer toggling to active_draft instead of active
        """
        if disable:
            records = self._get_customize_data(disable, is_view_data)
            if draft:
                records = records.filtered(is_draft_active)
                if reset_view_arch:
                    for view in records.filtered('arch_fs'):
                        view.arch_draft = view.with_context(read_arch_from_file=True, lang=None).arch
                records.write({'active_draft': 0})
            else:
                records = records.filtered('active')
                if reset_view_arch:
                    records.reset_arch(mode='hard')
                records.write({'active': False})

        if enable:
            records = self._get_customize_data(enable, is_view_data)
            if draft:
                records.filtered(lambda r: not is_draft_active(r)).write({'active_draft': 1})
            else:
                records.filtered(lambda x: not x.active).write({'active': True})

    @api.model
    def new_page(self, name=False, add_menu=False, template='website.default_page', ispage=True, namespace=None, page_values=None, menu_values=None, sections_arch=None, page_title=None):
        """ Create a new website page, and assign it a xmlid based on the given one
            :param name: the name of the page
            :param add_menu: if True, add a menu for that page
            :param template: potential xml_id of the page to create
            :param namespace: module part of the xml_id if none, the template module name is used
            :param page_values: default values for the page to be created
            :param menu_values: default values for the menu to be created
            :param sections_arch: HTML content of sections
            :param page_title: if set, it allows using 'name' for the URL and a different title
        """
        if namespace:
            template_module = namespace
        else:
            template_module, _ = template.split('.')
        page_url = '/' + self.env['ir.http']._slugify(name, max_length=1024, path=True)
        page_url = self.get_unique_path(page_url)
        page_key = self.env['ir.http']._slugify(name)
        result = {'url': page_url}

        if not name:
            name = 'Home'
            page_key = 'home'

        website = self.env.website
        template_record = self.env.ref(template).with_context(website_id=website.id)
        arch = template_record.arch
        if sections_arch:
            tree = html.fromstring(arch)
            wrap = tree.xpath('//div[@id="wrap"]')[0]
            for section in html.fromstring(f'<wrap>{sections_arch}</wrap>'):
                wrap.append(section)
            arch = etree.tostring(tree, encoding="unicode")
        key = self.get_unique_key(page_key, template_module)
        view = template_record.copy({'website_id': website.id, 'key': key})

        view.with_context(lang=None).write({
            'arch': arch.replace(template, key),
            'name': page_title or name,
        })
        result['view_id'] = view.id

        if view.arch_fs:
            view.arch_fs = False

        website = self.env.website
        if ispage:
            default_page_values = {
                'url': page_url,
                'website_id': website.id,  # remove it if only one website or not?
                'view_id': view.id,
                'track': True,
            }
            if page_values:
                default_page_values.update(page_values)
            page = self.env['website.page'].create(default_page_values)
            result['page_id'] = page.id
        if add_menu:
            menu = self.env['website.menu'].search([
                ('url', '=', page_url),
                ('website_id', '=', website.id),
            ], limit=1)
            if not menu:
                default_menu_values = {
                    'name': name,
                    'parent_id': website.menu_id.id,
                    'page_id': page.id,
                    'website_id': website.id,
                }
                if menu_values:
                    default_menu_values.update(menu_values)
                menu = self.env['website.menu'].create(default_menu_values)
            result['menu_id'] = menu.id
        return result

    def get_unique_path(self, page_url):
        """ Given an url, return that url suffixed by counter if it already exists
            :param page_url : the url to be checked for uniqueness
        """

        def _normalize_url(url):
            # Normalize the url and strip combining marks (so accents like 'è' become 'e' instead of 'e,`')
            return ''.join(c for c in unicodedata.normalize('NFKD', url) if unicodedata.category(c) != 'Mn')

        inc = 0
        # we only want a unique_path for website specific.
        # we need to be able to have /url for website=False, and /url for website=1
        # in case of duplicate, page manager will allow you to manage this case
        website_id = self.env.context.get('website_id') or self.env.context.get('host_id') or False
        domain_static = [('website_id', '=', website_id)]  # .website_domain()
        page_url_normalized = _normalize_url(page_url)
        page_temp_normalized = page_url_normalized
        website_pages = self.env['website.page'].with_context(active_test=False).sudo().search(domain_static)
        website_urls_normalized_set = set(website_pages.mapped(lambda p: _normalize_url(p.url) if p.url else ""))

        while page_temp_normalized in website_urls_normalized_set:
            inc += 1
            page_temp_normalized = f"{page_url_normalized}-{inc}"

        return page_url + (f"-{inc}" if inc else "")

    def _is_tracking_enabled(self, main_object):
        if self.env['ir.http'].is_a_bot():
            return False
        if main_object._name in ['ir.ui.view', 'website.page']:
            return main_object.track
        return True

    def _get_plausible_script_url(self):
        return self.env['ir.config_parameter'].sudo().get_str(
            'website.plausible_script') or 'https://plausible.io/js/plausible.js'

    def _get_plausible_server(self):
        return self.env['ir.config_parameter'].sudo().get_str(
            'website.plausible_server') or 'https://plausible.io'

    def _get_plausible_share_url(self):
        embed_url = f'/share/{self.plausible_site}?auth={self.plausible_shared_key}&embed=true&theme=system'
        return self.plausible_shared_key and tools.urls.urljoin(self._get_plausible_server(), embed_url) or ''

    def get_unique_key(self, string, template_module=False):
        """ Given a string, return an unique key including module prefix.
            It will be suffixed by a counter if it already exists to garantee uniqueness.
            :param string : the key to be checked for uniqueness, you can pass it with 'website.' or not
            :param template_module : the module to be prefixed on the key, if not set, we will use website
        """
        if template_module:
            string = template_module + '.' + string
        else:
            if not string.startswith('website.'):
                string = 'website.' + string

        # Look for unique key
        key_copy = string
        inc = 0
        domain_static = self.env.website.website_domain()
        website_id = self.env.context.get('website_id', False)
        if website_id:
            domain_static = [('website_id', 'in', (False, website_id))]
        while self.env['ir.ui.view'].with_context(active_test=False).sudo().search([('key', '=', key_copy)] + domain_static):
            inc += 1
            key_copy = string + (inc and "-%s" % inc or "")
        return key_copy

    @api.model
    def search_url_dependencies(self, res_model, res_ids):
        """ Search dependencies just for information. It will not catch 100%
        of dependencies and False positive is more than possible
        Each module could add dependences in this dict

        :returns: a dictionnary where key is the 'categorie' of object related to the given
            view, and the value is the list of text and link to the resource using given page
        """
        dependencies = {}
        page_model_name = 'Page'

        def _handle_views_and_pages(views):
            page_views, views = views.partitioned('page_ids')
            if page_views:
                dependencies.setdefault(page_model_name, [])
                dependencies[page_model_name] += [{
                    'field_name': 'Content',
                    'record_name': page.name,
                    'link': page.url,
                    'model_name': page_model_name,
                    'url': _choose_url(page.arch_db),
                } for page in page_views.page_ids]
            return views

        def _choose_url(field_value):
            return next((url for url, _domain in search_criteria if url in field_value), '')

        # Prepare what's needed to later generate the URL search domain for the
        # given records
        search_criteria = []
        for record in self.env[res_model].browse([int(res_id) for res_id in res_ids]):
            website = 'website_id' in record and record.website_id or self.env.website
            url = 'website_url' in record and record.website_url or record.url
            search_criteria.append((url, website.website_domain()))

        for model_name, field_name in self._get_html_fields():
            Model = self.env[model_name]
            if not Model.has_access('read'):
                continue

            # Generate the exact domain to search for the URL in this field
            domains = []
            for url, website_domain in search_criteria:
                domains.append(Domain.AND([
                    Domain.OR([
                        [(field_name, 'ilike', f'href=%{url}')],
                        [(field_name, 'ilike', f'data-success-page=%{url}')],
                    ]),
                    website_domain if hasattr(Model, 'website_id') else [],
                ]))

            # sudo() to bypass the field level access rights. i.e: robots_txt
            model_sudo = Model.sudo()
            dependency_records = model_sudo.search(Domain.OR(domains))
            if model_name == 'ir.ui.view':
                dependency_records = _handle_views_and_pages(dependency_records)
            if dependency_records:
                model_display_name = self.env['ir.model']._display_name_for([model_name])[0]['display_name']
                field_string = model_sudo.fields_get()[field_name]['string']
                dependencies.setdefault(model_display_name, [])
                dependencies[model_display_name] += [{
                    'field_name': field_string,
                    'record_name': rec.display_name,
                    'link': 'website_url' in rec and rec.website_url or f'/odoo/{model_name}/{rec.id}',
                    'model_name': model_display_name,
                    'url': _choose_url(rec[field_name]),
                } for rec in dependency_records]

        return dependencies

    # ----------------------------------------------------------
    # Utilities
    # ----------------------------------------------------------

    def _force(self):
        if request:
            request.session['force_website_id'] = self.id

    @api.model
    def is_public_user(self):
        return self.env.user == self.env.website.user_id

    @api.model
    def viewref(self, view_id, raise_if_not_found=True):
        ''' Given an xml_id or a view_id, return the corresponding view record.
            In case of website context, return the most specific one.

            Look also for archived views, no matter the context.

            :param view_id: either a string xml_id or an integer view_id
            :param raise_if_not_found: should the method raise an error if no view found
            :return: The view record or empty recordset
        '''
        if not isinstance(view_id, (int, str)):
            raise ValueError('Expecting a string or an integer, not a %s.' % (type(view_id)))

        return self.env['ir.ui.view'].sudo().with_context(active_test=False)._get_template_view(view_id, raise_if_not_found=raise_if_not_found)

    @api.model
    def _render_template(self, template, values=None):
        """ Render the template. If website is enabled on request, then extend rendering context with website values. """
        self.ensure_one()

        user = self.env.user
        IrUiView = self.env['ir.ui.view'].with_context(website_id=self.id)
        IrHttp = self.env['ir.http'].with_context(website_id=self.id)

        view = IrUiView._get_template_view(template).sudo()
        if isinstance(template, int) and view.key:
            view = IrUiView._get_template_view(view.key).sudo()
        view._handle_visibility(do_raise=True)

        if values is None:
            values = {}
        if 'main_object' not in values:
            values['main_object'] = view

        editable = user.has_group('website.group_website_designer')
        has_group_restricted_editor = user.has_group('website.group_website_restricted_editor')
        if not editable and has_group_restricted_editor and 'main_object' in values:
            try:
                main_object = values['main_object'].with_user(user.id)
                self._check_user_can_modify(main_object)
                editable = True
            except AccessError:
                pass
        translatable = has_group_restricted_editor and self.env.context.get('lang') != IrHttp._get_default_lang().code
        editable = editable and not (translatable and self.env.context.get('edit_translations'))

        if has_group_restricted_editor and user.has_group('website.group_multi_website'):
            values['multi_website_websites_current'] = self.name
            values['multi_website_websites'] = [
                {'website_id': website.id, 'name': website.name, 'domain': website.domain}
                for website in self.get_all() if website != self
            ]

            cur_company = self.env.company
            values['multi_website_companies_current'] = {'company_id': cur_company.id, 'name': cur_company.name}
            values['multi_website_companies'] = lazy(lambda: [
                {'company_id': comp.id, 'name': comp.name}
                for comp in user.company_ids if comp != cur_company
            ])

        # update values

        values.update(dict(
            website=self,
            is_view_active=self.is_view_active,
            translatable=translatable,
            editable=editable,
        ))

        if editable:
            # form editable object, add the backend configuration link
            if 'main_object' in values and has_group_restricted_editor:
                func = getattr(values['main_object'], 'get_backend_menu_id', False)
                values['backend_menu_id'] = lazy(lambda: func and func() or self.env['ir.model.data']._xmlid_to_res_id('website.menu_website_configuration'))

        # update context

        # Avoid cache inconsistencies: if the cookies have been accepted, the
        # DOM structure should reflect it after a reload and not be stuck in its
        # previous state (see the part related to cookies in
        # `_post_processing_att`).
        is_allowed_optional_cookies = self.env['ir.http']._is_allowed_cookie('optional')
        context = {'website_id': self.id, 'cookies_allowed': is_allowed_optional_cookies}
        if 'inherit_branding' not in self.env.context and not self.env.context.get('rendering_bundle'):
            if (editable or has_group_restricted_editor) and not (translatable and self.env.context.get('edit_translations')):
                context['inherit_branding'] = True

        return self.env['ir.qweb'].with_context(**context)._render(view.id, values)

    @api.model
    def is_view_active(self, key):
        """
            Return True if active, False if not active, None if not found
        """
        return self.env['ir.ui.view'].with_context(active_test=False)._get_cached_template_info(key).get('active')

    @api.model
    def pager(self, url, total, page=1, step=30, scope=5, url_args=None):
        return pager(url, total, page=page, step=step, scope=scope, url_args=url_args)

    def rule_is_enumerable(self, rule):
        """ Checks that it is possible to generate sensible GET queries for
            a given rule (if the endpoint matches its own requirements)
            :type rule: werkzeug.routing.Rule
            :rtype: bool
        """
        endpoint = rule.endpoint
        methods = endpoint.routing.get('methods') or ['GET']

        converters = list(rule._converters.values())
        if not ('GET' in methods
                and endpoint.routing['type'] == 'http'
                and endpoint.routing['auth'] in ('none', 'public')
                and endpoint.routing.get('website', False)
                and all(hasattr(converter, 'generate') for converter in converters)):
            return False

        # dont't list routes without argument having no default value or converter
        sign = inspect.signature(endpoint.original_endpoint)
        params = list(sign.parameters.values())[1:]  # skip self
        supported_kinds = (inspect.Parameter.POSITIONAL_ONLY,
                           inspect.Parameter.POSITIONAL_OR_KEYWORD)

        # check that all args have a converter
        return all(p.name in rule._converters for p in params
                   if p.kind in supported_kinds and p.default is inspect.Parameter.empty)

    def _enumerate_pages(self, query_string=None, force=False, ignore_custom_homepage=False):
        """ Available pages in the website/CMS. This is mostly used for links
            generation and can be overridden by modules setting up new HTML
            controllers for dynamic pages (e.g. blog).
            By default, returns template views marked as pages.

            :param str query_string: a (user-provided) string, fetches pages
                                     matching the string

            :param boolean ignore_custom_homepage: used to exclude the hompage url
                from the page list if the homepage is not ``/``
            :returns: a list of mappings with two keys: ``name`` is the displayable
                      name of the resource (page), ``url`` is the absolute URL
                      of the same.
            :rtype: list({name: str, url: str})
        """
        self = self.with_context(website_id=self.id)  # noqa: PLW0642

        # ==== WEBSITE.PAGES ====
        # '/' already has a http.route & is in the routing_map so it will already have an entry in the xml
        domain = [('view_id', '!=', False), ('url', '!=', '/')]
        if not force:
            domain += [
                ('website_indexed', '=', True),
                ('visibility', '=', 'public'),
                ('website_published', '=', True),
            ]

        if query_string:
            domain += [('url', 'like', query_string)]

        homepage_url = self.homepage_url
        pages = self._get_website_pages(domain)

        # Only fetch the fields needed below: lazily reading a view field would
        # prefetch arch_db arch_prev for every page and may end in a out-of-memory error.
        pages.view_id.fetch(['name', 'priority', 'write_date'])

        for page in pages:
            if ignore_custom_homepage and homepage_url == page['url']:
                continue
            record = {'loc': page['url'], 'id': page['id'], 'name': page['name']}
            if page.view_id.priority != 16:
                record['priority'] = min(round(page.view_id.priority / 32.0, 1), 1)
            last_dates = [d for d in (page.write_date, page.view_write_date) if d]
            if last_dates:
                record['lastmod'] = max(last_dates).date()
            yield record

        # ==== CONTROLLERS ====
        router = self.env['ir.http'].routing_map()
        url_set = set()

        if ignore_custom_homepage and homepage_url != '/':
            url_set.add(homepage_url)

        sitemap_endpoint_done = set()

        # Helper to normalize URLs while keeping '/' intact
        def _norm(url):
            return '/' if url == '/' else url.rstrip('/')

        # Avoid recomputing identical sitemap callables more than once
        def _unwrap_callable(f):
            # Unwrap functools.partial and bound methods to a stable function key
            if isinstance(f, functools.partial):
                f = f.func
            # Unwrap bound methods (obj.method) to their underlying function
            if isinstance(f, types.MethodType):
                return f.__func__
            return f

        for rule in router.iter_rules():
            sitemap_func = rule.endpoint.routing.get('sitemap')
            if sitemap_func is False:
                continue

            if rule.endpoint.routing.get('sitemap') is True:
                source = inspect.getsource(rule.endpoint.func)
                if ('return request.redirect' in source or 'return redirect(' in source):
                    logger.warning(
                        "Sitemap for controller %s (%s) is set to True, but the endpoint performs a redirect. "
                        "Even if the redirect occurs only under specific conditions, you must provide a sitemap "
                        "function and replicate the redirect logic there (returning the final intended URL). "
                        "This ensures the sitemap lists only reachable URLs and suppresses this warning.",
                        rule.endpoint.original_endpoint,
                        ', '.join(rule.endpoint.routing['routes']),
                    )

            if callable(sitemap_func):
                func_key = _unwrap_callable(sitemap_func)
                if func_key in sitemap_endpoint_done:
                    continue
                sitemap_endpoint_done.add(func_key)
                for loc in sitemap_func(self.with_context(lang=self.default_lang_id.code).env, rule, query_string):
                    loc_norm = {**loc, 'loc': _norm(loc['loc'])}
                    url = loc_norm['loc']
                    if url not in url_set:
                        yield loc_norm
                        url_set.add(url)
                continue

            if not self.rule_is_enumerable(rule):
                continue

            # Warn only if the 'sitemap' key is absent from routing (legacy behavior)
            if 'sitemap' not in rule.endpoint.routing:
                logger.warning('No Sitemap value provided for controller %s (%s)' %
                               (rule.endpoint.original_endpoint, ','.join(rule.endpoint.routing['routes'])))

            converters = rule._converters or {}
            if query_string and not converters and (query_string not in rule.build({}, append_unknown=False)[1]):
                continue

            values = [{}]
            # converters with a domain are processed after the other ones
            convitems = sorted(
                converters.items(),
                key=lambda x: (hasattr(x[1], 'domain') and (x[1].domain != '[]'), rule._trace.index((True, x[0]))))

            for (i, (name, converter)) in enumerate(convitems):
                if 'website_id' in self.env[converter.model]._fields and (not converter.domain or converter.domain == '[]'):
                    converter.domain = "[('website_id', 'in', (False, current_website_id))]"

                newval = []
                for val in values:
                    query = i == len(convitems) - 1 and query_string
                    if query:
                        r = "".join([x[1] for x in rule._trace[1:] if not x[0]])  # remove model converter from route
                        query = sitemap_qs2dom(query, r, self.env[converter.model]._rec_name)
                        if query.is_false():
                            continue

                    for rec in converter.generate(self.env, args=val, dom=query):
                        newval.append(val.copy())
                        newval[-1].update({name: rec.with_context(lang=self.default_lang_id.code)})
                values = newval

            for value in values:
                domain_part, url = rule.build(value, append_unknown=False)
                # Normalize trailing slash but keep '/'
                url = _norm(url)
                pattern = query_string and '*%s*' % "*".join(query_string.split('/'))
                if not query_string or fnmatch.fnmatch(url.lower(), pattern):
                    page = {'loc': url}
                    if url in url_set:
                        continue
                    url_set.add(url)

                    yield page

    def get_website_page_ids(self):
        """
        Returns website page IDs grouped by website.

        If called with an empty or non-existent recordset, returns all pages
        under the None key.
        Else, returns a mapping of website IDs to their respective page IDs.

        :returns: Dict mapping website ID (or None) to list of website.page IDs.
        :rtype: dict[int | None, list[int]]
        """
        if not self.env.user.has_group('website.group_website_restricted_editor'):
            # Note that `website.pages` have `0,0,0,0` ACL rights by default for
            # everyone except for the website designer which receive `1,0,0,0`.
            # So the "Website/Site/Content/Pages" menu to reach the page manager
            # is not shown to the restricted users, as the action linked model
            # (website.page) can't be access. It's how the Odoo framework works.
            # Still, we let the restricted editor access this resource for
            # custos granting them read and/or write access on page.
            raise AccessError(_("Access Denied"))

        domain = Domain('url', '!=', False)
        pages_sudo = self.env['website.page'].sudo()

        if not self or not self.exists():
            pages = pages_sudo.search(domain)
            return {None: pages.ids}

        pages_by_website = {}
        for website in self:
            website_domain = Domain.AND((domain, website.website_domain()))
            pages = pages_sudo.search(website_domain)
            pages_for_website = pages.with_context(website_id=website.id)._get_most_specific_pages()
            pages_by_website[website.id] = pages_for_website.ids

        return pages_by_website

    def _get_website_pages(self, domain=None, order='name', limit=None):
        domain = Domain(domain or Domain.TRUE) & self.env.website.website_domain()
        pages = self.env['website.page'].sudo().search(domain, order=order, limit=limit)
        pages = pages.with_context(website_id=self.env.website.id)._get_most_specific_pages()
        return pages

    def search_pages(self, needle=None, limit=None):
        name = self.env['ir.http']._slugify(needle, max_length=50, path=True)
        res = []
        for page in self._enumerate_pages(query_string=name, force=True):
            res.append(page)
            if len(res) == limit:
                break
        return res

    def check_existing_page(self, page):
        """
            Returns a boolean, whether the page is considered to exist for the
            current website. This is a heuristic and is not perfectly reliable.
        """
        # The page is considered to exist if there is a 'website.rewrite' record
        # that does a redirect 301 or 302, for simplicity we do not check
        # further whether the redirection points to an existing url.
        redirects_domain = self.env.website.website_domain() & Domain(
            [('url_from', '=', page), ('redirect_type', 'in', ('301', '302'))]
        )
        if len(self.env['website.rewrite'].search(redirects_domain, limit=1)) > 0:
            return True

        return page in self._get_served_urls({page})

    def _get_served_urls(self, urls, only_published=False):
        """
            Returns the subset of ``urls`` that are served on the website by a
            'website.page' record or by a route, for the current user. This is
            a heuristic and is not perfectly reliable. The 'website.page'
            records are fetched once for all the urls.

            :param set[str] urls: the urls to check
            :param bool only_published: whether to include only published
                'website.page' records
            :rtype: set[str]
        """
        self.ensure_one()
        # The page exists if there is a 'website.page' record with this url
        domain_by_url = {url: Domain('url', '=ilike', escape_like_value(url)) for url in urls}
        page_domain = Domain.OR(domain_by_url.values())
        if only_published:
            page_domain &= Domain('is_published', '=', True)
        pages = self.with_context(website_id=self.id)._get_website_pages(domain=page_domain)
        served = {url for url, domain in domain_by_url.items() if pages.filtered_domain(domain)}

        # The routes may differ per website (e.g. 'website.rewrite' 404 or 308)
        router = self.env['ir.http'].with_context(website_id=self.id).routing_map().bind('')
        served.update(url for url in urls - served if self._is_url_routed(router, url))
        return served

    def _is_url_routed(self, router, url):
        """
            Returns a boolean, whether the url is served by a route of the given
            router, for the current user.
        """
        # If there is no rules matching this page, it does not exists
        if not router.test(path_info=url, method='GET'):
            return False

        try:
            rule, args = router.match(url, method='GET', return_rule=True)
        except werkzeug.routing.RequestRedirect:
            # The page is considered to exist if it redirects (this happens if
            # there is a 'website.rewrite' 308), for simplicity we do not check
            # further whether the redirection points to an existing url.
            return True

        try:
            # The rule may have restriction for some records that appear in its
            # url, these are checked by `rule.build`.
            for arg in args:
                if isinstance(args[arg], models.BaseModel):
                    # Models from `router.match` are missing users in their env
                    args[arg] = args[arg].with_user(self.env.uid)
                    if not args[arg].with_context(website_id=self.id).has_access('read'):
                        return False
                    # For record that may be related to a website, we skip them
                    # if they are for a different website than the current one
                    if hasattr(args[arg], 'website_id') and args[arg].website_id and args[arg].website_id != self:
                        return False
            rule.build(args, append_unknown=False)
        except MissingError:
            return False
        return True

    def get_suggested_controllers(self):
        """
            Returns a tuple (name, url, icon).
            Where icon can be a module name, or a path
        """
        suggested_controllers = [
            (_('Homepage'), self.env['ir.http']._url_for('/'), 'website'),
            (_('Contact Us'), self.env['ir.http']._url_for('/contactus'), 'website_crm'),
        ]
        return suggested_controllers

    @api.model
    def image_url(self, record, field, size=None):
        """ Returns a local url that points to the image field of a given browse record. """
        sudo_record = record.sudo()
        sha = hashlib.sha512(str(sudo_record.write_date).encode('utf-8')).hexdigest()[:7]
        size = '' if size is None else '/%s' % size
        return '/web/image/%s/%s/%s%s?unique=%s' % (record._name, record.id, field, size, sha)

    def get_cdn_url(self, uri):
        self.ensure_one()
        if not uri:
            return ''
        cdn_url = self.cdn_url
        cdn_filters = (self.cdn_filters or '').splitlines()
        for flt in cdn_filters:
            if flt and re.match(flt, uri):
                return tools.urls.urljoin(cdn_url, uri)
        return uri

    @api.model
    def action_dashboard_redirect(self):
        if (self.env.user.has_group('base.group_system')
                or self.env.user.has_group('website.group_website_designer')):
            return self.env["ir.actions.actions"]._for_xml_id("website.backend_dashboard")
        raise AccessError(_("You don't have the necessary access rights to access this dashboard."))

    def get_client_action_url(self, url, mode_edit=False, mode_debug=0):
        action_params = {
            "path": url,
        }
        if mode_edit:
            action_params["enable_editor"] = 1
        if mode_debug:
            action_params["debug"] = mode_debug
        return "/odoo/action-website.website_preview?" + urls.url_encode(action_params)

    def get_client_action(self, url, mode_edit=False, website_id=False):
        action = self.env["ir.actions.actions"]._for_xml_id("website.website_preview")
        action['params'] = {
            'path': url,
            'enable_editor': mode_edit,
            'website_id': website_id,
        }
        return action

    def button_go_website(self, path='/'):
        self._force()
        return self.get_client_action(path)

    def _get_canonical_url(self):
        """ Returns the canonical URL of the current request. """
        self.ensure_one()
        # Homepage's canonical url is always '/'
        url = request.httprequest.path
        if url == self.homepage_url:
            url = '/'
        return self.env['ir.http']._url_localized(
            url=url, lang_code=request.lang.code, canonical_domain=self.get_base_url()
        )

    def _is_canonical_url(self):
        """Returns whether the current request URL is canonical."""
        self.ensure_one()
        # Compare URL at the first routing iteration because it's the one with
        # the language in the path. It is important to also test the domain of
        # the current URL.
        current_url = request.httprequest.url_root[:-1] + request.httprequest.environ['REQUEST_URI']
        canonical_url = self._get_canonical_url()
        # A request path with quotable characters (such as ",") is never
        # canonical because request.httprequest.base_url is always unquoted,
        # and canonical url is always quoted, so it is never possible to tell
        # if the current URL is indeed canonical or not.
        return current_url == canonical_url

    def _get_html_fields_blacklist(self):
        return (
            'mail.message', 'mail.activity', 'digest.tip',
        )

    def _get_html_fields(self):
        html_fields = [('ir.ui.view', 'arch_db')]
        cr = self.env.cr
        cr.execute("""
            SELECT f.model,
                   f.name
              FROM ir_model_fields f
              JOIN ir_model m
                ON m.id = f.model_id
             WHERE f.ttype = 'html'
               AND f.store = true
               AND m.transient = false
               AND f.model NOT LIKE 'ir.actions%%'
               AND f.model NOT IN %s
        """, ([self._get_html_fields_blacklist()]))
        for model_name, field_name, in cr.fetchall():
            try:
                model = self.env[model_name]
                field = model._fields[field_name]
                if model._abstract or not field.store or self.env.registry[model_name]._table_sql is not models.BaseModel._table_sql:
                    continue
            except KeyError:
                continue

            html_fields.append((model_name, field_name))
        return html_fields

    def _is_snippet_used(self, snippet_module, snippet_id, asset_version, asset_type, html_fields):
        snippet_occurences = []
        # Check snippet template definition to avoid disabling its related assets.
        # This special case is needed because snippet template definitions do not
        # have a `data-snippet` attribute (which is added during drag&drop).
        snippet_template_html = self.env['ir.qweb']._render(f'{snippet_module}.{snippet_id}', raise_if_not_found=False)
        if snippet_template_html:
            match = re.search('<([^>]*class="[^>]*)>', snippet_template_html)
            snippet_occurences.append(match.group())

        if self._check_snippet_used(snippet_occurences, asset_type, asset_version):
            return True

        html_fields = [(self.env[model_name], field_name) for model_name, field_name in html_fields]
        # As well as every snippet dropped in html fields
        self.env.cr.execute(SQL(" UNION ").join(
            SQL("SELECT regexp_matches(%s, %s, 'g') FROM %s",
                model._field_to_sql(model._table, field_name),
                f'<([^>]*data-snippet="{snippet_id}"[^>]*)>',
                SQL.identifier(model._table)
            )
            for model, field_name in html_fields
        ))

        snippet_occurences = [r[0][0] for r in self.env.cr.fetchall()]
        return self._check_snippet_used(snippet_occurences, asset_type, asset_version)

    def _check_snippet_used(self, snippet_occurences, asset_type, asset_version):
        for snippet in snippet_occurences:
            if asset_version == '000':
                if f'data-v{asset_type}' not in snippet:
                    return True
            else:
                if f'data-v{asset_type}="{asset_version}"' in snippet:
                    return True
        return False

    def _check_user_can_modify(self, record):
        """ Verify that the current user can modify the given record.

        :param record: record on which to perform the check
        :raise AccessError: if the operation is forbidden
        """
        record.check_access('write')

    def _disable_unused_snippets_assets(self):
        snippet_assets = self.env['ir.asset'].with_context(active_test=False).search_fetch(
            [('path', 'like', '/static%/snippets/')],
            ['active', 'path'], order='id')
        snippet_re = re.compile(r'(\w*)\/.*\/snippets\/(\w*)\/(\d{3})(?:_\w*)?\.(js|scss|css)')
        # regex will match /module/static/[.../]/snippets/snippet_id/XXX[_variable].asset_type
        # _variable is not kept since only module, snippet_id, asset_version (XXX), asset_type are relevant
        html_fields = self._get_html_fields()
        snippet_used = {}
        for snippet_asset in snippet_assets:
            match = snippet_re.match(snippet_asset.path)
            if not match:
                continue
            (snippet_module, snippet_id, asset_version, asset_type) = match.groups()
            if asset_type == 'scss':
                asset_type = 'css'
            key = (snippet_id, asset_version, asset_type)  # module is not relevant, we want the first one in the asset id order to filter module extension
            if key not in snippet_used:
                snippet_used[key] = self._is_snippet_used(snippet_module, snippet_id, asset_version, asset_type, html_fields)
            is_snippet_used = snippet_used[key]
            if is_snippet_used != snippet_asset.active:
                snippet_asset.active = is_snippet_used
                # Handle missing data-snippet attributes
                if snippet_id == 's_quotes_carousel' and asset_type == 'css' and asset_version in ['000', '001']:
                    old_blockquote_key = ('s_blockquote', '000', 'css')
                    if not snippet_used.get(old_blockquote_key):
                        snippet_used[old_blockquote_key] = True
                        old_blockquote_asset = snippet_assets.filtered(lambda asset: asset.path == 'website/static/src/snippets/s_blockquote/000.scss')
                        if old_blockquote_asset and not old_blockquote_asset.active:
                            old_blockquote_asset.active = True
        self.env['ir.asset'].flush_model()

    def _search_build_domain(self, domain_list, search, fields, extra=None):
        """
        Builds a search domain AND-combining a base domain with partial matches of each term in
        the search expression in any of the fields.

        :param domain_list: base domain combined in the search expression
        :param search: search expression string
        :param fields: list of field names to match the terms of the search expression with
        :param extra: function that returns an additional subdomain for a search term

        :return: domain limited to the matches of the search expression
        """
        # just like website.searchable.mixin
        domain = Domain.AND(domain_list)
        if search:
            for search_term in search.split(' '):
                subdomains = [Domain(field, 'ilike', escape_like_value(search_term)) for field in fields]
                if extra:
                    subdomains.append(extra(self.env, search_term))
                domain &= Domain.OR(subdomains)
        return domain

    def _search_text_from_html(self, html_fragment):
        """
        Returns the plain non-tag text from an html

        :param html_fragment: document from which text must be extracted

        :return text extracted from the html
        """
        # lxml requires one single root element
        tree = etree.fromstring('<p>%s</p>' % html_fragment, etree.XMLParser(recover=True))
        return ' '.join(tree.itertext())

    def _get_search_scopes(self):
        """
        Returns the search scopes that can be selected in the search bar options.

        :return: dict, per search type, of the scope label and of the path of its results page
        """
        return {
            'all': {'label': self.env._("Everything"), 'url': '/website/search'},
            'pages': {'label': self.env._("Pages"), 'url': '/pages'},
        }

    def get_search_scopes(self):
        """
        Returns the search scopes selectable in the search bar options.

        :return: list of dicts of the search type, of the label and of the results page
            path of each scope
        """
        if not self.env.user.has_group('website.group_website_restricted_editor'):
            return []

        return [
            {
                'search_type': search_type,
                'label': scope['label'],
                'url': scope['url'],
            }
            for search_type, scope in self._get_search_scopes().items()
        ]

    def set_header_search(self, search_type=None, order_by=None, limit=None):
        """
        Stores the header search bar settings edited from the builder.

        :param str search_type: search type to scope the header search bar to
        :param str order_by: order in which the header search bar sorts its results
        :param int limit: number of autocomplete suggestions, 0 to disable them
        """
        self.ensure_one()
        values = {}
        if search_type in self._get_search_scopes():
            values['header_search_type'] = search_type
        if order_by:
            values['header_search_order_by'] = order_by
        if isinstance(limit, int) and limit >= 0:
            values['header_search_limit'] = limit
        self.write(values)

    def _get_header_search_scope(self):
        """
        Returns the search type of the header search bar and the path of its results page.

        Falls back to the main search if the configured scope is gone, as the module that
        declared it may have been uninstalled.

        :return: dict of the search type and of the path of its results page
        """
        scopes = self._get_search_scopes()
        search_type = self.header_search_type if self.header_search_type in scopes else 'all'
        return {'search_type': search_type, 'url': scopes[search_type]['url']}

    def _search_get_details(self, search_type, order, options):
        """
        Returns indications on how to perform the searches

        :param search_type: type of search
        :param order: order in which the results are to be returned
        :param options: search options

        :return: list of search details obtained from the `website.searchable.mixin`'s `_search_get_detail()`
        """
        result = []
        if search_type in ['pages', 'website_page', 'all']:
            result.append(self.env['website.page']._search_get_detail(self, order, options))
        return result

    def _search_with_fuzzy(self, search_type, search, offset, limit, order, options):
        """ Performs a search with a search text or with a resembling word

        :param search_type: indicates what to search within, 'all' matches all available types
        :param search: text against which to match results
        :param offset: number of results to skip per model type involved in the result
        :param limit: maximum number of results per model type involved in the result
        :param order: order on which to sort results within a model type
        :param options: search options from the submitted form containing:

            - allowFuzzy: boolean indicating whether the fuzzy matching must be done
            - other options used by `_search_get_details()`

        :return: tuple containing:

            - count: total number of results across all involved models
            - results: list of results per model (see _search_exact)
            - fuzzy_term: similar word against which results were obtained, indicates there were
              no results for the initially requested search
        """
        fuzzy_term = False
        search_details = self._search_get_details(search_type, order, options)
        if search and options.get('allowFuzzy', True):
            count, results = self._search_exact(search_details, search, offset, limit, order)
            if not count:
                fuzzy_term = self._search_find_fuzzy_term(search_details, search)
                if fuzzy_term and fuzzy_term.lower() != search.lower():
                    count, results = self._search_exact(search_details, fuzzy_term, offset, limit, order)
                else:
                    fuzzy_term = False
        else:
            count, results = self._search_exact(search_details, search, offset, limit, order)
        return count, results, fuzzy_term

    def _search_exact(self, search_details, search, offset, limit, order):
        """
        Performs a search with a search text

        :param search_details: see :meth:`_search_get_details`
        :param search: text against which to match results
        :param offset: number of results to skip per model type involved in the result
        :param limit: maximum number of results per model type involved in the result
        :param order: order on which to sort results within a model type

        :return: tuple containing:

            - total number of results across all involved models
            - list of results per model made of:
                - initial search_detail for the model
                - count: number of results for the model
                - results: model list equivalent to a `model.search()`
        """
        all_results = []
        total_count = 0
        for search_detail in search_details:
            model = self.env[search_detail['model']]
            results, count = model._search_fetch(search_detail, search, offset, limit, order)
            search_detail['results'] = results
            total_count += count
            search_detail['count'] = count
            all_results.append(search_detail)
        return total_count, all_results

    def _search_render_results(self, search_details, limit):
        """
        Prepares data for the autocomplete and hybrid list rendering

        :param search_details: obtained from `_search_exact()`
        :param limit: maximum number or rows to render

        :return: the updated `search_details` containing an additional `results_data` field equivalent
            to the result of a `model.read()`
        """
        for search_detail in search_details:
            fields = search_detail['fetch_fields']
            results = search_detail['results']
            icon = search_detail['icon']
            mapping = search_detail['mapping']
            results_data = results._search_render_results(fields, mapping, icon, limit)
            search_detail['results_data'] = results_data
        return search_details

    def _search_find_fuzzy_term(self, search_details, search, limit=1000, word_list=None):
        """
        Returns the "closest" match of the search parameter within available words.

        :param search_details: obtained from `_search_get_details()`
        :param search: search term to which words must be matched against
        :param limit: maximum number of records fetched per model to build the word list
        :param word_list: if specified, this list of words is used as possible targets instead of
            the words contained in the match fields of each involved model

        :return: term on which a search can be performed instead of the initial search
        """
        # No fuzzy search for less that 4 characters, multi-words nor 80%+ numbers.
        if len(search) < 4 or ' ' in search or len(re.findall(r'\d', search)) / len(search) >= 0.8:
            return search
        search = search.lower()
        words = set()
        best_score = 0
        best_word = None
        enumerate_words = self._trigram_enumerate_words if self.env.registry.has_trigram else self._basic_enumerate_words
        for word in word_list or enumerate_words(search_details, search, limit):
            if search in word:
                return search
            if word[0] == search[0] and word not in words:
                similarity = similarity_score(search, word)
                if similarity > best_score:
                    best_score = similarity
                    best_word = word
                words.add(word)
        return best_word

    def _search_get_indirect_fields(self, fields, model):
        """
        Returns the list of indirect fields amongst the requested fields.

        :param fields: list of field names to be searched
        :param model: model within which to search
        :return: dict of indirect field details per indirect field name
        """
        # Are considered valid indirect fields, fields that belong to the
        # comodel behind a relational direct field.
        indirect_fields = {}
        for field in fields:
            field_parts = field.split('.')
            if len(field_parts) != 2:
                continue
            direct, indirect = field_parts
            if direct not in model._fields:
                continue
            direct_field = model._fields[direct]
            comodel_name = direct_field.comodel_name
            if comodel_name not in self.env:
                continue
            comodel_fields = self.env[comodel_name]._fields
            cofield = None
            if '_description_relation_field' in dir(direct_field):
                # One2many field's comodel reference to the model's id.
                cofield = direct_field._description_relation_field
                if cofield not in comodel_fields:
                    continue
            if indirect in comodel_fields:
                indirect_fields[field] = {
                    'direct': direct,
                    'indirect': indirect,
                    'comodel': self.env[comodel_name],
                    'cofield': cofield,
                }
        return indirect_fields

    def _trigram_enumerate_words(self, search_details, search, limit):
        """
        Browses through all words that need to be compared to the search term.
        It extracts all words of every field associated to models in the fields_per_model parameter.
        The search is restricted to a records having the non-zero pg_trgm.word_similarity() score.

        :param search_details: obtained from `_search_get_details()`
        :param search: search term to which words must be matched against
        :param limit: maximum number of records fetched per model to build the word list
        :return: yields words
        """
        def get_similarity_subquery(model, fields, id_column, rel_table='', rel_joinkey=''):
            """ Build a subquery retrieving the greatest word_similarity between search and fields.
            It adds joins/left joins to the subquery when needed.

            :param model: current model used to retrieve the subquery table
            :param fields: sequence of fields used in similarity computation
            :id_column: name of the column used to get the correct ids.
                E.g. id for model=product_template, product_tmpl_id for model=product_product)
            :rel_table: name of the rel table when search_fields in search_details contains a Many2many.
            :rel_joinkey: name of the column used to join model._table with rel_table.
            """
            subquery = Query(model)
            unaccent = self.env.registry.unaccent
            similarity = SQL(
                "GREATEST(%(similarities)s) as similarity",
                similarities=SQL(", ").join(
                    SQL("word_similarity(%(search)s, %(field)s)",
                        search=unaccent(SQL("%s", search)),
                        field=unaccent(subquery.table[field]),
                    )
                    for field in fields
                ),
            )
            where_clauses = []
            for field_name in fields:
                field = model._fields[field_name]
                if field.translate:
                    raw_field = subquery.table._with_model(model.with_context(prefetch_langs=True))[field_name]
                    where_clauses.append(SQL("(%(search)s <%% %(jsonb_path)s AND %(search)s <%% (%(field)s))",
                        search=unaccent(SQL("%s", search)),
                        jsonb_path=unaccent(SQL("jsonb_path_query_array(%s, '$.*')::text", raw_field)),
                        field=unaccent(subquery.table[field_name]),
                    ))
                else:
                    where_clauses.append(SQL("%(search)s <%% %(field)s",
                        search=unaccent(SQL("%s", search)),
                        field=unaccent(subquery.table[field_name]),
                    ))
            subquery.add_where(SQL(' OR ').join(where_clauses))
            tbl_alias = model._table
            if rel_table:
                rel_alias = subquery.make_alias(rel_table, rel_joinkey)
                subquery.add_join("JOIN", rel_alias, rel_table, SQL("%s = %s",
                        SQL.identifier(rel_alias, rel_joinkey),
                        subquery.table.id,
                    ),
                )
                tbl_alias = rel_alias
            return subquery.select(SQL("%s as id", SQL.identifier(tbl_alias, id_column)), similarity)

        match_pattern = r'[\w./-]{%s,}' % min(4, len(search) - 3)
        # SET the `<%` similarity threshold to 0.3 for the current transaction (cluster default is 0.6)
        self.env.cr.execute("SET LOCAL pg_trgm.word_similarity_threshold to 0.3;")
        for search_detail in search_details:
            model_name, fields = search_detail['model'], search_detail['search_fields']
            model = self.env[model_name]
            if search_detail.get('requires_sudo'):
                model = model.sudo()
            domain = Domain.AND(search_detail['base_domain'])
            direct_fields = set(fields).intersection(model._fields)
            indirect_fields = self._search_get_indirect_fields(fields, model)
            # Group indirect_fields by comodel
            indirect_fields_info = defaultdict(dict)  # {comodel: {field_name: field_info}}
            for name, indirect_field in indirect_fields.items():
                indirect_fields_info[indirect_field['comodel']][name] = indirect_field
            subqueries = [get_similarity_subquery(model, direct_fields, 'id')]
            for comodel in indirect_fields_info:
                comodel_similarity_fields = set()
                id_column = rel_table = rel_joinkey = ''
                for indirect_field_info in indirect_fields_info[comodel].values():
                    direct_field = model._fields[indirect_field_info['direct']]
                    if direct_field.type == 'one2many':
                        comodel_similarity_fields.add(indirect_field_info['indirect'])
                        id_column = indirect_field_info['cofield']
                    elif direct_field.type == 'many2many':
                        comodel_similarity_fields.add(indirect_field_info['indirect'])
                        id_column = direct_field.column1
                        rel_table = direct_field.relation
                        rel_joinkey = direct_field.column2
                subqueries.append(get_similarity_subquery(comodel, comodel_similarity_fields, id_column, rel_table, rel_joinkey))
            # Rank only the records eligible for the provider domain, before the
            # similarity LIMIT. The eligible ids are a sub-select (not fetched)
            # to keep the domain's joins/aliases out of the similarity query.
            query = SQL("""
                SELECT id,
                    MAX(similarity) as _best_similarity
                FROM (%(subqueries)s) sub
                WHERE id IN %(eligible_ids)s
                GROUP BY id
                ORDER BY _best_similarity DESC
                LIMIT 1000
            """,
                subqueries=SQL("\nUNION ALL\n").join(subqueries),  # UNION ALL allows to hit GIST indexes in subplans.
                eligible_ids=model._search(domain).subselect(),
            )
            ids = {row[0] for row in self.env.execute_query(query)}
            domain = Domain.AND([domain, Domain([('id', 'in', list(ids))])])
            records = model.search_read(domain, direct_fields, limit=limit)
            for record in records:
                for value in record.values():
                    if isinstance(value, str):
                        value = value.lower()
                        yield from re.findall(match_pattern, value)
            if indirect_fields:
                records = model.search(domain, limit=limit)
                for indirect_field in indirect_fields:
                    for value in records.mapped(indirect_field):
                        if isinstance(value, str):
                            value = value.lower()
                            yield from re.findall(match_pattern, value)

    def _basic_enumerate_words(self, search_details, search, limit):
        """
        Browses through all words that need to be compared to the search term.
        It extracts all words of every field associated to models in the fields_per_model parameter.

        :param search_details: obtained from `_search_get_details()`
        :param search: search term to which words must be matched against
        :param limit: maximum number of records fetched per model to build the word list
        :return: yields words
        """
        match_pattern = r'[\w./-]{%s,}' % min(4, len(search) - 3)
        first = escape_like_value(search[0])
        for search_detail in search_details:
            model_name, fields = search_detail['model'], search_detail['search_fields']
            model = self.env[model_name]
            if search_detail.get('requires_sudo'):
                model = model.sudo()
            domain = Domain.AND(search_detail['base_domain'])
            direct_fields = set(fields).intersection(model._fields)
            indirect_fields = self._search_get_indirect_fields(fields, model)
            fields = direct_fields.union(indirect_fields)
            fields_domain = Domain.OR(
                Domain(field, '=ilike', pattern)
                for field in fields
                for pattern in (
                    '%s%%' % first,
                    '%% %s%%' % first,
                    '%%>%s%%' % first,  # HTML
                )
            )
            domain &= fields_domain
            perf_limit = 1000
            records = model.search_read(domain, direct_fields, limit=perf_limit)
            if len(records) == perf_limit:
                # Exact match might have been missed because the fetched
                # results are limited for performance reasons.
                exact_records, _ = model._search_fetch(search_detail, search, offset=0, limit=1, order=None)
                if exact_records:
                    yield search
            for record in records:
                for field, value in record.items():
                    if isinstance(value, str):
                        value = value.lower()
                        if field == 'arch_db':
                            value = text_from_html(value)
                        for word in re.findall(match_pattern, value):
                            if word[0] == search[0]:
                                yield word.lower()
            if indirect_fields:
                records = model.search(domain, limit=limit)
                for indirect_field in indirect_fields:
                    for value in records.mapped(indirect_field):
                        if isinstance(value, str):
                            value = value.lower()
                            yield from re.findall(match_pattern, value)

    def _allConsentsGranted(self):
        """
        Checks if all (cookies) consents have been granted. Note that in the
        case no cookies bar has been enabled, this considers that full consent
        has been immediately given. Indeed, in that case, we suppose that the
        user implemented his own consent behavior through custom code / app.
        That custom code / app is able to override this function as desired and
        xpath the `tracking_code_config` script in `website.layout`.

        :return: True if all consents have been granted, False otherwise
        """
        self.ensure_one()
        return not self.cookies_bar or self.env['ir.http']._is_allowed_cookie('optional')

    @staticmethod
    def is_reachable(menu):
        return (
            menu.is_visible
            and menu.url not in ('/', '', '#')
            and not menu.url.startswith(('/?', '/#', ' '))
        )

    def _control_third_party_trackers_in_html(self, html_content):
        if not html_content or not self._should_remove_third_party_trackers():
            return html_content
        try:
            root_node = html.fromstring(str(html_content))
            els = root_node.xpath("//script | //iframe")
        except (etree.ParserError, etree.XMLSyntaxError):
            return html_content
        for el in els:
            self._remove_third_party_trackers(el.tag, el.attrib, ['domains'])
        return Markup(html.tostring(root_node, encoding="unicode"))

    def _should_remove_third_party_trackers(self):
        return (self.cookies_bar
            and self.block_third_party_domains
            and not self.env.context.get('cookies_allowed')
            and not self.env.user.has_group('website.group_website_restricted_editor'))

    def _remove_third_party_trackers(self, tagName, atts, cookies_watchlist):
        # If the cookie banner is activated, 3rd-party embedded iframes and
        # scripts should be controlled. As such:
        # - 'domains' is a watchlist on the iframe/script's src itself,
        # - 'classes' is a watchlist on container elements in which iframes
        # are/could be built on the fly client-side for some reason.
        watchlist_checker = {
            'domains': self._is_tag_domains_watchlisted,
            'classes': self._is_tag_classes_watchlisted,
        }
        remove_src = False
        for watch in cookies_watchlist:
            if (checker := watchlist_checker.get(watch)) and checker(tagName, atts):
                remove_src = True
                break
        if remove_src:
            atts['data-need-cookies-approval'] = 'true'
            # Case class in watchlist: we stop here. The element could
            # contain an iframe created on the fly client-side. It is marked
            # now so that the iframe can be marked later when created.
            # Case iframe/script's src in watchlist: we adapt the src.
            if atts.get("src"):
                atts['data-nocookie-src'] = atts['src']
                atts['src'] = 'about:blank'

    def _is_tag_domains_watchlisted(self, tagName, atts):
        domains = self.blocked_third_party_domains.split('\n')
        if tagName in ('iframe', 'script'):
            src_host = urlsplit((atts.get('src') or '').lower()).hostname
            if src_host:
                return any(
                    # "www.example.com" and "example.com" should block both.
                    src_host == domain.removeprefix('www.')
                    # "domain.com" should block "subdomain.domain.com", but
                    # not "(subdomain.)mydomain.com".
                    or src_host.endswith('.' + domain.removeprefix('www.'))
                    for domain in domains
                )
        return False

    def _is_tag_classes_watchlisted(self, tagName, atts):
        return self._get_blocked_iframe_containers_classes().intersection((atts.get('class') or '').split(' '))

    # ----------------------------------------------------------------------
    # Structured Data (JSON-LD)
    # ----------------------------------------------------------------------

    def _prepare_jsonld_vals(self):
        """Base Organization payload for the website."""
        self.ensure_one()
        base_url = self.get_base_url()
        return {
            '@type': 'Organization',
            '@id': f'{base_url}/#organization',
            'name': self.name,
            'url': base_url,
            'logo': f'{base_url}/web/image/website/{self.id}/logo',
        }

    @api.model
    def _get_settings_to_copy_onto_new_default_website(self):
        # This list is extended by other modules
        return []

    def _get_draft_records(self, view_key=None):
        """ Return the views having a draft and the pages created in the draft.

        :param str view_key: only the ones of the page of this view, which is
            its view with the ones extending it
        """
        self.ensure_one()
        View = self.env['ir.ui.view'].with_context(active_test=False)
        views = View.search(View._draft_views_domain(self.id))
        pages = self.env['website.page'].search([('website_id', '=', self.id), ('created_in_draft', '=', True)])
        if view_key:
            views = views.filtered(lambda view: root_view(view).key == view_key)
            pages = pages.filtered(lambda page: page.key == view_key)
        return views, pages

    def publish_draft(self, view_key=None):
        """ Publish the draft of the website.

        :param str view_key: only publish the own content of the page of this
            view. The theme and the menu stay in the draft.
        :return: what is left in the draft, as :meth:`get_draft_changes`
        """
        views, pages = self._get_draft_records(view_key)
        # the version saves the live state, so it is added first
        self.env['website.version']._record(self, views, pages, is_whole=not view_key)
        views._publish_draft()
        if not view_key:
            self.env['website.assets']._publish_draft(self.id)
            self._publish_menu_draft()
        pages._publish_created_in_draft()
        return self.get_draft_changes()

    def delete_draft(self, view_key=None):
        """ Delete the draft of the website.

        :param str view_key: only delete the draft of the own content of the
            page of this view. The theme and the menu stay in the draft.
        :return: what is left in the draft, as :meth:`get_draft_changes`
        """
        views, pages = self._get_draft_records(view_key)
        views._delete_draft()
        website = self.sudo()
        if not view_key:
            self.env['website.assets']._delete_draft(self.id)
            website.menu_draft = False
        elif pages and website.menu_draft:
            # the menus of the deleted pages cannot be published
            draft = {**website.menu_draft, 'data': [
                menu for menu in website.menu_draft['data'] if menu.get('page_id') not in pages.ids
            ]}
            website.menu_draft = any(draft.values()) and draft
        pages.unlink()
        return self.get_draft_changes()
