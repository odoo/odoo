from odoo import http
from odoo.http import request


class PosWebrtcController(http.Controller):

    @http.route("/pos/webrtc/signal", auth="user", type="jsonrpc")
    def webrtc_signal(self, config_id, message):
        """ Relay a WebRTC signaling message from a PoS device to the devices of the config. """
        config = request.env["pos.config"].browse(config_id)
        config.check_access("read")
        config._webrtc_signal(message, config._get_webrtc_session_tag(request.session.sid))

    @http.route("/pos/webrtc/relay", auth="user", type="jsonrpc")
    def webrtc_relay(self, config_id, sender, message, exclude):
        """ Relay a message from a PoS device to the devices of the config not in `exclude`. """
        config = request.env["pos.config"].browse(config_id)
        config.check_access("read")
        config._webrtc_relay(sender, message, exclude, config._get_webrtc_session_tag(request.session.sid))

    @http.route("/pos/webrtc/customer_display/signal", auth="user", type="jsonrpc")
    def webrtc_customer_display_signal(self, config_id, identifier, message):
        """ Relay a WebRTC signaling message from the terminal `identifier` to its customer displays. """
        config = request.env["pos.config"].browse(config_id)
        config.check_access("read")
        config._webrtc_customer_display_signal(identifier, message, "terminal", config._get_webrtc_session_tag(request.session.sid))

    @http.route("/pos/webrtc/customer_display/relay", auth="user", type="jsonrpc")
    def webrtc_customer_display_relay(self, config_id, identifier, sender, message, exclude):
        """ Relay a message from the terminal `identifier` to its customer displays not in `exclude`. """
        config = request.env["pos.config"].browse(config_id)
        config.check_access("read")
        config._webrtc_customer_display_relay(identifier, sender, message, exclude, config._get_webrtc_session_tag(request.session.sid))
