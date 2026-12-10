from odoo import http
from odoo.http import request


class StatsApiController(http.Controller):
    """JSON-RPC variant, for comparison with the REST-style routes.

    type='jsonrpc' expects a JSON-RPC 2.0 envelope:
        {"jsonrpc": "2.0", "method": "call", "params": {}}
    The returned dict becomes the JSON-RPC "result". CSRF does not apply.
    """

    @http.route(
        "/api/v1/stats/overview",
        type="jsonrpc", auth="bearer",
    )
    def overview(self):
        return request.env["school.api.service"].overview_stats()
