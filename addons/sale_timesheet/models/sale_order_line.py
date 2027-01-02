# Part of Odoo. See LICENSE file for full copyright and licensing details.
from collections import defaultdict

from odoo import api, fields, models, _
from odoo.fields import Domain
from odoo.tools import format_duration


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    qty_delivered_method = fields.Selection(selection_add=[('timesheet', 'Timesheets')])
    analytic_line_ids = fields.One2many(domain=[('project_id', '=', False)])  # only analytic lines, not timesheets (since this field determine if SO line came from expense)
    remaining_hours_available = fields.Boolean(compute='_compute_remaining_hours_available', compute_sudo=True)
    remaining_hours = fields.Float('Time Remaining on SO', compute='_compute_remaining_hours', compute_sudo=True, store=True)
    has_displayed_warning_upsell = fields.Boolean('Has Displayed Warning Upsell', copy=False, export_string_translation=False)
    timesheet_ids = fields.One2many('account.analytic.line', 'so_line', domain=[('project_id', '!=', False)], string='Timesheets', export_string_translation=False)

    @api.depends('remaining_hours_available', 'remaining_hours')
    @api.depends_context('with_remaining_hours', 'company')
    def _compute_display_name(self):
        super()._compute_display_name()
        with_remaining_hours = self.env.context.get('with_remaining_hours') and not self.env.context.get('skip_remaining_hours', False)
        if with_remaining_hours and any(line.remaining_hours_available for line in self):
            company = self.env.company
            encoding_uom = company.timesheet_encode_uom_id
            is_hour = is_day = False
            unit_label = ''
            if encoding_uom == self.env.ref('uom.product_uom_hour'):
                is_hour = True
                unit_label = _('remaining')
            elif encoding_uom == self.env.ref('uom.product_uom_day'):
                is_day = True
                unit_label = _('days remaining')
            for line in self:
                if line.remaining_hours_available:
                    remaining_time = ''
                    if is_hour:
                        remaining_time = f' ({format_duration(line.remaining_hours)} {unit_label})'
                    elif is_day:
                        remaining_days = company.project_time_mode_id._compute_quantity(line.remaining_hours, encoding_uom, round=False)
                        remaining_time = f' ({remaining_days:.02f} {unit_label})'
                    name = f'{line.display_name}{remaining_time}'
                    line.display_name = name

    @api.depends('product_id.service_policy', 'product_uom_id')
    def _compute_remaining_hours_available(self):
        for line in self:
            is_ordered_prepaid = line.product_id.service_policy == 'ordered_prepaid'
            is_time_product = line.product_uom_id and line.product_uom_id._has_common_reference(self.env.ref('uom.product_uom_hour'))
            line.remaining_hours_available = is_ordered_prepaid and is_time_product

    @api.depends('remaining_hours_available', 'qty_delivered', 'qty_delivered_method', 'product_uom_qty', 'product_uom_id')
    def _compute_remaining_hours(self):
        uom_hour = self.env.ref('uom.product_uom_hour')
        ts_lines = self.filtered(lambda line: line.remaining_hours_available and line.qty_delivered_method == 'timesheet')
        mapped_hours = defaultdict(float)
        if ts_lines:
            for uom, so_line, unit_amount in self.env['account.analytic.line'].sudo()._read_group(
                Domain.AND([
                    ts_lines._timesheet_compute_delivered_quantity_domain(),
                    [('so_line', 'in', ts_lines.ids)],
                ]),
                ['product_uom_id', 'so_line'],
                ['unit_amount:sum'],
            ):
                if uom:
                    mapped_hours[so_line.id] += uom._compute_quantity(unit_amount, uom_hour, round=False)
        for line in self:
            if not line.remaining_hours_available:
                line.remaining_hours = False
            elif line.qty_delivered_method == 'timesheet':
                line.remaining_hours = line.product_uom_id._compute_quantity(line.product_uom_qty, uom_hour, round=False) - mapped_hours[line.id]
            else:
                line.remaining_hours = line.product_uom_id._compute_quantity(line.product_uom_qty - line.qty_delivered, uom_hour, round=False)

    @api.depends('product_id')
    def _compute_qty_delivered_method(self):
        """ Sale Timesheet module compute delivered qty for product [('type', 'in', ['service']), ('service_type', '=', 'timesheet')] """
        super()._compute_qty_delivered_method()
        for line in self:
            if not line.is_expense and line.product_id.type == 'service' and line.product_id.service_type == 'timesheet':
                line.qty_delivered_method = 'timesheet'

    @api.depends('analytic_line_ids.project_id', 'project_id.pricing_type')
    def _compute_qty_delivered(self):
        super()._compute_qty_delivered()

    def _prepare_qty_delivered(self):
        delivered_qties = super()._prepare_qty_delivered()
        lines_by_timesheet = self.filtered(lambda sol: sol.qty_delivered_method == 'timesheet')
        domain = lines_by_timesheet._timesheet_compute_delivered_quantity_domain()
        mapping = lines_by_timesheet.sudo()._get_delivered_quantity_by_analytic(domain)
        for line in lines_by_timesheet:
            delivered_qties[line] = mapping.get(line.id or line._origin.id, 0.0)
        return delivered_qties

    def _timesheet_compute_delivered_quantity_domain(self):
        """ Hook for validated timesheet in addionnal module """
        domain = [('project_id', '!=', False)]
        if self.env.context.get('accrual_entry_date'):
            domain += [('date', '<=', self.env.context['accrual_entry_date'])]
        return domain

    ###########################################
    # Service : Project and task generation
    ###########################################

    def _convert_qty_company_hours(self, dest_company):
        company_time_uom_id = dest_company.project_time_mode_id
        allocated_hours = 0.0
        product_uom = self.product_uom_id
        if product_uom == self.env.ref('uom.product_uom_unit'):
            product_uom = self.env.ref('uom.product_uom_hour')
        if product_uom._has_common_reference(company_time_uom_id):
            if product_uom != company_time_uom_id:
                allocated_hours = product_uom._compute_quantity(self.product_uom_qty, company_time_uom_id, rounding_method='HALF-UP')
            else:
                allocated_hours = self.product_uom_qty
        return allocated_hours

    def _timesheet_create_project(self):
        project = super()._timesheet_create_project()
        # we can skip all the allocated hours calculation if allocated hours is already set on the template project
        if self.product_id.project_template_id.allocated_hours:
            project.write({
                'allocated_hours': self.product_id.project_template_id.allocated_hours,
                'allow_timesheets': True,
            })
            return project
        project_uom = self.company_id.project_time_mode_id
        uom_unit = self.env.ref('uom.product_uom_unit')
        uom_hour = self.env.ref('uom.product_uom_hour')

        # dict of inverse factors for each relevant UoM found in SO
        factor_per_id = {
            uom.id: uom.factor
            for uom in self.order_id.order_line.product_uom_id
            if uom._has_common_reference(project_uom)
        }
        # if sold as units, assume hours for time allocation
        factor_per_id[uom_unit.id] = uom_hour.factor

        allocated_hours = 0.0
        # method only called once per project, so also allocate hours for
        # all lines in SO that will share the same project
        for line in self.order_id.order_line:
            if line.is_service \
                    and line.product_id.service_tracking in ['task_in_project', 'project_only'] \
                    and line.product_id.project_template_id == self.product_id.project_template_id \
                    and line.product_uom_id.id in factor_per_id:
                uom_factor = factor_per_id[line.product_uom_id.id] / project_uom.factor
                allocated_hours += line.product_uom_qty * uom_factor

        project.write({
            'allocated_hours': allocated_hours,
            'allow_timesheets': True,
        })
        return project

    def _timesheet_create_project_prepare_values(self):
        """Generate project values"""
        values = super()._timesheet_create_project_prepare_values()
        values['allow_billable'] = True
        return values

    def _recompute_qty_to_invoice(self, start_date, end_date):
        """ Recompute the qty_to_invoice field for product containing timesheets

            Search the existed timesheets between the given period in parameter.
            Retrieve the unit_amount of this timesheet and then recompute
            the qty_to_invoice for each current product.

            :param start_date: the start date of the period
            :param end_date: the end date of the period
        """
        lines_by_timesheet = self.filtered(
            lambda sol:
            sol.product_id
            and sol.product_id._is_delivered_timesheet()
            and sol.invoice_status == 'to invoice')
        domain = Domain(lines_by_timesheet._timesheet_compute_delivered_quantity_domain())
        credit_notes = self.order_id.invoice_ids.filtered(lambda am: am.state == 'posted' and am.move_type == 'out_refund' and am.reversed_entry_id)
        refund_account_moves = credit_notes.reversed_entry_id
        timesheet_domain = Domain('timesheet_invoice_id', '=', False) | Domain('timesheet_invoice_id.state', '=', 'cancel') & Domain('timesheet_invoice_id.payment_state', '!=', 'invoicing_legacy')
        if refund_account_moves:
            credited_timesheet_domain = Domain('timesheet_invoice_id.state', '=', 'posted') & Domain('timesheet_invoice_id', 'in', refund_account_moves.ids)
            timesheet_domain |= credited_timesheet_domain
        domain &= timesheet_domain
        period_domain = Domain.TRUE
        if start_date:
            period_domain &= Domain('date', '>=', start_date)
        if end_date:
            period_domain &= Domain('date', '<=', end_date)
        mapping = lines_by_timesheet.sudo()._get_delivered_quantity_by_analytic(domain & period_domain)
        # Check the same eligible timesheets as the sudoed quantity computation.
        lines_with_timesheets_outside_period = {
            line.id
            for line, __ in self.env['account.analytic.line'].sudo()._read_group(
                domain & ~period_domain & Domain('so_line', 'in', lines_by_timesheet.ids),
                ['so_line'],
                ['__count'],
            )
        } if start_date or end_date else set()

        for line in lines_by_timesheet:
            period_qty = mapping.get(line.id, 0.0)
            remaining_qty = line.qty_delivered - line.qty_invoiced
            if line.invoice_lines.move_id & credit_notes:
                # `qty_delivered - qty_invoiced` to prevent over-billing
                # when credit notes complicate the invoiced state
                qty_to_invoice = max(0.0, min(period_qty, remaining_qty))
            else:
                qty_to_invoice = period_qty
                uom = line.product_uom_id
                # Reconcile rounding when the selection includes all eligible timesheets.
                if (
                    period_qty > 0.0
                    and remaining_qty > 0.0
                    and line.id not in lines_with_timesheets_outside_period
                    and uom.compare(abs(period_qty - remaining_qty), uom.rounding) <= 0
                ):
                    qty_to_invoice = remaining_qty
            if qty_to_invoice:
                line.qty_to_invoice = qty_to_invoice
            elif start_date or end_date:
                prev_inv_status = line.invoice_status
                line.qty_to_invoice = qty_to_invoice
                line.invoice_status = prev_inv_status

    def _get_action_per_item(self):
        """ Get action per Sales Order Item

            When the Sales Order Item contains a service product then the action will be View Timesheets.

            :returns: Dict containing id of SOL as key and the action as value
        """
        action_per_sol = super()._get_action_per_item()
        timesheet_action = self.env.ref('sale_timesheet.timesheet_action_from_sales_order_item').id
        timesheet_ids_per_sol = {}
        if self.env.user.has_group('hr_timesheet.group_hr_timesheet_user'):
            timesheet_read_group = self.env['account.analytic.line']._read_group([('so_line', 'in', self.ids), ('project_id', '!=', False)], ['so_line'], ['id:array_agg'])
            timesheet_ids_per_sol = {so_line.id: ids for so_line, ids in timesheet_read_group}
        for sol in self:
            timesheet_ids = timesheet_ids_per_sol.get(sol.id, [])
            if sol.is_service and len(timesheet_ids) > 0:
                action_per_sol[sol.id] = timesheet_action, timesheet_ids[0] if len(timesheet_ids) == 1 else False
        return action_per_sol

    @api.model
    def _get_product_service_policy(self):
        return super()._get_product_service_policy() + ['delivered_timesheet']
