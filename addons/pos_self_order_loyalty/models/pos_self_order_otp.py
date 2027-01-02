# Part of Odoo. See LICENSE file for full copyright and licensing details.

import secrets
import string
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import consteq, hmac

CODE_LENGTH = 6
VALIDITY = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
# per identifier: the cooldown alone lets anyone send a code to a number every minute, forever
MAX_CODES = 5
CODES_WINDOW = timedelta(hours=1)
MAX_ATTEMPTS = 5  # per code
# per identifier: a new code doesn't give new chances, or guessing would only be slowed down
MAX_FAILURES = 15
FAILURES_WINDOW = timedelta(hours=24)
OTP_SCOPE = 'self-loyalty-auth'
# Per company. Codes sent to phones cost money, and SMS pumping fraud (bots requesting codes for
# numbers they get paid for) rotates numbers, which the per-identifier limits don't stop
MAX_PHONE_CODES_PER_HOUR = 100


class PosSelfOrderOtp(models.Model):
    """One-time code proving that a self-order customer owns an identifier: an email
    address, or a phone number when a module sends codes by phone (e.g.
    pos_self_order_loyalty_sms).

    Keyed on the identifier rather than on a partner: the customer is only created once the
    code is validated, so nobody can create customers, or an account in someone else's
    name, without access to the mailbox or the phone.

    The record outlives its code (used up or expired) as long as it counts wrong codes for
    the identifier, see MAX_FAILURES.
    """
    _name = 'pos_self_order_loyalty.otp'
    _description = "Self-Order Identification Code"

    # normalized: a lowercase email, or an E.164 phone number, which can't contain a "@"
    identifier = fields.Char(required=True, index=True)
    company_id = fields.Many2one('res.company', required=True, ondelete='cascade')
    lang = fields.Char()
    code_hash = fields.Char()  # empty once the code can't be used anymore
    sent_at = fields.Datetime(required=True)
    expires_at = fields.Datetime(required=True)
    attempts = fields.Integer(default=0)  # on the current code
    failures = fields.Integer(default=0)  # on the identifier, since failures_since
    failures_since = fields.Datetime()
    codes_sent = fields.Integer(default=0)  # to the identifier, since codes_sent_since
    codes_sent_since = fields.Datetime()

    _identifier_company_unique = models.Constraint(
        'UNIQUE(identifier, company_id)', "Only one pending code per identifier and company.",
    )

    @api.model
    def _is_email(self, identifier):
        return '@' in identifier

    @api.model
    def _hash(self, identifier, code):
        return hmac(self.env(su=True), OTP_SCOPE, (identifier, code))

    @api.model
    def _get(self, identifier, company):
        return self.sudo().search([('identifier', '=', identifier), ('company_id', '=', company.id)])

    @api.model
    def _is_identifier_blocked(self, identifier, company):
        """Whether `identifier` made too many wrong attempts. It doesn't depend on whether a
        customer has this identifier, so it can't be used to find out who the customers are."""
        otp = self._get(identifier, company)
        return bool(otp) and otp._is_blocked()

    @api.model
    def _is_sending_limited(self, identifier, pos_config):
        """Whether no code may be sent to `identifier` for now, whoever it belongs to: it got
        too many codes lately (see MAX_CODES), or the company sent too many codes to phone
        numbers in the last hour."""
        otp = self._get(identifier, pos_config.company_id)
        if otp and otp._is_sending_blocked():
            return True
        if self._is_email(identifier):
            return False
        # A record per number, so this counts the numbers that got a code, whatever the channels
        recent_codes = self.sudo().search_count([
            ('company_id', '=', pos_config.company_id.id),
            ('identifier', 'not like', '@'),
            ('sent_at', '>', fields.Datetime.now() - timedelta(hours=1)),
        ], limit=MAX_PHONE_CODES_PER_HOUR)
        return recent_codes >= MAX_PHONE_CODES_PER_HOUR

    def _is_blocked(self):
        self.ensure_one()
        return self.failures >= MAX_FAILURES and self.failures_since > fields.Datetime.now() - FAILURES_WINDOW

    def _is_sending_blocked(self):
        self.ensure_one()
        return self.codes_sent >= MAX_CODES and self.codes_sent_since > fields.Datetime.now() - CODES_WINDOW

    def _register_failure(self):
        self.ensure_one()
        now = fields.Datetime.now()
        if not self.failures_since or self.failures_since <= now - FAILURES_WINDOW:
            self.write({'failures': 1, 'failures_since': now})
        else:
            self.failures += 1

    @api.model
    def _send_code(self, identifier, pos_config):
        """Send a new code to `identifier`. Does nothing during the resend cooldown, or while
        the identifier is blocked (see MAX_FAILURES)."""
        Otp = self.sudo()
        company = pos_config.company_id
        now = fields.Datetime.now()
        otp = self._get(identifier, company)
        if otp:
            # Concurrent requests can't bypass the cooldown and the limits
            otp.lock_for_update()
            if otp.sent_at > now - RESEND_COOLDOWN or otp._is_blocked() or otp._is_sending_blocked():
                return
        code = ''.join(secrets.choice(string.digits) for _ in range(CODE_LENGTH))
        values = {
            'code_hash': self._hash(identifier, code),
            'sent_at': now,
            'expires_at': now + VALIDITY,
            'attempts': 0,
            'lang': self.env.lang,
            'codes_sent': 1,
            'codes_sent_since': now,
        }
        if otp and otp.codes_sent_since and otp.codes_sent_since > now - CODES_WINDOW:
            values['codes_sent'] = otp.codes_sent + 1
            del values['codes_sent_since']
        if otp:
            otp.write(values)
        else:
            otp = Otp.create({**values, 'identifier': identifier, 'company_id': company.id})
        otp._deliver_code(code, pos_config)

    def _deliver_code(self, code, pos_config):
        """Send `code` to the identifier. Emails are sent here; the modules accepting phone
        numbers send to those (only identifiers normalized by the controller get here)."""
        self.ensure_one()
        if not self._is_email(self.identifier):
            return
        self.env.ref('pos_self_order_loyalty.mail_template_self_otp').sudo().with_context(
            otp_code=code,
            validity_minutes=self._get_validity_minutes(),
        ).send_mail(self.id, force_send=True, email_layout_xmlid='mail.mail_notification_light')

    @api.model
    def _get_validity_minutes(self):
        return int(VALIDITY.total_seconds() // 60)

    @api.model
    def _check_code(self, identifier, company, code):
        """Whether `code` is the valid code sent to `identifier`. A valid code can only be used
        once, and validating it forgets the wrong attempts made on the identifier."""
        if not isinstance(code, str) or len(code) != CODE_LENGTH or not code.isdigit():
            return False
        otp = self._get(identifier, company)
        if not otp or not otp.code_hash:
            return False
        # Concurrent attempts can't bypass the attempt limits
        otp.lock_for_update()
        if otp._is_blocked():
            return False
        if otp.attempts >= MAX_ATTEMPTS or otp.expires_at < fields.Datetime.now():
            otp.code_hash = False
            return False
        otp.attempts += 1
        if not consteq(otp.code_hash, self._hash(identifier, code)):
            otp._register_failure()
            return False
        otp.unlink()
        return True

    @api.autovacuum
    def _gc_expired_codes(self):
        now = fields.Datetime.now()
        self.sudo().search([
            ('expires_at', '<', now),
            '|', ('failures_since', '=', False), ('failures_since', '<=', now - FAILURES_WINDOW),
            # Forgetting the record would forget the codes sent too
            '|', ('codes_sent_since', '=', False), ('codes_sent_since', '<=', now - CODES_WINDOW),
        ]).unlink()
