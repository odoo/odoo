# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.http import request, route
from odoo.addons.mail.controllers import thread


class ThreadController(thread.ThreadController):
    @route()
    def mail_message_post(self, thread_model, thread_id, post_data, context=None, **kwargs):
        if selected_answer_id := kwargs.pop("selected_answer_id", None):
            request.update_context(selected_answer_id=selected_answer_id)
        return super().mail_message_post(thread_model, thread_id, post_data, context, **kwargs)

    @classmethod
    def _get_deleted_by_name(cls, message):
        # as for the operator name shown to the visitor, use the livechat username if any
        if message.channel_id.channel_type == "livechat":
            return request.env.user.livechat_username or super()._get_deleted_by_name(message)
        return super()._get_deleted_by_name(message)
