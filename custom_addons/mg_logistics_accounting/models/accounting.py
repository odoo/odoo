from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


DIMENSIONS = ('mg_shipment_id', 'mg_voyage_id', 'mg_trip_id')
INCOME_TYPES = ('income', 'income_other')
EXPENSE_TYPES = ('expense', 'expense_other', 'expense_depreciation', 'expense_direct_cost')
PNL_TYPES = INCOME_TYPES + EXPENSE_TYPES
REPORT_MEASURES = {'mg_revenue', 'mg_cost', 'mg_margin'}


class LogisticsAccountingDimensions(models.AbstractModel):
    _name = 'mg.logistics.accounting.dimensions'
    _description = 'Company checked logistics accounting dimensions'

    mg_shipment_id = fields.Many2one('mg.shipment', string='Logistics Shipment',
                                    check_company=True, ondelete='restrict', index=True)
    mg_voyage_id = fields.Many2one('mg.voyage', string='Marine Voyage',
                                  check_company=True, ondelete='restrict', index=True)
    mg_trip_id = fields.Many2one('mg.transport.trip', string='Land Trip',
                                check_company=True, ondelete='restrict', index=True)

    @api.constrains('company_id', *DIMENSIONS)
    def _mg_check_dimension_companies(self):
        # Purchase's base model does not set _check_company_auto in Odoo 19.
        # Check these added fields explicitly without changing core PO behavior.
        for record in self:
            for field_name in DIMENSIONS:
                target = record[field_name]
                if target:
                    target.check_access('read')
                    if target.company_id != record.company_id:
                        raise ValidationError(_('Logistics dimensions must belong to the document company.'))

    def _mg_dimension_values(self):
        self.ensure_one()
        return {field_name: self[field_name].id for field_name in DIMENSIONS}


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'mg.logistics.accounting.dimensions']

    def _mg_lock_dimensions(self):
        if not self:
            return
        self.check_access('write')
        self.flush_recordset(['state'])
        # Narrow SQL row lock only; operational changes use the ORM.
        self.env.cr.execute('SELECT id FROM account_move WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(self.ids)])
        self.invalidate_recordset(['state'])

    def write(self, vals):
        if set(DIMENSIONS) & vals.keys():
            self._mg_lock_dimensions()
        for move in self.filtered(lambda record: record.state == 'posted'):
            if any(field_name in vals and (vals[field_name] or False) != move[field_name].id
                   for field_name in DIMENSIONS):
                raise UserError(_('Reset the entry to draft under standard accounting controls before changing logistics dimensions.'))
        return super().write(vals)

    def _post(self, soft=True):
        # Header dimensions are defaults, not a replacement for line allocation.
        # Explicit line values survive consolidated purchase invoices.
        logistics_moves = self.filtered(lambda move: any(move[field_name] for field_name in DIMENSIONS)
                                        or any(move.line_ids.mapped(field_name) for field_name in DIMENSIONS))
        logistics_moves._mg_lock_dimensions()
        for move in logistics_moves:
            defaults = {key: value for key, value in move._mg_dimension_values().items() if value}
            if not defaults:
                continue
            for line in move.line_ids.filtered(lambda record: record.account_id.account_type in PNL_TYPES):
                missing = {key: value for key, value in defaults.items() if not line[key]}
                if missing:
                    line.write(missing)
        return super()._post(soft=soft)


class AccountMoveLine(models.Model):
    _name = 'account.move.line'
    _inherit = ['account.move.line', 'mg.logistics.accounting.dimensions']

    mg_revenue = fields.Monetary(string='Logistics Revenue', currency_field='company_currency_id',
                                 compute='_compute_mg_profitability', store=True)
    mg_cost = fields.Monetary(string='Logistics Cost', currency_field='company_currency_id',
                              compute='_compute_mg_profitability', store=True)
    mg_margin = fields.Monetary(string='Logistics Margin', currency_field='company_currency_id',
                                compute='_compute_mg_profitability', store=True)

    @api.depends('balance', 'account_id.account_type')
    def _compute_mg_profitability(self):
        # Derived report measures only. Odoo balance remains the accounting source.
        for line in self:
            line.mg_revenue = -line.balance if line.account_id.account_type in INCOME_TYPES else 0
            line.mg_cost = line.balance if line.account_id.account_type in EXPENSE_TYPES else 0
            line.mg_margin = line.mg_revenue - line.mg_cost

    @api.model_create_multi
    def create(self, vals_list):
        if any(REPORT_MEASURES & values.keys() for values in vals_list):
            raise AccessError(_('Profitability measures are derived from the accounting balance.'))
        records = super().create(vals_list)
        if any(line.parent_state == 'posted' and any(line[name] for name in DIMENSIONS) for line in records):
            raise UserError(_('Add logistics journal items while the entry is in draft.'))
        return records

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        for field_name in REPORT_MEASURES:
            values.pop(field_name, None)
        return values

    def write(self, vals):
        if REPORT_MEASURES & vals.keys():
            raise AccessError(_('Profitability measures are derived from the accounting balance.'))
        if set(DIMENSIONS) & vals.keys():
            self.move_id._mg_lock_dimensions()
            self.invalidate_recordset(['parent_state'])
        for line in self.filtered(lambda record: record.parent_state == 'posted'):
            if any(field_name in vals and (vals[field_name] or False) != line[field_name].id
                   for field_name in DIMENSIONS):
                raise UserError(_('Logistics dimensions on posted journal items are immutable.'))
        return super().write(vals)


class SaleOrder(models.Model):
    _name = 'sale.order'
    _inherit = ['sale.order', 'mg.logistics.accounting.dimensions']

    def _prepare_invoice(self):
        values = super()._prepare_invoice()
        values.update(self._mg_dimension_values())
        return values

    def _get_invoice_grouping_keys(self):
        # Different logistics documents cannot silently inherit the first header.
        return super()._get_invoice_grouping_keys() + list(DIMENSIONS)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _prepare_invoice_line(self, **optional_values):
        values = super()._prepare_invoice_line(**optional_values)
        values.update(self.order_id._mg_dimension_values())
        return values


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'mg.logistics.accounting.dimensions']


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    def _prepare_account_move_line(self, move=False):
        values = super()._prepare_account_move_line(move=move)
        values.update(self.order_id._mg_dimension_values())
        return values
