import math
from uuid import UUID, uuid4
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


BUSINESS_FIELDS = frozenset({'tank_id', 'client_reference', 'observed_at', 'quantity',
                             'correction_of_id', 'correction_reason', 'remarks', 'voyage_id'})
PROTECTED_FIELDS = frozenset({'company_id', 'vessel_id', 'received_at', 'reported_by_id',
                              'capacity_at_capture', 'uom_id', 'create_uid', 'create_date'})


class BunkerReading(models.Model):
    _name = 'mg.bunker.reading'
    _description = 'قراءة وقود ميدانية محفوظة'
    _rec_name = 'client_reference'
    _order = 'observed_at desc, id desc'
    _check_company_auto = True

    tank_id = fields.Many2one('mg.bunker.tank', string='الخزان', required=True, ondelete='restrict', check_company=True)
    voyage_id = fields.Many2one('mg.voyage', string='الرحلة المرتبطة', ondelete='restrict', check_company=True)
    vessel_id = fields.Many2one(related='tank_id.vessel_id', store=True, index=True)
    company_id = fields.Many2one(related='tank_id.company_id', store=True, index=True)
    client_reference = fields.Char(string='معرف الإرسال الفريد', required=True, copy=False, index=True, default=lambda self: str(uuid4()))
    observed_at = fields.Datetime(string='وقت القياس الفعلي', required=True)
    quantity = fields.Float(string='الكمية المقاسة', required=True)
    received_at = fields.Datetime(string='وقت الاستلام بالنظام', required=True, readonly=True)
    reported_by_id = fields.Many2one('res.users', string='مسجل القراءة', required=True, readonly=True, ondelete='restrict')
    capacity_at_capture = fields.Float(string='السعة المسجلة وقت الاستلام', readonly=True, required=True)
    uom_id = fields.Many2one('uom.uom', string='وحدة القياس المحفوظة', required=True, readonly=True, ondelete='restrict')
    correction_of_id = fields.Many2one('mg.bunker.reading', string='تصحيح القراءة', ondelete='restrict', check_company=True)
    correction_reason = fields.Text(string='سبب التصحيح')
    remarks = fields.Text(string='ملاحظات القياس')
    _receipt_unique = models.Constraint('UNIQUE(company_id, client_reference)', 'معرف الإرسال مسجل مسبقًا في الشركة.')
    _correction_unique = models.Constraint('UNIQUE(correction_of_id)', 'القراءة مصححة بالفعل؛ صحح أحدث قراءة في السلسلة.')

    @api.model
    def _normalize_capture(self, values):
        if set(values) - BUSINESS_FIELDS or any('default_' + f in self.env.context for f in PROTECTED_FIELDS):
            raise UserError(_('لا يجوز إدخال بيانات المصدر أو ساعات الاستلام أو هوية المسجل مباشرة.'))
        values = dict(values)
        if not {'tank_id', 'client_reference', 'observed_at', 'quantity'} <= values.keys():
            raise ValidationError(_('يجب إدخال الخزان ومعرف الإرسال ووقت القياس والكمية صراحةً، بما فيها القراءة الصفرية.'))
        for key in ('correction_of_id', 'correction_reason', 'remarks', 'voyage_id'):
            values.setdefault(key, self.env.context.get('default_' + key, False))
        for key in ('correction_reason', 'remarks'):
            values[key] = values[key] or False
        if isinstance(values['quantity'], bool):
            raise ValidationError(_('يجب إدخال كمية عددية صريحة.'))
        tank = self.env['mg.bunker.tank'].browse(values['tank_id']).exists()
        tank.check_access('read')
        if not tank:
            raise ValidationError(_('الخزان غير موجود.'))
        voyage = self.env['mg.voyage'].browse(values['voyage_id']).exists()
        if values['voyage_id'] and not voyage:
            raise ValidationError(_('الرحلة غير موجودة.'))
        if voyage:
            voyage.check_access('read')
            if voyage.vessel_id != tank.vessel_id:
                raise ValidationError(_('يجب أن تتطابق سفينة الرحلة مع سفينة الخزان.'))
        try:
            values['client_reference'] = str(UUID(values['client_reference']))
            values['observed_at'] = fields.Datetime.to_datetime(values['observed_at'])
            quantity = float(values['quantity'])
        except (ValueError, TypeError, AttributeError):
            raise ValidationError(_('معرف الإرسال أو وقت القياس أو الكمية غير صالح.')) from None
        if not values['observed_at'] or not math.isfinite(quantity) or quantity < 0:
            raise ValidationError(_('وقت القياس مطلوب والكمية يجب أن تكون محددة وغير سالبة.'))
        values['quantity'] = quantity
        correction = self.browse(values.get('correction_of_id')).exists()
        if values.get('correction_of_id') and not correction:
            raise ValidationError(_('القراءة الأصلية غير موجودة.'))
        if correction:
            correction.check_access('read')
            if correction.tank_id != tank or not (values.get('correction_reason') or '').strip():
                raise ValidationError(_('التصحيح يتطلب قراءة للخزان نفسه وسببًا موثقًا.'))
        return values, tank

    @api.model_create_multi
    def create(self, vals_list):
        normalized = []
        for vals in vals_list:
            values, tank = self._normalize_capture(vals)
            if not tank.active:
                raise UserError(_('لا يمكن تسجيل قراءة جديدة لخزان مؤرشف.'))
            if values['voyage_id']:
                self.env['mg.voyage'].browse(values['voyage_id'])._mg_bunker_capture_touch()
            values.update(received_at=fields.Datetime.now(), reported_by_id=self.env.uid,
                          capacity_at_capture=tank.capacity, uom_id=tank.uom_id.id)
            normalized.append(values)
        return super().create(normalized)

    @api.model
    def capture(self, values):
        """JSON-2 friendly retry entry point; unique SQL key arbitrates races.

        A serialization/unique collision requires a fresh transaction retry.
        Never return another sender's hidden record or overwrite a prior payload.
        """
        self.check_access('create')
        values, tank = self._normalize_capture(values)
        prior = self.search([('company_id', '=', tank.company_id.id),
                             ('client_reference', '=', values['client_reference'])], limit=1)
        if prior:
            for key in BUSINESS_FIELDS:
                actual = prior[key]
                if key in ('tank_id', 'correction_of_id', 'voyage_id'):
                    actual = actual.id or False
                expected = values.get(key, False)
                if actual != expected:
                    raise UserError(_('إعادة الإرسال تحمل بيانات مختلفة؛ استخدم معرفًا جديدًا وتصحيحًا موثقًا.'))
            return prior.id
        return self.create(values).id

    def write(self, vals):
        raise UserError(_('القراءة محفوظة؛ أنشئ تصحيحًا مرتبطًا بدل تعديل الأصل.'))

    def unlink(self):
        raise UserError(_('لا يمكن حذف القراءات المحفوظة.'))
