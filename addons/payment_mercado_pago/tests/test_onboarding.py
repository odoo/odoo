# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from odoo.addons.payment.tests.http_common import PaymentHttpCommon
from odoo.addons.payment_mercado_pago import const
from odoo.addons.payment_mercado_pago.tests.common import MercadoPagoCommon


@tagged("post_install", "-at_install")
class TestOnboarding(MercadoPagoCommon, PaymentHttpCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.admin_user = cls.env.ref("base.user_admin")

    def test_failed_authorization_renders_error_page(self):
        self.authenticate(self.admin_user.login, self.admin_user.password)
        url = self._build_url(const.OAUTH_RETURN_ROUTE)
        params = {
            "provider_id": self.provider.id,
            "authorization_code": "dummy_auth_code",
            "csrf_token": self.csrf_token(),
        }
        with (
            patch.object(
                self.env.registry["payment.provider"],
                "_send_api_request",
                side_effect=ValidationError("error"),
            ),
            patch.object(
                self.env.registry["ir.ui.view"], "_render_template", return_value="<html/>"
            ) as mock_render,
        ):
            self._make_http_get_request(url, params=params)

        self.assertEqual(mock_render.call_args.args[0], "payment.authorization_error")

    @mute_logger("odoo.addons.payment.models.payment_provider")
    def test_proxy_rejection_is_shown_on_the_authorization_error_page(self):
        self.provider.action_reset_credentials()
        self.provider.is_live = True
        proxy_response = requests.Response()
        proxy_response.status_code = 403
        proxy_response._content = json.dumps({"message": "Account mismatch"}).encode()
        self.authenticate(self.admin_user.login, self.admin_user.password)
        params = {
            "provider_id": self.provider.id,
            "authorization_code": "dummy_auth_code",
            "csrf_token": self.csrf_token(),
        }
        with (
            patch(
                "odoo.addons.payment.models.payment_provider.requests.request",
                return_value=proxy_response,
            ) as request_mock,
            patch.object(
                self.env.registry["ir.ui.view"], "_render_template", return_value="<html/>"
            ) as render_mock,
        ):
            self._make_http_get_request(self._build_url(const.OAUTH_RETURN_ROUTE), params=params)
        self.assertIs(request_mock.call_args.kwargs["json"]["is_live"], True)
        template, values = render_mock.call_args.args[:2]
        self.assertEqual(template, "payment.authorization_error")
        self.assertIn("Account mismatch", values["error_message"])

    def test_successful_authorization_redirects_to_provider_form(self):
        self.authenticate(self.admin_user.login, self.admin_user.password)
        url = self._build_url(const.OAUTH_RETURN_ROUTE)
        params = {
            "provider_id": self.provider.id,
            "authorization_code": "dummy_auth_code",
            "csrf_token": self.csrf_token(),
        }
        mock_response = {
            "expires_in": 3600,
            "access_token": "dummy_access_token",
            "refresh_token": "dummy_refresh_token",
            "public_key": "dummy_public_key",
        }
        with patch.object(
            self.env.registry["payment.provider"], "_send_api_request", return_value=mock_response
        ):
            response = self._make_http_get_request(url, params=params)

        action = self.env.ref("payment.action_payment_provider")
        location = response.history[0].headers["Location"]
        self.assertEqual(urlsplit(location).path, f"/odoo/action-{action.id}/{self.provider.id}")
