# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ProductSupplierinfo(models.Model):
    _name = 'product.supplierinfo'
    _description = "Supplier Pricelist"
    _order = 'sequence, min_qty DESC, price, id'
    _rec_name = 'partner_id'

    partner_id = fields.Many2one(
        'res.partner', 'Vendor',
        ondelete='cascade', required=True,
        check_company=True)
    product_name = fields.Char(
        'Vendor Product Name',
        help="This vendor's product name will be used when printing a request for quotation. Keep empty to use the internal one.")
    product_code = fields.Char(
        'Vendor Product Code',
        help="This vendor's product code will be used when printing a request for quotation. Keep empty to use the internal one.")
    sequence = fields.Integer(
        'Sequence', default=1, help="Assigns the priority to the list of product vendor.")
    uom_id = fields.Many2one(
        'uom.uom', 'Unit', compute='_compute_uom_id', store=True, readonly=False, required=True, precompute=True)
    min_qty = fields.Float(
        'Quantity', default=1.0, required=True, digits="Product Unit",
        help="The quantity to purchase from this vendor to benefit from the unit price. If a vendor unit is set, quantity should be specified in this unit, otherwise it should be specified in the default unit of the product.")
    price = fields.Float(
        'Unit Price', min_display_digits='Product Price', default=0.0, help="The price to purchase a product")
    price_discounted = fields.Float('Discounted Price', compute='_compute_price_discounted')
    company_id = fields.Many2one(
        'res.company', 'Company',
        default=lambda self: self.env.company.id, index=1)
    currency_id = fields.Many2one(
        'res.currency', 'Currency',
        default=lambda self: self.env.company.currency_id.id,
        required=True)
    date_start = fields.Date('Start Date', help="Start date for this vendor price")
    date_end = fields.Date('End Date', help="End date for this vendor price")
    is_valid = fields.Boolean('Valid', compute='_compute_is_valid')
    product_id = fields.Many2one(
        'product.product', 'Product Variant', check_company=True,
        ui_domain="[('product_tmpl_id', '=', product_tmpl_id)] if product_tmpl_id else []",
        compute='_compute_product_id', store=True, readonly=False, precompute=True,
        help="If not set, the vendor price will apply to all variants of this product.")
    product_tmpl_id = fields.Many2one(
        'product.template', 'Product Template', check_company=True, compute='_compute_product_tmpl_id', precompute=True,
        store=True, readonly=False, required=True, index=True, ondelete='cascade')
    product_variant_count = fields.Integer('Variant Count', related='product_tmpl_id.product_variant_count')
    delay = fields.Integer(
        'Lead Time', default=1, required=True,
        help="Lead time in days between the confirmation of the purchase order and the receipt of the products in your warehouse. Used by the scheduler for automatic computation of the purchase order planning.")
    discount = fields.Float(
        string="Discount (%)",
        digits='Discount',
        readonly=False)

    @api.depends('product_id', 'product_tmpl_id')
    def _compute_uom_id(self):
        for rec in self:
            if not rec.uom_id:
                rec.uom_id = rec.product_id.uom_id if rec.product_id else rec.product_tmpl_id.uom_id

    @api.depends('product_id', 'product_tmpl_id')
    def _compute_price(self):
        for rec in self:
            rec.price = rec.product_id.standard_price if rec.product_id else rec.product_tmpl_id.standard_price if rec.product_tmpl_id else 0.0

    @api.depends('discount', 'price')
    def _compute_price_discounted(self):
        for rec in self:
            product_uom = (rec.product_id or rec.product_tmpl_id).uom_id
            rec.price_discounted = rec.uom_id._compute_price(rec.price, product_uom) * (1 - rec.discount / 100)

    @api.depends('product_id')
    def _compute_product_tmpl_id(self):
        for rec in self:
            if rec.product_id:
                rec.product_tmpl_id = rec.product_id.product_tmpl_id

    @api.depends('product_id', 'product_tmpl_id', 'product_variant_count')
    def _compute_product_id(self):
        for rec in self:
            if self.env.get('default_product_id'):
                rec.product_id = self.env.get('default_product_id')

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        """Clear product variant if it no longer matches the product template."""
        if self.product_id and self.product_id not in self.product_tmpl_id.product_variant_ids:
            self.product_id = False

    @api.depends('date_start', 'date_end')
    def _compute_is_valid(self):
        today = fields.Date.context_today(self)
        for supplierinfo in self:
            supplierinfo.is_valid = (
                (not supplierinfo.date_start or supplierinfo.date_start <= today)
                and (not supplierinfo.date_end or supplierinfo.date_end >= today)
            )

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        invalid_suppliers = self.filtered(lambda r: r.date_end and r.date_start and r.date_end < r.date_start)
        if invalid_suppliers:
            raise ValidationError(_(
                "End date can't be earlier than the start date. Please check dates for vendor pricelist: %s", ', '.join(invalid_suppliers.mapped('partner_id.name'))
            ))

    def _get_seller_info(self):
        if not self:
            return {}
        self.ensure_one()
        return {
            'supplierinfo': self,
            'partner_id': self.partner_id,
            'price': self.price,
            'discount': self.discount,
            'price_discounted': self.price_discounted,
            'currency_id': self.currency_id,
            'uom_id': self.uom_id,
            'min_qty': self.min_qty,
            'delay': self.delay,
        }

    @api.model
    def get_import_templates(self):
        return [{
            'label': _('Template for Vendor Pricelists'),
            'template': '/product/static/xls/product_supplierinfo.xls'
        }]

    def _sanitize_vals(self, vals):
        """Sanitize vals to sync product variant & template on read/write."""
        # add product's product_tmpl_id if none present in vals
        if  vals.get('product_id') and not vals.get('product_tmpl_id'):
            product = self.env['product.product'].browse(vals['product_id'])
            vals['product_tmpl_id'] = product.product_tmpl_id.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._sanitize_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        self._sanitize_vals(vals)
        return super().write(vals)

    def _get_filtered_suppliers(self, company_id, product_id, params=False):
        return self.filtered(lambda s:
                             (not s.company_id or s.company_id.id == company_id.id)
                             and (s.partner_id.sudo().active
                                  and (not s.product_id
                                       or s.product_id == product_id))
                             and (not params
                                  or not params.get('partner_id')
                                  or s.partner_id == params.get('partner_id')))
