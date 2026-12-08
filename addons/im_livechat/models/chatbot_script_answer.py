# Part of Odoo. See LICENSE file for full copyright and licensing details.

import textwrap

from odoo import api, models, fields
from odoo.fields import Domain
from odoo.tools.mail import html_to_inner_content
from odoo.addons.mail.tools.discuss import Store


class ChatbotScriptAnswer(models.Model):
    _name = 'chatbot.script.answer'
    _description = 'Chatbot Script Answer'
    _order = 'script_step_id, sequence, id'

    name = fields.Char(string='Answer', required=True, translate=True, copy=True)
    sequence = fields.Integer(string='Sequence', default=1)
    redirect_link = fields.Char('Redirect Link',
        help="The visitor will be redirected to this link upon clicking the option "
             "(note that the script will end if the link is external to the livechat website).")
    script_step_id = fields.Many2one(
        'chatbot.script.step', string='Script Step', required=True, index=True, ondelete='cascade')
    chatbot_script_id = fields.Many2one(related='script_step_id.chatbot_script_id')

    @api.depends('script_step_id')
    @api.depends_context('chatbot_script_answer_display_short_name')
    def _compute_display_name(self):
        if self.env.context.get('chatbot_script_answer_display_short_name'):
            return super()._compute_display_name()

        for answer in self:
            if answer.script_step_id:
                answer_message = html_to_inner_content(answer.script_step_id.message)
                shortened_message = textwrap.shorten(answer_message, width=26, placeholder=" [...]")
                answer.display_name = f"{shortened_message} → {answer.name}"
            else:
                answer.display_name = answer.name

    @api.model
    def _search_display_name(self, operator, value):
        """Search the records whose name or step message are matching the ``name`` pattern."""
        if value and operator == 'ilike':
            # search on both name OR step's message (combined with passed args)
            return Domain('name', operator, value) | Domain('script_step_id.message', operator, value)
        return super()._search_display_name(operator, value)

    def _get_redirect_link(self):
        self.ensure_one()
        return self.redirect_link

    def _store_script_answer_fields(self, res: Store.FieldList):
        res.extend(["name"])
        res.attr("redirect_link", lambda answer: answer._get_redirect_link(), version=False)
