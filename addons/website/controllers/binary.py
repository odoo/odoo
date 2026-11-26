from odoo import http
from odoo.http import request
from odoo.addons.web.controllers.binary import Binary


class WebsiteBinary(Binary):
    @http.route([
        '/web/assets/<int:website_id>/<unique>/<string:filename>'], type='http', auth="public")  # replica=False
    def content_assets_website(self, website_id=None, **kwargs):
        # Keep me synchronized with odoo.http.router.serve_db_assets
        if website_id not in request.env['website'].get_all().ids:
            raise request.not_found()
        request.update_context(website_id=website_id)
        return super().content_assets(**kwargs, assets_params={'website_id': website_id})
