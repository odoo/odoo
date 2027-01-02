# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.
import datetime

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ProductProduct(models.Model):
    _inherit = "product.product"

    def _compute_quantities_dict(self, lot_id, owner_id, package_id, from_date=False, to_date=False):
        return super(ProductProduct, self.with_context(with_expiration=datetime.date.today()))._compute_quantities_dict(lot_id, owner_id, package_id, from_date, to_date)

    free_qty = fields.Float(help="Available quantity (computed as Quantity On Hand "
             "- reserved quantity - quantity to remove)\n"
             "In a context with a single Stock Location, this includes "
             "goods stored in this location, or any of its children.\n"
             "In a context with a single Warehouse, this includes "
             "goods stored in the Stock Location of this Warehouse, or any "
             "of its children.\n"
             "Otherwise, this includes goods stored in any Stock Location "
             "with 'internal' type.")

    virtual_available = fields.Float(help="Forecast quantity (computed as Quantity On Hand "
             "- Outgoing + Incoming - Quantity to Remove)\n"
             "In a context with a single Stock Location, this includes "
             "goods stored in this location, or any of its children.\n"
             "In a context with a single Warehouse, this includes "
             "goods stored in the Stock Location of this Warehouse, or any "
             "of its children.\n"
             "Otherwise, this includes goods stored in any Stock Location "
             "with 'internal' type.")


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    use_expiration_date = fields.Boolean(string='Use Expiration Date',
        help='When this box is ticked, you have the possibility to specify dates to manage'
        ' product expiration, on the product and on the corresponding lot/serial numbers')
    expiration_time = fields.Integer(string='Expiration Date',
        help='Number of days after the receipt of the products (from the vendor'
        ' or in stock after production) after which the goods may become dangerous'
        ' and must not be consumed. It will be computed on the lot/serial number.')
    use_time = fields.Integer(string='Best Before Date',
        help='Number of days before the Expiration Date after which the goods starts'
        ' deteriorating, without being dangerous yet. It will be computed on the lot/serial number.')
    removal_time = fields.Integer(string='Removal Date',
        help='Number of days before the Expiration Date after which the goods'
        ' should be removed from the stock and not be counted in the Fresh On Hand Stock anymore.'
        'It will be computed on the lot/serial number.')
    alert_time = fields.Integer(string='Alert Date',
        help='Number of days before the Expiration Date after which an alert should be'
        ' raised on the lot/serial number. It will be computed on the lot/serial number.')

    def write(self, vals):
        if 'tracking' in vals and not vals['tracking']:
            vals['use_expiration_date'] = False
        return super().write(vals)

    @api.constrains('expiration_time', 'use_time', 'removal_time', 'alert_time')
    def _check_expiration_times(self):
        today = fields.Datetime.today()
        for template in self:
            try:
                expiration_date = today + datetime.timedelta(days=template.expiration_time)
                other_days = (template.use_time, template.removal_time, template.alert_time)
                expiration_date - datetime.timedelta(days=max(other_days))
                expiration_date - datetime.timedelta(days=min(other_days))
            except OverflowError:
                raise ValidationError(self.env._("The expiration days are out of range."))
