from psycopg2 import errors

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    mg_transport_order_ids = fields.One2many('mg.transport.order', 'mg_sale_order_id')

    def _mg_check_dispatch_source(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group('mg_land_transport.group_transport_user'):
            raise AccessError(_('يلزم دور مسؤول توزيع النقل.'))
        if self.state != 'sale':
            raise UserError(_('أكّد أمر البيع قبل طلب النقل البري.'))

    def action_mg_request_land_transport(self):
        self._mg_check_dispatch_source()
        existing = self.env['mg.transport.order'].search([('mg_sale_order_id', '=', self.id)], limit=1)
        if existing:
            return existing._mg_open_transport()
        return {
            'type': 'ir.actions.act_window', 'name': _('إنشاء أمر نقل بري'),
            'res_model': 'mg.sale.land.transport.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_sale_order_id': self.id},
        }


class LandTransport(models.Model):
    _inherit = 'mg.transport.order'

    mg_sale_order_id = fields.Many2one('sale.order', string='أمر البيع المصدر',
        check_company=True, ondelete='restrict', readonly=True, index=True, copy=False)
    mg_delivery_partner_id = fields.Many2one('res.partner', string='جهة التسليم',
        check_company=True, ondelete='restrict', readonly=True, copy=False)
    mg_delivery_address = fields.Text(string='عنوان التسليم عند إنشاء الطلب', readonly=True, copy=False)

    _source_unique = models.Constraint('UNIQUE (mg_sale_order_id)', 'يوجد بالفعل أمر نقل بري مرتبط بأمر البيع.')

    def _mg_open_transport(self):
        self.ensure_one()
        self.check_access('read')
        return {
            'type': 'ir.actions.act_window', 'name': _('أمر النقل البري'),
            'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'current',
        }

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            for name in ('mg_sale_order_id', 'mg_delivery_partner_id', 'mg_delivery_address'):
                if values.get(name) or self.env.context.get('default_' + name):
                    raise AccessError(_('أنشئ الربط من أمر البيع المؤكد فقط.'))
        return super().create(vals_list)

    def write(self, vals):
        if {'mg_sale_order_id', 'mg_delivery_partner_id', 'mg_delivery_address'} & vals.keys():
            raise AccessError(_('لا يمكن تعديل مصدر البيع أو عنوان التسليم المحفوظ.'))
        if {'company_id', 'partner_id'} & vals.keys() and self.filtered('mg_sale_order_id'):
            raise AccessError(_('لا يمكن تغيير شركة أو عميل أمر نقل مرتبط ببيع.'))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _mg_preserve_sale_transport_source(self):
        if self.filtered('mg_sale_order_id'):
            raise UserError(_('ألغِ أمر النقل المرتبط بدل حذفه للحفاظ على التتبع.'))

    @api.model
    def _mg_create_from_sale(self, sale, route):
        sale._mg_check_dispatch_source()
        sale.lock_for_update(allow_referencing=True)
        sale.invalidate_recordset(["state", "partner_id", "partner_shipping_id", "company_id", "currency_id"])
        sale._mg_check_dispatch_source()
        sale.partner_id.check_access('read')
        delivery = sale.partner_shipping_id
        delivery.check_access('read')
        self.check_access('create')
        existing = self.search([('mg_sale_order_id', '=', sale.id)], limit=1)
        if existing:
            return existing
        route.ensure_one()
        route.check_access('read')
        if not route.active or route.company_id != sale.company_id:
            raise ValidationError(_('اختر مسارًا نشطًا من شركة أمر البيع نفسها.'))
        if not delivery or not (delivery.street or delivery.street2):
            raise ValidationError(_('أكمل عنوان التسليم في أمر البيع قبل إنشاء النقل.'))
        model = self.with_context({k: v for k, v in self.env.context.items() if not k.startswith('default_')})
        values = {
            'mg_sale_order_id': sale.id,
            'partner_id': sale.partner_id.id,
            'mg_delivery_partner_id': delivery.id,
            'mg_delivery_address': delivery.contact_address,
            'route_id': route.id,
            'company_id': sale.company_id.id,
            'currency_id': sale.currency_id.id,
        }
        try:
            with self.env.cr.savepoint():
                return super(LandTransport, model).create(values)
        except errors.UniqueViolation as exc:
            if exc.diag.constraint_name != 'mg_transport_order_source_unique':
                raise
            existing = self.search([('mg_sale_order_id', '=', sale.id)], limit=1)
            if existing:
                return existing
            raise UserError(_('أُنشئ أمر النقل في طلب متزامن. أعد فتح أمر البيع لعرضه.')) from exc


class SaleLandTransportWizard(models.TransientModel):
    _name = 'mg.sale.land.transport.wizard'
    _description = 'Create Land Transport from Sales Order'

    sale_order_id = fields.Many2one('sale.order', string='أمر البيع', required=True, readonly=True)
    company_id = fields.Many2one(related='sale_order_id.company_id')
    route_id = fields.Many2one('mg.transport.route', string='المسار', required=True)

    def action_create_transport(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['mg.transport.order']._mg_create_from_sale(
            self.sale_order_id, self.route_id,
        )._mg_open_transport()
