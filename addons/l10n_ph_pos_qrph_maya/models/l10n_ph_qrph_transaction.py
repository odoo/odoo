# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class L10n_PhQrphTransaction(models.Model):
    _inherit = 'l10n_ph.qrph.transaction'

    # An order is only stored once it is paid, but transactions are generated while it is still
    # being keyed in: the uuid is what ties them to it until it exists.
    pos_order_uuid = fields.Char(string="Order UUID", readonly=True, index='btree_not_null')
    pos_order_id = fields.Many2one('pos.order', string="POS Order", index='btree_not_null', readonly=True)

    def _get_record(self):
        return self.pos_order_id or super()._get_record()

    @api.model
    def _get_record_vals(self, res_model, res_id, res_uuid=None):
        if res_model == 'pos.order':
            # sudo: the cashier or the kiosk generating the transaction may not read the orders.
            order = self.env['pos.order'].sudo().search([('uuid', '=', res_uuid)], limit=1)
            return {'pos_order_id': order.id, 'pos_order_uuid': res_uuid}
        return super()._get_record_vals(res_model, res_id, res_uuid)

    @api.model
    def _get_latest_transaction(self, model, model_id, company_id, model_uuid=None):
        if model == 'pos.order':
            if not model_uuid:
                return self.browse()
            return self.search([
                ('pos_order_uuid', '=', model_uuid),
                ('company_id', '=', company_id),
            ], limit=1)
        return super()._get_latest_transaction(model, model_id, company_id, model_uuid)
