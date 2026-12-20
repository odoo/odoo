from math import isfinite

from psycopg2.errors import UniqueViolation

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


_HEADER_FIELDS = {
    'mg_loading_picking_id', 'mg_loading_sale_id', 'mg_loading_warehouse_id',
    'mg_loading_address', 'mg_ship_to_id', 'mg_ship_to_address',
    'mg_origin_zone_id', 'mg_destination_zone_id', 'mg_zone_tariff_id', 'mg_pricing_date',
    'mg_predeparture_source', 'mg_trip_fare_id',
}


def _check_input(env, vals_list, forbidden):
    if (any(forbidden.intersection(vals) for vals in vals_list)
            or any('default_' + key in env.context for key in forbidden)):
        raise AccessError(_('تُستخرج هذه الحقول من إذن الإخراج المعتمد فقط.'))


def _clean_context(records):
    return records.with_context({k: v for k, v in records.env.context.items()
                                 if not k.startswith('default_')})


class ResCompany(models.Model):
    _inherit = 'res.company'

    mg_address_transport_enabled = fields.Boolean(
        string='استخدام عنوان المخزن والتسليم لطلبات النقل البرّي الجديدة',
        default=False,
    )

    mg_predeparture_loading = fields.Boolean(
        string='استخدام إذن التجهيز الداخلي قبل التسليم',
        default=False,
        help='خيار لشركات النقل حسب العناوين؛ لا يغير إعداد أي مستودع أو حالة تسليم العميل.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.user.has_group('base.group_system'):
            _check_input(self.env, vals_list, {'mg_address_transport_enabled', 'mg_predeparture_loading'})
        return super().create(vals_list)

    def write(self, values):
        if ({'mg_address_transport_enabled', 'mg_predeparture_loading'}.intersection(values)
                and not self.env.user.has_group('base.group_system')):
            raise AccessError(_('تفعيل سياسة النقل حسب العنوان من صلاحيات مدير النظام.'))
        return super().write(values)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_mg_request_land_transport(self):
        self.ensure_one()
        self._mg_check_dispatch_source()
        legacy = self.env['mg.transport.order'].search([('mg_sale_order_id', '=', self.id)], limit=1)
        if legacy:
            return legacy._mg_open_transport()
        if not self.company_id.mg_address_transport_enabled:
            return super().action_mg_request_land_transport()
        if not self.env.user.has_group('stock.group_stock_user'):
            raise AccessError(_('يتطلب إنشاء مسودة حسب العناوين صلاحية المخزون.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('مسودة نقل بري من مستند مخزني'),
            'res_model': 'mg.address.transport.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_sale_order_id': self.id},
        }


class TransportOrder(models.Model):
    _inherit = 'mg.transport.order'

    route_id = fields.Many2one(required=False)
    mg_loading_picking_id = fields.Many2one('stock.picking', string='المستند المخزني المصدر',
        check_company=True, ondelete='restrict', index=True, readonly=True, copy=False)
    mg_loading_sale_id = fields.Many2one('sale.order', string='أمر البيع المرجعي',
        check_company=True, ondelete='restrict', readonly=True, copy=False)
    mg_loading_warehouse_id = fields.Many2one('stock.warehouse', string='مخزن التحميل الفعلي',
        check_company=True, ondelete='restrict', readonly=True, copy=False)
    mg_loading_address = fields.Text(string='عنوان مخزن التحميل عند الإنشاء', readonly=True, copy=False)
    mg_ship_to_id = fields.Many2one('res.partner', string='جهة التسليم',
        check_company=True, ondelete='restrict', readonly=True, copy=False)
    mg_ship_to_address = fields.Text(string='عنوان تسليم العميل عند الإنشاء', readonly=True, copy=False)
    mg_origin_zone_id = fields.Many2one('res.country.state', string='منطقة التحميل المثبتة', readonly=True, copy=False, ondelete='restrict')
    mg_destination_zone_id = fields.Many2one('res.country.state', string='منطقة التسليم المثبتة', readonly=True, copy=False, ondelete='restrict')
    mg_zone_tariff_id = fields.Many2one('mg.address.zone.tariff', string='التعرفة المطبقة', readonly=True, copy=False, check_company=True, ondelete='restrict')
    mg_pricing_date = fields.Date(string='تاريخ أساس التسعير', readonly=True, copy=False)
    mg_predeparture_source = fields.Boolean(
        string='مصدر التجهيز قبل التسليم', readonly=True, copy=False,
    )
    mg_trip_fare_id = fields.Many2one(
        'mg.road.trip.fare', string='تقدير أجرة الرحلة', readonly=True, copy=False,
        index=True, check_company=True, ondelete='restrict',
        groups='mg_land_transport.group_transport_manager',
    )

    def _mg_link_trip_fare(self, fare, clear=False):
        return super(TransportOrder, self).write({'mg_trip_fare_id': False if clear else fare.id})

    _loading_unique = models.Constraint('UNIQUE(mg_loading_picking_id)',
        'يوجد أمر نقل لهذا الإذن؛ افتح المسودة المسجلة بدل تكرارها.')

    @api.constrains('route_id', 'mg_loading_picking_id')
    def _check_location_basis(self):
        for order in self:
            if bool(order.route_id) == bool(order.mg_loading_picking_id):
                raise ValidationError(_('يلزم مسار للشحن القديم أو إذن إخراج واحد للشحن حسب العناوين.'))

    @api.model_create_multi
    def create(self, vals_list):
        _check_input(self.env, vals_list, _HEADER_FIELDS)
        orders = super().create(vals_list)
        orders._check_location_basis()
        return orders

    def write(self, vals):
        if _HEADER_FIELDS.intersection(vals):
            raise AccessError(_('لا يمكن تعديل مراجع أو عناوين التحميل المحفوظة.'))
        if {'route_id', 'line_ids', 'partner_id', 'company_id', 'amount', 'currency_id', 'invoice_id'}.intersection(vals):
            if self.filtered('mg_loading_picking_id'):
                raise AccessError(_('لقطة الإذن والعناوين والأصناف ثابتة؛ التسعير غير متاح لهذه المسودة.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _preserve_loading_source(self):
        if self.filtered('mg_loading_picking_id'):
            raise UserError(_('ألغِ المسودة بدل حذفها؛ يبقى ارتباط إذن الإخراج محفوظًا.'))

    def _check_loading_financial_gate(self):
        if self.filtered(lambda order: order.mg_loading_picking_id and not order.mg_zone_tariff_id):
            raise UserError(_('يلزم تطبيق تعرفة صالحة قبل تقديم المسودة للاعتماد.'))

    def _submit_approval(self, *args, **kwargs):
        self._check_loading_financial_gate()
        return super()._submit_approval(*args, **kwargs)

    def action_submit_emergency(self):
        self._check_loading_financial_gate()
        return super().action_submit_emergency()

    def action_approve(self):
        self._check_loading_financial_gate()
        return super().action_approve()

    def _require_approved(self):
        if self.filtered('mg_loading_picking_id'):
            raise UserError(_('تخصيص الرحلة حسب العناوين غير متاح قبل تهيئة التحقق من رخصة السائق.'))
        return super()._require_approved()

    def action_apply_zone_tariff(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('mg_land_transport.group_transport_manager'):
            raise AccessError(_('يلزم دور مدير النقل لتطبيق التعرفة.'))
        self.lock_for_update()
        self.invalidate_recordset(['state', 'mg_zone_tariff_id'])
        if self.state != 'draft' or not self.mg_loading_picking_id:
            raise UserError(_('التسعير متاح لمسودات النقل حسب العناوين فقط.'))
        if self.mg_predeparture_source:
            raise UserError(_('تسعير إذن التجهيز غير متاح قبل اعتماد قاعدة أجرة الرحلة.'))
        if self.mg_zone_tariff_id:
            return True
        if not self.mg_origin_zone_id or not self.mg_destination_zone_id or not self.mg_pricing_date:
            raise ValidationError(_('مناطق العناوين أو تاريخ الإذن غير مثبتة في المسودة.'))
        tariff = self.env['mg.address.zone.tariff'].search([
            ('company_id', '=', self.company_id.id), ('currency_id', '=', self.currency_id.id),
            ('origin_id', '=', self.mg_origin_zone_id.id), ('destination_id', '=', self.mg_destination_zone_id.id),
            ('valid_from', '<=', self.mg_pricing_date), ('valid_until', '>=', self.mg_pricing_date),
            ('basis', '=', 'per_loading'),
        ], limit=2)
        if len(tariff) != 1:
            raise ValidationError(_('تعذر تطبيق التعرفة: لا توجد تعرفة صالحة أو توجد أكثر من تعرفة للفترة والاتجاه والعملة.'))
        return super(TransportOrder, self).write({'amount': tariff.amount, 'mg_zone_tariff_id': tariff.id})

    @api.model
    def _mg_create_from_sale(self, sale, route):
        sale._mg_check_dispatch_source()
        sale.lock_for_update(allow_referencing=True)
        sale.invalidate_recordset(['company_id'])
        if (sale.company_id.mg_address_transport_enabled
                or self.search_count([('mg_loading_sale_id', '=', sale.id)])):
            raise UserError(_('استخدم إذن الإخراج لتجنب تكرار أوامر نقل البيع نفسها.'))
        return super()._mg_create_from_sale(sale, route)

    @api.model
    def _mg_validate_pack_chain(self, move, sale, warehouse):
        frontier = move.move_dest_ids
        visited = move
        customer_moves = self.env['stock.move']
        while frontier:
            frontier.check_access('read')
            visited |= frontier
            live = frontier.filtered(lambda m: m.state != 'cancel')
            if any(m.company_id != sale.company_id or m.product_id != move.product_id for m in live):
                raise ValidationError(_('تحتوي سلسلة التجهيز منتجات أو شركات لا تطابق المستند.'))
            customer_moves |= live.filtered(lambda m: m.location_dest_id.usage == 'customer')
            frontier = live.move_dest_ids - visited
        customer_moves.picking_id.check_access('read')
        if (not customer_moves or any(
                m.state == 'done' or m.sale_line_id.order_id != sale or not m.picking_id
                or m.picking_id.picking_type_id != warehouse.out_type_id
                or m.picking_id.partner_id != sale.partner_shipping_id for m in customer_moves)):
            raise ValidationError(_('يلزم ربط التجهيز بتسليم عميل غير مكتمل لنفس البيع وعنوانه.'))

    @api.model
    def _from_validated_loading(self, sale, picking):
        sale.ensure_one()
        picking.ensure_one()
        sale._mg_check_dispatch_source()
        if not self.env.user.has_group('stock.group_stock_user'):
            raise AccessError(_('يتطلب إنشاء مسودة حسب العناوين صلاحية المخزون.'))
        self.check_access('create')
        picking.check_access('read')
        sale.lock_for_update(allow_referencing=True)
        picking.lock_for_update(allow_referencing=True)
        sale.invalidate_recordset(['state', 'company_id', 'partner_id', 'partner_shipping_id'])
        picking.invalidate_recordset(['state', 'company_id', 'sale_id', 'partner_id'])
        sale._mg_check_dispatch_source()
        if not sale.company_id.mg_address_transport_enabled:
            raise UserError(_('سياسة النقل حسب العناوين غير مفعلة لهذه الشركة.'))
        if picking.company_id != sale.company_id or picking.sale_id != sale:
            raise ValidationError(_('اختر مستندًا مخزنيًا مرتبطًا بأمر البيع والشركة نفسيهما.'))
        if self.search_count([('mg_sale_order_id', '=', sale.id)]):
            raise UserError(_('يوجد أمر نقل سابق مرتبط بهذا البيع. راجعه قبل إنشاء مسودة من الإذن.'))
        prior = self.search([('mg_loading_picking_id', '=', picking.id)], limit=1)
        if prior:
            return prior
        predeparture = sale.company_id.mg_predeparture_loading
        if self.search_count([('mg_loading_sale_id', '=', sale.id),
                              ('mg_predeparture_source', '=', not predeparture)]):
            raise UserError(_('لا تجمع إذن التجهيز وإذن التسليم كمصدرين للنقل لنفس البيع.'))
        if predeparture:
            expected = sale.warehouse_id
            if (not expected or expected.delivery_steps != 'pick_pack_ship'
                    or picking.picking_type_id != expected.pack_type_id
                    or picking.location_id != expected.wh_pack_stock_loc_id
                    or picking.location_dest_id != expected.wh_output_stock_loc_id):
                raise ValidationError(_('اختر إذن تجهيز من منطقة التعبئة إلى موقع الإخراج لمخزن البيع.'))
        elif (picking.partner_id != sale.partner_shipping_id
                or picking.picking_type_code != 'outgoing' or picking.location_dest_id.usage != 'customer'):
            raise ValidationError(_('اختر إذن إخراج عميل لهذا البيع ونفس عنوان التسليم.'))
        if picking.state != 'done':
            raise UserError(_('لا تُعد الكمية المحجوزة أو المتوقعة كمية فعلية؛ اختر إذنًا مكتملًا.'))
        moves = picking.move_ids.filtered(lambda move: move.state == 'done' and move.quantity > 0)
        moves.check_access('read')
        if not moves or any(move.sale_line_id.order_id != sale or move.company_id != sale.company_id
                            for move in moves):
            raise ValidationError(_('لا توجد حركات فعلية مؤكدة لهذا البيع، أو يحتوي الإذن حركات بيع أخرى.'))
        details = moves.move_line_ids.filtered(lambda line: line.quantity > 0)
        details.check_access('read')
        if any(move.id not in details.move_id.ids for move in moves):
            raise ValidationError(_('تتطلب الكمية الفعلية تفاصيل تحميل أصلية لكل حركة.'))
        if any(line.location_dest_id != picking.location_dest_id for line in details):
            raise ValidationError(_('تتطلب المسودة تطابق وجهة تفاصيل الحركة مع المستند المصدر.'))
        if predeparture:
            if any(line.location_id != picking.location_id for line in details):
                raise ValidationError(_('مصدر التجهيز الفعلي يجب أن يكون منطقة التعبئة المحددة.'))
            for move in moves:
                self._mg_validate_pack_chain(move, sale, expected)
        source_locations = details.location_id
        if any(loc.usage != 'internal' or not loc.warehouse_id for loc in source_locations):
            raise ValidationError(_('تعذر تحديد مخزن فعلي لكل موقع تحميل في الإذن.'))
        warehouses = source_locations.warehouse_id
        if len(warehouses) != 1 or warehouses.company_id != sale.company_id:
            raise ValidationError(_('يجب أن تكون حركة الشحنة من مخزن واحد في شركة أمر البيع.'))
        warehouse = warehouses
        loading = warehouse.partner_id
        destination = sale.partner_shipping_id
        (loading | destination).check_access('read')
        if not all(partner and (partner.street or partner.street2) for partner in (loading, destination)):
            raise ValidationError(_('أكمل عنوان الشارع الفعلي للمخزن وعنوان تسليم العميل أولاً.'))
        header = dict(
            route_id=False, partner_id=sale.partner_id.id, company_id=sale.company_id.id,
            currency_id=sale.currency_id.id, amount=0,
            mg_loading_picking_id=picking.id, mg_loading_sale_id=sale.id,
            mg_loading_warehouse_id=warehouse.id, mg_loading_address=loading.contact_address,
            mg_ship_to_id=destination.id, mg_ship_to_address=destination.contact_address,
            mg_origin_zone_id=loading.state_id.id, mg_destination_zone_id=destination.state_id.id,
            mg_predeparture_source=predeparture,
            mg_pricing_date=picking.date_done.date() if picking.date_done and not predeparture else False,
        )
        try:
            with self.env.cr.savepoint():
                order = super(TransportOrder, _clean_context(self)).create(header)
        except UniqueViolation as exc:
            if exc.diag.constraint_name != 'mg_transport_order_loading_unique':
                raise
            prior = self.search([('mg_loading_picking_id', '=', picking.id)], limit=1)
            if prior:
                return prior
            raise UserError(_('أُنشئت مسودة للإذن في عملية متزامنة؛ أعد فتح الإذن.')) from exc
        payload = [{
            'order_id': order.id, 'name': move.product_id.display_name,
            'product_id': move.product_id.id, 'quantity': move.quantity,
            'uom_id': move.product_uom.id, 'unit_weight_kg': 0, 'unit_volume_m3': 0,
            'mg_loading_move_id': move.id,
        } for move in moves]
        self.env['mg.transport.order.line']._create_loading_snapshot(order, payload)
        return order


class TransportOrderLine(models.Model):
    _inherit = 'mg.transport.order.line'

    mg_loading_move_id = fields.Many2one('stock.move', string='الحركة الأصلية المنفذة',
        check_company=True, ondelete='restrict', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        _check_input(self.env, vals_list, {'mg_loading_move_id'})
        default = self.env.context.get('default_order_id')
        targets = self.env['mg.transport.order'].browse(
            list({vals.get('order_id', default) for vals in vals_list} - {None, False}))
        if targets.filtered('mg_loading_picking_id'):
            raise AccessError(_('أصناف هذه المسودة تُثبت من إذن الإخراج فقط.'))
        return super().create(vals_list)

    @api.model
    def _create_loading_snapshot(self, order, payload):
        order.ensure_one()
        if not order.mg_loading_picking_id or order.line_ids:
            raise ValidationError(_('تُنشأ لقطة الأصناف مرة واحدة فقط من الإذن.'))
        return super(TransportOrderLine, _clean_context(self)).create(payload)

    def write(self, values):
        target = self.env['mg.transport.order'].browse(values.get('order_id'))
        if ('mg_loading_move_id' in values or (self.order_id | target).filtered('mg_loading_picking_id')):
            raise AccessError(_('لا يمكن تعديل أو نقل أسطر لقطة إذن الإخراج.'))
        return super().write(values)

    @api.ondelete(at_uninstall=False)
    def _preserve_loading_line(self):
        if self.order_id.filtered('mg_loading_picking_id'):
            raise UserError(_('أسطر إذن الإخراج جزء من الأثر التشغيلي ولا تُحذف.'))


class AddressTransportWizard(models.TransientModel):
    _name = 'mg.address.transport.wizard'
    _description = 'إعداد مسودة نقل حسب العناوين'

    sale_order_id = fields.Many2one('sale.order', string='أمر البيع', required=True, readonly=True)
    company_id = fields.Many2one(related='sale_order_id.company_id')
    picking_id = fields.Many2one('stock.picking', string='المستند المخزني المكتمل', required=True)
    matching_type = fields.Char(compute='_compute_matching_type')

    @api.depends('sale_order_id.company_id.mg_predeparture_loading')
    def _compute_matching_type(self):
        for wizard in self:
            wizard.matching_type = 'internal' if wizard.company_id.mg_predeparture_loading else 'outgoing'

    def action_create_transport(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['mg.transport.order']._from_validated_loading(
            self.sale_order_id, self.picking_id)._mg_open_transport()

class AddressZoneTariff(models.Model):
    _name = 'mg.address.zone.tariff'
    _description = 'تعرفة اتجاهية للمناطق'
    _inherit = 'mg.company.mixin'
    _rec_name = 'origin_id'

    active = fields.Boolean(default=True)
    origin_id = fields.Many2one('res.country.state', required=True, string='منطقة التحميل', ondelete='restrict')
    destination_id = fields.Many2one('res.country.state', required=True, string='منطقة التسليم', ondelete='restrict')
    currency_id = fields.Many2one('res.currency', required=True, related=False,
                                 default=lambda self: self.env.company.currency_id, string='العملة')
    amount = fields.Monetary(required=True, string='المبلغ')
    valid_from = fields.Date(required=True, string='نافذة الصلاحية من')
    valid_until = fields.Date(required=True, string='نافذة الصلاحية إلى')
    basis = fields.Selection([('per_loading', 'مبلغ ثابت لكل إذن إخراج'), ('per_trip', 'أجرة واحدة للرحلة')], required=True, string='أساس التسعير')

    @api.constrains('amount', 'currency_id', 'valid_from', 'valid_until')
    def _check_tariff(self):
        for tariff in self:
            if (tariff.valid_from > tariff.valid_until or not isfinite(tariff.amount)
                    or tariff.currency_id.compare_amounts(tariff.amount, 0) <= 0):
                raise ValidationError(_('أدخل سعرًا موجبًا وفترة صلاحية صحيحة.'))

    def write(self, values):
        if set(values) - {'active'}:
            raise UserError(_('لا تعدّل تعرفة محفوظة؛ أرشفها وأنشئ سجلًا جديدًا.'))
        return super().write(values)
