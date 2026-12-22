# Part of Odoo. See LICENSE file for full copyright and licensing details.

import collections
from datetime import datetime, timedelta

from werkzeug.exceptions import BadRequest, NotFound, TooManyRequests

from odoo.http import Controller, request, route
from odoo.tools import email_normalize, single_email_re

# Max attempts per source IP per rolling window, same shape as res.users' login cooldown
# (odoo/addons/base/models/res_users.py, ResUsers._assert_can_auth).
GIFT_CARD_SEND_RATE_LIMIT = (5, 3600)


class GiftCard(Controller):
    @route("/gift_card/send", type="jsonrpc", auth="public")
    def send_gift_card(self, code, email):
        # This endpoint is public and unauthenticated: without a rate limit it would be an
        # oracle for brute-forcing valid gift card codes (200 vs 404), and would let anyone who
        # already knows one valid code spam an arbitrary email address with a "you've received a
        # gift card" message.
        self._check_gift_card_send_rate_limit()
        email = email_normalize(email)
        if not (code and email and single_email_re.match(email)):
            raise BadRequest
        # sudo to allow public users to read it
        gift_card = (
            self
            .env["loyalty.card"]
            .sudo()
            .search([("code", "=", code), ("program_type", "=", "gift_card")], limit=1)
        )
        if not gift_card:
            raise NotFound
        email_template = gift_card._get_default_template()
        sender = gift_card._mail_get_customer()
        email_values = {
            "email_to": email,
            "recipient_ids": [],
            "subject": self.env._(
                "You've received a gift card from %s",
                sender.display_name or gift_card.company_id.name,
            ),
        }
        # Guest send has no valid from (defaults to public user)
        if not email_template.email_from:
            author = gift_card._get_mail_author()
            email_values.update(author_id=author.id, email_from=author.email_formatted)
        email_template.send_mail(gift_card.id, email_values=email_values)
        return True

    def _check_gift_card_send_rate_limit(self):
        """Raise if the current request's source IP has exceeded GIFT_CARD_SEND_RATE_LIMIT.

        In-memory, per-worker counter: not shared across workers/processes and reset on
        restart, same tradeoff as res.users' own login cooldown - acceptable here since the
        goal is to blunt automated bulk attempts, not provide a hard guarantee.
        """
        if not request:
            return
        limit, interval = GIFT_CARD_SEND_RATE_LIMIT
        registry = request.env.registry
        attempts = getattr(registry, "_gift_card_send_attempts", None)
        if attempts is None:
            attempts = registry._gift_card_send_attempts = collections.defaultdict(
                lambda: (0, datetime.min)
            )
        source = request.httprequest.remote_addr
        count, window_start = attempts[source]
        now = datetime.now()
        if now - window_start > timedelta(seconds=interval):
            count, window_start = 0, now
        if count >= limit:
            raise TooManyRequests
        attempts[source] = (count + 1, window_start)
