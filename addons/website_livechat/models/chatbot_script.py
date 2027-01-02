# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class ChatbotScript(models.Model):
    _inherit = 'chatbot.script'

    redirect_record_warning = fields.Text(compute='_compute_redirect_record_warning')

    @api.depends("script_step_ids.answer_ids.redirect_record_ref")
    @api.depends_context("website_id", "host_id")
    def _compute_redirect_record_warning(self):
        for script in self:
            script.redirect_record_warning = "\n".join(
                f"- {answer.display_name}: {warning}"
                for answer in script.script_step_ids.answer_ids
                if (warning := answer._get_redirect_record_warning())
            )

    def action_test_script(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_url',
            'url': '/chatbot/%s/test' % self.id,
            'target': 'new',
        }
