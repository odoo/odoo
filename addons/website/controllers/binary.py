from odoo import http
from odoo.http import request
from odoo.addons.web.controllers.binary import Binary


class WebsiteBinary(Binary):
    @http.route([
        '/web/assets/<int:website_id>/<unique>/<string:filename>',
        '/web/assets/<int:website_id>/draft/<unique>/<string:filename>',
        '/web/assets/<int:website_id>/version/<int:website_version>/<unique>/<string:filename>',
        ], type='http', auth="public", replica=True)
    def content_assets_website(self, website_id=None, website_version=False, **kwargs):
        if website_id not in request.env['website'].get_all().ids:
            raise request.not_found()
        request.update_context(website_id=website_id)
        assets_params = {'website_id': website_id}
        is_draft = request.httprequest.path.startswith(f'/web/assets/{website_id}/draft/')
        if is_draft or website_version:
            if not request.env['ir.http']._can_preview_draft():
                raise request.not_found()
            Version = request.env['website.version']
            if website_version and not Version._get_of_website(website_version, website_id):
                raise request.not_found()
            assets_params['draft_preview'] = is_draft
            assets_params['website_version'] = website_version
        return super().content_assets(**kwargs, assets_params=assets_params)
