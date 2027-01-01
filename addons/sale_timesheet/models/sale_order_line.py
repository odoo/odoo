# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, _
from odoo.fields import Domain
from odoo.tools import float_compare


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    qty_delivered_method = fields.Selection(selection_add=[('timesheet', 'Timesheets')])
    analytic_line_ids = fields.One2many(domain=[('project_id', '=', False)])  # only analytic lines, not timesheets (since this field determine if SO line came from expense)
    remaining_hours_available = fields.Boolean(compute='_compute_remaining_hours_available', compute_sudo=True)
    remaining_hours = fields.Float('Time Remaining on SO', compute='_compute_remaining_hours', compute_sudo=True, store=True)
    has_displayed_warning_upsell = fields.Boolean('Has Displayed Warning Upsell', copy=False, export_string_translation=False)
    timesheet_ids = fields.One2many('account.analytic.line', 'so_line', domain=[('project_id', '!=', False)], string='Timesheets', export_string_translation=False)

    @api.depends('remaining_hours_available', 'remaining_hours')
    @api.depends_context('with_remaining_hours', 'company', 'formatted_display_name')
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
            elif encoding_uom == self.env.ref('uom.product_uom_day'):
                is_day = True
                unit_label = _('days remaining')
            for line in self:
                if line.remaining_hours_available:
                    remaining_time = ''
                    if is_hour:
                        remaining_time = f' ({self.env["account.analytic.line"]._format_portal_hours(line.remaining_hours)})'
                    elif is_day:
                        remaining_days = company.project_time_mode_id._compute_quantity(line.remaining_hours, encoding_uom, round=False)
                        remaining_time = f' ({remaining_days:.02f} {unit_label})'
                    if self.env.context.get('formatted_display_name'):
                        name = f'{line.display_name} --{remaining_time}--'
                    else:
                        name = f'{line.display_name}{remaining_time}'
                    line.display_name = name

    @api.depends('product_id.service_policy', 'product_uom_id')
    def _compute_remaining_hours_available(self):
        for line in self:
            is_ordered_prepaid = line.product_id.service_policy == 'ordered_prepaid'
            is_time_product = line.product_uom_id and line.product_uom_id._has_common_reference(self.env.ref('uom.product_uom_hour'))
            line.remaining_hours_available = is_ordered_prepaid and is_time_product

    @api.depends('remaining_hours_available', 'qty_delivered', 'product_uom_qty', 'product_uom_id')
    def _compute_remaining_hours(self):
        uom_hour = self.env.ref('uom.product_uom_hour')
        for line in self:
            remaining_hours = None
            if line.remaining_hours_available:
                qty_left = line.product_uom_qty - line.qty_delivered
                remaining_hours = line.product_uom_id._compute_quantity(qty_left, uom_hour, round=False)
            line.remaining_hours = remaining_hours

    @api.depends('analytic_line_ids.project_id', 'project_id.pricing_type')
    def _compute_qty_delivered(self):
        super()._compute_qty_delivered()

    def _prepare_qty_delivered(self):
        delivered_qties = super()._prepare_qty_delivered()
        lines_by_timesheet = self.filtered(lambda sol: sol.qty_delivered_method == 'timesheet')
        domain = lines_by_timesheet._timesheet_compute_delivered_quantity_domain()
        mapping = lines_by_timesheet.sudo()._get_delivered_quantity_by_analytic(domain)
        for line in lines_by_timesheet:
            delivered_qties[line] += mapping.get(line.id or line._origin.id, 0.0)
        return delivered_qties

    def _timesheet_compute_delivered_quantity_domain(self):
        """ Hook for validated timesheet in addionnal module """
        domain = [('project_id', '!=', False)]
        if self.env.context.get('accrual_entry_date'):
            domain += [('date', '<=', self.env.context['accrual_entry_date'])]
        return domain

    @api.model
    def _get_delivered_quantity_by_analytic_domain(self):
        """"To make sure we don't consider timesheets while computing delivered quantities
        from non timesheet AALs (e.g. Services and Materials)"""
        domain = super()._get_delivered_quantity_by_analytic_domain()
        return Domain.AND([domain, Domain('project_id', '=', False)])

    def _compute_field_value(self, field):
        if field.name != 'qty_delivered' or self.env.context.get('mail_activity_automation_skip'):
            return super()._compute_field_value(field)
        prepaid_lines = self.filtered(lambda sol:
            sol.id
            and sol.is_service
            and sol.product_id.service_policy == 'ordered_prepaid'
        )
        previous_qty_delivered = {line.id: line.qty_delivered for line in prepaid_lines}
        super()._compute_field_value(field)
        # Only newly delivered time can trigger the upsell activity
        precision = self.env['decimal.precision'].precision_get('Product Unit')
        newly_delivered_lines = prepaid_lines.filtered(lambda sol:
            float_compare(sol.qty_delivered, previous_qty_delivered[sol.id], precision_digits=precision) > 0
        )
        upsellable_orders = newly_delivered_lines.order_id.filtered(lambda so:
            so.state == 'sale'
            and (so.user_id or so.partner_id.user_id)  # salesperson needed to assign upsell activity
        )
        for order in upsellable_orders:
            upsellable_lines = order._get_prepaid_service_lines_to_upsell() & newly_delivered_lines
            if upsellable_lines:
                order._create_upsell_activity()
                # We want to display only one time the warning for each SOL
                upsellable_lines.write({'has_displayed_warning_upsell': True})

    def write(self, vals):
        if 'product_uom_qty' in vals:
            precision = self.env['decimal.precision'].precision_get('Product Unit')
            new_uom = self.env['uom.uom'].browse(vals.get('product_uom_id'))
            self.filtered(lambda sol:
                sol.has_displayed_warning_upsell
                and float_compare(
                    (new_uom or sol.product_uom_id)._compute_quantity(vals['product_uom_qty'], sol.product_uom_id, round=False),
                    sol.product_uom_qty,
                    precision_digits=precision,
                ) > 0
            ).write({'has_displayed_warning_upsell': False})
        return super().write(vals)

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
        timesheet_domain = Domain('reinvoice_move_id', '=', False) | Domain('reinvoice_move_id.state', '=', 'cancel') & Domain('reinvoice_move_id.payment_state', '!=', 'invoicing_legacy')
        if refund_account_moves:
            credited_timesheet_domain = Domain('reinvoice_move_id.state', '=', 'posted') & Domain('reinvoice_move_id', 'in', refund_account_moves.ids)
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

        rounding = 10 ** -self.env['decimal.precision'].precision_get('Product Unit')
        for line in lines_by_timesheet:
            period_qty = mapping.get(line.id, 0.0)
            remaining_qty = line.qty_delivered - line.qty_invoiced
            if line.invoice_lines.move_id & credit_notes:
                # `qty_delivered - qty_invoiced` to prevent over-billing
                # when credit notes complicate the invoiced state
                qty_to_invoice = max(0.0, min(period_qty, remaining_qty))
            else:
                qty_to_invoice = period_qty
                # Reconcile rounding when the selection includes all eligible timesheets.
                if (
                    period_qty > 0.0
                    and remaining_qty > 0.0
                    and line.id not in lines_with_timesheets_outside_period
                    and line.product_uom_id.compare(abs(period_qty - remaining_qty), rounding) <= 0
                ):
                    qty_to_invoice = remaining_qty
            if qty_to_invoice:
                line.qty_to_invoice = qty_to_invoice
            elif start_date or end_date:
                prev_inv_status = line.invoice_status
                line.qty_to_invoice = qty_to_invoice
                line.invoice_status = prev_inv_status

    @api.model
    def _get_product_service_policy(self):
        return super()._get_product_service_policy() + ['delivered_timesheet']

    def _is_line_reinvoicable(self):
        """If line is supposed to be delivered based on a timesheet then we skip the expense policy
        check in super."""
        if self.product_id.service_type == 'timesheet':
            return (
                not self.is_expense
                and self.product_id.invoice_policy == 'delivery'
            )

        return super()._is_line_reinvoicable()

    @api.depends('analytic_line_ids.amount', 'qty_delivered_method')
    def _compute_purchase_price(self):
        # filter out the sale.order.lines called by this override of _compute_purchase_price for which
        # we don't want the purchase price to be recomputed. Without filtring out the sale.order.lines
        # for which the recomputation was triggered by a depency from another override of _compute_purchase_price
        service_non_timesheet_sols = self.filtered(
            lambda sol: not sol.is_expense and sol.is_service and
            sol.product_id.service_policy in ['ordered_prepaid', 'delivered_manual', 'delivered_milestones'] and
            sol.state == 'sale' and sol.purchase_price != 0
        )
        timesheet_sols = self.filtered(
            lambda sol: sol.qty_delivered_method == 'timesheet' and not sol.product_id.standard_price
        )
        super(SaleOrderLine, self - timesheet_sols - service_non_timesheet_sols)._compute_purchase_price()
        if timesheet_sols:
            group_amount = self.env['account.analytic.line']._read_group(
                [('so_line', 'in', timesheet_sols.ids), ('project_id', '!=', False)],
                ['so_line'],
                ['amount:sum', 'unit_amount:sum'])
            mapped_sol_timesheet_amount = {
                so_line.id: - amount_sum / unit_amount_sum if unit_amount_sum else 0.0
                for so_line, amount_sum, unit_amount_sum in group_amount
            }
            for line in timesheet_sols:
                line = line.with_company(line.company_id)
                product_cost = mapped_sol_timesheet_amount.get(line.id, line.product_id.standard_price)
                product_uom = line.product_uom_id or line.product_id.uom_id
                if product_uom != line.company_id.project_time_mode_id:
                    product_cost = product_uom._compute_quantity(
                        product_cost,
                        line.company_id.project_time_mode_id
                    )

                line.purchase_price = line._convert_to_sol_currency(
                    product_cost, line.product_id.cost_currency_id)
