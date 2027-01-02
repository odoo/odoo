from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class Voyage(models.Model):
    _inherit = 'mg.voyage'

    mg_bunker_capture_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if ('default_mg_bunker_capture_revision' in self.env.context
                or any('mg_bunker_capture_revision' in vals for vals in vals_list)):
            raise AccessError(_('مراجعة ربط الوقود يتحكم بها الخادم.'))
        return super().create(vals_list)

    def _mg_bunker_capture_touch(self):
        self.check_access('read')
        # Narrow elevation updates only a private contention counter. The original
        # actor has already authorized the voyage; no payload is returned elevated.
        for voyage in self:
            elevated = voyage.sudo()
            super(Voyage, elevated).write({'mg_bunker_capture_revision': elevated.mg_bunker_capture_revision + 1})

    def write(self, vals):
        if 'mg_bunker_capture_revision' in vals:
            raise AccessError(_('مراجعة ربط الوقود يتحكم بها الخادم.'))
        if 'vessel_id' in vals:
            self.check_access('write')
            for voyage in self:
                # Existence only, after source authorization; hidden readings must
                # also prevent rebinding a vessel. No hidden record is disclosed.
                if voyage.vessel_id.id != vals['vessel_id'] and self.env['mg.bunker.reading'].sudo().search_count([('voyage_id', '=', voyage.id)], limit=1):
                    raise UserError(_('لا يمكن تغيير سفينة رحلة مرتبطة بقراءات وقود محفوظة.'))
        return super().write(vals)
