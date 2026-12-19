"""An approved commercial fixture consumes one native Sales quotation.

Sales remains the sole pricing, tax, order-confirmation and invoicing authority.
The fixture captures the maritime scope and a live quotation snapshot for the
shared independent approval engine; it never manufactures an invoice or ledger.
"""
from math import isfinite

from odoo import api, Command, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class CharterFixture(models.Model):
    _name = 'mg.charter.fixture'
    _inherit = 'mg.approval.mixin'
    _description = 'Approved Maritime Commercial Fixture'
    _order = 'id desc'
    _check_company_auto = True

    sale_order_id = fields.Many2one(
        'sale.order', string='Sales Quotation', required=True, readonly=True,
        copy=False, check_company=True, ondelete='restrict', index=True,
        help='One existing native Sales quotation is permanently bound to this fixture.')
    lead_id = fields.Many2one('crm.lead', string='Commercial Opportunity',
        check_company=True, ondelete='restrict', index=True)
    agreement_id = fields.Many2one('mg.vessel.agreement', string='Contract Version',
        check_company=True, ondelete='restrict', index=True)
    vessel_ids = fields.Many2many('mg.vessel', 'mg_charter_fixture_vessel_rel',
        'fixture_id', 'vessel_id', string='Fixture Vessels', check_company=True)
    laycan_from = fields.Date(required=True, tracking=True)
    laycan_to = fields.Date(required=True, tracking=True)
    cargo_description = fields.Text(tracking=True)
    cargo_tonnes = fields.Float(string='Cargo Quantity (metric tonnes)', default=0,
        tracking=True, help='Maritime planning quantity; never creates company-owned stock.')
    commercial_notes = fields.Text(tracking=True)

    # These are native Sales values, not a second commercial amount or a second
    # currency choice. Public create/write also reject explicit overrides.
    amount = fields.Monetary(related='sale_order_id.amount_total', store=True,
        readonly=True, string='Quotation Total', currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', related='sale_order_id.currency_id',
        store=True, readonly=True, required=True, default=None)
    partner_id = fields.Many2one('res.partner', related='sale_order_id.partner_id',
        store=True, readonly=True, check_company=True, default=None)
    fixed_at = fields.Datetime(readonly=True, copy=False)
    fixed_by_id = fields.Many2one('res.users', readonly=True, copy=False,
        ondelete='restrict')
    state = fields.Selection(selection_add=[('fixed', 'Fixed')],
        ondelete={'fixed': 'set default'})

    _quotation_unique = models.Constraint('UNIQUE(sale_order_id)',
        'A Sales quotation can be bound to only one maritime fixture.')

    def _fixture_derived_fields(self):
        return {'amount', 'currency_id', 'partner_id'}

    def _fixture_lifecycle_fields(self):
        return {'fixed_at', 'fixed_by_id'}

    def _approval_material_fields(self):
        return super()._approval_material_fields() | {
            'name', 'sale_order_id', 'lead_id', 'agreement_id', 'vessel_ids',
            'laycan_from', 'laycan_to', 'cargo_description', 'cargo_tonnes',
            'commercial_notes',
        }

    def _approval_child_fields(self, field_name):
        if field_name == 'vessel_ids':
            # Master-data labels may evolve without rewriting agreed terms;
            # vessel identity and company remain part of the authorization.
            return {'company_id'}
        return super()._approval_child_fields(field_name)

    def _approval_material_payload(self):
        self.ensure_one()
        # Refresh native calculated values before serializing the derived
        # fixture amount. Tax configuration can have changed since a quote was
        # last opened even though the order's line IDs stayed the same.
        quotation = self.sale_order_id._mg_charter_quote_payload()
        payload = super()._approval_material_payload()
        payload['quotation'] = quotation
        return payload

    def _check_vessel_commands(self, commands):
        """Maritime scopes link existing assets; embedded asset CRUD is denied."""
        target_ids = set()
        for command in commands or []:
            if not isinstance(command, (list, tuple)) or not command:
                raise ValidationError(_('Select fixture vessels using relation commands.'))
            operation = command[0]
            if operation == Command.SET and len(command) >= 3 and isinstance(command[2], (list, tuple)):
                target_ids.update(command[2])
            elif operation == Command.LINK and len(command) >= 2:
                target_ids.add(command[1])
            elif operation not in (Command.CLEAR, Command.UNLINK):
                raise ValidationError(_('Create or edit vessel assets in the vessel register before linking them.'))
        if any(type(value) is not int or value <= 0 for value in target_ids):
            raise ValidationError(_('Select valid vessel identifiers.'))
        if target_ids:
            vessels = self.env['mg.vessel'].browse(target_ids).exists()
            if len(vessels) != len(target_ids):
                raise ValidationError(_('A fixture vessel does not exist.'))
            vessels.check_access('write')

    def _check_related_terms_access(self):
        self.mapped('vessel_ids').check_access('write')
        self.mapped('lead_id').check_access('read')
        self.mapped('agreement_id').check_access('read')

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if (self._fixture_derived_fields() | self._fixture_lifecycle_fields()) & values.keys():
                raise AccessError(_('Quotation totals, customer, currency and fixing evidence are server controlled.'))
            order_id = values.get('sale_order_id') or self.default_get(['sale_order_id']).get('sale_order_id')
            if type(order_id) is not int or order_id <= 0:
                raise ValidationError(_('Select an existing native Sales quotation.'))
            order = self.env['sale.order'].browse(order_id).exists()
            if not order:
                raise ValidationError(_('The selected Sales quotation does not exist.'))
            order.check_access('write')
            order.lock_for_update(allow_referencing=True)
            if order.state not in ('draft', 'sent'):
                raise UserError(_('Bind an unconfirmed draft or sent Sales quotation.'))
            if order.order_line.invoice_lines:
                raise UserError(_('Bind a quotation without existing invoice history. Existing invoices do not gain retrospective maritime approval.'))
            if order._mg_charter_fixtures():
                raise UserError(_('This quotation already belongs to a maritime fixture.'))
            company_id = values.get('company_id', order.company_id.id)
            if company_id != order.company_id.id:
                raise ValidationError(_('The fixture company must be the quotation company.'))
            if not self.env.su and order.company_id not in self.env.companies:
                raise AccessError(_('Create a fixture only within your enabled companies.'))
            lead_id = values.get('lead_id', self.default_get(['lead_id']).get('lead_id', order.opportunity_id.id))
            if (lead_id or False) != (order.opportunity_id.id or False):
                raise ValidationError(_('Select the same commercial opportunity as the native quotation.'))
            if order.opportunity_id:
                order.opportunity_id.check_access('read')
                if order.opportunity_id.company_id != order.company_id:
                    raise ValidationError(_('A maritime quotation opportunity needs the same explicit legal entity.'))
            values['lead_id'] = lead_id or False
            commands = values.get('vessel_ids', self.default_get(['vessel_ids']).get('vessel_ids', []))
            self._check_vessel_commands(commands)
            values.update(sale_order_id=order.id, company_id=order.company_id.id,
                vessel_ids=commands, amount=order.amount_total,
                currency_id=order.currency_id.id, partner_id=order.partner_id.id,
                fixed_at=False, fixed_by_id=False)
            if values.get('name', 'New') == 'New':
                values['name'] = self.env['ir.sequence'].with_company(order.company_id).next_by_code(
                    'mg.charter.fixture')
                if not values['name']:
                    raise UserError(_('Configure an available charter fixture sequence for this company.'))
        records = super().create(vals_list)
        records._check_related_terms_access()
        for record in records:
            record.sale_order_id._mg_bind_charter_fixture(record)
        return records

    def write(self, values):
        if self._fixture_derived_fields() & values.keys():
            raise AccessError(_('Change quotation pricing, customer and currency in native Sales.'))
        if self._fixture_lifecycle_fields() & values.keys():
            raise AccessError(_('Fixture fixing evidence is server controlled.'))
        if 'sale_order_id' in values:
            raise AccessError(_('A fixture quotation binding is permanent; use a new quotation for a new fixture.'))
        if 'lead_id' in values and any((record.lead_id.id or False) != (values['lead_id'] or False) for record in self):
            raise UserError(_('Link the commercial opportunity in native Sales before binding a new fixture.'))
        if 'company_id' in values and any(record.company_id.id != values['company_id'] for record in self):
            raise UserError(_('A fixture and its approval history cannot be transferred to another company.'))
        if self._approval_material_fields() & values.keys():
            self.check_access('write')
            self.lock_for_update()
            self._check_related_terms_access()
            if any(record.state not in ('draft', 'rejected') for record in self):
                raise UserError(_('Return an unconfirmed fixture to draft before changing commercial terms. Fixed and cancelled terms remain frozen.'))
        if 'vessel_ids' in values:
            self._check_vessel_commands(values['vessel_ids'])
        result = super().write(values)
        if {'vessel_ids', 'lead_id', 'agreement_id'} & values.keys():
            self._check_related_terms_access()
        return result

    @api.constrains('laycan_from', 'laycan_to', 'cargo_tonnes')
    def _check_fixture_terms(self):
        for record in self:
            if record.laycan_from and record.laycan_to and record.laycan_to < record.laycan_from:
                raise ValidationError(_('The laycan end cannot precede its start.'))
            if not isfinite(record.cargo_tonnes) or record.cargo_tonnes < 0:
                raise ValidationError(_('Cargo quantity must be finite and nonnegative.'))

    def _check_quotation_binding(self):
        self.ensure_one()
        order = self.sale_order_id
        order.check_access('write')
        if (order.company_id != self.company_id or order._mg_charter_fixtures() != self
                or order.opportunity_id != self.lead_id
                or self.lead_id and self.lead_id.company_id != self.company_id):
            raise UserError(_('The native quotation binding and fixture company must remain consistent.'))
        self._check_company()
        return order

    def _submit_approval(self, emergency=False, revalidation=False):
        self.check_access('write')
        self.lock_for_update()
        for record in self:
            if revalidation or record.state in ('fixed', 'cancelled'):
                raise UserError(_('Only an unconfirmed fixture can enter commercial approval.'))
            order = record._check_quotation_binding()
            order.lock_for_update(allow_referencing=True)
            if order.state not in ('draft', 'sent'):
                raise UserError(_('The fixture needs an unconfirmed native Sales quotation.'))
            if not record.vessel_ids:
                raise UserError(_('Select at least one fixture vessel before requesting approval.'))
            record._check_related_terms_access()
            # Live native amounts and line/tax parameters are validated and
            # captured by this same payload during request creation.
            order._mg_charter_quote_payload()
        return super()._submit_approval(emergency=emergency, revalidation=False)

    def _mg_quote_changed(self):
        """Serialize a native quotation material mutation with its approval.

        Called only by the private Sales bridge after ordinary actor rights
        checks. A shared parent revision makes child-only concurrent edits
        conflict with an approval snapshot instead of silently winning.
        """
        self.check_access('write')
        self.lock_for_update()
        if any(record.state in ('fixed', 'cancelled') for record in self):
            raise UserError(_('The quotation terms of a fixed or cancelled fixture are frozen.'))
        for record in self:
            record._approval_touch_content()
            if record.state in ('pending', 'approved'):
                record._transition('draft', {'pending', 'approved'})
                record._log_event('approval_invalidated', 'Native Sales quotation terms changed.')
        return True

    def _check_chartering_manager(self):
        if not self.env.su and not self.env.user.has_group('mg_chartering.group_chartering_manager'):
            raise AccessError(_('Explicit chartering manager permission is required to fix or cancel a fixture.'))

    def _check_commercial_confirmation(self):
        """The single guard consumed by fixture and native Sales confirmation."""
        self._check_chartering_manager()
        self.check_access('write')
        self.lock_for_update()
        for record in self:
            if record.state != 'approved':
                raise UserError(_('Only an independently approved fixture can be fixed.'))
            order = record._check_quotation_binding()
            order.lock_for_update(allow_referencing=True)
            if order.state not in ('draft', 'sent'):
                raise UserError(_('Confirm the fixture only from an unconfirmed Sales quotation.'))
            record._require_approved()
            if not record.vessel_ids:
                raise UserError(_('Select at least one fixture vessel.'))
            record._check_related_terms_access()
            agreement = record.agreement_id
            # Amendment activation changes the predecessor's exclusive cutover.
            # Serialize consuming this version with that change, without
            # requiring the commercial manager to edit legal contract terms.
            if agreement:
                agreement.lock_for_update(allow_referencing=True)
            if not agreement or agreement.state not in ('active', 'superseded') or not agreement.activated_at:
                raise UserError(_('Select an activated contract version before fixing the fixture.'))
            if record.vessel_ids - agreement.vessel_ids:
                raise UserError(_('The activated contract version must cover every fixture vessel.'))
            if (agreement.effective_from > record.laycan_from
                    or (agreement.effective_until and agreement.effective_until < record.laycan_to)
                    or (agreement.superseded_on and agreement.superseded_on <= record.laycan_to)):
                raise UserError(_('The selected activated contract version must cover the entire laycan window.'))
        return True

    def _mg_mark_fixed(self):
        self.check_access('write')
        self.lock_for_update()
        for record in self:
            if record.state == 'fixed' and record.sale_order_id.state == 'sale':
                continue
            if record.state != 'approved' or record.sale_order_id.state != 'sale':
                raise UserError(_('Record a fixed fixture only after successful native Sales confirmation.'))
            record._require_approved()
            super(CharterFixture, record).write({'fixed_at': fields.Datetime.now(),
                'fixed_by_id': self.env.uid})
            record._transition('fixed', {'approved'})
            record._log_event('fixture_fixed', 'Native Sales order %s confirmed.' % record.sale_order_id.id)
        return True

    def _mg_mark_cancelled(self):
        self._check_chartering_manager()
        self.check_access('write')
        self.lock_for_update()
        for record in self:
            if record.sale_order_id.state != 'cancel':
                raise UserError(_('Cancel the native Sales order before recording fixture cancellation.'))
            if record.state != 'cancelled':
                record._transition('cancelled', {'draft', 'pending', 'approved', 'rejected', 'fixed'})
                record._log_event('fixture_cancelled', 'Native Sales order %s cancelled; posted invoices remain under native Accounting.' % record.sale_order_id.id)
        return True

    def action_fix(self):
        self._check_commercial_confirmation()
        # No independent invoice path and no automatic customer email.
        return self.mapped('sale_order_id').with_context(send_email=False).action_confirm()

    def action_cancel(self):
        self._check_chartering_manager()
        self.check_access('write')
        self.lock_for_update()
        for record in self:
            record._check_quotation_binding()
        return self.mapped('sale_order_id').action_cancel()

    def action_reset_approval(self):
        self.check_access('write')
        self.lock_for_update()
        if any(record.state in ('fixed', 'cancelled') for record in self):
            raise UserError(_('Fixed and cancelled fixtures remain historical; use a new quotation and fixture.'))
        self._transition('draft', {'pending', 'approved', 'rejected'})
        return True

    def action_open_sale_order(self):
        self.ensure_one()
        self.check_access('read')
        self.sale_order_id.check_access('read')
        return {'type': 'ir.actions.act_window', 'name': _('Sales Quotation'),
            'res_model': 'sale.order', 'view_mode': 'form', 'views': [(False, 'form')],
            'res_id': self.sale_order_id.id, 'target': 'current'}

    def copy(self, default=None):
        raise UserError(_('Create a new fixture with its own unbound native Sales quotation.'))
