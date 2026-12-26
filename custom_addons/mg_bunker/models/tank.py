import math
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class BunkerTank(models.Model):
    _name = 'mg.bunker.tank'
    _description = 'سجل خزانات الوقود البحري'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _check_company_auto = True

    name = fields.Char(string='اسم الخزان', required=True, tracking=True)
    code = fields.Char(string='رمز الخزان', required=True, copy=False, tracking=True)
    active = fields.Boolean(default=True)
    vessel_id = fields.Many2one('mg.vessel', string='السفينة', required=True, ondelete='restrict', check_company=True)
    company_id = fields.Many2one(related='vessel_id.company_id', store=True, index=True)
    product_id = fields.Many2one('product.product', string='منتج الوقود', required=True, ondelete='restrict', check_company=True)
    capacity = fields.Float(string='السعة الفنية المعتمدة', required=True, tracking=True)
    uom_id = fields.Many2one('uom.uom', string='وحدة كتلة السعة', required=True, ondelete='restrict')
    specification_reference = fields.Char(string='مرجع المواصفة الفنية', required=True, tracking=True)
    _code_unique = models.Constraint('UNIQUE(vessel_id, code)', 'رمز الخزان مستخدم على السفينة نفسها.')

    @api.constrains('vessel_id', 'product_id', 'capacity', 'uom_id', 'code', 'specification_reference')
    def _check_specification(self):
        mass = self.env.ref('uom.product_uom_kgm')
        for tank in self:
            tank.vessel_id.check_access('read')
            tank.product_id.check_access('read')
            if not math.isfinite(tank.capacity) or tank.capacity <= 0:
                raise ValidationError(_('يجب أن تكون سعة الخزان قيمة موجبة محددة.'))
            if not tank.uom_id._has_common_reference(mass):
                raise ValidationError(_('يجب استخدام وحدة كتلة؛ لا يجوز تحويل الحجم إلى كتلة دون بيانات كثافة معتمدة.'))
            if not tank.product_id.uom_id._has_common_reference(mass):
                raise ValidationError(_('يجب أن يكون منتج الوقود مسجلًا بوحدة كتلة متوافقة.'))
            if not tank.code.strip() or not tank.specification_reference.strip():
                raise ValidationError(_('يجب تسجيل رمز الخزان ومرجع المواصفة الفنية.'))

    @api.model_create_multi
    def create(self, vals_list):
        # Normalize before SQL uniqueness; do not allow alternate whitespace identities.
        values = [dict(vals, code=vals.get('code', self.env.context.get('default_code', '')).strip().upper()) for vals in vals_list]
        return super().create(values)

    def write(self, vals):
        vals = dict(vals)
        if 'vessel_id' in vals or 'product_id' in vals or 'uom_id' in vals:
            raise UserError(_('هوية الخزان ثابتة؛ أرشف السجل وأنشئ سجلًا جديدًا لتغيير السفينة أو المنتج أو الوحدة.'))
        if 'code' in vals:
            vals['code'] = vals['code'].strip().upper()
        return super().write(vals)

    def unlink(self):
        raise UserError(_('أرشف سجل الخزان للمحافظة على التتبع الفني.'))


class Attachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _mg_maritime_models(self):
        return super()._mg_maritime_models() | {'mg.bunker.tank', 'mg.bunker.reading'}
