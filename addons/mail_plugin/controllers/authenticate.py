# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import datetime
import hmac
import json
import logging
import odoo
import werkzeug
from markupsafe import Markup

from odoo import _, http
from odoo.http import request
from werkzeug.exceptions import NotFound

_logger = logging.getLogger(__name__)

PLUGIN_REDIRECT_URLS = {
    'https://download.odoo.com/plugins/outlook/taskpane.html',
    'https://download.odoo.com/plugins/v15/outlook/taskpane.html',
    'https://script.google.com/macros/d/1wAzxJBkBYbIs_P2K76RpoBGovgjNNfSoRASf7660wgkxwYa89WZmh2gS/usercallback',
}


class Authenticate(http.Controller):

    @http.route(['/mail_client_extension/auth', '/mail_plugin/auth'], type='http', auth="user", methods=['GET'], website=True)
    def auth(self, **values):
        """
         Once authenticated this route renders the view that shows an app wants to access Odoo.
         The user is invited to allow or deny the app. The form posts to `/mail_client_extension/auth/confirm`.

         old route name "/mail_client_extension/auth is deprecated as of saas-14.3,it is not needed for newer
         versions of the mail plugin but necessary for supporting older versions
         """
        if not request.env.user._is_internal():
            return request.render('mail_plugin.app_error', {'error': _('Access Error: Only Internal Users can link their inboxes to this database.')})
        if not self._is_plugin_redirect(values.get('redirect')):
            return self._render_redirect_refused(values.get('redirect'))
        return request.render('mail_plugin.app_auth', values)

    @http.route(['/mail_client_extension/auth/confirm', '/mail_plugin/auth/confirm'], type='http', auth="user", methods=['POST'])
    def auth_confirm(self, scope, friendlyname, redirect, info=None, do=None, **kw):
        """
        Called by the `app_auth` template. If the user decided to allow the app to access Odoo, a temporary auth code
        is generated and they are redirected to `redirect` with this code in the URL. It should redirect to the app, and
        the app should then exchange this auth code for an access token by calling
        `/mail_client/auth/access_token`.

        old route name "/mail_client_extension/auth/confirm is deprecated as of saas-14.3,it is not needed for newer
        versions of the mail plugin but necessary for supporting older versions
        """
        if not self._is_plugin_redirect(redirect):
            return self._render_redirect_refused(redirect)
        parsed_redirect = werkzeug.urls.url_parse(redirect)
        params = parsed_redirect.decode_query()
        if do:
            name = friendlyname if not info else f'{friendlyname}: {info}'
            auth_code = self._generate_auth_code(scope, name)
            # params is a MultiDict which does not support .update() with kwargs
            # the state attribute is needed for the gmail connector
            params.update({'success': 1, 'auth_code': auth_code, 'state': kw.get('state', '')})
        else:
            params.update({'success': 0, 'state': kw.get('state', '')})
        updated_redirect = parsed_redirect.replace(query=werkzeug.urls.url_encode(params))
        return request.redirect(updated_redirect.to_url(), local=False)

    @http.route(['/mail_plugin/auth/check_version'], type='jsonrpc', auth="none", cors="*",
                methods=['POST', 'OPTIONS'])
    def auth_check_version(self):
        """Allow to know if the module is installed and which addin version is supported."""
        return 1

    # In this case, an exception will be thrown in case of preflight request if only POST is allowed.
    @http.route(['/mail_client_extension/auth/access_token', '/mail_plugin/auth/access_token'], type='jsonrpc', auth="none", cors="*",
                methods=['POST', 'OPTIONS'])
    def auth_access_token(self, auth_code='', **kw):
        """
        Called by the external app to exchange an auth code, which is temporary and was passed in a URL, for an
        access token, which is permanent, and can be used in the `Authorization` header to authorize subsequent requests

        old route name "/mail_client_extension/auth/access_token is deprecated as of saas-14.3,it is not needed for newer
        versions of the mail plugin but necessary for supporting older versions
        """
        if not auth_code:
            return {"error": "Invalid code"}
        auth_message = self._get_auth_code_data(auth_code)
        if not auth_message:
            return {"error": "Invalid code"}
        if auth_message.get('scope') != 'outlook':
            return {"error": "Invalid scope"}
        request.update_env(user=auth_message['uid'])
        scope = 'odoo.plugin.' + auth_message.get('scope', '')
        expiration_days = int(request.env['ir.config_parameter'].sudo().get_param(
            'mail_plugin.access_token_expiration_days', 30))
        if expiration_days <= 0:
            expiration_days = 30
        # created in SUDO to ignore the limit
        api_key = request.env['res.users.apikeys'].sudo()._generate(
            scope,
            auth_message['name'],
            datetime.datetime.now() + datetime.timedelta(days=expiration_days),
        )
        return {'access_token': api_key}

    def _is_plugin_redirect(self, redirect):
        if redirect in PLUGIN_REDIRECT_URLS:
            return True
        custom_urls = request.env['ir.config_parameter'].sudo().get_param('mail_plugin.auth_redirect_urls') or ''
        return redirect in [url.strip() for url in custom_urls.splitlines() if url.strip()]

    def _render_redirect_refused(self, redirect):
        _logger.info(
            "Mail plugin authorization refused: %r is not a registered plugin page"
            " (add one URL per line to the system parameter mail_plugin.auth_redirect_urls)", redirect)
        html = Markup(
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\"/>"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"/><title>{title}</title>"
            "<style>body {{font-family: sans-serif; max-width: 40em; margin: 2em auto; padding: 0 1em}}"
            " code {{display: block; word-break: break-all}}</style></head>"
            "<body><h3>{title}</h3><p>{explanation}</p><p><code>{redirect}</code></p>"
            "<p>{how_to}</p><p><code>{parameter}</code></p><p>{warning}</p></body></html>"
        ).format(
            title=_("This mail plugin isn't allowed to connect to this database."),
            explanation=_("It wants to receive the access code on a page that Odoo doesn't publish:"),
            redirect=redirect or '',
            how_to=_(
                "If you host this plugin yourself, an administrator can allow it by adding this URL, on its own line, "
                "to the system parameter (Settings > Technical > System Parameters, in developer mode):"),
            parameter='mail_plugin.auth_redirect_urls',
            warning=_("Only add a URL you trust: that plugin can then access the database as any user who allows it."),
        )
        return request.make_response(html, status=403)

    def _get_auth_code_data(self, auth_code):
        data, auth_code_signature = auth_code.split('.')
        data = base64.b64decode(data)
        auth_code_signature = base64.b64decode(auth_code_signature)
        signature = odoo.tools.misc.hmac(request.env(su=True), 'mail_plugin', data).encode()
        if not hmac.compare_digest(auth_code_signature, signature):
            return None

        auth_message = json.loads(data)
        # Check the expiration
        if datetime.datetime.utcnow() - datetime.datetime.fromtimestamp(auth_message['timestamp']) > datetime.timedelta(
                minutes=3):
            return None

        return auth_message

    # Using UTC explicitly in case of a distributed system where the generation and the signature verification do not
    # necessarily happen on the same server
    def _generate_auth_code(self, scope, name):
        if not request.env.user._is_internal():
            raise NotFound()
        auth_dict = {
            'scope': scope,
            'name': name,
            'timestamp': int(datetime.datetime.utcnow().timestamp()),
            # <- elapsed time should be < 3 mins when verifying
            'uid': request.env.uid,
        }
        auth_message = json.dumps(auth_dict, sort_keys=True).encode()
        signature = odoo.tools.misc.hmac(request.env(su=True), 'mail_plugin', auth_message).encode()
        auth_code = "%s.%s" % (base64.b64encode(auth_message).decode(), base64.b64encode(signature).decode())
        _logger.info('Auth code created - user %s, scope %s', request.env.user, scope)
        return auth_code
