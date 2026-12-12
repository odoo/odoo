# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request

from odoo.addons.portal.controllers import mail


class MailController(mail.MailController):

    @classmethod
    def _redirect_to_record(cls, model, res_id, access_token=None, **kwargs):
        # let forum.post._get_visitor_website_url build the URL in the
        # language the visitor browses the website in
        if model == 'forum.post':
            request.update_context(frontend_lang=request.cookies.get('frontend_lang') or '')
        return super()._redirect_to_record(model, res_id, access_token=access_token, **kwargs)
