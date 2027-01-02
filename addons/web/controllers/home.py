# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
from urllib.parse import urlsplit

import psycopg2

import odoo.exceptions
from odoo.exceptions import AccessError
from odoo.http import Controller, request, route
from odoo.http.router import db_list
from odoo.http.session import authenticate, check, touch
from odoo.tools import LazyTranslate, _, config, hmac
from odoo.tools.cloc import Cloc
from odoo.tools.urls import urljoin

from .utils import (
    _get_login_redirect_url,
    ensure_db,
    is_user_internal,
    og_title_from_path,
)

_lt = LazyTranslate(__name__)
_logger = logging.getLogger(__name__)


# Shared parameters for all login/signup flows
SIGN_UP_REQUEST_PARAMS = {'db', 'login', 'debug', 'token', 'message', 'error', 'scope', 'mode',
                          'redirect', 'redirect_hostname', 'email', 'name', 'partner_id',
                          'password', 'confirm_password', 'city', 'country_id', 'lang', 'signup_email'}
LOGIN_SUCCESSFUL_PARAMS = set()
CREDENTIAL_PARAMS = ['login', 'password', 'type']


class Home(Controller):

    @route('/', type='http', auth="none")
    def index(self, s_action=None, db=None, **kw):
        if request.db and request.session.uid and not is_user_internal(request.session.uid):
            return request.redirect_query('/web/login_successful', query=request.params)
        return request.redirect_query('/odoo', query=request.params)

    def _web_client_readonly(self, rule, args):
        return False

    # ideally, this route should be `auth="user"` but that don't work in non-monodb mode.
    @route(['/web', '/odoo', '/odoo/<path:subpath>', '/scoped_app/<path:subpath>'], type='http', auth="none", replica=_web_client_readonly)
    def web_client(self, s_action=None, **kw):

        # Ensure we have both a database and a user
        ensure_db()
        if not request.session.uid:
            return request.redirect_query('/web/login', query={'redirect': request.httprequest.full_path}, code=303)
        if kw.get('redirect'):
            return request.redirect(kw.get('redirect'), 303)
        check(request.session, request)
        if not is_user_internal(request.session.uid):
            return request.redirect('/web/login_successful', 303)

        # Side-effect, refresh the session lifetime
        touch(request.session)

        # Restore the user on the environment, it was lost due to auth="none"
        request.update_env(user=request.session.uid)
        try:
            if request.env.user:
                request.env.user._on_webclient_bootstrap()
            context = request.env['ir.http'].webclient_rendering_context()

            # Add the browser_cache_secret here and not in session_info() so it is only returned
            # by pages with cache-control: "no-store" (see below)
            # Reuse session security related fields, to change the key when a security event
            # occurs for the user, like a password or 2FA change.
            hmac_payload = request.env.user._session_token_get_values()  # already ordered
            session_info = context.get("session_info")
            session_info['browser_cache_secret'] = hmac(request.env(su=True), "browser_cache_key", hmac_payload)

            response = request.render('web.webclient_bootstrap', qcontext=context)
            response.headers['X-Frame-Options'] = 'DENY'
            response.headers['Cache-Control'] = 'no-store'
            return response
        except AccessError:
            return request.redirect('/web/login?error=access')

    # `/web/webclient/load_menus` must be `check_identity=False`
    # because it is called in Javascript using a simple `fetch` rather than a `rpc(...)`
    # within a QWeb template (see `web.webclient_bootstrap` in `webclient_templates.xml`).
    # Only `rpc` is overriden to catch `CheckIdentityException` to display the screen lock dialog.
    # `fetch` isn't and therefore raises an error upon receiving a `CheckIdentityException`.
    @route('/web/webclient/load_menus', type='http', auth='user', methods=['GET'], replica=True, check_identity=False)
    def web_load_menus(self, lang=None):
        """
        Loads the menus for the webclient
        :param lang: language in which the menus should be loaded (only works if language is installed)
        :return: the menus (including the images in Base64)
        """
        if lang:
            request.update_context(lang=lang)

        menus = request.env["ir.ui.menu"].load_web_menus(request.session.debug)
        return request.make_json_response(menus, [
            ('Cache-Control', 'no-store'),
        ])

    def _login_redirect(self, uid, redirect=None):
        return _get_login_redirect_url(uid, redirect)

    @route('/web/login', type='http', auth='none', replica=False, list_as_website_content=_lt("Login"))
    def web_login(self, redirect=None, **kw):
        ensure_db()
        request.params['login_success'] = False
        if request.httprequest.method == 'GET' and redirect and request.session.uid:
            return request.redirect(redirect)

        # simulate hybrid auth=user/auth=public, despite using auth=none to be able
        # to redirect users when no db is selected - cfr ensure_db()
        if request.env.uid is None:
            if request.session.uid is None:
                # no user -> auth=public with specific website public user
                request.env["ir.http"]._auth_method_public({})
            else:
                # auth=user
                request.update_env(user=request.session.uid)

        values = {k: v for k, v in request.params.items() if k in SIGN_UP_REQUEST_PARAMS}
        try:
            values['databases'] = db_list()
        except odoo.exceptions.AccessDenied:
            values['databases'] = None

        if request.httprequest.method == 'POST':
            try:
                credential = {key: value for key, value in request.params.items() if key in CREDENTIAL_PARAMS and value}
                credential.setdefault('type', 'password')
                if 'login' in credential:
                    credential['login'] = credential['login'].strip()
                if request.env['res.users']._should_captcha_login(credential):
                    request.env['ir.http']._verify_request_recaptcha_token('login')
                auth_info = authenticate(request.session, request.env, credential)
                request.params['login_success'] = True
                return request.redirect(self._login_redirect(auth_info['uid'], redirect=redirect))
            except odoo.exceptions.AccessDenied as e:
                if e.args == odoo.exceptions.AccessDenied().args:
                    values['error'] = _("Wrong login/password")
                else:
                    values['error'] = e.args[0]
        else:
            if 'error' in request.params and request.params.get('error') == 'access':
                values['error'] = _('Only employees can access this database. Please contact the administrator.')

        if 'login' not in values and request.session.get('auth_login'):
            values['login'] = request.session.get('auth_login')

        if not odoo.tools.config['list_db']:
            values['disable_database_manager'] = True

        safe_redirect = redirect if (redirect and redirect.startswith('/') and not redirect.startswith('//')) else None
        values['disable_opengraph'] = bool(safe_redirect and safe_redirect.startswith('/odoo'))
        if values['disable_opengraph']:
            url_root = request.httprequest.url_root
            try:
                values['og_url'] = urljoin(url_root, safe_redirect)
            except ValueError:
                values['og_url'] = request.httprequest.url
            values['og_title'] = og_title_from_path(request.env, safe_redirect)
            values['og_image_url'] = urljoin(url_root, '/web/static/img/og_image.png')
            values['og_domain'] = urlsplit(url_root).hostname

        response = request.render('web.login', values)
        response.headers['Cache-Control'] = 'no-cache'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'self'"
        return response

    @route('/web/login_successful', type='http', auth='user', website=True, sitemap=False)
    def login_successful_external_user(self, **kwargs):
        """Landing page after successful login for external users (unused when portal is installed)."""
        valid_values = {k: v for k, v in kwargs.items() if k in LOGIN_SUCCESSFUL_PARAMS}
        return request.render('web.login_successful', valid_values)

    @route('/web/become', type='http', auth='user', sitemap=False, replica=True)
    def switch_to_admin(self):
        uid = request.env.user.id
        if request.env.user._is_system() and uid != odoo.SUPERUSER_ID:
            request.session.update(
                uid=odoo.SUPERUSER_ID,
                auth_method='become_superuser',
                auth_detail=f'id={uid}',
                _devices={},
            )
            uid = odoo.SUPERUSER_ID
            # invalidate session token cache as we've changed the uid
            request.env.transaction.invalidate_ormcache()

        return request.redirect(self._login_redirect(uid))

    @route("/web/cloc", type="jsonrpc", auth="user")
    def cloc_report(self):
        if self.env.user._is_admin():
            c = Cloc()
            c.count_env(self.env(su=True))
            return c.report_as_dict()
        return {}

    @route('/web/health', type='http', auth='none', save_session=False)
    def health(self, db_server_status=False):
        health_info = {'status': 'pass'}
        status = 200
        if db_server_status:
            try:
                odoo.sql_db.db_connect(config['db_system']).cursor().close()
                health_info['db_server_status'] = True
            except psycopg2.Error:
                health_info['db_server_status'] = False
                health_info['status'] = 'fail'
                status = 500
        data = json.dumps(health_info)
        headers = [('Content-Type', 'application/json'),
                   ('Cache-Control', 'no-store')]
        return request.make_response(data, headers, status=status)

    @route(['/robots.txt'], type='http', auth="none")
    def robots(self, **kwargs):
        allowed_routes = self._get_allowed_robots_routes()
        robots_content = ["User-agent: *", "Disallow: /"]
        robots_content.extend(f"Allow: {route}" for route in allowed_routes)

        return request.make_response("\n".join(robots_content), [('Content-Type', 'text/plain')])

    def _get_allowed_robots_routes(self):
        """Override this method to return a list of allowed routes.

        :return: A list of URL paths that should be allowed by robots.txt
              Examples: ['/social_instagram/', '/sitemap.xml', '/web/']
        """
        return []
