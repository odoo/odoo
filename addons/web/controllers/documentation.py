from urllib.parse import quote

from odoo.http import Controller, request, route
from odoo.release import documentation_url


class Documentation(Controller):

    @route('/web/documentation', type='http', auth='none', replica=True, methods=['GET'])
    def open_root(self, **kwargs):
        return self._redirect_to_documentation('')

    @route('/web/documentation/<path:target>', type='http', auth='none', replica=True, methods=['GET'])
    def open(self, target, **kwargs):
        return self._redirect_to_documentation(target)

    def _redirect_to_documentation(self, target):
        """
        Redirect to the odoo documentation corresponding to the version of the database.
        """
        url = f'{documentation_url}/{quote(target, safe="/")}'
        if query_string := request.httprequest.query_string:
            url += '?' + query_string.decode()
        return request.redirect(url, local=False)
