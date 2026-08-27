# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class PosSelfOrderOtp(models.Model):
    _inherit = 'pos_self_order_loyalty.otp'

    def _deliver_code(self, code, pos_config):
        # Not instead of the other channels: with "WhatsApp Enabled" too, the code is also
        # sent by WhatsApp (see pos_self_order_loyalty_whatsapp)
        super()._deliver_code(code, pos_config)
        if self._is_email(self.identifier) or not pos_config.module_pos_sms:
            return
        template = self.env.ref('pos_self_order_loyalty_sms.sms_template_self_otp').sudo()
        body = template.with_context(
            otp_code=code,
            validity_minutes=self._get_validity_minutes(),
        )._render_field('body', self.ids, compute_lang=True)[self.id]
        self.env['sms.sms'].sudo().create({'number': self.identifier, 'body': body}).send()
