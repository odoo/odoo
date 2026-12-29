# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from werkzeug.exceptions import BadRequest

from odoo import http
from odoo.http import request
from odoo.tools.urls import query_update


class GoogleAuth(http.Controller):

    @http.route('/google_account/authentication', type='http', auth="public")
    def oauth2callback(self, **kw):
        """ This route/function is called by Google when user Accept/Refuse the consent of Google """
        state = json.loads(kw.get('state', '{}'))
        service = state.get('s')
        url_return = state.get('f')
        if (not service or (kw.get('code') and not url_return)):
            raise BadRequest()

        if kw.get('code'):
            base_url = request.httprequest.url_root.strip('/') or request.env.user.get_base_url()
            access_token, refresh_token, ttl = request.env['google.service']._get_google_tokens(
                kw['code'],
                service,
                redirect_uri=f'{base_url}/google_account/authentication'
            )
            service_field = 'res_users_settings_id'
            if service_field in request.env.user:
                request.env.user[service_field]._set_google_auth_tokens(access_token, refresh_token, ttl)
                self._post_google_auth_success_hook()
            else:
                raise Warning('No callback field for service <%s>' % service)
            return request.redirect(query_update(url_return, {"auth_success": "True"}))
        elif kw.get('error'):
            return request.redirect(query_update(url_return, {"error": kw['error']}))
        else:
            return request.redirect(query_update(url_return, {"error": "Unknown_error"}))

    def _post_google_auth_success_hook(self):
        """ This hook can be overridden to run logic after the user has been successfully authenticated with Google """
        return
