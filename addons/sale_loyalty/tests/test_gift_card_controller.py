# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import Mock, patch

from werkzeug.exceptions import TooManyRequests

from odoo.tests import TransactionCase, tagged

from odoo.addons.sale_loyalty.controllers.gift_card import GIFT_CARD_SEND_RATE_LIMIT, GiftCard


@tagged("-at_install", "post_install")
class TestGiftCardController(TransactionCase):
    def test_send_gift_card_is_rate_limited_per_source_ip(self):
        """The public, unauthenticated /gift_card/send endpoint must stop responding to a given
        source IP after too many attempts, since without a limit it's an oracle for brute-forcing
        valid gift card codes and lets anyone who knows one code spam an arbitrary email address.
        """
        controller = GiftCard()
        mock_request = Mock()
        mock_request.env = self.env
        mock_request.httprequest.remote_addr = "203.0.113.1"
        self.addCleanup(
            lambda: (
                delattr(self.env.registry, "_gift_card_send_attempts")
                if hasattr(self.env.registry, "_gift_card_send_attempts")
                else None
            )
        )

        limit, _interval = GIFT_CARD_SEND_RATE_LIMIT
        with patch("odoo.addons.sale_loyalty.controllers.gift_card.request", mock_request):
            for _ in range(limit):
                controller._check_gift_card_send_rate_limit()
            with self.assertRaises(TooManyRequests):
                controller._check_gift_card_send_rate_limit()

    def test_send_gift_card_rate_limit_is_per_source_ip(self):
        """A different source IP must not be affected by another IP's attempts."""
        controller = GiftCard()
        mock_request = Mock()
        mock_request.env = self.env
        self.addCleanup(
            lambda: (
                delattr(self.env.registry, "_gift_card_send_attempts")
                if hasattr(self.env.registry, "_gift_card_send_attempts")
                else None
            )
        )

        limit, _interval = GIFT_CARD_SEND_RATE_LIMIT
        with patch("odoo.addons.sale_loyalty.controllers.gift_card.request", mock_request):
            mock_request.httprequest.remote_addr = "203.0.113.2"
            for _ in range(limit):
                controller._check_gift_card_send_rate_limit()

            mock_request.httprequest.remote_addr = "203.0.113.3"
            controller._check_gift_card_send_rate_limit()  # must not raise
