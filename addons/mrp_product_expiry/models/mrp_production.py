# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta
from odoo import models, _


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    def write(self, vals):
        res = super().write(vals)
        if 'date_finished' in vals:
            self.filtered(lambda p: p.state == 'done')._update_produced_lots_dates()
        return res

    def _update_produced_lots_dates(self):
        for production in self:
            for lot in production.move_finished_ids.move_line_ids.lot_id.filtered(lambda l: not l.production_date):
                lot.production_date = production.date_finished
                if lot.use_expiration_date:
                    expiration_date = production.date_finished + timedelta(days=lot.product_id.expiration_time)
                    time_delta = lot.expiration_date and expiration_date - lot.expiration_date
                    lot.expiration_date = expiration_date
                    lot._sync_related_dates(time_delta)

    def pre_button_mark_done(self):
        confirm_expired_lots = self._check_expired_lots()
        if confirm_expired_lots:
            return confirm_expired_lots
        return super().pre_button_mark_done()

    def _check_expired_lots(self):
        # We use the 'skip_expired' context key to avoid to make the check when
        # user already confirmed the wizard about using expired lots.
        if self.env.context.get('skip_expired'):
            return False
        expired_lot_ids = self.move_raw_ids.move_line_ids.filtered(lambda ml: ml.lot_id.product_expiry_alert).lot_id.ids
        if expired_lot_ids:
            return {
                'name': _('Confirmation'),
                'type': 'ir.actions.act_window',
                'res_model': 'expiry.picking.confirmation',
                'view_mode': 'form',
                'views': [(False, 'form')],
                'target': 'new',
                'context': self._get_expired_context(expired_lot_ids),
            }

    def _get_expired_context(self, expired_lot_ids):
        context = dict(self.env.context)
        context.update({
            'default_lot_ids': [(6, 0, expired_lot_ids)],
            'default_production_ids': self.ids,
        })
        return context
