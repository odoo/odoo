# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.exceptions import UserError


class WebsiteSearchableMixin(models.AbstractModel):
    _inherit = 'website.searchable.mixin'

    @api.ondelete(at_uninstall=False)
    def _unlink_except_chatbot_redirect(self):
        if not (answers := self._get_chatbot_redirect_answers()):
            return
        # Don't block when user confirmed deletion, or from module uninstall
        # (the confirmation only counts if the dialog could show the answers to the user)
        confirmed = (
            self.env.context.get('website_url_dependencies_confirmed')
            and self.env['chatbot.script.answer'].has_access('read')
        )
        if confirmed or self.env.context.get('force_delete'):
            # sudo - chatbot.script.answer: the user confirmed the deletion (or it is an uninstall),
            # the redirections must be cleared even if they cannot edit the chatbots
            answers.sudo().redirect_record_ref = False
        else:
            raise UserError(self.env._(
                "You cannot delete a record used as redirection by the following chatbot answers:\n%(answers)s",
                answers=self._format_chatbot_redirect_answers(answers),
            ))

    def write(self, vals):
        if 'active' in vals and not vals['active'] and (answers := self._get_chatbot_redirect_answers()):
            raise UserError(self.env._(
                "You cannot archive a record used as redirection by the following chatbot answers:\n%(answers)s",
                answers=self._format_chatbot_redirect_answers(answers),
            ))
        if 'is_published' in vals and not vals['is_published'] and (answers := self._get_chatbot_redirect_answers()):
            raise UserError(self.env._(
                "You cannot unpublish a record used as redirection by the following chatbot answers:\n%(answers)s",
                answers=self._format_chatbot_redirect_answers(answers),
            ))
        return super().write(vals)

    def _get_chatbot_redirect_answers(self):
        # sudo - chatbot.script.answer: any user deleting, archiving or unpublishing a record must
        # know if it is used by a chatbot.
        return self.env['chatbot.script.answer'].sudo().search([
            ('redirect_record_ref', 'in', [f'{record._name},{record.id}' for record in self]),
        ]).sudo(False)

    def _format_chatbot_redirect_answers(self, answers):
        # sudo - chatbot.script.answer: blocked users must know which answers block them
        return "\n".join(
            self.env._(
                "- %(chatbot)s: %(answer)s",
                chatbot=answer.sudo().chatbot_script_id.title,
                answer=answer.sudo().display_name,
            )
            for answer in answers
        )
