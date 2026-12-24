# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import colorsys
import datetime
import logging
import math
import os
import re
import string
import urllib.parse
import zipfile
from hashlib import md5, sha256
from io import BytesIO
from itertools import islice
from textwrap import shorten
from xml.etree import ElementTree as ET

import requests
import werkzeug.urls
import werkzeug.wrappers
from lxml import etree, html
from markupsafe import escape as markup_escape
from werkzeug.exceptions import NotFound

from odoo import _, fields, http, models, release, tools
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.http import request
from odoo.http.router import serve_ir_http
from odoo.http.session import SessionExpiredException
from odoo.http.stream import STATIC_CACHE_LONG
from odoo.tools import OrderedSet, py_to_js_locale
from odoo.tools import html_escape as escape
from odoo.tools.image import hex_to_rgb
from odoo.tools.json import scriptsafe as json
from odoo.tools.mimetypes import guess_mimetype
from odoo.tools.misc import file_open
from odoo.tools.sql import escape_like_value
from odoo.tools.translate import LazyTranslate, TRANSLATED_ELEMENTS
from odoo.tools.urls import idna_encode

from odoo.addons.base.models.ir_http import EXTENSION_TO_WEB_MIMETYPES
from odoo.addons.portal.controllers.portal import pager as portal_pager
from odoo.addons.portal.controllers.web import Home
from odoo.addons.web.controllers.binary import Binary
from odoo.addons.web.controllers.session import Session
from odoo.addons.html_editor.controllers.svg_utils import get_shape_svg, make_shaped_image
from odoo.addons.html_editor.models.ir_attachment import SUPPORTED_IMAGE_MIMETYPES
from odoo.addons.website.tools import adapt_dark_palette_content

_lt = LazyTranslate(__name__)
logger = logging.getLogger(__name__)

# Completely arbitrary limits
MAX_IMAGE_WIDTH, MAX_IMAGE_HEIGHT = IMAGE_LIMITS = (1024, 768)
LOC_PER_SITEMAP = 45000
SITEMAP_CACHE_TIME = datetime.timedelta(hours=12)
MAX_FONT_FILE_SIZE = 10 * 1024 * 1024
SUPPORTED_FONT_EXTENSIONS = ['ttf', 'woff', 'woff2', 'otf']
FORCE_SHOW_FIELDS = ['name', 'search_item_metadata', 'tags']
API_WEBSITE_IMAGES_URL = 'https://website-image.api.odoo.com/images/'
CONFIGURATOR_PREVIEW_UNSAFE_URL_CHARS = set('"\'<>()\\ \t\r\n')
CONFIGURATOR_PREVIEW_CSP = (
    "default-src 'none';"
    " base-uri 'self';"
    " form-action 'none';"
    " sandbox allow-same-origin;"
    f" img-src 'self' data: {API_WEBSITE_IMAGES_URL};"
    " style-src 'unsafe-inline';"
    " font-src 'self' data: https://fonts.gstatic.com;"
    " frame-ancestors 'self'"
)
CONFIGURATOR_PREVIEW_FALLBACK_IMAGES = {
    f'website.{image_name}': f'website.{fallback_image_name}'
    for image_name, fallback_image_name in [
        ('s_intro_pill_default_image', 'library_image_10'),
        ('s_intro_pill_default_image_2', 'library_image_14'),
        ('s_banner_default_image_2', 's_image_text_default_image'),
        ('s_banner_default_image_3', 's_product_list_default_image_1'),
        ('s_striped_top_default_image', 's_picture_default_image'),
        ('s_text_cover_default_image', 's_cover_default_image'),
        ('s_showcase_default_image', 's_image_text_default_image'),
        ('s_image_hexagonal_default_image', 's_cover_default_image'),
        ('s_image_hexagonal_default_image_1', 's_company_team_image_1'),
        ('s_accordion_image_default_image', 's_image_text_default_image'),
        ('s_pricelist_boxed_default_background', 's_product_catalog_default_image'),
        ('s_image_title_default_image', 's_cover_default_image'),
        ('s_key_images_default_image_1', 's_media_list_default_image_1'),
        ('s_key_images_default_image_2', 's_image_text_default_image'),
        ('s_key_images_default_image_3', 's_media_list_default_image_2'),
        ('s_key_images_default_image_4', 's_text_image_default_image'),
        ('s_kickoff_default_image', 's_cover_default_image'),
        ('s_quadrant_default_image_1', 'library_image_03'),
        ('s_quadrant_default_image_2', 'library_image_10'),
        ('s_quadrant_default_image_3', 'library_image_13'),
        ('s_quadrant_default_image_4', 'library_image_05'),
        ('s_sidegrid_default_image_1', 'library_image_03'),
        ('s_sidegrid_default_image_2', 'library_image_10'),
        ('s_sidegrid_default_image_3', 'library_image_13'),
        ('s_sidegrid_default_image_4', 'library_image_05'),
        ('s_cta_box_default_image', 'library_image_02'),
        ('s_image_punchy_default_image', 's_cover_default_image'),
        ('s_image_frame_default_image', 's_carousel_default_image_2'),
        ('s_carousel_intro_default_image_1', 's_cover_default_image'),
        ('s_carousel_intro_default_image_2', 's_image_text_default_image'),
        ('s_carousel_intro_default_image_3', 's_text_image_default_image'),
        ('s_website_form_overlay_default_image', 's_cover_default_image'),
        ('s_website_form_cover_default_image', 's_cover_default_image'),
        ('s_split_intro_default_image', 's_cover_default_image'),
        ('s_framed_intro_default_image', 's_cover_default_image'),
        ('s_splash_intro_default_image', 's_cover_default_image'),
        ('s_wavy_grid_default_image_1', 's_cover_default_image'),
        ('s_wavy_grid_default_image_2', 's_image_text_default_image'),
        ('s_wavy_grid_default_image_3', 's_text_image_default_image'),
        ('s_wavy_grid_default_image_4', 's_carousel_default_image_1'),
        ('s_timeline_images_default_image_1', 's_media_list_default_image_1'),
        ('s_timeline_images_default_image_2', 's_media_list_default_image_2'),
        ('s_carousel_cards_default_image_1', 's_carousel_default_image_1'),
        ('s_carousel_cards_default_image_2', 's_carousel_default_image_2'),
        ('s_carousel_cards_default_image_3', 's_carousel_default_image_3'),
        ('s_banner_connected_default_image', 's_cover_default_image'),
    ]
}

# Matches the translation marker inside attribute values
# (e.g. alt="<span data-oe-translation-source-sha="...">term</span>")
# when a record is read with edit_translations=True.
_TRANSLATION_MARKER_MATCHER = re.compile(
    r'<span [^>]*data-oe-translation-source-sha="([^"]+)"[^>]*>(.*?)</span>',
    re.DOTALL,
)


class QueryURL:
    def __init__(self, path='', path_args=None, **args):
        self.path = path
        self.args = args
        self.path_args = OrderedSet(path_args or [])

    def __call__(self, path=None, path_args=None, **kw):
        path_prefix = path or self.path
        path = ''
        for key, value in self.args.items():
            kw.setdefault(key, value)
        slug = request.env['ir.http']._slug
        path_args = OrderedSet(path_args or []) | self.path_args
        paths, fragments = {}, []
        for key, value in kw.items():
            if value and key in path_args:
                if isinstance(value, models.BaseModel):
                    paths[key] = slug(value)
                else:
                    paths[key] = "%s" % value
            elif value:
                if isinstance(value, (list, set)):
                    fragments.append(urllib.parse.urlencode([(key, item) for item in value if item]))
                else:
                    fragments.append(urllib.parse.urlencode([(key, value)]))
        for key in path_args:
            value = paths.get(key)
            if value is not None:
                path += '/' + key + '/' + value
        if fragments:
            path += '?' + '&'.join(fragments)
        if not path.startswith(path_prefix):
            path = path_prefix + path
        return path


