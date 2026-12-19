# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.survey.controllers.main import Survey
from odoo.http import request
from odoo.tools import consteq


class SurveySurveyController(Survey):

    def _extract_answer_additional_vals(self, post):
        # Override
        additional_values = super()._extract_answer_additional_vals(post)
        model, _, mailing_id = post.get('utm_reference', '').partition(',')
        mailing = request.env['mailing.mailing'].sudo().browse(
            int(mailing_id) if model == 'mailing.mailing' and mailing_id.isdigit() else []
        ).exists()
        values = {**additional_values, 'mass_mailing_id': mailing.id}
        if trace := self._get_signed_trace(mailing, post.get('mailing_trace_id', ''), post.get('mailing_trace_hash')):
            values['email'] = trace.email
            if trace.model in request.env:
                recipient = request.env[trace.model].sudo().browse(trace.res_id).exists()
                customer = recipient._mail_get_customer() if recipient else request.env['res.partner']
                values['nickname'] = customer.name or (recipient.name if 'name' in recipient._fields else False)
        return values

    def _get_signed_trace(self, mailing, trace_id, token):
        """Return the mailing trace of the public recipient if the token is valid, an empty recordset otherwise."""
        Trace = request.env['mailing.trace']
        if not mailing or not token or not trace_id.isdigit() or not request.env.user._is_public():
            return Trace
        trace = Trace.sudo().browse(int(trace_id)).exists()
        if (trace.mass_mailing_id != mailing or not trace.email
                or not consteq(mailing._generate_mailing_survey_token(trace.id), token)):
            return Trace
        return trace

    def _prepare_retry_additional_values(self, answer):
        # Override
        return {
            **super()._prepare_retry_additional_values(answer),
            'mass_mailing_id': answer.mass_mailing_id.id,
        }
