from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_PROTECTED = {'state', 'amount', 'currency_id', 'tariff_id', 'origin_id', 'destination_id'}


class RoadTripFare(models.Model):
    _name = 'mg.road.trip.fare'
    _description = 'تقدير أجرة رحلة برية مجمّعة'
    _inherit = 'mg.company.mixin'
    _check_company_auto = True

    name = fields.Char(string='مرجع الرحلة المقترحة', required=True)
    state = fields.Selection([('draft', 'مسودة'), ('quoted', 'أجرة مقدّرة'), ('cancelled', 'ملغى')],
                             string='الحالة', readonly=True, required=True, default='draft', copy=False)
    order_ids = fields.Many2many('mg.transport.order', string='مسودات أذون التجهيز', check_company=True,
                                  required=True, copy=False)
    rate_date = fields.Date(string='تاريخ اختبار سريان التعرفة', required=True)
    amount = fields.Monetary(string='أجرة الرحلة المقدّرة', readonly=True, copy=False)
    currency_id = fields.Many2one('res.currency', string='العملة', readonly=True, copy=False, related=False)
    tariff_id = fields.Many2one('mg.address.zone.tariff', string='تعرفة الرحلة', readonly=True,
                               ondelete='restrict', check_company=True, copy=False)
    origin_id = fields.Many2one('res.country.state', string='منطقة التحميل', readonly=True, copy=False)
    destination_id = fields.Many2one('res.country.state', string='منطقة التسليم', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if any(_PROTECTED.intersection(vals) for vals in vals_list) or any(
                'default_' + key in self.env.context for key in _PROTECTED):
            raise AccessError(_('التعرفة والحالة تنتجان من إجراء الاحتساب فقط.'))
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) - {'name', 'order_ids', 'rate_date'}:
            raise AccessError(_('لا تُعدّل نتائج التقدير أو حالته مباشرة.'))
        self.check_access('write')
        self.lock_for_update()
        self.invalidate_recordset(['state'])
        if any(r.state != 'draft' for r in self):
            raise UserError(_('تظل بيانات التقدير الموثق محفوظة بعد الاحتساب.'))
        return super().write(vals)

    def _check_manager(self):
        self.ensure_one()
        self.check_access('write')
        if not self.env.user.has_group('mg_land_transport.group_transport_manager'):
            raise AccessError(_('هذه العملية من صلاحيات مدير النقل.'))
        self.lock_for_update()
        self.invalidate_recordset(['state', 'order_ids', 'rate_date'])

    def _lock_sources(self):
        orders = self.order_ids.sorted('id')
        orders.check_access('write')
        orders.lock_for_update()
        orders.invalidate_recordset(['state', 'mg_trip_fare_id', 'mg_zone_tariff_id'])
        return orders

    def action_quote(self):
        self._check_manager()
        if self.state == 'quoted':
            return True
        if self.state != 'draft':
            raise UserError(_('لا يُعاد تسعير تقدير ملغى.'))
        orders = self._lock_sources()
        if not orders or any(
                order.company_id != self.company_id or order.state != 'draft'
                or not order.mg_predeparture_source or not order.mg_loading_picking_id
                or order.route_id or order.mg_zone_tariff_id or order.mg_trip_fare_id for order in orders):
            raise ValidationError(_('اختر مسودات تجهيز صحيحة للشركة لم تُدرج في تقدير آخر.'))
        origins, destinations, currencies = orders.mg_origin_zone_id, orders.mg_destination_zone_id, orders.currency_id
        if (len(origins) != 1 or len(destinations) != 1 or len(currencies) != 1
                or any(not (o.mg_origin_zone_id and o.mg_destination_zone_id and o.currency_id) for o in orders)):
            raise ValidationError(_('الأجرة الواحدة تتطلب منطقتَي تحميل وتسليم وعملة متطابقة في جميع الأذون.'))
        tariff = self.env['mg.address.zone.tariff'].search([
            ('company_id', '=', self.company_id.id), ('currency_id', '=', currencies.id),
            ('origin_id', '=', origins.id), ('destination_id', '=', destinations.id),
            ('valid_from', '<=', self.rate_date), ('valid_until', '>=', self.rate_date),
            ('basis', '=', 'per_trip'),
        ], limit=2)
        if len(tariff) != 1:
            raise ValidationError(_('تعذر تقدير الأجرة: يلزم سجل تعرفة رحلة واحد صالح للاتجاه والعملة والتاريخ.'))
        with self.env.cr.savepoint():
            super(RoadTripFare, self).write({
                'state': 'quoted', 'tariff_id': tariff.id, 'amount': tariff.amount, 'currency_id': currencies.id,
                'origin_id': origins.id, 'destination_id': destinations.id,
            })
            orders._mg_link_trip_fare(self)
        return True

    def action_cancel(self):
        self._check_manager()
        if self.state != 'quoted':
            raise UserError(_('يمكن إلغاء تقدير محتسب فقط.'))
        orders = self._lock_sources()
        if any(order.mg_trip_fare_id != self or order.state != 'draft' for order in orders):
            raise UserError(_('لا يمكن تحرير أذون لم تعد مسودات لهذا التقدير.'))
        with self.env.cr.savepoint():
            orders._mg_link_trip_fare(self, clear=True)
            super(RoadTripFare, self).write({'state': 'cancelled'})
        return True

    @api.ondelete(at_uninstall=False)
    def _keep_quotes(self):
        if any(r.state != 'draft' for r in self):
            raise UserError(_('يبقى التقدير الملغى أو المحتسب في سجل المراجعة.'))