class Website(Home):

    def sitemap_index(env, rule, qs):
        def match(loc):
            return not qs or qs.lower() in loc.lower()

        website_page = env['website.page'].sudo().search([
            ('url', '=', '/'),
            ('is_published', '=', True),
        ], limit=1)
        if website_page and match('/'):
            yield {'loc': '/'}
            return

        top_menu = env.website.menu_id
        reachable_menus = top_menu.child_id.filtered(env.website.is_reachable)
        if reachable_menus:
            loc = reachable_menus[0].url
            if match(loc):
                yield {'loc': loc}

    @http.route('/', auth="public", website=True, sitemap=sitemap_index)
    def index(self, **kw):
        """ The goal of this controller is to make sure we don't serve a 404 as
        the website homepage. As this is the website entry point, serving a 404
        is terrible.
        There is multiple fallback mechanism to prevent that:
        - If homepage URL is set (empty by default), serve the website.page
        matching it
        - If homepage URL is set (empty by default), serve the controller
        matching it
        - If homepage URL is not set, serve the `/` website.page
        - Serve the first accessible menu as last resort. It should be relevant
        content, at least better than a 404
        - Serve 404
        Most DBs will just have a website.page with '/' as URL and keep the
        homepage_url setting empty.
        """
        homepage_url = self.env.website.homepage_url
        if homepage_url and homepage_url != '/':
            request.reroute(homepage_url)

        # Check for page
        website_page = request.env['ir.http']._serve_page()
        if website_page:
            return website_page

        # Check for controller
        if homepage_url and homepage_url != '/':
            try:
                rule, args = request.env['ir.http']._match(homepage_url)
                return serve_ir_http(request, rule, args)
            except (AccessError, NotFound, SessionExpiredException):
                pass

        # prefetch all menus (it will prefetch website.page too)
        top_menu = self.env.website.menu_id
        reachable_menus = top_menu.child_id.filtered(self.env.website.is_reachable)
        if reachable_menus:
            return request.redirect(reachable_menus[0].url)

        raise request.not_found()

    def system_page_http_error(env):
        template_codes = ['403', '404']
        debug_mode = request and request.session.debug
        if debug_mode:
            template_codes += ['4xx', '400', '415', '422']

        return [
            {
                'route_title': _lt("Error Page %s", code),
                'route_url': f'/website/http_error/{code}',
            } for code in template_codes
        ]

    @http.route("/website/http_error/<string:status_code>", type="http", auth="public", website=True, list_as_website_content=system_page_http_error)
    def website_http_error_page(self, status_code):
        """
        Generic error page renderer for 4xx, 403, 404, 500, etc.
        """
        template = f"http_routing.{status_code}"
        if not request.env.user.has_group('website.group_website_designer') or not request.env.ref(template, raise_if_not_found=False):
            template = "http_routing.404"
        return request.render(template, {'is_error_page': True})

    @http.route('/website/force/<int:website_id>', type='http', auth="user", website=True, sitemap=False, multilang=False, replica=True)
    def website_force(self, website_id, path='/', isredir=False, **kw):
        """ To switch from a website to another, we need to force the website in
        session, AFTER landing on that website domain (if set) as this will be a
        different session.
        """
        if not (request.env.user.has_group('website.group_multi_website')
           and request.env.user.has_group('website.group_website_restricted_editor')):
            # The user might not be logged in on the forced website, so he won't
            # have rights. We just redirect to the path as the user is already
            # on the domain (basically a no-op as it won't change domain or
            # force website).
            # Website 1 : 127.0.0.1 (admin)
            # Website 2 : 127.0.0.2 (not logged in)
            # Click on "Website 2" from Website 1
            return request.redirect(path)

        website = request.env['website'].browse(website_id)

        if not isredir and website.domain:
            try:
                domain_from = idna_encode(request.httprequest.environ.get('HTTP_HOST', ''))
            except ValueError:
                domain_from = None
            if domain_from != website.domain_punycode:
                # redirect to correct domain for a correct routing map
                query_params = urllib.parse.urlencode({'isredir': 1, 'path': path})
                url_to = tools.urls.urljoin(
                    website.domain,
                    f'/website/force/{website.id}?{query_params}',
                )
                return request.redirect(url_to)
        website._force()
        return request.redirect(path)

    @http.route('/website/get_current_website_id', type='jsonrpc', auth="user", replica=True)
    def get_current_website(self):
        return self.env.context.get('host_id')

    @http.route(['/@/', '/@/<path:path>'], type='http', auth='public', website=True, sitemap=False, multilang=False, replica=True)
    def client_action_redirect(self, path='', **kw):
        """ Redirect internal users to the backend preview of the requested path
        URL (client action iframe).
        Non internal users will be redirected to the regular frontend version of
        that URL.
        """
        path = '/' + path
        mode_edit = bool(kw.pop('enable_editor', False))
        mode_debug = kw.get('debug', 0)
        if kw:
            path += '?' + werkzeug.urls.url_encode(kw)

        if request.env.user._is_internal():
            path = self.env.website.get_client_action_url(path, mode_edit, mode_debug)

        return request.redirect(path)

    # ------------------------------------------------------
    # Login - overwrite of the web login so that regular users are redirected to the backend
    # while portal users are redirected to the frontend by default
    # ------------------------------------------------------

    def _login_redirect(self, uid, redirect=None):
        """ Redirect regular users (employees) to the backend) and others to
        the frontend
        """
        if not redirect and request.params.get('login_success'):
            if request.env['res.users'].browse(uid)._is_internal():
                redirect = '/odoo?' + request.httprequest.query_string.decode()
            else:
                redirect = '/my'
        return super()._login_redirect(uid, redirect=redirect)

    # Force website=True + auth='public', required for login form layout
    @http.route(website=True, auth="public", sitemap=False)
    def web_login(self, *args, **kw):
        return super().web_login(*args, **kw)

    # ------------------------------------------------------
    # Tracking
    # ------------------------------------------------------

    @http.route('/website/odoo_track', type='jsonrpc', auth='public', methods=['POST'], website=True, csrf=True)
    def track(self, res_model, res_id, **kwargs):
        if request.env['ir.http'].is_a_bot():
            return {}
        url = request.httprequest.referrer
        extra_tracking_vals = {}
        if (
            res_model and res_id
            and res_model in request.env
            and hasattr(request.env[res_model], '_get_extra_tracking_values')
        ):
            params = dict(kwargs, res_model=res_model, res_id=res_id, url=url)
            extra_tracking_vals = request.env[res_model].browse(res_id).sudo()._get_extra_tracking_values(**params)

        request.env['ir.http']._get_visitor_from_request(
            force_create=True,
            force_track_values={
                'url': url,
                **extra_tracking_vals,
            },
        )
        return {}

    # ------------------------------------------------------
    # Business
    # ------------------------------------------------------

    @http.route('/website/get_languages', type='jsonrpc', auth="user", website=True, replica=True)
    def website_languages(self, **kwargs):
        return [(py_to_js_locale(lg.code), lg.url_code, lg.name) for lg in self.env.website.language_ids]

    @http.route('/website/get_translated_elements', type='jsonrpc', auth="user", replica=True)
    def translated_elements(self, **kwargs):
        return list(TRANSLATED_ELEMENTS)

    @http.route('/website/lang/<lang>', type='http', auth="public", website=True, multilang=False)
    def change_lang(self, lang, r='/', **kwargs):
        """ :param lang: supposed to be value of `url_code` field """
        if lang == 'default':
            lang = self.env.website.default_lang_id.url_code
            r = '/%s%s' % (lang, r or '/')
        lang_code = request.env['res.lang']._get_data(url_code=lang).code or lang
        # replace context with correct lang, to avoid that the url_for of request.redirect remove the
        # default lang in case we switch from /fr -> /en with /en as default lang.
        request.update_context(lang=lang_code)
        redirect = request.redirect(r or ('/%s' % lang))
        redirect.set_cookie('frontend_lang', lang_code)
        return redirect

    @http.route(['/website/country_infos/<model("res.country"):country>'], type='jsonrpc', auth="public", methods=['POST'], website=True, replica=True)
    def country_infos(self, country, **kw):
        fields = country.get_address_fields()
        return dict(fields=fields, states=[(st.id, st.name, st.code) for st in country.state_ids], phone_code=country.phone_code)

    @http.route(['/robots.txt'], type='http', auth="public", website=True, multilang=False, sitemap=False)
    def robots(self, **kwargs):
        # Don't use the current website domain here, the template is in charge of
        # detecting if the current URL is the domain one and add a `Disallow: /`
        # if it's not the case to prevent the crawler to continue.
        return request.render('website.robots', {
            'allowed_routes': self._get_allowed_robots_routes(),
            'url_root': request.httprequest.url_root,
        }, mimetype='text/plain')

    @http.route('/llms.txt', type='http', auth='public', website=True, multilang=False, sitemap=False)
    def llms_txt(self):
        website = request.env.website
        llms_txt = website.llms_txt

        if not llms_txt or not llms_txt.strip():
            raise request.not_found()

        return request.make_response(llms_txt, headers=[('Content-Type', 'text/plain; charset=utf-8')])

    @http.route('/sitemap.xml', type='http', auth="public", website=True, multilang=False, sitemap=False)
    def sitemap_xml_index(self, **kwargs):
        Attachment = request.env['ir.attachment'].sudo()
        mimetype = 'application/xml;charset=utf-8'
        content = None
        url_root = request.httprequest.url_root
        # For a same website, each domain has its own sitemap (cache)
        hashed_url_root = md5(url_root.encode()).hexdigest()[:8]
        sitemap_base_url = '/sitemap-%d-%s' % (self.env.website.id, hashed_url_root)

        def create_sitemap(url, content):
            return Attachment.create({
                'raw': content.encode(),
                'mimetype': mimetype,
                'type': 'binary',
                'name': url,
                'url': url,
            })
        dom = [('url', '=', '%s.xml' % sitemap_base_url), ('type', '=', 'binary')]
        sitemap = Attachment.search(dom, limit=1)
        if sitemap:
            # Check if stored version is still valid
            create_date = fields.Datetime.from_string(sitemap.create_date)
            delta = datetime.datetime.now() - create_date
            if delta < SITEMAP_CACHE_TIME:
                content = sitemap.raw.content

        if not content:
            # Remove all sitemaps in ir.attachments as we're going to regenerated them
            dom = [('type', '=', 'binary'), '|', ('url', '=like', '%s-%%.xml' % sitemap_base_url),
                   ('url', '=', '%s.xml' % sitemap_base_url)]
            sitemaps = Attachment.search(dom)
            sitemaps.unlink()

            pages = 0
            locs = self.env.website.with_user(self.env.website.user_id)._enumerate_pages(ignore_custom_homepage=True)
            while True:
                values = {
                    'locs': islice(locs, 0, LOC_PER_SITEMAP),
                    'url_root': url_root[:-1],
                }
                urls = self.env.website._render_template('website.sitemap_locs', values)
                if urls.strip():
                    content = self.env.website._render_template('website.sitemap_xml', {'content': urls})
                    pages += 1
                    last_sitemap = create_sitemap('%s-%d.xml' % (sitemap_base_url, pages), content)
                else:
                    break

            if not pages:
                return request.not_found()
            elif pages == 1:
                # rename the -id-page.xml => -id.xml
                last_sitemap.write({
                    'url': "%s.xml" % sitemap_base_url,
                    'name': "%s.xml" % sitemap_base_url,
                })
            else:
                # TODO: in master/saas-15, move current_website_id in template directly
                pages_with_website = ["%d-%s-%d" % (self.env.website.id, hashed_url_root, p) for p in range(1, pages + 1)]

                # Sitemaps must be split in several smaller files with a sitemap index
                content = self.env.website._render_template('website.sitemap_index_xml', {
                    'pages': pages_with_website,
                    # URLs inside the sitemap index have to be on the same
                    # domain as the sitemap index itself
                    'url_root': url_root,
                })
                create_sitemap('%s.xml' % sitemap_base_url, content)

        return request.make_response(content, [('Content-Type', mimetype)])

    # if not icon provided in DOM, browser tries to access /favicon.ico, eg when
    # opening an order pdf
    @http.route(['/favicon.ico'], type='http', auth='public', website=True, multilang=False, sitemap=False, replica=True)
    def favicon(self, **kw):
        response = request.redirect(self.env.website.image_url(self.env.website, 'favicon'), code=301)
        response.headers['Cache-Control'] = f'public, max-age={STATIC_CACHE_LONG}'
        return response

    @http.route('/website/info', type='http', auth="public", website=True, sitemap=False, replica=True, list_as_website_content=_lt("Website Information"))
    def website_info(self, **kwargs):
        Module = request.env['ir.module.module'].sudo()
        apps = Module.search([('state', '=', 'installed'), ('application', '=', True)])
        l10n = Module.search([('state', '=', 'installed'), ('name', '=like', 'l10n_%')])
        values = {
            'apps': apps,
            'l10n': l10n,
            'version': {
                'server_version': release.version,
                'server_version_info': release.version_info,
                'server_serie': release.serie,
            }
        }
        return request.render('website.website_info', values)

    @http.route(['/website/configurator', '/website/configurator/<int:step>'], type='http', auth="user", website=True, multilang=False)
    def website_configurator(self, step=1, **kwargs):
        if not request.env.user.has_group('website.group_website_designer'):
            raise werkzeug.exceptions.NotFound()
        if self.env.website.configurator_done:
            return request.redirect('/')
        if request.env.lang != self.env.website.default_lang_id.code:
            return request.redirect('/%s%s' % (self.env.website.default_lang_id.url_code, request.httprequest.path))
        action_url = f"/odoo/action-website.website_configurator?menu_id={request.env.ref('website.menu_website_configuration').id}"
        if step > 1:
            action_url += '&step=' + str(step)
        return request.redirect(action_url)

    @http.route('/website/cookie-policy', type='http', auth="public", website=True, sitemap=False, replica=True)
    def cookie_policy_redirect(self, **kwargs):
        url = self.env.website.cookie_policy_id.sudo().url or '/cookie-policy'
        return request.redirect(url)

    def _is_configurator_preview_path(self, preview_url):
        return (
            bool(re.fullmatch(r'/[a-z0-9_]+/static/description/preview\.html', preview_url))
            or preview_url in request.env['website']._get_configurator_preview_urls()
        )

    def _load_configurator_preview_html(self, preview_url):
        """Load the static HTML used by the configurator theme preview.

        :param str preview_url: local static file path
        :return: preview HTML
        :rtype: str
        """
        if not self._is_configurator_preview_path(preview_url):
            raise NotFound()
        try:
            with tools.file_open(preview_url.lstrip('/'), 'rb') as file:
                return file.read().decode('utf-8')
        except FileNotFoundError as exc:
            raise NotFound() from exc

    def _get_configurator_preview_resources(self, theme_name, industry_id):
        """Fetch the industry replacements for a preview.

        :param str theme_name: name of the previewed theme
        :param int industry_id: selected website industry id
        :return: the IAP resources personalizing the preview
        :rtype: dict
        """
        if industry_id <= 0:
            return {}
        return request.env['website'].configurator_get_custom_resources(industry_id, theme_name)

    def _get_theme_static_preview_image_url(self, theme_name, image_name):
        """Find an image directly in the theme static preview files.

        :param str theme_name: name of the previewed theme
        :param str image_name: original image name or URL segment
        :return: static URL to the theme image, if found
        :rtype: str | None
        """
        if not theme_name:
            return None
        image_name = urllib.parse.unquote(image_name).split('?', 1)[0]
        image_basename = image_name.split('.', 1)[1] if '.' in image_name else image_name
        image_basename = image_basename.rsplit('/', 1)[-1]
        image_extension_index = image_basename.rfind('.')
        image_stem = image_basename[:image_extension_index] if image_extension_index > 0 else image_basename
        image_ext = image_basename[image_extension_index:] if image_extension_index > 0 else ''
        candidate_names = [image_basename] if image_ext else [
            f'{image_basename}.{ext}'
            for ext in ('png', 'jpg', 'jpeg', 'webp', 'svg', 'gif')
        ]
        image_folders = ('configurator', 'content', 'backgrounds', 'pictures', 'snippets')
        for folder in image_folders:
            for candidate_name in candidate_names:
                candidate_path = f'{theme_name}/static/src/img/{folder}/{candidate_name}'
                try:
                    with tools.file_open(candidate_path, 'rb'):
                        return f'/{candidate_path}'
                except FileNotFoundError:
                    continue
        if image_stem and image_stem != image_basename:
            for folder in image_folders:
                for ext in ('png', 'jpg', 'jpeg', 'webp', 'svg', 'gif'):
                    candidate_path = f'{theme_name}/static/src/img/{folder}/{image_stem}.{ext}'
                    try:
                        with tools.file_open(candidate_path, 'rb'):
                            return f'/{candidate_path}'
                    except FileNotFoundError:
                        continue
        return None

    def _get_configurator_industry_image_url(self, images_map, image_name):
        """Return the IAP industry image replacing a preview image, if any.

        :param dict images_map: industry image replacement mapping
        :param str image_name: original image name or URL segment
        :return: replacement image URL, if any
        :rtype: str | None
        """
        image_name = urllib.parse.unquote(image_name).split('?', 1)[0]
        if image_name not in images_map:
            image_name = CONFIGURATOR_PREVIEW_FALLBACK_IMAGES.get(image_name, image_name)
        image_url = images_map.get(image_name)
        if image_url:
            return image_url.replace('/small/', '/')
        return None

    def _get_configurator_preview_image_url(self, theme_name, images_map, image_name):
        """Return the replacement URL for a preview image.

        :param str theme_name: name of the previewed theme
        :param dict images_map: industry image replacement mapping
        :param str image_name: original image name or URL segment
        :return: replacement image URL, if any
        :rtype: str | None
        """
        image_url = self._get_configurator_industry_image_url(images_map, image_name)
        if image_url:
            return image_url
        image_name = urllib.parse.unquote(image_name).split('?', 1)[0]
        image_name = CONFIGURATOR_PREVIEW_FALLBACK_IMAGES.get(image_name, image_name)
        return self._get_theme_static_preview_image_url(theme_name, image_name)

    def _is_safe_configurator_preview_image_url(self, image_url):
        if not image_url:
            return False
        if any(segment in ('.', '..') for segment in urllib.parse.unquote(image_url).split('/')):
            return False
        if set(image_url) & CONFIGURATOR_PREVIEW_UNSAFE_URL_CHARS:
            return False
        if image_url.startswith(API_WEBSITE_IMAGES_URL):
            return True
        if not image_url.startswith('/'):
            return False
        module, _, path = image_url[1:].partition('/')
        return module.startswith('theme_') and path.startswith('static/src/img/')

    def _apply_configurator_preview_images(self, final_html, theme_name, images_map):
        """Replace preview image URLs with industry-specific images.

        :param str final_html: preview HTML
        :param str theme_name: name of the previewed theme
        :param dict images_map: industry image replacement mapping
        :return: preview HTML with updated image URLs
        :rtype: str
        """
        shape_urls = set(re.findall(r'/html_editor/image_shape/([^/"\']+)/([^"\'\s)]+)', final_html))
        for image_name, shape_path in shape_urls:
            mapped_image_url = self._get_configurator_preview_image_url(theme_name, images_map, image_name)
            if not self._is_safe_configurator_preview_image_url(mapped_image_url):
                continue
            shape_src = f'/html_editor/image_shape/{image_name}/{shape_path}'
            shape_file_path, _, shape_query = shape_path.partition('?')
            module, _, shape_filename = shape_file_path.partition('/')
            if not shape_filename:
                continue
            if not mapped_image_url.startswith(API_WEBSITE_IMAGES_URL):
                local_image_path = urllib.parse.unquote(mapped_image_url)
                if not self._is_safe_configurator_preview_image_url(local_image_path):
                    continue
                try:
                    with file_open(
                        local_image_path.lstrip('/'),
                        'rb',
                        filter_ext=tuple(SUPPORTED_IMAGE_MIMETYPES.values()),
                    ) as file:
                        image = file.read()
                except (FileNotFoundError, ValueError):
                    continue
                mimetype = guess_mimetype(image)
                if mimetype not in SUPPORTED_IMAGE_MIMETYPES:
                    continue
                shape_svg = get_shape_svg(module, 'image_shapes', shape_filename)
                shape_options = dict(urllib.parse.parse_qsl(shape_query.replace('&amp;', '&'), keep_blank_values=True))
                shape_svg = make_shaped_image(request.env, shape_svg, image, mimetype, shape_options)
                shape_data_uri = 'data:image/svg+xml;base64,%s' % base64.b64encode(shape_svg.encode()).decode()
                final_html = final_html.replace(shape_src, shape_data_uri)
                continue
            shaped_url = f'/html_editor/image_shape_url/{module}/{shape_filename}'
            image_query = werkzeug.urls.url_encode({'image_url': mapped_image_url})
            shaped_url = f'{shaped_url}?{shape_query}&{image_query}' if shape_query else f'{shaped_url}?{image_query}'
            final_html = final_html.replace(shape_src, shaped_url)

        # The preview generator keeps theme images local (in src or in a
        # style url()) and stores their attachment key in the
        # industry_image_key attribute: replace the local image when an IAP
        # industry image matches the key.
        def replace_keyed_image(match):
            el = match.group(0)
            image_url = self._get_configurator_industry_image_url(images_map, match.group(1))
            if not self._is_safe_configurator_preview_image_url(image_url):
                return el
            el = re.sub(r'src="[^"]*"', lambda _m: f'src="{image_url}"', el)
            return re.sub(r'url\((["\']?)[^)]*?\1\)', lambda m: f'url({m.group(1)}{image_url}{m.group(1)})', el)

        final_html = re.sub(r'<[^>]*\bindustry_image_key="([^"]*)"[^>]*>', replace_keyed_image, final_html)

        def replace_image_url(match):
            image_url = match.group(0)
            mapped_image_url = self._get_configurator_preview_image_url(
                theme_name,
                images_map,
                image_url.replace('/web/image/', '', 1),
            )
            if not self._is_safe_configurator_preview_image_url(mapped_image_url):
                return image_url
            return mapped_image_url

        final_html = re.sub(r'/web/image/[^"\'\s,)]+', replace_image_url, final_html)
        return final_html

    def _apply_configurator_preview_texts(self, final_html, catalog):
        if not catalog:
            return final_html

        def replace_keyed_text(match):
            slot, _, field = match.group(2).rpartition('.')
            value = catalog.get(slot, {}).get(field)
            if not value:
                return match.group(0)
            if field == 'price':
                value = f'{value:.2f}'
            return f'{match.group(1)}{markup_escape(value)}'

        return re.sub(
            r'(<[^>]*\bindustry_text_key="([^"]*)"[^>]*>)[^<]*',
            replace_keyed_text,
            final_html,
        )

    def _get_configurator_preview_shape_url(self, shape_url, palette_map):
        """Replace palette references in a shape URL query string.

        :param str shape_url: original shape URL
        :param dict palette_map: mapping from ``o-color-X`` names to hex colors
        :return: shape URL with resolved palette colors
        :rtype: str
        """
        decoded_shape_url = shape_url.replace('&amp;', '&')
        parsed_shape_url = urllib.parse.urlsplit(decoded_shape_url)
        shape_query_items = urllib.parse.parse_qsl(
            parsed_shape_url.query, keep_blank_values=True
        )
        has_palette_color = False
        updated_shape_query_items = []
        for key, value in shape_query_items:
            palette_color = palette_map.get(value)
            if palette_color:
                value = palette_color
                has_palette_color = True
            updated_shape_query_items.append((key, value))
        if not has_palette_color:
            return shape_url
        updated_shape_url = urllib.parse.urlunsplit(
            (
                parsed_shape_url.scheme,
                parsed_shape_url.netloc,
                parsed_shape_url.path,
                urllib.parse.urlencode(updated_shape_query_items),
                parsed_shape_url.fragment,
            )
        )
        return updated_shape_url.replace('&', '&amp;') if '&amp;' in shape_url else updated_shape_url

    def _apply_configurator_preview_shape_colors(self, final_html, palette_map):
        """Apply selected palette colors to preview shape URLs.

        :param str final_html: preview HTML
        :param dict palette_map: mapping from ``o-color-X`` names to hex colors
        :return: preview HTML with updated shape URLs
        :rtype: str
        """
        for shape_url in set(re.findall(r'/(?:html_editor|web_editor)/(?:image_)?shape/[^"\'\s)]+', final_html)):
            updated_shape_url = self._get_configurator_preview_shape_url(shape_url, palette_map)
            if updated_shape_url != shape_url:
                final_html = final_html.replace(shape_url, updated_shape_url)
        return final_html

    def _is_configurator_preview_color(self, color):
        """Check a palette color, as the configurator normalizes them.

        :param str color: ``#RRGGBB``, or ``#RRGGBBAA`` when it carries alpha
        :return: whether it may be written in the preview style sheet
        :rtype: bool
        """
        return color.startswith('#') and len(color) in (7, 9) and set(color[1:]) <= set(string.hexdigits)

    def _get_configurator_preview_contrast_color(self, background_color):
        """Pick a readable text color for a preview background color.

        :param str background_color: background color as a ``#RRGGBB`` value
        :return: dark or light text color, or an empty string for invalid input
        :rtype: str
        """
        background_color = background_color.strip()
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', background_color):
            return ''
        background_rgb = hex_to_rgb(background_color)
        _, _, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in background_rgb))
        # Preview-only fallback to avoid dark text on dark generated previews.
        return '#212529' if value > 0.5 else '#FFFFFF'

    def _get_configurator_preview_color_combination_text_variables(self, final_html, palette_map):
        """Build text color variables for preview color combinations.

        :param str final_html: preview HTML containing the color-combination
            background variables
        :param dict palette_map: mapping from ``o-color-X`` names to hex colors
        :return: CSS variable declarations for color-combination text colors
        :rtype: str
        """
        color_combination_backgrounds = {}
        background_regex = (
            r'--o-cc([1-5])-bg\s*:\s*'
            r'(?:var\(--(o-color-[1-5])\)|(#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?))\s*;'
        )
        for color_combination, color_name, color_value in re.findall(background_regex, final_html):
            background_color = palette_map.get(color_name) if color_name else color_value
            if background_color:
                color_combination_backgrounds[color_combination] = background_color

        text_variables = []
        for color_combination, background_color in sorted(color_combination_backgrounds.items()):
            text_color = self._get_configurator_preview_contrast_color(background_color)
            if text_color:
                text_variables.append(f'--o-cc{color_combination}-text:{text_color};')
        return ''.join(text_variables)

    def _get_configurator_preview_overrides(self, palette, final_html, is_dark=False):
        """Return the CSS variables injected into static configurator previews.

        The selected palette overrides the preview's base colors. Text colors
        are derived from palette and color-combination backgrounds to keep them
        readable after the palette changes.

        :param list[str] palette: selected palette colors ordered from
            ``o-color-1`` to ``o-color-5``
        :param str final_html: static preview HTML used to read the original
            color-combination backgrounds
        :param bool is_dark: whether the selected palette uses a dark base
        :return: style tag containing the configurator preview CSS variables
        :rtype: str
        """
        palette_map = {
            f'o-color-{index}': color
            for index, color in enumerate(palette, start=1)
            if color
        }
        root_variables = ''.join(
            f'--o-color-{index}: {color};'
            for index, color in enumerate(palette, start=1)
            if color
        )
        root_variables += self._get_configurator_preview_color_combination_text_variables(
            final_html,
            palette_map,
        )
        background_color_overrides = ''
        for color_name, background_color in sorted(palette_map.items()):
            text_color = self._get_configurator_preview_contrast_color(background_color)
            if text_color:
                background_color_overrides += (
                    f'.bg-{color_name}'
                    f'{{--color:{text_color};color:{text_color};}}'
                )
        dark_mode_overrides = ''
        if is_dark:
            root_variables += (
                '--body-bg:var(--o-color-4);'
                '--body-color:var(--o-color-5);'
            )
            dark_mode_overrides = (
                '#wrapwrap>main,#wrapwrap.o_footer_effect_enable>main{'
                'background-color:var(--o-color-4);'
                'color:var(--o-color-5);'
                '}'
            )
        # The menu and footer text colors are compiled against the palette the
        # preview was generated with. They are recomputed for the selected one
        # whether it is dark or light, otherwise a preview generated on a dark
        # menu keeps white links on the light menu it is shown with.
        area_overrides = ''
        for area_name, area_selector in (
            ('menu', '#wrapwrap header .navbar'),
            ('footer', '#wrapwrap footer'),
        ):
            background_match = re.search(
                rf'--{area_name}\s*:\s*'
                r'(?:var\(--(o-color-[1-5])\)|(#[0-9a-fA-F]{6}))\s*;',
                final_html,
            )
            if not background_match:
                continue
            color_name, color_value = background_match.groups()
            background_color = palette_map.get(color_name) if color_name else color_value
            if not background_color:
                continue
            text_color = self._get_configurator_preview_contrast_color(background_color)
            area_overrides += (
                f'{area_selector},'
                f'{area_selector} :is('
                'h1,h2,h3,h4,h5,h6,a:not(.btn),.btn-link,.text-muted'
                f'){{color:{text_color}!important;}}'
            )
        # Chrome may show thin gaps between sections in scaled iframes. The
        # `.o_we_shape` and `section` rules overlap them to hide those gaps.
        # In a scaled iframe, Chrome also samples a backdrop-filter from the
        # wrong area, so blurred boxes show mirrored patches of the page; the
        # blur is dropped and their translucent background is kept.
        return (
            '<style id="o_configurator_theme_preview_overrides">'
            f':root{{{root_variables}}}'
            f'{background_color_overrides}'
            f'{dark_mode_overrides}'
            f'{area_overrides}'
            '.o_we_shape{top:-2px;bottom:-2px;}'
            'section{margin-top:-2px;}'
            '.o_bg_blur_option{backdrop-filter:none;}'
            '</style>'
        )

    def _inject_configurator_preview_overrides(self, final_html, preview_url, preview_overrides):
        """Inject the preview base URL and CSS overrides into the HTML head.

        :param str final_html: preview HTML
        :param str preview_url: original preview URL used as the document base
        :param str preview_overrides: style tag with configurator CSS variables
        :return: preview HTML with the base tag and CSS overrides
        :rtype: str
        """
        base_tag = f'<base href="{markup_escape(preview_url)}">'
        head_match = re.search(r'<head\b[^>]*>', final_html, flags=re.IGNORECASE)
        if head_match:
            final_html = final_html[:head_match.end()] + base_tag + final_html[head_match.end():]
            head_end_match = re.search(r'</head>', final_html, flags=re.IGNORECASE)
            if head_end_match:
                return (
                    final_html[:head_end_match.start()]
                    + preview_overrides
                    + final_html[head_end_match.start():]
                )
            return final_html + preview_overrides
        return base_tag + preview_overrides + final_html

    @http.route('/website/configurator/preview', type='http', auth="user", website=True, multilang=False)
    def website_configurator_preview(
        self,
        theme_name=None,
        preview_url='',
        industry_id=-1,
        color1='',
        color2='',
        color3='',
        color4='',
        color5='',
        is_dark='0',
        **kwargs,
    ):
        if not request.env.user.has_group('website.group_website_designer'):
            raise NotFound()
        if not theme_name or not re.fullmatch(r'[a-z0-9_]+', theme_name):
            raise NotFound()
        Module = request.env['ir.module.module'].sudo()
        if not Module.search_count([*Module.get_themes_domain(), ('name', '=', theme_name)], limit=1):
            raise NotFound()
        resources_theme_name = '' if preview_url else theme_name
        if preview_url:
            if preview_url not in request.env['website']._get_configurator_preview_urls():
                raise NotFound()
        else:
            preview_url = request.env['website']._get_configurator_theme_preview_url(theme_name)
            if not preview_url:
                raise NotFound()

        try:
            industry_id = int(industry_id)
        except ValueError as exc:
            raise NotFound() from exc
        is_dark_color_palette = is_dark == '1'
        palette = [
            color if self._is_configurator_preview_color(color) else ''
            for color in (color1, color2, color3, color4, color5)
        ]
        palette_map = {
            f'o-color-{index}': color
            for index, color in enumerate(palette, start=1)
            if color
        }
        resources = self._get_configurator_preview_resources(resources_theme_name, industry_id)

        final_html = self._load_configurator_preview_html(preview_url)
        final_html = self._apply_configurator_preview_shape_colors(final_html, palette_map)
        final_html = self._apply_configurator_preview_images(
            final_html, theme_name, resources.get('images', {})
        )
        final_html = self._apply_configurator_preview_texts(
            final_html, resources.get('catalog', {})
        )
        if is_dark_color_palette:
            preview_doc = html.document_fromstring(final_html)
            preview_doctype = preview_doc.getroottree().docinfo.doctype
            adapt_dark_palette_content(preview_doc)
            final_html = etree.tostring(
                preview_doc,
                encoding='unicode',
                method='html',
                doctype=preview_doctype or None,
            )
        # Add palette variables to make static previews reflect the current configurator selection.
        preview_overrides = self._get_configurator_preview_overrides(
            palette,
            final_html,
            is_dark=is_dark_color_palette,
        )
        final_html = self._inject_configurator_preview_overrides(
            final_html,
            preview_url,
            preview_overrides,
        )

        return request.make_response(final_html, [
            ('Content-Type', 'text/html; charset=utf-8'),
            ('Content-Security-Policy', CONFIGURATOR_PREVIEW_CSP),
        ])

    @http.route('/website/get_suggested_links', type='jsonrpc', auth="user", website=True, replica=True)
    def get_suggested_link(self, needle, limit=10, recent_url=None):
        """
            Return the internal URLs to suggest for ``needle``, each URL once,
            in the order to display them.

            When only ``/`` is typed: the recent URL, the last modified pages,
            the other pages sorted by name, then the apps URLs. Once the user
            types more: the recent URL, then the shortest matching URLs first.

            :param str recent_url: the URL the user used last, returned first
                when it still exists and matches ``needle``, even if it is not
                among the other suggestions.
        """
        website = self.env.website
        needle_lower = needle.lower()
        limit = None if limit == "no_limit" else int(limit)
        controllers = [(url, name) for name, url in website.get_suggested_controllers()]
        controller_names = dict(controllers)

        def matches(url, name):
            return needle_lower in url.lower() or needle_lower in (name or '').lower()

        def label(url, name):
            return f'{url} ({name})' if name else url

        # url -> name of the URLs to suggest, in the order to display them.
        suggested = {
            page.url: page.name
            for page in website._get_website_pages(order='write_date desc', limit=5)
            if matches(page.url, page.name)
        }
        # Pages served by a controller (e.g. /shop) have no name of their own.
        pages = [
            (page['loc'], page.get('name') or controller_names.get(page['loc']))
            for page in website.search_pages(needle, limit)
        ]
        for url, name in sorted(pages, key=lambda page: label(*page)):
            suggested.setdefault(url, name)

        # The recent URL and the apps URLs are only added if they match and are served.
        if recent_url and recent_url.startswith('/') and recent_url not in suggested:
            page = website._get_website_pages(domain=[('url', '=', recent_url)], limit=1)
            controllers.insert(0, (recent_url, page.name or controller_names.get(recent_url)))
        candidates = [(url, name) for url, name in controllers if url not in suggested and matches(url, name)]
        existing_urls = website._filter_existing_pages(url for url, _name in candidates)
        for url, name in candidates:
            if url in existing_urls:
                suggested.setdefault(url, name)

        # The recent URL first then, once the user types, the closest (shortest) match.
        typed = needle.strip('/')
        urls = sorted(suggested, key=lambda url: (url != recent_url, typed and (len(url), url)))
        return {'links': [{'value': url, 'label': label(url, suggested[url])} for url in urls]}

    @http.route('/website/check_existing_link', type='jsonrpc', auth="user", website=True, replica=True)
    def check_existing_link(self, link):
        return self.env.website.check_existing_page(link)

    @http.route('/website/save_session_layout_mode', type='jsonrpc', auth='public', website=True, replica=True)
    def save_session_layout_mode(self, layout_mode, view_id):
        assert layout_mode in ('grid', 'list'), "Invalid layout mode"
        request.session[f'website_{view_id}_layout_mode'] = layout_mode

    @http.route('/website/snippet/filters', type='jsonrpc', auth='public', website=True, replica=True)
    def get_dynamic_filter(self, filter_id, **kwargs):
        """Render records from an existing website.snippet.filter as HTML cards.

        :param int filter_id: id of the `website.snippet.filter` to use as data source.
        :param str template_key: MANDATORY.
        :param int limit: MANDATORY. max records to render (capped at 16).
        :param list search_domain: extra domain ANDed with the filter's base domain.
        :param str res_model: with res_id and limit=1, render that one record instead.
        :param int res_id: id of the single record to render, see res_model.
        :return: one HTML string per rendered record.
        :rtype: list[str]
        """
        dynamic_filter_sudo = request.env['website.snippet.filter'].sudo()
        if filter_id:
            dynamic_filter_sudo = dynamic_filter_sudo.search(
                Domain('id', '=', filter_id) & self.env.website.website_domain()
            )
        single_record_filter = kwargs.get('limit') == 1 and kwargs.get('res_model') and kwargs.get('res_id')
        dynamic_filter_found = single_record_filter or dynamic_filter_sudo
        return dynamic_filter_sudo._render(**kwargs) if dynamic_filter_found else []

    @http.route('/website/snippet/options_filters', type='jsonrpc', auth='user', website=True, replica=True)
    def get_dynamic_snippet_filters(self, model_name=None, search_domain=None):
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            raise werkzeug.exceptions.NotFound()
        domain = self.env.website.website_domain()
        if search_domain:
            search_domain = Domain(search_domain)
            assert all(condition.field_expr in request.env['website.snippet.filter']._fields for condition in search_domain.iter_conditions())
            domain &= search_domain
        if model_name:
            domain &= (
                Domain('filter_id.model_id', '=', model_name)
                | Domain('action_server_id.model_id.model', '=', model_name)
            )
        dynamic_filter = request.env['website.snippet.filter'].with_context(lang=request.env.user.lang).sudo().search_read(
            domain, ['id', 'name', 'limit', 'model_name', 'help'], order='id asc'
        )
        return dynamic_filter

    @http.route('/website/snippet/filter_templates', type='jsonrpc', auth='public', website=True, replica=True)
    def get_dynamic_snippet_templates(self, filter_name=False):
        """List the QWeb card templates usable with /website/snippet/filters' template_key.

        :param str filter_name: only return templates whose key contains this - leave
            empty to list all of them.
        :return: one dict per template with at least its `key` (the template_key to pass to
            /website/snippet/filters) and `name`.
        :rtype: list[dict]
        """
        domain = [['key', 'ilike', '.dynamic_filter_template_'], ['type', '=', 'qweb']]
        if filter_name:
            domain.append(['key', 'ilike', escape_like_value('_%s_' % filter_name)])
        templates = request.env['ir.ui.view'].sudo().search_read(domain, ['key', 'name', 'arch_db'])

        for t in templates:
            attribs = etree.fromstring(t.pop('arch_db')).attrib or {}
            t['numberOfElements'] = attribs.get('data-number-of-elements')
            t['numberOfElementsSmallDevices'] = attribs.get('data-number-of-elements-sm')
            t['numberOfRecords'] = attribs.get('data-number-of-elements-fetch')
            t['rowPerSlide'] = attribs.get('data-row-per-slide')
            t['extraClasses'] = attribs.get('data-extra-classes')
            t['extraSnippetClasses'] = attribs.get('data-extra-snippet-classes')
            t['containerClasses'] = attribs.get('data-container-classes')
            t['contentClasses'] = attribs.get('data-content-classes')
            t['columnClasses'] = attribs.get('data-column-classes')
            t['thumb'] = attribs.get('data-thumb')
        return templates

    @http.route('/website/get_current_currency', type='jsonrpc', auth="public", website=True, replica=True)
    def get_current_currency(self, **kwargs):
        """Return the currency the prices of the current website are expressed in.

        :return: the currency's `id`, its `symbol` and the `position` of that symbol
            relative to the amount ('before' or 'after').
        :rtype: dict
        """
        currency_id = self.env.website.company_id.currency_id
        return {
            'id': currency_id.id,
            'symbol': currency_id.symbol,
            'position': currency_id.position,
        }

    @http.route("/website/get_new_pages", type="jsonrpc", auth="user")
    def get_new_page_records(self, page_ids):
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            raise werkzeug.exceptions.Forbidden()
        page_records = request.env["website.page"].sudo().search_read(
            [("id", "in", page_ids)],
            ["is_new_page_template"]
        )
        return page_records

    # --------------------------------------------------------------------------
    # Search Bar
    # --------------------------------------------------------------------------

    def _shorten_around_match(self, text, keyword, width=80, placeholder="..."):
        """
        Return a shortened version of `text`, ensuring `keyword` stays visible
        within the returned text. If truncation is necessary, the output is
        centered around the match and uses `placeholder` to indicate omitted
        content.

        Handles multi-word keywords by finding the first token match.

            >>> _shorten_around_match("aaa bbb ccc ddd", "ccc", 12)
            "...bb ccc..."

            >>> _shorten_around_match("aaa bbb ccc ddd eee fff", "ccc fff", 15)
            "...bbb ccc d..."

        :param text: Text to shorten
        :param keyword: Substring or multi-word phrase that must remain visible
        :param width: Maximum length of the returned text
        :param placeholder: String used to indicate omitted content

        :return: Shortened text ensuring `keyword` remains visible if possible
        """
        if not text or not keyword or len(text) <= width:
            return text

        lower_text = text.lower()
        lower_keyword = keyword.lower()

        # Try exact match first
        match_pos = lower_text.find(lower_keyword)

        # If no exact match, break keyword into tokens and find first match
        if match_pos == -1:
            tokens = lower_keyword.split()
            for token in tokens:
                match_pos = lower_text.find(token)
                if match_pos != -1:
                    keyword = text[match_pos:match_pos + len(token)]
                    break

        # Still no match found or match already within visible range, shorten
        # normally
        if match_pos == -1 or match_pos < (width // 2):
            return shorten(text, width=width, placeholder=placeholder)

        # Account for placeholder space when calculating text range
        placeholder_len = len(placeholder)
        available_chars = width - (2 * placeholder_len)

        # Center the visible range around the matched keyword
        half_range = available_chars // 2
        match_end = match_pos + len(keyword)
        start = max(match_pos - half_range, 0)
        end = start + available_chars

        # Move the range back if we went past the end of the text
        if end >= len(text):
            end = len(text)
            # No trailing placeholder needed - extend range backward to use the
            # extra space
            start = max(end - available_chars - placeholder_len, 0)

        # Extend range forward if it cuts off part of the match
        elif end < match_end:
            end = match_end
            start = max(end - available_chars, 0)

        truncated = text[start:end]

        # Add placeholders where content was omitted
        if start > 0:
            truncated = placeholder + truncated
        if end < len(text):
            truncated += placeholder

        return truncated

    def _get_search_order(self, order):
        # OrderBy will be parsed in orm and so no direct sql injection
        # id is added to be sure that order is a unique sort key
        order = order or 'name ASC'
        return 'is_published desc, %s, id desc' % order

    @http.route('/website/snippet/autocomplete', type='jsonrpc', auth='public', website=True, replica=True)
    def autocomplete(self, search_type=None, term=None, order=None, offset=0, limit=6, max_nb_chars=999, options=None):
        """
        Returns list of results according to the term and options

        :param str search_type: indicates what to search within, 'all' matches all available types
        :param str term: search term written by the user, empty to match everything
        :param str order: order of the results, as an ORM order string over the searched
            model's own fields, e.g. 'create_date desc'. Defaults to 'name ASC'. Published
            records always come first, whatever this is set to.
        :param int offset: number of results to skip, defaults to 0
        :param int limit: number of results to consider, defaults to 6
        :param int max_nb_chars: max number of characters for text fields
        :param dict options: options map containing
            allowFuzzy: enables the fuzzy matching when truthy
            fuzzy (boolean): True when called after finding a name through fuzzy matching
            renderTemplate (bool): If True, returns rendered HTML instead of grouped dict results

        :returns: dict (or False if no result) containing
            - 'results' (dict | str):
                    - dict: contain multiple groups of results, each group is a dict with:
                            - 'groupName' (str): the name of the group of results
                            - 'searchCount' (int): the number of results in this group
                            - 'data' (list of dict): the actual results (only their needed field values)
                                    Which keys are present depends on what is being
                                    searched: they are the ones that model declares in
                                    its `_search_get_detail` mapping, so they vary per
                                    search_type and any module may extend them. No record
                                    id is among them - a result carries what it takes to
                                    display the record and a URL to reach it, not a
                                    handle to pass to a route that expects an id.
                    - str: rendered HTML template (if `renderTemplate=True`)
                    note: the monetary fields will be strings properly formatted and
                    already containing the currency
                    note: a field the term was found in does NOT come back as plain
                    text. The matching segments are wrapped in
                    `<span class="o_search_matching_text">` so the caller can highlight
                    them, which turns that field into HTML - the same field is plain
                    text on a record where the term did not match, so the two arrive
                    mixed in a single response.
            - 'results_count' (int): the number of results in the database
                    that matched the search query
            - 'parts' (dict): presence of fields across all results
            - 'fuzzy_search': search term used instead of requested search
        """
        order = self._get_search_order(order)
        options = options or {}
        results_count, search_results, fuzzy_term = self.env.website._search_with_fuzzy(search_type, term, offset, limit, order, options)
        # Sort results based on sequence for ordered results.
        search_results.sort(key=lambda d: d.get('sequence', float('inf')))
        if not results_count:
            return {
                'results': "" if options.get('renderTemplate') else {},
                'results_count': 0,
                'parts': {},
            }

        if options.get("proportionateAllocation") and results_count > limit:
            """
            Distribute a global result limit proportionally across groups
            based on their contribution to the total results.

            Example:
                Total retrieved results across 3 models = 50
                    - M1: 5   (10%)
                    - M2: 10  (20%)
                    - M3: 35  (70%)

                With limit = 30:
                    - M1 → 10% of 30 ≈ 3
                    - M2 → 20% of 30 ≈ 6
                    - M3 → 70% of 30 ≈ 21

            Note:
                Due to rounding and minimum allocation guarantees,
                the total number of allocated results may slightly exceed `limit`.
            """
            total_obtained_results = sum(len(m.get("results", [])) for m in search_results)
            for model in search_results:
                results_data = model.get("results")
                if results_data:
                    # Calculate proportional allocation for this group
                    allocated_count = math.ceil(
                        (len(results_data) / total_obtained_results) * limit
                    )
                    # Ensure at least 1 result per group to maintain visibility
                    allocated_count = max(allocated_count, 1)
                    model["results"] = results_data[:allocated_count]

        term = fuzzy_term or term
        search_results = self.env.website._search_render_results(search_results, limit)

        mappings = []
        result = {}
        for search_result in search_results:
            if not search_result['results_data']:
                continue
            mappings.append(search_result['mapping'])
            group_name = search_result.get('group_name')
            group_key = search_result.get('model').replace('.', '_')
            result_data = []
            model = request.env[search_result['model']]
            for record in search_result['results_data']:
                mapping = record['_mapping']
                mapped = {
                    '_icon': record.get('_icon'),
                    'group_name': group_name,
                }
                skip_matching_area = False
                for mapped_name, field_meta in mapping.items():
                    value = record.get(field_meta.get('name'))
                    if not value:
                        mapped[mapped_name] = ''
                        continue
                    field_type = field_meta.get('type')
                    if field_type == 'text' and field_meta.get('truncate', True):
                        value = self._shorten_around_match(value, term, max_nb_chars)

                    if field_meta.get('match'):
                        # If one field matches, we skip matching areas.
                        if skip_matching_area and mapped_name not in FORCE_SHOW_FIELDS and not field_meta.get('force_show'):
                            continue
                        skip_field, value, field_type = model._search_highlight_field(field_meta, value, term)
                        if skip_field:
                            continue
                        if field_type == 'html':
                            skip_matching_area = True

                    qweb_field = f'''ir.qweb.field.{field_type}'''
                    if field_type not in ('image', 'binary') and qweb_field in request.env:
                        opt = {}
                        if field_type == 'monetary':
                            opt['display_currency'] = options.get('display_currency')
                        elif field_type == 'float':
                            opt['precision'] = field_meta.get('precision', 2)
                        value = request.env[qweb_field].value_to_html(value, opt)
                    mapped[mapped_name] = escape(value)
                result_data.append(mapped)

            result[group_key] = {
                'groupName': group_name,
                'searchCount': search_result.get('count') or 0,
                'data': result_data,
                'has_more': search_result.get('count') > offset + limit
            }

        if options.get('renderTemplate'):
            values = [item for group in result.values() for item in group['data']]
            result = self.env['ir.ui.view']._render_template('website.search_result_items', {'results': values})

        return {
            'results': result,
            'results_count': results_count,
            'parts': {key: True for mapping in mappings for key in mapping},
            'fuzzy_search': fuzzy_term,
        }

    def _get_page_search_options(self, **post):
        return {
            'allowFuzzy': not post.get('noFuzzy'),
        }

    @http.route(['/pages', '/pages/page/<int:page>'], type='http', auth="public", website=True, sitemap=False, replica=True)
    def pages_list(self, page=1, search='', **kw):
        options = self._get_page_search_options(**kw)
        step = 50
        pages_count, details, fuzzy_search_term = self.env.website._search_with_fuzzy(
            "pages", search, offset=0, limit=page * step, order='name asc, website_id desc, id',
            options=options)
        pages = details[0].get('results', request.env['website.page'])

        pager = portal_pager(
            url="/pages",
            url_args={'search': search},
            total=pages_count,
            page=page,
            step=step
        )

        pages = pages[(page - 1) * step:page * step]

        values = {
            'pager': pager,
            'pages': pages,
            'search': fuzzy_search_term or search,
            'search_count': pages_count,
            'original_search': fuzzy_search_term and search,
        }
        return request.render("website.list_website_public_pages", values)

    def _get_hybrid_search_options(self, **post):
        return {
            'allowFuzzy': not post.get('noFuzzy'),
        }

    @http.route([
        '/website/search',
        '/website/search/<string:search_type>',
    ], type='http', auth="public", website=True, sitemap=False, replica=True)
    def hybrid_list(self, search='', limit=24, search_type='all', **kw):
        if not search:
            return request.render('website.list_hybrid')

        options = self._get_hybrid_search_options(**kw)
        data = self.autocomplete(search_type=search_type, term=search, order='name asc', limit=limit, offset=0, max_nb_chars=75, options=options)

        results = data.get('results', [])
        search_count = data.get('results_count', 0)
        parts = data.get('parts', {})

        values = {
            'results': results,
            'parts': parts,
            'search': search,
            'limit': limit,
            'fuzzy_search': data.get('fuzzy_search'),
            'search_count': search_count,
        }
        return request.render('website.list_hybrid', values)

    # ------------------------------------------------------
    # Edit
    # ------------------------------------------------------

    @http.route(['/website/add', '/website/add/<path:path>'], type='http', auth="user", website=True, methods=['POST'])
    def pagenew(self, path="", website_id=False, add_menu=False, template=False, redirect=False, **kwargs):
        # for supported mimetype, get correct default template
        _, ext = os.path.splitext(path)
        ext_special_case = ext != '.html' and ext in EXTENSION_TO_WEB_MIMETYPES

        if not template and ext_special_case:
            default_templ = 'website.default_%s' % ext.lstrip('.')
            if request.env.ref(default_templ, False):
                template = default_templ

        template = template and dict(template=template) or {}
        website_id = kwargs.get('website_id')
        if website_id:
            website = request.env['website'].browse(int(website_id))
            website._force()
        else:
            website = self.env.website

        page = website.new_page(
            path,
            add_menu=add_menu,
            sections_arch=kwargs.get('sections_arch'),
            page_title=kwargs.get('page_title'),
            **template
        )
        url = page['url']
        # In case the page is created through the 404 "Create Page" button, the
        # URL may use special characters which are slugified on page creation.
        # If that URL is also a menu, we update it accordingly.
        # NB: we don't want to slugify on menu creation as it could redirect
        # towards files (with spaces, apostrophes, etc.).
        # When searching for a menu, we also match URLs with or without a
        # leading slash to prevent mismatches when records were created without
        # a leading slash.
        menu = request.env['website.menu'].search([('url', 'in', ['/' + path, path]), ('page_id', '=', False)])
        if menu:
            menu.page_id = page['page_id']

        if redirect:
            if ext_special_case:  # redirect non html pages to backend to edit
                return request.redirect(f"/odoo/ir.ui.view/{page.get('view_id')}")
            return request.redirect(request.env['website'].get_client_action_url(url, True))

        if ext_special_case:
            return json.dumps({'view_id': page.get('view_id')})
        return json.dumps({'url': url})

    @http.route('/website/get_new_page_templates', type='jsonrpc', auth='user', website=True, replica=True)
    def get_new_page_templates(self, **kw):
        View = request.env['ir.ui.view']
        result = []
        website_lang = self.env.website.default_lang_id.code
        groups_html = self.env.website._render_template("website.new_page_template_groups")
        groups_el = etree.fromstring(f'<data>{groups_html}</data>')
        for group_el in groups_el.getchildren():
            group = {
                'id': group_el.attrib['id'],
                'title': group_el.text,
                'templates': [],
            }
            if group_el.attrib['id'] == 'custom':
                for page in self.env.website._get_website_pages(domain=[('is_new_page_template', '=', True)]):
                    # _render_template would by default drop elements set to
                    # be invisible at the current date and time. Setting the
                    # flag `rendering_new_page_template` prevents it, because
                    # the user may be creating on purpose a template with an
                    # invisible element with the intent of changing it later.
                    html_tree = html.fromstring(self.env.website.with_context(
                        inherit_branding=False,
                        rendering_new_page_template=True,
                        lang=website_lang,
                    )._render_template(page.key))
                    wrap_el = html_tree.xpath('//div[@id="wrap"]')[0]
                    group['templates'].append({
                        'key': page.key,
                        'template': html.tostring(wrap_el, encoding='unicode'),
                        'name': page.name,
                    })
                group['is_custom'] = True
                result.append(group)
                continue
            for template in View.search([
                ('mode', '=', 'primary'),
                '|',
                ('key', 'like', escape_like_value(f'new_page_template_sections_{group["id"]}_')),
                ('key', 'like', f'configurator_pages_{group["id"]}'),
                self.env.website.website_domain(),
            ], order='key'):
                try:
                    html_tree = html.fromstring(self.env.website.with_context(inherit_branding=False, lang=website_lang)._render_template(
                        template.key,
                    ))
                    for section_el in html_tree.xpath("//section[@data-snippet]"):
                        # data-snippet must be the short general name
                        snippet = section_el.attrib['data-snippet']
                        # Because the templates are generated from specific
                        # t-snippet-calls such as:
                        # "website.new_page_template_about_us_0_s_text_block",
                        # the generated data-snippet looks like:
                        # "new_page_template_about_us_0_s_text_block"
                        # while it should be "s_text_block" only.
                        if '_s_' in snippet:
                            section_el.attrib['data-snippet'] = f's_{snippet.split("_s_")[-1]}'

                    group['templates'].append({
                        'key': template.key,
                        'template': html.tostring(html_tree, encoding='unicode'),
                        'is_from_configurator': 'configurator_pages' in template.key,
                    })
                except Exception as error:
                    if hasattr(error, 'qweb'):
                        # Do not fail if theme is not compatible.
                        logger.warning("Theme not compatible with template %r: %s", template.key, error)
                    else:
                        raise
            if group['templates']:
                result.append(group)
        return result

    @http.route('/website/save_xml', type='jsonrpc', auth='user', website=True)
    def save_xml(self, view_id, arch):
        request.env['ir.ui.view'].browse(view_id).with_context(
            lang=self.env.website.default_lang_id.code,
            delay_translations=self._get_delay_translations(),
        ).arch = arch

    def _get_delay_translations(self):
        disable_delay_translations = self.env['ir.config_parameter'].sudo().get_bool(
            'website.disable_delay_translations'
        )
        return not disable_delay_translations

    @http.route("/website/get_switchable_related_views", type="jsonrpc", auth="user", website=True, replica=True)
    def get_switchable_related_views(self, key):
        views = request.env["ir.ui.view"].get_related_views(key, bundles=False).filtered(lambda v: v.customize_show)
        views = views.sorted(key=lambda v: (v.inherit_id.id, v.name))
        return views.with_context(display_website=False).read(['name', 'id', 'key', 'xml_id', 'active', 'inherit_id'])

    @http.route('/website/reset_template', type='jsonrpc', auth='user', methods=['POST'])
    def reset_template(self, view_id, mode='soft', **kwargs):
        """ This method will try to reset a broken view.
        Given the mode, the view can either be:
        - Soft reset: restore to previous architecture.
        - Hard reset: it will read the original `arch` from the XML file if the
        view comes from an XML file (arch_fs).
        """
        view = request.env['ir.ui.view'].browse(int(view_id))
        # Deactivate COW to not fix a generic view by creating a specific
        view.with_context(website_id=None).reset_arch(mode)
        return True

    @http.route(['/website/seo_suggest'], type='jsonrpc', auth="user", website=True, replica=True)
    def seo_suggest(self, keywords=None, lang=None):
        """
        Suggests search keywords based on a given input using Google's
        autocomplete API.

        This method takes in a `keywords` string and an optional `lang`
        parameter that defines the language and geographical region for
        tailoring search suggestions. It sends a request to Google's
        autocomplete service and returns the search suggestions in JSON format.

        :param str keywords: the keyword string for which suggestions
            are needed.
        :param str lang: a string representing the language and geographical
            location, formatted as:
            - `language_territory@modifier`, where:
                - `language`: 2-letter ISO language code (e.g., "en" for
                  English).
                - `territory`: Optional, 2-letter country code (e.g., "US" for
                  United States).
                - `modifier`: Optional, generally script variant (e.g.,
                  "latin").
            If `lang` is not provided or does not match the expected format, the
            default language is set to English (`en`) and the territory to the
            United States (`US`).

        :returns: JSON list of strings
            A list of suggested keywords returned by Google's autocomplete
            service. If no suggestions are found or if there's an error (e.g.,
            connection issues), an empty list is returned.
        """
        pattern = r'^([a-zA-Z]+)(?:_(\w+))?(?:@(\w+))?$'
        match = re.match(pattern, lang)
        language = [match.group(1), match.group(2) or ''] if match else ['en', 'US']
        url = "https://google.com/complete/search"
        try:
            req = requests.get(url, params={
                'ie': 'utf8', 'oe': 'utf8', 'output': 'toolbar', 'q': keywords, 'hl': language[0], 'gl': language[1]})
            req.raise_for_status()
            response = req.content
        except (OSError, requests.RequestException):
            return json.dumps([])
        try:
            xmlroot = ET.fromstring(response)
        except ET.ParseError:
            return json.dumps([])
        return json.dumps([sugg[0].attrib['data'] for sugg in xmlroot if len(sugg) and sugg[0].attrib['data']])

    @http.route(['/website/get_media_elements'], type='jsonrpc', auth="user", website=True)
    def get_media_elements(self, models):
        """Collect image alt text and embedded video descriptions for the SEO dialog.

        Read the supplied HTML fields and include translation keys when needed.
        """
        result = []
        current_lang = self.env.context.get('lang')
        is_translated = current_lang != self.env.website.default_lang_id.code
        for model in models:
            record = request.env[model['model']].browse(model['id'])
            field_name = 'arch_db' if model['field'] == 'arch' else model['field']
            record = record.with_context(edit_translations=True) if is_translated else record
            tree = html.fromstring(str(record[field_name]))
            base = {
                'updated': False,
                'res_model': model['model'],
                'res_id': model['id'],
                'field': field_name,
            }
            # Only process static img elements (with src) - skip dynamic
            # template images (t-att*)
            for index, el in enumerate(tree.xpath('//img[@src]')):
                role = el.get('role')
                decorative = role == "presentation"
                raw_alt = el.get('alt')
                if decorative and raw_alt is not None:
                    continue
                source_sha = None
                if is_translated:
                    # The alt attribute carries the translation marker
                    # instead of plain text; extract the sha of the base
                    # language term (the translation key) and the term as
                    # currently rendered in this language.
                    match = _TRANSLATION_MARKER_MATCHER.search(raw_alt or '')
                    if not match:
                        # No source term to translate from, skip.
                        continue
                    source_sha, raw_alt = match.group(1), match.group(2)
                values = {
                    **base,
                    'type': 'img',
                    'src': el.get('src'),
                    'alt': (raw_alt or '').strip(),
                    'decorative': False,
                    'id': self._get_media_id(model['model'], model['id'], field_name, 'img', index),
                }
                if is_translated:
                    values['source_sha'] = source_sha
                result.append(values)
            for index, el in enumerate(tree.xpath("//div[hasclass('media_iframe_video')]")):
                raw_description = el.get('data-video-description')
                if is_translated:
                    match = _TRANSLATION_MARKER_MATCHER.search(raw_description or '')
                    if not match:
                        # No source term to translate from, skip.
                        continue
                    source_sha, raw_description = match.group(1), match.group(2)
                values = {
                    **base,
                    'type': 'video',
                    'src': el.get('data-embed-url') or el.get('data-src') or el.get('data-oe-expression'),
                    'description': (raw_description or '').strip(),
                    'id': self._get_media_id(model['model'], model['id'], field_name, 'video', index),
                }
                if is_translated:
                    values['source_sha'] = source_sha
                result.append(values)
        return json.dumps(result)

    @http.route(['/website/seo/check_pages'], type='jsonrpc', auth="user", website=True)
    def check_pages_seo(self, page_ids):
        """Check the SEO of the given pages.

        The pages are rendered in the default language of their website and
        checked for the issues the SEO dialog reports: description length,
        image and video descriptions, headings structure (Their links are
        checked by the caller, which then stores the result on the pages).

        :param list[int] page_ids: ids of the pages to check
        :return: by page id, whether the page has issues and, if not, its local
            links to check
        :rtype: dict[int, dict]
        """
        pages = request.env['website.page'].browse(page_ids)
        pages.check_access('write')
        # Pages shared by all websites are checked on the current one
        current_website = self.env.website
        results = {}
        for page in pages:
            website = page.website_id or current_website
            lang = website.default_lang_id.code
            # `get_media_elements` reads the website and the language from the
            # request
            request.update_context(website_id=website.id, lang=lang)
            content = website.with_context(lang=lang)._render_template(page.view_id.id, {'main_object': page})
            tree = html.fromstring(str(content))
            has_issues = self._has_seo_content_issues(tree)
            results[page.id] = {
                'has_issues': has_issues,
                'links': [] if has_issues else self._get_seo_local_links(tree, page.url),
            }
        return results

    def _has_seo_content_issues(self, tree):
        """Return whether the given rendered page has issues reported by the SEO
        dialog."""
        # Check the description of the page: the stored one or the default one,
        # and accept an empty description.
        description = (tree.xpath("string(//meta[@name='description']/@content)") or '').strip()
        if description and not 50 <= len(description) <= 160:
            return True

        # As the SEO dialog, only check the media of the static content
        models = OrderedSet()
        media_els = tree.xpath(
            "//*[@id='wrapwrap']//img | //*[@id='wrapwrap']//div[hasclass('media_iframe_video')]"
        )
        for media_el in media_els:
            record_els = media_el.xpath('ancestor-or-self::*[@data-oe-model and @data-oe-field and @data-oe-id][1]')
            if not record_els:
                continue
            model, res_id, field = (record_els[0].get(attr) for attr in ('data-oe-model', 'data-oe-id', 'data-oe-field'))
            if self.is_static_content(model, field, record_els[0].get('data-oe-type')):
                models.add((model, int(res_id), field))
        media = json.loads(self.get_media_elements([
            {'model': model, 'id': res_id, 'field': field} for model, res_id, field in models
        ]))
        if any(not (element['alt'] if element['type'] == 'img' else element['description']) for element in media):
            return True

        # Check the headings (1~6).
        main_els = tree.xpath('//main')
        levels = [int(el.tag[1]) for el in main_els[0].iter('h1', 'h2', 'h3', 'h4', 'h5', 'h6')] if main_els else []
        if levels.count(1) != 1:
            return True
        previous_level = 0
        for level in levels:
            if level > previous_level + 1:
                return True
            previous_level = level
        return False

    def _get_seo_local_links(self, tree, page_url):
        """Return the links of the given rendered page that the SEO dialog
        checks: the local ones of its static content, without anchor."""
        base_url = tools.urls.urljoin(request.httprequest.host_url, page_url)
        host = request.httprequest.host
        links = OrderedSet()
        for link_el in tree.xpath("//*[@id='wrapwrap']//a[@href and not(hasclass('oe_unremovable'))]"):
            href = link_el.get('href')
            url = urllib.parse.urlsplit(urllib.parse.urljoin(base_url, href))
            if href in ('', '#') or url.scheme not in ('http', 'https') or url.netloc != host:
                continue
            record_els = link_el.xpath(
                'ancestor-or-self::*[(@data-res-model and @data-res-id) or (@data-oe-model and @data-oe-id)][1]'
            )
            if not record_els or not self.is_static_content(
                record_els[0].get('data-oe-model'),
                record_els[0].get('data-oe-field'),
                record_els[0].get('data-oe-type')):
                continue
            links.add(url.path + (f'?{url.query}' if url.query else ''))
        return list(links)

    def is_static_content(self, record_model, record_field, record_type):
        return (record_model == 'ir.ui.view' and record_field == 'arch') or record_type == 'html'

    @http.route(['/website/update_media_elements'], type='jsonrpc', auth="user", website=True)
    def update_media_elements(self, elements):
        """Save image alt text and video descriptions edited in the SEO dialog.

        Update image alt/role and video data-video-description attributes in source HTML.
        Translated text is saved through the field translation route instead.
        """
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            raise werkzeug.exceptions.Forbidden()
        # Group updates by (model, id, field) so that each record is parsed and
        # written only once, avoiding redundant writes and potential overwrites.
        updates_by_record = {}
        for el in elements:
            field = 'arch_db' if el['field'] == 'arch' else el['field']
            key = (el['res_model'], el['res_id'], field)
            updates_by_record.setdefault(key, {})[el['id']] = el
        for (model, res_id, field), update_map in updates_by_record.items():
            record = request.env[model].browse(res_id)
            if not record.has_access('write'):
                continue
            tree = html.fromstring(str(record[field]))
            modified = False
            for index, element in enumerate(tree.xpath('//img[@src]')):
                update = update_map.get(self._get_media_id(model, res_id, field, 'img', index))
                if not update:
                    continue
                if update['decorative']:
                    element.set('alt', '')
                    element.set('role', 'presentation')
                else:
                    element.set('alt', update['alt'])
                    element.attrib.pop('role', None)
                modified = True
            for index, element in enumerate(tree.xpath("//div[hasclass('media_iframe_video')]")):
                update = update_map.get(self._get_media_id(model, res_id, field, 'video', index))
                if not update:
                    continue
                element.set('data-video-description', update['description'])
                modified = True
            if modified:
                new_html_content = html.tostring(tree, encoding='unicode', method='html')
                record.with_context(delay_translations=self._get_delay_translations()).write({field: new_html_content})

    @staticmethod
    def _get_media_id(model, model_id, field, media_type, index):
        return f"{model}-{model_id}-{field}-{media_type}-{index}"

    def _update_html_link(self, value, link):
        """ :return: the html ``value`` with ``link`` replaced or removed, or
            None if ``link`` is not in it
        """
        tree = html.fromstring(str(value))
        modified = False
        for element in tree.xpath('//a'):
            href, _sep, fragment = (element.get('href') or '').partition('#')
            if href and (link['oldLink'] == href or link['oldLink'] == href + '/'):
                if link['remove']:
                    element.drop_tag()
                else:
                    new_link = link['newLink']
                    if fragment and '#' not in new_link:
                        new_link = f'{new_link}#{fragment}'
                    element.set('href', new_link)
                modified = True
        return html.tostring(tree, encoding='unicode', method='html') if modified else None

    @http.route(['/website/update_broken_links'], type='jsonrpc', auth="user", website=True)
    def update_broken_links(self, links):
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            raise werkzeug.exceptions.Forbidden()
        for link in links:
            record = request.env[link['res_model']].browse(link['res_id'])
            if not record.has_access('write'):
                continue
            field_name = 'arch_db' if link['field'] == 'arch' else link['field']
            field = record._fields[field_name]
            if not field.translate:
                new_html = self._update_html_link(record[field_name], link)
                if new_html:
                    record.write({field_name: new_html})
                continue
            translations = record._get_stored_translations(field_name) or {}
            modified = False
            for lang, html_value in translations.items():
                new_html = self._update_html_link(html_value, link)
                if new_html:
                    translations[lang] = field.convert_to_cache(new_html, record)
                    modified = True
            if modified:
                record.write({field_name: translations})

    @http.route(['/website/get_seo_data'], type='jsonrpc', auth="user", website=True, replica=True)
    def get_seo_data(self, res_id, res_model):
        """
        Fetch SEO metadata for a given record.

        This endpoint is used by the website editor to retrieve meta fields
        (title, description, keywords, OpenGraph image, etc.) in the context
        of the current user and language. Access is granted if the user has
        the `website.group_website_restricted_editor` group, or if they have
        sufficient access rights on the record itself.

        Args:
            res_id (int): ID of the record to fetch metadata for.
            res_model (str): Model name of the record (e.g. ``website.page``).

        Returns:
            dict: A mapping of SEO data including:
                - `lang` (object): Current language (object with at least `code` and `name`).
                - `multi_lang` (bool): Whether the website supports multiple languages.
                - `can_edit_seo` (bool): Whether the current user can edit SEO fields.
                - `website_is_published` (bool, optional): Page publication status (for website pages).
                - `website_indexed` (bool, optional): Whether the page is indexed (for website pages).
                - `website_id` (int, optional): ID of the related website (for website pages).
                - `url` (str, optional): URL of the page (for website pages).
                - `key` (str, optional): Key of the page (for website pages).
                - `website_meta_title` (str): Title for SEO.
                - `website_meta_description` (str): Description for SEO.
                - `website_meta_keywords` (str): Keywords for SEO.
                - `website_meta_og_img` (str): URL of the OpenGraph image.
                - `has_social_default_image` (bool): Whether the site has a default social sharing image.
                - `seo_name` (str, optional): Slugified custom SEO name (if supported).
                - `seo_name_default` (str, optional): Default slugified name (fallback).

        Raises:
            werkzeug.exceptions.Forbidden: If the user lacks the required access rights.
        """
        def _get_translation(record, field_name, lang_code=None):
            """ Return the translation for a field in the current language, or ''. """
            field = record._fields.get(field_name)
            if not field.store:
                return record[field_name] or ''

            translations = dict(record._get_stored_translations(field_name) or {})
            return translations.get(lang_code or request.lang.code, '')

        # Access checks
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            # Still ok if user can access the record anyway.
            try:
                record = request.env[res_model].browse(res_id)
                record.check_access('write')
            except AccessError:
                raise werkzeug.exceptions.Forbidden()

        record = request.env[res_model].browse(res_id)
        res = {
            'lang': request.lang,
            'multi_lang': self.env.website.language_count > 1,
            'default_lang_code': self.env.website.default_lang_id.code,
            'can_edit_seo': True,
        }
        if res_model == 'website.page':
            res["website_is_published"] = record.website_published

        try:
            self.env.website._check_user_can_modify(record)
        except AccessError:
            res['can_edit_seo'] = False
        if request.env.user.has_group('website.group_website_restricted_editor'):
            record = record.sudo()

        # Basic field values
        base_fields = ['website_meta_og_img']
        if res_model == "website.page":
            base_fields.extend(['website_indexed', 'website_id', 'url', 'key'])
        res.update(record.read(base_fields)[0])

        # Translatable fields
        # Use view_id for website.page translations
        source_record = record.view_id if res_model == 'website.page' else record
        for field_name in ['website_meta_title', 'website_meta_description', 'website_meta_keywords']:
            res[field_name] = _get_translation(source_record, field_name)
            # The client needs to know whether the default language is empty
            # before writing from another language, otherwise the translated
            # value may become the fallback/base value.
            res[f'default_{field_name}'] = _get_translation(
                source_record, field_name, self.env.website.default_lang_id.code
            )

        res['has_social_default_image'] = self.env.website.has_social_default_image

        # SEO name handling (custom slugify)
        if res_model not in ('website.page', 'ir.ui.view') and 'seo_name' in record:
            res['seo_name_default'] = request.env['ir.http']._slugify(record.display_name or '')
            res['seo_name'] = (
                request.env['ir.http']._slugify(record.seo_name)
                if record.seo_name
                else ''
            )

        return res

    @http.route(['/website/check_can_modify_any'], type='jsonrpc', auth="user", website=True, replica=True)
    def check_can_modify_any(self, records):
        if not request.env.user.has_group('website.group_website_restricted_editor'):
            raise werkzeug.exceptions.Forbidden()
        first_error = None
        for rec in records:
            try:
                record = request.env[rec['res_model']].browse(rec['res_id'])
                self.env.website._check_user_can_modify(record)
                return True
            except AccessError as e:
                if not first_error:
                    first_error = e
                continue
        raise first_error

    @http.route(['/google<string(length=16):key>.html'], type='http', auth="public", website=True, sitemap=False, replica=True)
    def google_console_search(self, key, **kwargs):
        if not self.env.website.google_search_console:
            logger.warning('Google Search Console not enable')
            raise werkzeug.exceptions.NotFound()
        gsc = self.env.website.google_search_console
        trusted = gsc[gsc.startswith('google') and len('google'):gsc.endswith('.html') and -len('.html') or None]

        if key != trusted:
            if key.startswith(trusted):
                self.env.website.sudo().google_search_console = "google%s.html" % key
            else:
                logger.warning('Google Search Console %s not recognize' % key)
                raise werkzeug.exceptions.NotFound()

        return request.make_response("google-site-verification: %s" % self.env.website.google_search_console)

    @http.route('/website/google_maps_api_key', type='jsonrpc', auth='public', website=True, replica=True)
    def google_maps_api_key(self):
        return json.dumps({
            'google_maps_api_key': self.env.website.google_maps_api_key or ''
        })

    @http.route('/website/get_allowed_root_attrs', type='jsonrpc', auth="user", replica=True)
    def allowed_root_attrs(self):
        return request.env['ir.ui.view']._get_allowed_root_attrs()

    # ------------------------------------------------------
    # Themes
    # ------------------------------------------------------

    @http.route('/website/google_font_metadata', type='jsonrpc', auth='user', website=True)
    def google_font_metadata(self):
        """ Avoid CORS by caching google fonts metadata on server """
        Attachment = request.env['ir.attachment']
        metadata = Attachment.search([
            ('name', '=', 'googleFontMetadata'),
            ('public', '=', True),
        ], limit=1)
        yesterday = fields.Datetime.add(fields.Datetime.now(), days=-1)
        if not metadata or metadata.write_date < yesterday:
            req = requests.get('https://fonts.google.com/metadata/fonts', timeout=5)
            if req.status_code != requests.codes.ok:
                return {
                    'familyMetadataList': [],
                }
            json_content = req.content
            if metadata:
                metadata.raw = json_content
            else:
                metadata = Attachment.create({
                    'public': True,
                    'name': 'googleFontMetadata',
                    'type': 'binary',
                    'mimetype': 'application/json',
                    'raw': json_content,
                })
                metadata['url'] = f"/web/font/{metadata.id}/{metadata['name']}"
        return json.loads(metadata.raw.content)

    @http.route(['/website/theme_customize_data_get'], type='jsonrpc', auth='user', website=True, replica=True)
    def theme_customize_data_get(self, keys, is_view_data):
        records = self.env.website._get_customize_data(keys, is_view_data)
        return records.filtered('active').mapped('key')

    @http.route(['/website/theme_customize_data'], type='jsonrpc', auth='user', website=True)
    def theme_customize_data(self, is_view_data, enable=None, disable=None, reset_view_arch=False):
        """
        Enables and/or disables views/assets according to list of keys.

        :param is_view_data: True = "ir.ui.view", False = "ir.asset"
        :param enable: list of views/assets keys to enable
        :param disable: list of views/assets keys to disable
        :param reset_view_arch: restore the default template after disabling
        """
        self.env.website._toggle_customize_data(
            enable=enable,
            disable=disable,
            is_view_data=is_view_data,
            reset_view_arch=reset_view_arch,
        )

    @http.route(['/website/theme_customize_bundle_reload'], type='jsonrpc', auth='user', website=True, replica=True)
    def theme_customize_bundle_reload(self):
        """
        Reloads asset bundles and returns their unique URLs.
        """
        return {
            'web.assets_frontend': request.env['ir.qweb']._get_asset_link_urls('web.assets_frontend', request.session.debug),
            'font_urls': self.env.website._get_font_urls(),
        }

    @http.route(['/website/update_footer_template'], type='jsonrpc', auth='user', website=True)
    def update_footer_template(self, template_key, possible_values):
        """ Enables the footer template and its corresponding copyright template
            on template change. The goal is to ensure that the content width of
            the copyright aligns with the footer.
        """

        # Define templates views to enable/disable
        views_enable = [template_key]
        views_disable = self.theme_customize_data_get(possible_values, is_view_data=True)

        # Define the possible footer classes and corresponding views
        width_views = {
            'container-fluid': 'website.footer_copyright_content_width_fluid',
            'o_container_small': 'website.footer_copyright_content_width_small',
        }

        # Parse new footer template and get the content width
        new_template = self.env.website._get_customize_data([template_key], is_view_data=True)
        if not new_template or not new_template[0].arch:
            return

        tree = etree.HTML(new_template[0].arch)
        container_classes = ['container', 'container-fluid', 'o_container_small']
        classes_selector = ' or '.join([f"hasclass('{c}')" for c in container_classes])
        res = tree.xpath(f"//div[{classes_selector}]")

        # Define copyright views to enable/disable
        if res:
            classes = res[0].get('class').split()
            width = next((c for c in container_classes if c in classes), False)
            if width:
                view = width_views.get(width)
                if view is not None:
                    views_enable += [view]
                views_disable += [v for k, v in width_views.items() if k != width]

        # Activate/Deactivate the computed views
        self.theme_customize_data(is_view_data=True,
                                  enable=views_enable,
                                  disable=views_disable,
                                  reset_view_arch=False)

    # ------------------------------------------------------
    # Server actions
    # ------------------------------------------------------

    @http.route(['/website/theme_upload_font'], type='jsonrpc', auth='user', website=True)
    def theme_upload_font(self, name, data):
        """
        Uploads font binary data and returns metadata about accessing individual fonts.
        :param name: name of the uploaded file
        :param data: binary content of the uploaded file
        :return: list of dict describing each contained font with:
            - name
            - mimetype
            - attachment id
            - attachment URL
        """
        def check_content(filename, data):
            """ Returns True only if data matches the font extension. """
            # Do not pollute general guess_mimetype with this.
            ext = filename.rsplit('.')[-1].lower()
            if ext == 'otf':
                return data.startswith(b'OTTO')
            elif ext == 'woff':
                return data.startswith(b'wOFF')
            elif ext == 'woff2':
                return data.startswith(b'wOF2')
            elif ext == 'ttf':
                # Based on https://docs.fileformat.com/font/ttf/#true-type-file-format-specifications
                TOC_OFFSET = 12
                TOC_ENTRY_LENGTH = 16
                table_size = int.from_bytes(data[4:6], 'big') * TOC_ENTRY_LENGTH
                if TOC_OFFSET + table_size > len(data):
                    return False
                mandatory_tags = {b'cmap', b'glyf', b'head', b'hhea', b'hmtx', b'loca', b'maxp', b'name', b'post'}
                for offset in range(TOC_OFFSET, TOC_OFFSET + table_size, TOC_ENTRY_LENGTH):
                    tag = data[offset:offset + 4]
                    mandatory_tags.discard(tag)
                return not mandatory_tags
            return False

        def create_attachment(font, data):
            """ Creates font attachments right away to avoid keeping
            several extracted contents in memory. """
            ext = font['name'].rsplit('.')[-1].lower()
            font['mimetype'] = f'font/{ext}'
            attachment = request.env['ir.attachment'].create({
                'name': font['name'],
                'mimetype': font['mimetype'],
                'raw': data,
                'public': True,
            })
            attachment['url'] = f"/web/font/{attachment.id}/{font['name']}"
            font['id'] = attachment.id
            font['url'] = f"/web/content/{attachment.id}/{font['name']}"
            return font

        result = []
        binary_data = base64.b64decode(data, validate=True)
        readable_data = BytesIO(binary_data)
        if zipfile.is_zipfile(readable_data):
            with zipfile.ZipFile(readable_data, "r") as zip_file:
                for entry in zip_file.infolist():
                    if entry.file_size > MAX_FONT_FILE_SIZE:
                        raise UserError(_("File '%s' exceeds maximum allowed file size", entry.filename))
                    if entry.filename.rsplit('.', 1)[-1].lower() not in SUPPORTED_FONT_EXTENSIONS \
                            or entry.filename.startswith('__MACOSX') \
                            or '/.' in entry.filename:
                        continue
                    data = zip_file.read(entry)
                    if not check_content(entry.filename, data):
                        continue
                    result.append(create_attachment({
                        'name': f'{name}-{entry.filename.replace("/", "-")}',
                    }, data))
        elif name.rsplit('.', 1)[-1].lower() in SUPPORTED_FONT_EXTENSIONS and check_content(name, binary_data):
            result.append(create_attachment({
                'name': name,
            }, binary_data))
        if not result:
            raise UserError(_("File '%s' is not recognized as a font", name))
        return result

    @http.route([
        '/website/action/<path_or_xml_id_or_id>',
        '/website/action/<path_or_xml_id_or_id>/<path:path>',
    ], type='http', auth="public", website=True)
    def actions_server(self, path_or_xml_id_or_id, **post):
        ServerActions = request.env['ir.actions.server']
        action = action_id = None

        # find the action_id: either an xml_id, the path, or an ID
        if isinstance(path_or_xml_id_or_id, str) and '.' in path_or_xml_id_or_id:
            action = request.env.ref(path_or_xml_id_or_id, raise_if_not_found=False).sudo()
        if not action:
            action = ServerActions.sudo().search(
                [('website_path', '=', path_or_xml_id_or_id), ('website_published', '=', True)], limit=1)
        if not action:
            try:
                action_id = int(path_or_xml_id_or_id)
                action = ServerActions.sudo().browse(action_id).exists()
            except ValueError:
                pass

        # run it, return only if we got a Response object
        if action:
            if action.state == 'code' and action.website_published:
                # use main session env for execution
                action_res = ServerActions.browse(action.id).run()
                if isinstance(action_res, werkzeug.wrappers.Response):
                    return action_res

        return request.redirect('/')

    # ------------------------------------------------------
    # Assets Resources
    # ------------------------------------------------------

    @http.route("/website/get_assets_editor_resources", type="jsonrpc", auth="user", website=True)
    def get_assets_editor_resources(self, key, get_views=True, get_scss=True, get_js=True, bundles=False, bundles_restriction=[], only_user_custom_files=True):
        """
        Transmit the resources the assets editor needs to work.

        Params:
            key (str): the key of the view the resources are related to

            get_views (bool, default=True):
                True if the views must be fetched

            get_scss (bool, default=True):
                True if the style must be fetched

            get_js (bool, default=True):
                True if the javascript must be fetched

            bundles (bool, default=False):
                True if the bundles views must be fetched

            bundles_restriction (list, default=[]):
                Names of the bundles in which to look for scss files
                (if empty, search in all of them)

            only_user_custom_files (bool, default=True):
                True if only user custom files must be fetched

        Returns:
            dict: views, scss, js
        """
        # Related views must be fetched if the user wants the views and/or the style
        views = request.env["ir.ui.view"].with_context(no_primary_children=True, __views_get_original_hierarchy=[]).get_related_views(key, bundles=bundles)
        views = views.read(['name', 'id', 'key', 'xml_id', 'arch', 'active', 'inherit_id'])

        scss_files_data_by_bundle = []
        js_files_data_by_bundle = []

        if get_scss:
            scss_files_data_by_bundle = self._load_resources('scss', views, bundles_restriction, only_user_custom_files)
        if get_js:
            js_files_data_by_bundle = self._load_resources('js', views, bundles_restriction, only_user_custom_files)

        return {
            'views': get_views and views or [],
            'scss': get_scss and scss_files_data_by_bundle or [],
            'js': get_js and js_files_data_by_bundle or [],
        }

    def _load_resources(self, file_type, views, bundles_restriction, only_user_custom_files):
        AssetsUtils = request.env['website.assets']

        files_data_by_bundle = []
        t_call_assets_attribute = 't-js'
        extensions = {file_type}
        if file_type == 'scss':
            t_call_assets_attribute = 't-css'
            # stylesheets are SCSS or plain CSS files
            extensions = {'scss', 'css'}

        # Compile regex outside of the loop
        # This will used to exclude library scss files from the result
        excluded_url_matcher = re.compile(r"^(.+/lib/.+)|(.+import_bootstrap.+\.scss)$")

        # First check the t-call-assets used in the related views
        url_infos = dict()
        for v in views:
            for asset_call_node in etree.fromstring(v["arch"]).xpath("//t[@t-call-assets]"):
                attr = asset_call_node.get(t_call_assets_attribute)
                if attr and not json.loads(attr.lower()):
                    continue
                asset_name = asset_call_node.get("t-call-assets")

                # Loop through bundle files to search for file info
                files_data = []
                for file_info in request.env["ir.qweb"]._get_asset_content(asset_name)[0]:
                    if file_info["url"].rpartition('.')[2] not in extensions:
                        continue
                    url = file_info["url"]

                    # Exclude library files (see regex above)
                    if excluded_url_matcher.match(url):
                        continue

                    # Check if the file is customized and get bundle/path info
                    file_data = AssetsUtils._get_data_from_url(url)
                    if not file_data:
                        continue

                    # Save info according to the filter (arch will be fetched later)
                    url_infos[url] = file_data

                    if '/user_custom_' in url \
                            or file_data['customized'] \
                            or file_type == 'scss' and not only_user_custom_files:
                        files_data.append(url)

                # scss data is returned sorted by bundle, with the bundles
                # names and xmlids
                if files_data:
                    files_data_by_bundle.append([asset_name, files_data])

        # Filter bundles/files:
        # - A file which appears in multiple bundles only appears in the
        #   first one (the first in the DOM)
        # - Only keep bundles with files which appears in the asked bundles
        #   and only keep those files
        for i in range(0, len(files_data_by_bundle)):
            bundle_1 = files_data_by_bundle[i]
            for j in range(0, len(files_data_by_bundle)):
                bundle_2 = files_data_by_bundle[j]
                # In unwanted bundles, keep only the files which are in wanted bundles too (web._helpers)
                if bundle_1[0] not in bundles_restriction and bundle_2[0] in bundles_restriction:
                    bundle_1[1] = [item_1 for item_1 in bundle_1[1] if item_1 in bundle_2[1]]
        for i in range(0, len(files_data_by_bundle)):
            bundle_1 = files_data_by_bundle[i]
            for j in range(i + 1, len(files_data_by_bundle)):
                bundle_2 = files_data_by_bundle[j]
                # In every bundle, keep only the files which were not found
                # in previous bundles
                bundle_2[1] = [item_2 for item_2 in bundle_2[1] if item_2 not in bundle_1[1]]

        # Only keep bundles which still have files and that were requested
        files_data_by_bundle = [
            data for data in files_data_by_bundle
            if (len(data[1]) > 0 and (not bundles_restriction or data[0] in bundles_restriction))
        ]

        # Fetch the arch of each kept file, in each bundle
        urls = []
        for bundle_data in files_data_by_bundle:
            urls += bundle_data[1]
        custom_attachments = AssetsUtils._get_custom_attachment(urls, op='in')

        for bundle_data in files_data_by_bundle:
            for i in range(0, len(bundle_data[1])):
                url = bundle_data[1][i]
                url_info = url_infos[url]

                content = AssetsUtils._get_content_from_url(url, url_info, custom_attachments)

                bundle_data[1][i] = {
                    'url': "/%s/%s" % (url_info["module"], url_info["resource_path"]),
                    'arch': content.decode('utf-8') if hasattr(content, 'decode') else content,
                    'customized': url_info["customized"],
                }

        return files_data_by_bundle

    # ------------------------------------------------------
    # Translations
    # ------------------------------------------------------

    @http.route("/website/field/translation/update", type="jsonrpc", auth="user", website=True)
    def update_field_translation(self, model, record_id, field_name, translations):
        record = request.env[model].browse(record_id)
        field = record._fields[field_name]
        source_lang = None
        if callable(field.translate):
            for translation in translations.values():
                for key, value in translation.items():
                    translation[key] = field.translate.term_converter(value)
            source_lang = record._get_base_lang()
        return record._update_field_translations(field_name, translations, lambda old_term: sha256(old_term.encode()).hexdigest(), source_lang=source_lang)


class WebsiteSession(Session):

    # Force auth='public', required for logout
    @http.route(auth="public")
    def logout(self, *args, **kw):
        return super().logout(*args, **kw)

    @http.route(website=True)
    def session_identity(self, redirect=None):
        return super().session_identity(redirect)


class WebsiteBinary(Binary):

    # Backward compatibility routes
    @http.route([
        '/website/image',
        '/website/image/<xmlid>',
        '/website/image/<xmlid>/<int:width>x<int:height>',
        '/website/image/<xmlid>/<field>',
        '/website/image/<xmlid>/<field>/<int:width>x<int:height>',
        '/website/image/<model>/<id>/<field>',
        '/website/image/<model>/<id>/<field>/<int:width>x<int:height>'
    ], type='http', auth="public", website=False, multilang=False, replica=True)
    def website_content_image(self, id=None, max_width=0, max_height=0, **kw):  # noqa: A002
        if max_width:
            kw['width'] = max_width
        if max_height:
            kw['height'] = max_height
        if id:
            identifier, _, unique = id.partition('_')
            kw['id'] = int(identifier)
            if unique:
                kw['unique'] = unique
        return self.content_image(**kw)
