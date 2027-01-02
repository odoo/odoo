# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class ResUsers(models.Model):
    _inherit = 'res.users'

    def get_website_meta(self):
        return self.partner_id.get_website_meta()

    def get_website_meta_i18n_value(self, field_name, lang_code):
        return self.partner_id.get_website_meta_i18n_value(field_name, lang_code)

    def _get_lcp_image_hints(self, default_image=False):
        return self.partner_id._get_lcp_image_hints(default_image)
