import re

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


# ISO 6346 alphabet values omit multiples of eleven. The final remainder 10 maps to 0.
ISO_LETTERS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',
    (10, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 23, 24,
     25, 26, 27, 28, 29, 30, 31, 32, 34, 35, 36, 37, 38)))


def valid_iso6346(number):
    if not re.fullmatch(r'[A-Z]{3}[UJZ][0-9]{7}', number or ''):
        return False
    weighted = sum((int(char) if char.isdigit() else ISO_LETTERS[char]) * (2 ** index)
                   for index, char in enumerate(number[:10]))
    return (weighted % 11) % 10 == int(number[-1])


class ContainerType(models.Model):
    _name = 'mg.container.type'
    _description = 'ISO Container Type'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(string='ISO Size / Type Code', required=True, index=True)
    size_teu = fields.Float(string='TEU', required=True)
    maximum_gross_weight = fields.Float(string='Maximum Gross Weight (kg)')
    volume = fields.Float(string='Internal Volume (m³)')
    active = fields.Boolean(default=True)

    _code_uniq = models.Constraint('UNIQUE(code)', 'ISO container type code must be unique.')
    _dimensions = models.Constraint('CHECK(size_teu > 0 AND maximum_gross_weight >= 0 AND volume >= 0)',
                                    'Container dimensions must be valid and nonnegative.')


class Container(models.Model):
    _name = 'mg.container'
    _description = 'Logistics Container'
    _inherit = ['mg.company.mixin', 'mail.thread', 'mail.activity.mixin']
    _check_company_auto = True
    _order = 'name'

    name = fields.Char(string='Container Number', required=True, index=True, tracking=True)
    active = fields.Boolean(default=True)
    iso_validation = fields.Boolean(string='Apply ISO 6346 Validation', default=True,
                                    help='Disable only for equipment outside ISO 6346 scope.')
    type_id = fields.Many2one('mg.container.type', required=True, ondelete='restrict')
    owner_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    leasing_company_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    seal_number = fields.Char(tracking=True)
    condition = fields.Selection([('sound', 'Sound'), ('damaged', 'Damaged'), ('repair', 'Under Repair')],
                                  default='sound', required=True, tracking=True)
    load_state = fields.Selection([('empty', 'Empty'), ('laden', 'Laden')], default='empty', required=True, tracking=True)
    gross_weight = fields.Float(string='Gross Weight (kg)', tracking=True)
    vgm = fields.Float(string='Verified Gross Mass (kg)', tracking=True)
    vgm_verified_at = fields.Datetime()
    vgm_verified_by_id = fields.Many2one('res.partner', check_company=True, ondelete='restrict')
    location_id = fields.Many2one('mg.location', string='Current Location', check_company=True,
                                  readonly=True, ondelete='restrict', tracking=True)
    shipment_id = fields.Many2one('mg.shipment', check_company=True, readonly=True, ondelete='restrict', tracking=True)
    last_movement_at = fields.Datetime(readonly=True, copy=False)
    movement_ids = fields.One2many('mg.container.movement', 'container_id')

    _number_uniq = models.Constraint('UNIQUE(name)', 'A container number must identify one container in the group.')
    _weight_positive = models.Constraint('CHECK(gross_weight >= 0 AND vgm >= 0)', 'Container weights cannot be negative.')

    @api.constrains('name', 'iso_validation')
    def _check_number(self):
        for container in self:
            if container.iso_validation and not valid_iso6346(container.name):
                raise ValidationError(_('Container number fails ISO 6346 format or checksum validation.'))

    @api.constrains('gross_weight', 'vgm', 'type_id', 'vgm_verified_at', 'vgm_verified_by_id')
    def _check_weights(self):
        for container in self:
            maximum = container.type_id.maximum_gross_weight
            if maximum and max(container.gross_weight, container.vgm) > maximum:
                raise ValidationError(_('Container weight exceeds its configured maximum gross weight.'))
            if container.vgm and (not container.vgm_verified_at or not container.vgm_verified_by_id):
                raise ValidationError(_('VGM requires a verification time and responsible party.'))

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'name' in values:
                values['name'] = values['name'].strip().upper()
            if values.get('last_movement_at', self.env.context.get('default_last_movement_at')):
                raise AccessError(_('Movement time is maintained by the container movement journal.'))
            values['last_movement_at'] = False
        return super().create(vals_list)

    def write(self, values):
        if {'location_id', 'shipment_id', 'last_movement_at'} & values.keys():
            raise AccessError(_('Record a container movement to update its location or shipment.'))
        if 'company_id' in values and any(record.company_id.id != values['company_id'] for record in self):
            raise AccessError(_('A container cannot be moved to another company.'))
        if 'name' in values:
            if any(record.movement_ids for record in self):
                raise UserError(_('A container with movement history cannot be renumbered.'))
            values['name'] = values['name'].strip().upper()
        return super().write(values)

    def unlink(self):
        if any(record.movement_ids or record.shipment_id for record in self):
            raise UserError(_('Archive containers with operational history instead of deleting them.'))
        return super().unlink()

    def _lock_movement(self):
        self.check_access('write')
        if not self.env.user.has_group('mg_logistics_core.group_logistics_user'):
            raise AccessError(_('Logistics operations access is required.'))
        if not self:
            return
        self.flush_recordset()
        # Native Odoo 19 asset lock protects the movement journal under concurrency.
        self.lock_for_update()
        self.invalidate_recordset(['location_id', 'shipment_id', 'last_movement_at'])

    def _apply_movement(self, movement):
        self.ensure_one()
        result = super().write({'location_id': movement.location_id.id,
                                'shipment_id': movement.shipment_id.id,
                                'last_movement_at': movement.occurred_at})
        self._log_event('container_movement', str(movement.id))
        return result


