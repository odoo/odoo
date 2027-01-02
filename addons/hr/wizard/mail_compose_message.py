# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.exceptions import UserError


class MailComposeMessage(models.TransientModel):
    _inherit = 'mail.compose.message'

    def _is_personal_info_review(self):
        """Whether the composer sends the personal information review request.

        See ``hr.employee.action_request_personal_info_review``.
        """
        self.ensure_one()
        return self.model == 'hr.employee' and self.template_id == self.env.ref('hr.mail_template_personal_info_review', raise_if_not_found=False)

    def action_schedule_message(self):
        """Refuse to schedule the review request: the scheduled message would be posted without
        the forced e-mail of :meth:`_action_send_mail_comment`."""
        if any(composer._is_personal_info_review() for composer in self):
            raise UserError(self.env._("The personal information review request cannot be scheduled. Send it now."))
        return super().action_schedule_message()

    def _action_send_mail_comment(self, res_ids):
        """Send the personal information review request by e-mail, even to the employees notified in Odoo.

        See ``hr.employee.action_request_personal_info_review``.
        """
        if not self._is_personal_info_review():
            return super()._action_send_mail_comment(res_ids)
        return super(MailComposeMessage, self.with_context(hr_notify_force_email=True))._action_send_mail_comment(res_ids)
