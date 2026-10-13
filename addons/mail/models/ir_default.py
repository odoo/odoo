# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, models
from odoo.exceptions import AccessError


class IrDefault(models.Model):
    _inherit = 'ir.default'

    def _check_accessible_field_id(self):
        forbidden_models = {'mail.message', 'mail.notification', 'mail.message.schedule', 'mail.activity'}
        if any(field.model in forbidden_models for field in self.field_id.sudo()):
            raise AccessError(_("You are not allowed to set default values on this model."))
        super()._check_accessible_field_id()
