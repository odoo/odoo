# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from odoo import models, tools


class MailMail(models.Model):
    _inherit = 'mail.mail'

    def _send(self, *args, **kwargs):
        """Fetch the tracked survey links of the sent mailings once per batch."""
        survey_mailings = self.mailing_id.filtered(lambda mailing: '/survey/start/' in (mailing.body_html or ''))
        if not survey_mailings:
            return super()._send(*args, **kwargs)
        survey_codes = self.env['link.tracker.code'].sudo().search([
            ('link_id.mass_mailing_id', 'in', survey_mailings.ids),
            ('link_id.url', 'like', '/survey/start/'),
        ]).mapped('code')
        return super(MailMail, self.with_context(mailing_survey_codes=survey_codes))._send(*args, **kwargs)

    def _prepare_outgoing_body(self):
        """Add the recipient token to the tracked survey links, so that the survey can
        identify the recipient."""
        body = super()._prepare_outgoing_body()
        trace = self.mailing_trace_ids[:1]
        survey_codes = self.env.context.get('mailing_survey_codes')
        if not body or not survey_codes or not trace.email:
            return body
        survey_paths = {f'/r/{code}/m/{trace.id}' for code in survey_codes}
        token = self.mailing_id._generate_mailing_survey_token(trace.id)
        Wrapper = body.__class__
        for href, url in set(re.findall(tools.mail.URL_REGEX, body)):
            if any(url.endswith(path) for path in survey_paths):
                new_href = href.replace(url, f'{url}?mailing_trace_id={trace.id}&mailing_trace_hash={token}')
                body = body.replace(Wrapper(href), Wrapper(new_href))
        return body
