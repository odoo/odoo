# Part of Odoo. See LICENSE file for full copyright and licensing details.

from werkzeug.exceptions import NotFound

from odoo import http
from odoo.http import request
from odoo.tools import file_open


class ApplePayController(http.Controller):
    _domain_association_url = "/.well-known/apple-developer-merchantid-domain-association"

    @http.route(_domain_association_url, type="http", auth="public", methods=["GET"])
    def apple_pay_get_domain_association_file(self):
        """Get the domain association file for Apple Pay.

        Payment providers handle the process of Apple Pay's merchant validation. The provider and
        Apple will access this route to check the content of the file and verify that the web domain
        is registered.

        The file of the first enabled provider accepting Apple Pay is returned, as only one file can
        be served per web domain.

        See https://developer.apple.com/documentation/applepayontheweb/setting-up-your-server.

        :return: The content of the domain association file.
        :rtype: str
        :raise NotFound: If no enabled provider accepts Apple Pay.
        """
        apple_pay_providers = (
            request
            .env["payment.provider"]
            .sudo()
            .search([])
            .filtered(lambda provider: provider._is_apple_pay_enabled())
        )
        for provider_sudo in apple_pay_providers:
            file_path = provider_sudo._get_apple_pay_domain_association_file_path()
            if file_path and provider_sudo._is_apple_pay_enabled():
                with file_open(file_path) as f:
                    return f.read()
        raise NotFound
