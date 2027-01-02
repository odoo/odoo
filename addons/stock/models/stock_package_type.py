# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class StockPackageType(models.Model):
    _name = 'stock.package.type'
    _description = "Stock package type"
    _order = "sequence, id"

    def _get_default_length_uom(self):
        return self.env['product.template']._get_length_uom_name_from_ir_config_parameter()

    def _get_default_weight_uom(self):
        return self.env['product.template']._get_weight_uom_name_from_ir_config_parameter()

    name = fields.Char('Package Type', required=True)
    sequence = fields.Integer('Sequence', default=1, help="The first in the sequence is the default one.")
    sequence_id = fields.Many2one('ir.sequence', 'Reference Sequence', check_company=True, copy=False)
    sequence_code = fields.Char('Sequence Prefix', related="sequence_id.code", readonly=False)
    height = fields.Float('Height', help="Packaging Height")
    width = fields.Float('Width', help="Packaging Width")
    packaging_length = fields.Float('Length', help="Packaging Length")
    base_weight = fields.Float(string='Weight', help='Weight of the package type')
    max_weight = fields.Float('Max Weight', help='Maximum weight shippable in this packaging')
    barcode = fields.Char('Barcode', copy=False)
    weight_uom_name = fields.Char(string='Weight unit of measure label', compute='_compute_weight_uom_name', default=_get_default_weight_uom)
    length_uom_name = fields.Char(string='Length unit of measure label', compute='_compute_length_uom_name', default=_get_default_length_uom)
    company_id = fields.Many2one('res.company', 'Company', index=True)
    package_use = fields.Selection([
        ('disposable', 'Disposable'),
        ('reusable', 'Reusable (totes)'),
        ], string='Package Use', default='disposable', required=True,
        help="""Reusable packages are used for batch picking and emptied afterwards to be reused. In the barcode application, scanning a reusable package will add the products in this package.
        Disposable packages aren't reused, when scanning a disposable package in the barcode application, the contained products are added to the transfer.""")
    has_quants = fields.Boolean('Has Contents', compute='_compute_has_quants')
    storage_category_capacity_ids = fields.One2many('stock.storage.category.capacity', 'package_type_id', 'Storage Category Capacity', copy=True)
    route_ids = fields.Many2many('stock.route', string='Routes', domain=[('package_type_selectable', '=', True)])

    _barcode_uniq = models.Constraint(
        'unique(barcode)',
        'A barcode can only be assigned to one package type!',
    )
    _positive_height = models.Constraint(
        'CHECK(height>=0.0)',
        'Height must be positive',
    )
    _positive_width = models.Constraint(
        'CHECK(width>=0.0)',
        'Width must be positive',
    )
    _positive_length = models.Constraint(
        'CHECK(packaging_length>=0.0)',
        'Length must be positive',
    )
    _positive_max_weight = models.Constraint(
        'CHECK(max_weight>=0.0)',
        'Max Weight must be positive',
    )

    @api.depends('name', 'packaging_length', 'width', 'height')
    @api.depends_context('formatted_display_name')
    def _compute_display_name(self):
        packages_to_process_ids = []
        for package in self:
            if package.env.context.get('formatted_display_name') and package.packaging_length and package.width and package.height:
                package.display_name = f"{package.name}\t--{package.packaging_length} x {package.width} x {package.height}--"
            else:
                packages_to_process_ids.append(package.id)
        if packages_to_process_ids:
            super(StockPackageType, self.env['stock.package.type'].browse(packages_to_process_ids))._compute_display_name()

    def _compute_has_quants(self):
        pack_type_quants = dict(self.env['stock.package']._read_group(
            domain=[('quant_ids', '!=', False), ('package_type_id', 'in', self.ids)], groupby=['package_type_id'], aggregates=['__count']))

        for package_type in self:
            package_type.has_quants = pack_type_quants.get(package_type, 0) > 0

    def _compute_length_uom_name(self):
        for package_type in self:
            package_type.length_uom_name = self.env['product.template']._get_length_uom_name_from_ir_config_parameter()

    def _compute_weight_uom_name(self):
        for package_type in self:
            package_type.weight_uom_name = self.env['product.template']._get_weight_uom_name_from_ir_config_parameter()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('sequence_id') and vals.get('sequence_code'):
                sequence_code = vals.pop('sequence_code')
                vals['sequence_id'] = self.env['ir.sequence'].sudo().create({
                    'name': self.env._('Package Type Sequence %(code)s', code=sequence_code),
                    'code': sequence_code,
                    'prefix': sequence_code,
                    'padding': 7,
                    'company_id': vals.get('company_id'),
                }).id
        return super().create(vals_list)

    def write(self, vals):
        seq_vals = {}
        if 'sequence_code' in vals:
            sequence_code = seq_vals['code'] = vals.pop('sequence_code')
            seq_vals['name'] = self.env._('Package Type Sequence %(code)s', code=sequence_code)
            seq_vals['prefix'] = sequence_code
        if 'company_id' in vals:
            seq_vals['company_id'] = vals['company_id']
        if seq_vals:
            seq_to_todo_ids = set()
            for package_type in self:
                if not package_type.sequence_id:
                    sequence = self.env['ir.sequence'].sudo().create({
                        **seq_vals,
                        'padding': 7,
                        'company_id': seq_vals.get('company_id', package_type.company_id.id),
                    })
                    package_type.sequence_id = sequence
                else:
                    seq_to_todo_ids.add(package_type.sequence_id.id)
            if seq_to_todo_ids:
                self.env['ir.sequence'].browse(list(seq_to_todo_ids)).sudo().write(seq_vals)
        return super().write(vals)

    def _get_volume(self):
        """ Volume of one package of this type, in the unit of the product volumes (m³ or ft³). """
        self.ensure_one()
        volume_uom = self.env['product.template']._get_volume_uom_id_from_ir_config_parameter()
        volume_factor = 1e-9 if volume_uom == self.env.ref('uom.product_uom_cubic_meter', raise_if_not_found=False) else 1.0
        return self.packaging_length * self.width * self.height * volume_factor

    def _get_next_name_by_sequence(self):
        if len(self) == 1 and self.sequence_id:
            return self.sequence_id.next_by_id()
        return self.env['ir.sequence'].next_by_code('stock.package')
