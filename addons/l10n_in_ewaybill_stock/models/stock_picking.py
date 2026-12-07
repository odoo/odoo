# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    l10n_in_ewaybill_ids = fields.One2many('l10n.in.ewaybill', 'picking_id', string="Ewaybill")
    l10n_in_ewaybill_name = fields.Char(
        "Indian Ewaybill Number",
        compute='_compute_l10n_in_ewaybill_details'
    )
    l10n_in_ewaybill_feature_enabled = fields.Boolean(related='company_id.l10n_in_ewaybill_feature')

    def _get_l10n_in_ewaybill_form_action(self):
        return self.env.ref('l10n_in_ewaybill.l10n_in_ewaybill_form_action')._get_action_dict()

    def _get_default_l10n_in_ewaybill_type(self):
        type_xml_trailing_id = (
            'type_delivery_challan_sub_sales_return'
            if self.picking_type_code == 'incoming'
            else 'type_delivery_challan_sub_others'
        )
        return self.env.ref(f'l10n_in_ewaybill_stock.{type_xml_trailing_id}').id

    def action_l10n_in_ewaybill_create(self):
        self.ensure_one()
        if product_with_no_hsn := self.move_ids.mapped('product_id').filtered(lambda p: not p.l10n_in_hsn_code):
            raise UserError(
                _("Please set HSN code in below products: \n%s", '\n'.join(product_with_no_hsn.mapped('name'))))
        if self.l10n_in_ewaybill_ids:
            raise UserError(_("Ewaybill already created for this picking."))
        action = self._get_l10n_in_ewaybill_form_action()
        ewaybill = self.env['l10n.in.ewaybill'].create({
            'picking_id': self.id,
            'type_id': self._get_default_l10n_in_ewaybill_type(),
        })
        action['res_id'] = ewaybill.id
        return action

    def action_open_l10n_in_ewaybill(self):
        self.ensure_one()
        action = self._get_l10n_in_ewaybill_form_action()
        action['res_id'] = self.l10n_in_ewaybill_ids and self.l10n_in_ewaybill_ids[0].id
        return action

    @api.depends('l10n_in_ewaybill_ids.applicability', 'l10n_in_ewaybill_ids.state', 'l10n_in_ewaybill_ids.name')
    def _compute_l10n_in_ewaybill_details(self):
        for picking in self:
            ewaybill = picking.l10n_in_ewaybill_ids and picking.l10n_in_ewaybill_ids[0]
            if (
                picking.country_code == 'IN'
                and (ewaybill.applicability == 'challan' or ewaybill.state in ('generated', 'extended'))
            ):
                picking.l10n_in_ewaybill_name = ewaybill.name
            else:
                picking.l10n_in_ewaybill_name = False

    @api.ondelete(at_uninstall=False)
    def _unlink_l10n_in_ewaybill_picking(self):
        if pickings := self.filtered(lambda p: p.l10n_in_ewaybill_ids.filtered(lambda e: e.state in ('generated', 'extended'))):
            raise UserError(_(
                "This documents (%s) cannot be deleted since it already has a generated E-waybill.",
                ", ".join(pickings.mapped('name'))
            ))
        self.l10n_in_ewaybill_ids.unlink()
