from werkzeug.exceptions import Unauthorized

from odoo import http
from odoo.http import request
from odoo.tools import consteq


class PosWebrtcController(http.Controller):

    @http.route("/pos/webrtc/config/signal", auth="user", type="jsonrpc")
    def webrtc_config_signal(self, config_id, message):
        """ Relay a WebRTC signaling message from a PoS device to the devices of the config. """
        self._get_webrtc_config(config_id)._webrtc_config_signal(message, self._get_webrtc_session_tag())

    @http.route("/pos/webrtc/config/relay", auth="user", type="jsonrpc")
    def webrtc_config_relay(self, config_id, sender, message, exclude):
        """ Relay a message from a PoS device to the devices of the config not in `exclude`. """
        self._get_webrtc_config(config_id)._webrtc_config_relay(sender, message, exclude, self._get_webrtc_session_tag())

    @http.route("/pos/webrtc/customer_display_terminal/signal", auth="user", type="jsonrpc")
    def webrtc_customer_display_terminal_signal(self, config_id, identifier, message):
        """ Relay a WebRTC signaling message from the terminal `identifier` to its customer displays. """
        self._get_webrtc_config(config_id)._webrtc_customer_display_signal(identifier, message, "terminal", self._get_webrtc_session_tag())

    @http.route("/pos/webrtc/customer_display_terminal/relay", auth="user", type="jsonrpc")
    def webrtc_customer_display_terminal_relay(self, config_id, identifier, sender, message, exclude):
        """ Relay a message from the terminal `identifier` to its customer displays not in `exclude`. """
        self._get_webrtc_config(config_id)._webrtc_customer_display_relay(identifier, sender, message, exclude, self._get_webrtc_session_tag())

    @http.route("/pos/webrtc/customer_display/signal", auth="public", type="jsonrpc", website=True)
    def webrtc_customer_display_signal(self, config_id, identifier, access_token, message):
        """ Relay a WebRTC signaling message from a customer display to its terminal `identifier`. """
        pos_config_sudo = request.env["pos.config"].sudo().browse(int(config_id))
        if not consteq(access_token, pos_config_sudo.access_token):
            raise Unauthorized
        pos_config_sudo._webrtc_customer_display_signal(identifier, message, "customer_display")

    def _get_webrtc_config(self, config_id):
        """ The config `config_id`, readable by the current user. """
        config = request.env["pos.config"].browse(config_id)
        config.check_access("read")
        return config

    def _get_webrtc_session_tag(self):
        """ The tag ending the WebRTC device ids of the current session. """
        return request.env["pos.config"]._get_webrtc_session_tag(request.session.sid)
