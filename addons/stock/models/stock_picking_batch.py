# Part of Odoo. See LICENSE file for full copyright and licensing details.
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.fields import Domain

from odoo.addons.stock.models.stock_move import PROCUREMENT_PRIORITIES


class StockPickingBatch(models.Model):
    _name = 'stock.picking.batch'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = "Batch Transfer"
    _order = "priority desc, name desc"

    name = fields.Char(
        string='Batch Transfer', default=lambda self: _('New'),
        copy=False, required=True, readonly=True)
    description = fields.Char('Description')
    user_id = fields.Many2one(
        'res.users', string='Responsible', tracking=True, check_company=True)
    company_id = fields.Many2one(
        'res.company', string="Company", required=True, readonly=True,
        index=True, default=lambda self: self.env.company)
    picking_ids = fields.One2many(
        'stock.picking', 'batch_id', string='Transfers',
        ui_domain="[('id', 'in', allowed_picking_ids)]", check_company=True,
        help='List of transfers associated to this batch')
    show_check_availability = fields.Boolean(
        compute='_compute_show_check_availability',
        string='Show Reserve Button')
    show_allocation = fields.Boolean(
        compute='_compute_show_allocation',
        string='Show Allocation Button')
    allowed_picking_ids = fields.One2many('stock.picking', compute='_compute_allowed_picking_ids')
    move_ids = fields.One2many(
        'stock.move', string="Stock moves", compute='_compute_move_ids')
    move_line_ids = fields.One2many(
        'stock.move.line', string='Stock move lines',
        compute='_compute_move_line_ids', inverse='_set_move_line_ids', search='_search_move_line_ids')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'In progress'),
        ('done', 'Done'),
        ('cancel', 'Cancelled')], default='draft',
        store=True, compute='_compute_state',
        copy=False, tracking=True, required=True, readonly=True, index=True)
    priority = fields.Selection(PROCUREMENT_PRIORITIES, string='Priority', default='0')
    picking_type_id = fields.Many2one(
        'stock.picking.type', 'Operation Type', check_company=True, copy=False,
        index=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse', related='picking_type_id.warehouse_id')
    picking_type_code = fields.Selection(
        related='picking_type_id.code')
    scheduled_date = fields.Datetime(
        'Scheduled Date', copy=False, store=True, readonly=False, compute="_compute_scheduled_date",
        help="""Scheduled date for the transfers to be processed.
              - If manually set then scheduled date for all transfers in batch will automatically update to this date.
              - If not manually changed and transfers are added/removed/updated then this will be their earliest scheduled date
                but this scheduled date will not be set for all transfers in batch.""")
    end_date = fields.Datetime('End Date', compute='_compute_end_date', store=True)
    is_wave = fields.Boolean('This batch is a wave')
    show_lots_text = fields.Boolean(compute='_compute_show_lots_text')
    estimated_shipping_weight = fields.Float(
        "shipping_weight", compute='_compute_shipping_weight', digits='Product Unit')
    estimated_shipping_volume = fields.Float(
        "shipping_volume", compute='_compute_shipping_volume', digits='Product Unit')
    properties = fields.Properties('Properties', definition='picking_type_id.batch_properties_definition', copy=True)

    @api.depends('description')
    @api.depends_context('add_to_existing_batch')
    def _compute_display_name(self):
        if not self.env.context.get('add_to_existing_batch'):
            return super()._compute_display_name()
        for batch in self:
            batch.display_name = f"{batch.name}: {batch.description}" if batch.description else batch.name

    @api.depends('scheduled_date')
    def _compute_end_date(self):
        for batch in self:
            if not batch.end_date or (batch.scheduled_date and batch.end_date < batch.scheduled_date):
                batch.end_date = batch.scheduled_date + timedelta(hours=1) if batch.scheduled_date else False

    @api.depends('picking_type_id')
    def _compute_show_lots_text(self):
        for batch in self:
            batch.show_lots_text = batch.picking_ids and batch.picking_ids[0].show_lots_text

    def _get_outermost_packages(self):
        """ Outermost packages of the pickings in self: from the package history for done pickings, from move lines otherwise. """
        done_pickings = self.picking_ids.filtered(lambda p: p.state == 'done')
        return (self.picking_ids - done_pickings).move_line_ids.result_package_id.outermost_package_id | done_pickings.package_history_ids.outermost_dest_id

    def _compute_shipping_weight(self):
        done_pickings = self.picking_ids.filtered(lambda p: p.state == 'done')

        ongoing_outermost_packages = (self.picking_ids - done_pickings).move_line_ids.result_package_id.outermost_package_id

        __, all_ongoing_pack_ids = ongoing_outermost_packages._get_all_children_package_dest_ids()
        direct_done_children_by_pack, all_done_pack_ids = done_pickings.package_history_ids._get_all_history_children_package_dest_ids()

        in_scope_ongoing_pack_ids = set(self.env['stock.package'].search_fetch([('id', 'in', all_ongoing_pack_ids), ('picking_ids', 'in', self.picking_ids.ids)]).ids)
        in_scope_pack_ids = in_scope_ongoing_pack_ids | all_done_pack_ids

        defined_weights_per_pack = self.env['stock.package']._get_defined_weights_per_package(in_scope_pack_ids)
        content_weight_per_picking = self.picking_ids._get_content_weight_per_pickings(in_scope_pack_ids)

        for batch in self:
            weight = sum(picking.weight_bulk for picking in batch.picking_ids)
            for package in batch._get_outermost_packages():
                weight += package._get_effective_weight_in_pickings(batch.picking_ids, defined_weights_per_pack, content_weight_per_picking, in_scope_ongoing_pack_ids, direct_done_children_by_pack)
            batch.estimated_shipping_weight = weight

    def _compute_shipping_volume(self):
        done_pickings = self.picking_ids.filtered(lambda p: p.state == 'done')

        ongoing_outermost_packages = (self.picking_ids - done_pickings).move_line_ids.result_package_id.outermost_package_id

        __, all_ongoing_pack_ids = ongoing_outermost_packages._get_all_children_package_dest_ids()
        direct_done_children_by_pack, all_done_pack_ids = done_pickings.package_history_ids._get_all_history_children_package_dest_ids()

        in_scope_ongoing_pack_ids = set(self.env['stock.package'].search_fetch([('id', 'in', all_ongoing_pack_ids), ('picking_ids', 'in', self.picking_ids.ids)]).ids)
        in_scope_pack_ids = in_scope_ongoing_pack_ids | all_done_pack_ids

        defined_volumes_per_pack = self.env['stock.package']._get_defined_volume_per_package(in_scope_pack_ids)
        content_volume_per_picking = self.picking_ids._get_content_volume_per_pickings(in_scope_pack_ids)

        for batch in self:
            volume = sum(picking.bulk_volume for picking in batch.picking_ids)
            for package in batch._get_outermost_packages():
                volume += package._get_effective_volume_in_pickings(batch.picking_ids, defined_volumes_per_pack, content_volume_per_picking, in_scope_ongoing_pack_ids, direct_done_children_by_pack)
            batch.estimated_shipping_volume = volume

    @api.depends('company_id', 'picking_type_id', 'state')
    def _compute_allowed_picking_ids(self):
        allowed_picking_states = ['waiting', 'confirmed', 'assigned']

        for batch in self:
            domain_states = list(allowed_picking_states)
            # Allows to add draft pickings only if batch is in draft as well.
            if batch.state == 'draft':
                domain_states.append('draft')
            domain = [
                ('company_id', '=', batch.company_id.id),
                ('state', 'in', domain_states),
            ]
            if batch.picking_type_id:
                domain += [('picking_type_id', '=', batch.picking_type_id.id)]
            batch.allowed_picking_ids = self.env['stock.picking'].search(domain)

    @api.depends('picking_ids', 'picking_ids.move_ids')
    def _compute_move_ids(self):
        for batch in self:
            batch.move_ids = batch.picking_ids.move_ids

    @api.depends('picking_ids.show_check_availability')
    def _compute_show_check_availability(self):
        for batch in self:
            batch.show_check_availability = any(picking.show_check_availability for picking in batch.picking_ids)

    @api.depends('picking_ids', 'picking_ids.move_line_ids')
    def _compute_move_line_ids(self):
        for batch in self:
            batch.move_line_ids = batch.picking_ids.move_line_ids

    def _search_move_line_ids(self, operator, value):
        if operator in Domain.NEGATIVE_OPERATORS:
            return NotImplemented
        domain = Domain('picking_ids.move_line_ids', operator, value)
        if operator == 'in' and False in value:  # relation may be falsy
            domain |= Domain('picking_ids', '=', False)
        return domain

    @api.depends('state', 'move_ids', 'picking_type_id')
    def _compute_show_allocation(self):
        self.show_allocation = False
        for batch in self:
            if batch.picking_type_id.auto_show_allocation_report:
                batch.show_allocation = batch.picking_ids._get_show_allocation(batch.picking_type_id)

    @api.depends('picking_ids', 'picking_ids.state')
    def _compute_state(self):
        batchs = self.filtered(lambda batch: batch.state not in ['cancel', 'done'])
        for batch in batchs:
            if not batch.picking_ids:
                continue
            # Cancels automatically the batch picking if all its transfers are cancelled.
            if all(picking.state == 'cancel' for picking in batch.picking_ids):
                batch.state = 'cancel'
            # Batch picking is marked as done if all its not canceled transfers are done.
            elif all(picking.state in ['cancel', 'done'] for picking in batch.picking_ids):
                batch.state = 'done'

    @api.depends('picking_ids', 'picking_ids.scheduled_date')
    def _compute_scheduled_date(self):
        for rec in self:
            rec.scheduled_date = min(rec.picking_ids.filtered('scheduled_date').mapped('scheduled_date'), default=False)

    @api.onchange('scheduled_date')
    def onchange_scheduled_date(self):
        if self.scheduled_date:
            self.picking_ids.scheduled_date = self.scheduled_date

    def _set_move_line_ids(self):
        new_move_lines = self[0].move_line_ids
        for picking in self.picking_ids:
            old_move_lines = picking.move_line_ids
            picking.move_line_ids = new_move_lines.filtered(lambda ml: ml.picking_id.id == picking.id)
            move_lines_to_unlink = old_move_lines - new_move_lines
            if move_lines_to_unlink:
                move_lines_to_unlink.unlink()

    # -------------------------------------------------------------------------
    # CRUD
    # -------------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                company_id = vals.get('company_id', self.env.company.id)
                picking_type = self.env['stock.picking.type'].browse(vals.get('picking_type_id'))
                if picking_type:
                    vals['name'] = self._prepare_name(picking_type, company_id)
        return super().create(vals_list)

    def write(self, vals):
        batches_to_rename = self.env['stock.picking.batch']
        if vals.get('picking_type_id'):
            picking_type = self.env['stock.picking.type'].browse(vals.get('picking_type_id'))
            batches_to_rename = self.filtered(lambda b: b.picking_type_id != picking_type)
        res = super().write(vals)
        if not self.picking_ids:
            self.filtered(lambda b: b.state == 'in_progress').action_cancel()
        if vals.get('picking_type_id'):
            self._sanity_check()
            for batch in batches_to_rename:
                batch.name = self._prepare_name(picking_type, batch.company_id)
        if vals.get('picking_ids'):
            batch_without_picking_type = self.filtered(lambda batch: not batch.picking_type_id)
            if batch_without_picking_type:
                picking = self.picking_ids and self.picking_ids[0]
                batch_without_picking_type.picking_type_id = picking.picking_type_id.id
        if 'user_id' in vals:
            self.picking_ids.assign_batch_user(vals['user_id'])
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_if_not_done(self):
        if any(batch.state == 'done' for batch in self):
            raise UserError(_("You cannot delete Done batch transfers."))

    # -------------------------------------------------------------------------
    # Action methods
    # -------------------------------------------------------------------------
    def action_confirm(self):
        """Sanity checks, confirm the pickings and mark the batch as confirmed."""
        self.ensure_one()
        if not self.picking_ids:
            raise UserError(_("You have to set some pickings to batch."))
        self.picking_ids.action_confirm()
        self._check_company()
        self.state = 'in_progress'
        return True

    def action_cancel(self):
        self.state = 'cancel'
        self.picking_ids = False
        return True

    def action_reset_to_ready(self):
        self.picking_ids.with_context(reset_batch=True).action_reset_to_ready()
        self.state = 'in_progress'
        return True

    def action_print(self):
        self.ensure_one()
        return self.env.ref('stock.action_report_picking_batch').report_action(self)

    def action_done(self):
        def has_no_quantity(picking):
            return all(not m.picked or m.uom_id.is_zero(m.quantity) for m in picking.move_ids if m.state not in ('done', 'cancel'))

        def is_empty(picking):
            return all(m.uom_id.is_zero(m.quantity) for m in picking.move_ids if m.state not in ('done', 'cancel'))

        self.ensure_one()
        self._check_company()
        # Empty 'assigned' or 'waiting for another operation' pickings will be removed from the batch when it is validated.
        pickings = self.mapped('picking_ids').filtered(lambda picking: picking.state not in ('cancel', 'done'))
        empty_waiting_pickings = self.mapped('picking_ids').filtered(lambda p: (p.state in ('waiting', 'confirmed') and has_no_quantity(p)) or (p.state == 'assigned' and is_empty(p)))
        pickings = pickings - empty_waiting_pickings

        empty_pickings = pickings.filtered(has_no_quantity)

        # Run sanity_check as a batch and ignore the one in button_validate() since it is done here.
        pickings._sanity_check(separate_pickings=False)
        context = {
            'skip_sanity_check': True,   # Skip sanity_check in pickings button_validate()
            'pickings_to_detach': empty_waiting_pickings.ids,  # Remove 'waiting' pickings from the batch
            'batches_to_validate': self.ids,  # Skip current batch in auto_wave
        }
        if len(empty_pickings) != len(pickings):
            # If some pickings are at least partially done, other pickings (empty & waiting) will be removed from batch without being cancelled in case of no backorder
            pickings = pickings - empty_pickings
            context['pickings_to_detach'] = context['pickings_to_detach'] + empty_pickings.ids

        for picking in pickings:
            picking.message_post(
                body=Markup("<b>%s:</b> %s <a href=#id=%s&view_type=form&model=stock.picking.batch>%s</a>") % (
                    _("Transferred by"),
                    _("Batch Transfer"),
                    picking.batch_id.id,
                    picking.batch_id.name))

        if empty_waiting_pickings:
            self.message_post(body=_(
                "%s was removed from the batch, no quantity processed",
                Markup(', ').join([picking._get_html_link() for picking in empty_waiting_pickings])
            ))

        return pickings.with_context(**context).button_validate()

    def action_assign(self):
        self.ensure_one()
        self.picking_ids.action_assign()

    def action_put_in_pack(self, *, package_id=False, package_type_id=False, package_name=False):
        """ Action to put move lines with 'Done' quantities into a new pack
        This method follows same logic to stock.picking.
        """
        self.ensure_one()
        if self.state not in ('done', 'cancel'):
            return self.move_line_ids.action_put_in_pack(package_id=package_id, package_type_id=package_type_id, package_name=package_name)

    def action_view_allocation_report(self):
        return self.env["ir.actions.actions"]._for_xml_id("stock.allocation_report_action")

    def action_open_label_layout(self):
        if self.env.user.has_group('stock.group_production_lot') and self.move_line_ids.lot_id:
            view = self.env.ref('stock.picking_label_type_form')
            return {
                'name': _('Choose Type of Labels To Print'),
                'type': 'ir.actions.act_window',
                'res_model': 'picking.label.type',
                'views': [(view.id, 'form')],
                'target': 'new',
                'context': {'default_picking_ids': self.picking_ids.ids},
            }
        return self.move_ids.action_open_label_layout()

    def action_merge(self):
        if not self:
            return
        if len(self) < 2:
            raise UserError(self.env._('Please select at least two batch/wave transfers to merge.'))
        if len(self.picking_type_id) > 1:
            raise UserError(_('Batch/Wave transfers with different operation types cannot be merged.'))
        if len(set(self.mapped('is_wave'))) > 1:
            raise UserError(_('Batch transfers cannot be merged with wave transfers and vice versa.'))
        if len(set(self.mapped('state'))) > 1:
            raise UserError(_('Batch/Wave transfers with different states cannot be merged.'))
        if self[0].state in ['done', 'cancel']:
            raise UserError(_('You cannot merge done or cancelled batch/wave transfers.'))

        target_batch = self[:1]
        other_batches = self[1:]
        earliest_batch = self.filtered(lambda b: b.scheduled_date).sorted(key=lambda b: b.scheduled_date)[:1]
        merged_batch_vals = earliest_batch._get_merged_batch_vals() if earliest_batch else {}
        target_batch.move_line_ids |= other_batches.move_line_ids
        target_batch.picking_ids |= other_batches.picking_ids
        if merged_batch_vals:
            target_batch.write(merged_batch_vals)
        other_batches.unlink()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Batch transfers have been merged into the following transfer'),
                'message': '%s',
                'links': [{
                    'label': target_batch.name,
                    'url': f"/odoo/action-stock.stock_picking_batch_action/{target_batch.id}",
                }],
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def action_batch_detailed_operations(self):
        self.ensure_one()
        view_id = self.env.ref('stock.stock_move_line_view_list_from_batch').id
        return {
            'name': _('Detailed Operations'),
            'view_mode': 'list',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.move.line',
            'views': [(view_id, 'list')],
            'domain': [('id', 'in', self.picking_ids.move_line_ids.ids)],
            'context': {
                'default_company_id': self.company_id.id,
                'default_picking_id': self.picking_ids and self.picking_ids[0].id or False,
                'picking_ids': self.picking_ids.ids,
                'show_lots_text': self.show_lots_text,
                'picking_code': self.picking_type_code,
                'create': self.state not in ('done', 'cancel'),
            }
        }

    def action_see_packages(self):
        self.ensure_one()
        if self.state == 'done':
            return {
                'name': self.env._("Packages"),
                'res_model': 'stock.package.history',
                'view_mode': 'list',
                'views': [(False, 'list')],
                'type': 'ir.actions.act_window',
                'domain': [('picking_ids', 'in', self.picking_ids.ids)],
                'context': {
                    'search_default_main_packages': True,
                }
            }

        return {
            'name': self.env._("Packages"),
            'res_model': 'stock.package',
            'view_mode': 'list,kanban,form',
            'views': [(self.env.ref('stock.stock_package_view_list_editable').id, 'list'), (False, 'kanban'), (False, 'form')],
            'type': 'ir.actions.act_window',
            'domain': [('picking_ids', 'in', self.picking_ids.ids)],
            'context': {
                'picking_ids': self.picking_ids.ids,
                'location_id': self.picking_ids[:1].location_id.id,
                'can_add_entire_packs': self.picking_type_code != 'incoming',
                'search_default_main_packages': True,
            },
        }

    # -------------------------------------------------------------------------
    # Miscellaneous
    # -------------------------------------------------------------------------
    @api.model
    def _prepare_name(self, picking_type, company_id):
        sequence = self.env['ir.sequence'].with_company(company_id).next_by_code("picking.batch") or '/'
        split = sequence.rsplit('/', 1)
        if len(split) != 2:
            if self:
                self.message_post(
                    body=_(
                        "The sequence 'picking.batch' is misconfigured. "
                        "Its prefix should end with a '/' separator.",
                    ),
                )
            return f"{picking_type.sequence_code}{sequence}"
        sequence_prefix, sequence_number = split
        return f"{sequence_prefix}/{picking_type.sequence_code}{sequence_number}"

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields, attributes)
        if "is_wave" in res:
            res["is_wave"]["searchable"] = False
        return res

    def _sanity_check(self):
        for batch in self:
            if not batch.picking_ids <= batch.allowed_picking_ids:
                erroneous_pickings = batch.picking_ids - batch.allowed_picking_ids
                raise UserError(_(
                    "The following transfers cannot be added to batch transfer %(batch)s. "
                    "Please check their states and operation types.\n\n"
                    "Incompatibilities: %(incompatible_transfers)s",
                    batch=batch.name,
                    incompatible_transfers=erroneous_pickings.mapped('name')))

    def _track_log_get_default_subtype(self, track_init_values):
        if 'state' in track_init_values:
            return self.env.ref('stock.mt_batch_state')
        return super()._track_log_get_default_subtype(track_init_values)

    def _is_picking_auto_mergeable(self, picking):
        """ Verifies if a picking can be safely inserted into the batch without violating auto_batch_constrains.
        """
        # A picking done through `_action_done` (e.g. PoS closing) stays in its batch, `_sanity_check` rejects it
        if any(p.state == 'done' for p in self.picking_ids) and picking.state != 'done':
            return False
        res = True
        if self.picking_type_id.batch_max_lines:
            res = res and (len(self.move_ids) + len(picking.move_ids) <= self.picking_type_id.batch_max_lines)
        if self.picking_type_id.batch_max_pickings:
            res = res and (len(self.picking_ids) + 1 <= self.picking_type_id.batch_max_pickings)
        return res

    def _is_line_auto_mergeable(self, num_of_moves=False, num_of_pickings=False, weight=False):
        """ Verifies if a line can be safely inserted into the wave without violating auto_batch_constrains.
        """
        self.ensure_one()
        res = True
        if num_of_moves:
            res = res and self._are_moves_auto_mergeable(num_of_moves)
        if num_of_pickings:
            res = res and self._are_pickings_auto_mergeable(num_of_pickings)
        return res

    def _are_moves_auto_mergeable(self, num_of_moves):
        self.ensure_one()
        res = True
        if self.picking_type_id.batch_max_lines:
            res = res and (len(self.move_ids) + num_of_moves <= self.picking_type_id.batch_max_lines)
        return res

    def _are_pickings_auto_mergeable(self, num_of_pickings):
        self.ensure_one()
        res = True
        if self.picking_type_id.batch_max_pickings:
            res = res and (len(self.picking_ids) + num_of_pickings <= self.picking_type_id.batch_max_pickings)
        return res

    def _get_merged_batch_vals(self):
        self.ensure_one()
        return {
            'user_id': self.user_id.id,
            'description': self.description,
            'scheduled_date': self.scheduled_date,
        }

    @api.model
    def _get_picking_operations(self, move_lines):
        return [{
            'product_name': move_line.product_id.display_name,
            'quantity': move_line.quantity_product_uom,
            'uom': move_line.product_id.uom_id.name,
            'packaging_uom_qty': move_line.packaging_uom_qty,
            'packaging_uom_name': move_line.packaging_uom_id.name,
            'picking_name': move_line.picking_id.name,
            'lot_name': move_line.lot_id.name or move_line.lot_name,
            'product_barcode': move_line.product_id.barcode,
            'package': move_line.package_id.display_name,
            'result_package': move_line.result_package_id.display_name,
        } for move_line in move_lines]
