# Part of Odoo. See LICENSE file for full copyright and licensing details.

import werkzeug.exceptions

from odoo import models
from odoo.http import request


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _pre_dispatch(cls, rule, args):
        # Must run before super(): its canonical-slug redirect would otherwise
        # send the visitor to the answer's own URL first (extra hop).
        if redirect_url := cls._get_forum_answer_redirect_url(rule, args):
            werkzeug.exceptions.abort(request.redirect(redirect_url, code=301))
        super()._pre_dispatch(rule, args)

    @classmethod
    def _get_forum_answer_redirect_url(cls, rule, args):
        """ Answers have no page of their own: return the URL of their question
        page (anchored on the answer), in the visitor's language, or None when
        the request is not a readable answer served by the question route. """
        if request.httprequest.method not in ('GET', 'HEAD'):
            return None
        if rule.rule != '/forum/<model("forum.forum"):forum>/<model("forum.post"):question>':
            return None

        # Done by super() too, but needed now for the slugs and the URL prefix
        # to be in the visitor's language (converted args also hold a
        # placeholder uid until then).
        request.update_context(lang=request.lang.code)
        answer = args['question'].with_env(request.env)
        if not (answer.exists() and answer.has_access('read') and answer.parent_id):
            return None
        question = answer.parent_id
        if not (
            question.has_access('read')
            and question.forum_id.can_access_from_current_website()
        ):
            return None
        return request.env['ir.http']._url_for(answer.website_url)
