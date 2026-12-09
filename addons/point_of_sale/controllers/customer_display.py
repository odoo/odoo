# Part of Odoo. See LICENSE file for full copyright and licensing details.

from werkzeug.exceptions import BadRequest, Unauthorized

from odoo import http
from odoo.http import request
from odoo.tools import consteq


class PosCustomerDisplay(http.Controller):
    @http.route("/pos_customer_display/<id_>/<identifier>", auth="public", type="http", website=True)
    def pos_customer_display(self, id_, identifier, **kw):
        pos_config_sudo = request.env["pos.config"].sudo().browse(int(id_))
        if not consteq(kw.get('access_token', ''), pos_config_sudo.access_token):
            return request.not_found()
        return request.render(
            "point_of_sale.customer_display_index",
            {
                "session_info": {
                    "user_context": {
                      "lang":  request.env.user.lang or pos_config_sudo.company_id.partner_id.lang
                    },
                    **request.env["ir.http"].get_frontend_session_info(),
                    **pos_config_sudo._get_customer_display_data(),
                    'bus_info': request.env["ir.http"]._get_bus_session_info(),
                    'identifier': identifier,
                },
                'theme': kw.get('theme', 'light'),
                "pos_config_id": pos_config_sudo.id,
                "pos_session_id": pos_config_sudo.current_session_id.id if pos_config_sudo.has_active_session else False,
            },
        )

    def _get_pos_config_sudo(self, config_id, access_token):
        pos_config_sudo = request.env["pos.config"].sudo().browse(int(config_id))
        if not consteq(access_token, pos_config_sudo.access_token):
            raise Unauthorized
        return pos_config_sudo

    @http.route("/pos_customer_display/register-device", auth="public", type="jsonrpc", website=True)
    def register_device(self, config_id, identifier, access_token, payload):
        pos_config_sudo = self._get_pos_config_sudo(config_id, access_token)
        pos_config_sudo._notify(f"REGISTER_CUSTOMER_DISPLAY_DEVICE-{identifier}", payload)

    @http.route("/pos_customer_display/action", auth="public", type="jsonrpc", website=True)
    def customer_display_action(self, config_id, identifier, access_token, payload):
        pos_config_sudo = self._get_pos_config_sudo(config_id, access_token)
        is_valid = (
            isinstance(payload, dict)
            and isinstance(payload.get("type"), str)
            and isinstance(payload.get("data"), dict)
        )
        if not is_valid:
            raise BadRequest
        pos_config_sudo._notify(f"CUSTOMER_DISPLAY_ACTION-{identifier}", payload)