class ContainerMovement(models.Model):
    _name = 'mg.container.movement'
    _description = 'Container Movement Journal'
    _check_company_auto = True
    _order = 'occurred_at desc, id desc'

    container_id = fields.Many2one('mg.container', required=True, check_company=True, ondelete='restrict', index=True)
    company_id = fields.Many2one('res.company', related='container_id.company_id', store=True, index=True)
    kind = fields.Selection([('gate_in', 'Gate In'), ('gate_out', 'Gate Out'),
                             ('transfer', 'Transfer'), ('interchange', 'Interchange')], required=True)
    from_location_id = fields.Many2one('mg.location', check_company=True, readonly=True, ondelete='restrict')
    location_id = fields.Many2one('mg.location', string='Destination Location', required=True,
                                  check_company=True, ondelete='restrict')
    occurred_at = fields.Datetime(default=fields.Datetime.now, required=True, index=True)
    responsible_id = fields.Many2one('res.partner', string='Responsible Party', required=True,
                                     check_company=True, ondelete='restrict')
    shipment_id = fields.Many2one('mg.shipment', check_company=True, ondelete='restrict')
    external_reference = fields.Char(index=True)
    notes = fields.Text()

    _external_movement_uniq = models.Constraint('UNIQUE(container_id, external_reference)', 'External container movement already recorded.')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            values['container_id'] = values.get('container_id') or self.env.context.get('default_container_id')
        containers = self.env['mg.container'].browse([values.get('container_id') for values in vals_list if values.get('container_id')])
        containers._lock_movement()
        movements = self.browse()
        for values in vals_list:
            container = self.env['mg.container'].browse(values.get('container_id'))
            if not container.exists():
                raise ValidationError(_('Select a container before recording its movement.'))
            if values.get('company_id', container.company_id.id) != container.company_id.id:
                raise AccessError(_('Movement company must match its container.'))
            values['company_id'] = container.company_id.id
            # A caller cannot provide a false origin or a company outside the asset company.
            origin = values.get('from_location_id', self.env.context.get('default_from_location_id'))
            if origin and origin != container.location_id.id:
                raise ValidationError(_('Movement origin does not match the current container location.'))
            values['from_location_id'] = container.location_id.id
            when = fields.Datetime.to_datetime(values.get('occurred_at') or self.env.context.get('default_occurred_at') or fields.Datetime.now())
            if container.last_movement_at and when < container.last_movement_at:
                raise ValidationError(_('A movement cannot predate the latest container movement.'))
            values['occurred_at'] = when
            if 'shipment_id' not in values:
                values['shipment_id'] = self.env.context.get('default_shipment_id', container.shipment_id.id)
            movement = super().create([values])
            container._apply_movement(movement)
            movements |= movement
        return movements

    def write(self, values):
        raise AccessError(_('Container movements are immutable. Record a correcting movement.'))

    def unlink(self):
        raise AccessError(_('Container movements cannot be deleted.'))
