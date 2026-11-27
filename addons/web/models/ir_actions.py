# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class IrActionsAct_Window(models.Model):
    _inherit = 'ir.actions.act_window'

    hub_view_id = fields.Many2one(
        'ir.ui.view', string='Hub View', ui_domain="[('type', '=', 'hub'), ('model', '=', res_model)]",
        ondelete='set null',
        help="Hub shown for the records displayed by this action: its buttons are shown as tabs "
             "above the views of the actions opened for one of them. Without hub view, they "
             "have no hub.",
    )

    @api.constrains('hub_view_id', 'res_model')
    def _check_hub_view_id(self):
        for action in self:
            hub_view = action.hub_view_id
            if hub_view and (hub_view.type != 'hub' or hub_view.model != action.res_model):
                raise ValidationError(self.env._(
                    'The hub view of action “%(action)s” must be a hub view on model %(model)s.',
                    action=action.name, model=action.res_model,
                ))

    def _get_readable_fields(self):
        return super()._get_readable_fields() | {'hub_view_id'}
