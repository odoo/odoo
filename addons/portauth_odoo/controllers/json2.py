from odoo import http
from odoo.addons.rpc.controllers.json2 import WebJson2Controller
from odoo.addons.portauth_odoo import ingress


class PortAuthJson2Controller(WebJson2Controller):
    @http.route()
    def web_json_2_rpc(self, __model__, __method__, **kwargs):
        ingress.capture(__model__, __method__)
        return super().web_json_2_rpc(__model__, __method__, **kwargs)
