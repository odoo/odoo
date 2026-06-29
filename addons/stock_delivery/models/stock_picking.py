# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup
import json
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from odoo.addons.web.controllers.utils import clean_action


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    carrier_price = fields.Float(string="Shipping Cost")
    delivery_type = fields.Selection(related='carrier_id.delivery_type', readonly=True)
    allowed_carrier_ids = fields.Many2many('delivery.carrier', compute='_compute_allowed_carrier_ids')
    carrier_id = fields.Many2one("delivery.carrier", string="Carrier", ui_domain="[('id', 'in', allowed_carrier_ids)]", check_company=True, index='btree_not_null', tracking=True)
    carrier_tracking_ref = fields.Char(string='Tracking Reference', copy=False)
    carrier_tracking_url = fields.Char(string='Tracking URL', compute='_compute_carrier_tracking_url')
    is_return_picking = fields.Boolean(compute='_compute_return_picking')
    return_label_ids = fields.One2many('ir.attachment', compute='_compute_return_label')
    destination_country_code = fields.Char(related='partner_id.country_id.code', string="Destination Country")
    integration_level = fields.Selection(related='carrier_id.integration_level')

    @api.depends('partner_id', 'carrier_id.max_weight', 'carrier_id.max_volume', 'carrier_id.must_have_tag_ids', 'carrier_id.excluded_tag_ids', 'move_ids.product_id.product_tag_ids', 'move_ids.product_id.weight', 'move_ids.product_id.volume')
    def _compute_allowed_carrier_ids(self):
        all_carriers = self.env['delivery.carrier'].search(
            self.env['delivery.carrier']._check_company_domain(self.company_id)
        )
        for picking in self:
            carriers = all_carriers.filtered(lambda c: not c.company_id or c.company_id == picking.company_id)
            picking.allowed_carrier_ids = carriers.available_carriers(picking.partner_id, picking) if picking.partner_id else carriers

    @api.depends('carrier_id', 'carrier_tracking_ref')
    def _compute_carrier_tracking_url(self):
        for picking in self:
            picking.carrier_tracking_url = picking.carrier_id.get_tracking_link(picking) if picking.carrier_id and picking.carrier_tracking_ref else False

    @api.depends('carrier_id', 'move_ids')
    def _compute_return_picking(self):
        for picking in self:
            if picking.carrier_id and picking.carrier_id.can_generate_return:
                picking.is_return_picking = any(m.origin_returned_move_id and m.location_dest_usage == 'internal' for m in picking.move_ids)
            else:
                picking.is_return_picking = False

    def _compute_return_label(self):
        for picking in self:
            if picking.carrier_id:
                picking.return_label_ids = self.env['ir.attachment'].search([('res_model', '=', 'stock.picking'), ('res_id', '=', picking.id), ('name', '=like', '%s%%' % picking.carrier_id.get_return_label_prefix())])
            else:
                picking.return_label_ids = False

    def get_multiple_carrier_tracking(self):
        self.ensure_one()
        try:
            return json.loads(self.carrier_tracking_url)
        except (ValueError, TypeError):
            return False

    def _pre_action_done_hook(self):
        """Override of ``stock`` to warn about a payment to collect before validating.

        The wizard is only a reminder; the payment itself is recorded in PoS by settling the order.
        """
        res = super()._pre_action_done_hook()
        if (
            res is True
            and not self.env.context.get('skip_pay_on_delivery_notice')
            and self._filtered_pending_payment_on_delivery()
        ):
            return self.env['pay.on.delivery']._get_records_action(
                name=self.env._("Collect Payment"), target='new'
            )
        return res

    def _filtered_pending_payment_on_delivery(self):
        return self.filtered(
            lambda picking: (
                picking.location_dest_id.usage == 'customer'
                and picking.sale_id.sudo().transaction_ids._filtered_pending_pay_on_delivery()
                and picking.sale_id.amount_unpaid
            )
        )

    def button_validate(self):
        res = super().button_validate()
        if res is not True:
            return res
        # FIXME: this won't run if the next action is to print the picking report
        for picking in self:
            # `_get_new_picking_values` is used to propagate the carrier before a picking is created (i.e. carrier is set on an SO).
            # Whereas this case handles the propagation of carrier after the picking validation as the carrier maybe set
            # at later stages as well, specifically at the picking level rather than on the Sales Order.
            # This ensures the behavior is consistent across all scenarios (push + pull, all pull, and all push rules).
            if picking.carrier_id:
                picking._get_next_transfers().filtered(
                    lambda p: not p.carrier_id and any(rule.propagate_carrier for rule in p.move_ids.rule_id)
                ).write({'carrier_id': picking.carrier_id.id, 'carrier_tracking_ref': picking.carrier_tracking_ref})
        return res

    def _carrier_exception_note(self, exception):
        self.ensure_one()
        line_1 = _("Exception occurred with respect to carrier on the transfer")
        line_2 = _("Manual actions might be needed.")
        line_3 = _("Exception:")
        return Markup(
            '<div> {line_1} {picking_link}. {line_2}<div class="mt16"><p>{line_3} {exception}</p></div></div>',
        ).format(
            line_1=line_1,
            line_2=line_2,
            line_3=line_3,
            picking_link=self._get_html_link(title=self.name),
            exception=exception,
        )

    def _send_confirmation_email(self):
        self.filtered(
            lambda pick: (
                pick.carrier_id
                and pick.carrier_id.integration_level == "rate_and_ship"
                and pick.picking_type_code != "incoming"
                and not pick.carrier_tracking_ref
                and pick.picking_type_id.print_label
            ),
        ).sudo().send_to_shipper()
        return super()._send_confirmation_email()

    def send_to_shipper(self):
        results = self.env['delivery.carrier'].send_shipping(self)
        for picks, res in results.items():
            if "exact_price" not in res:
                self._post_shipping_information(picks, res)
                continue
            exact_price_per_picking = res['exact_price'] / len(picks)
            for pick in picks:
                pick.carrier_price = pick.carrier_id._apply_margins(exact_price_per_picking, pick.sale_id)
                if pick.carrier_id.free_over and pick.sale_id:
                    amount_without_delivery = pick.sale_id._compute_amount_total_without_delivery()
                    if pick.carrier_id._compute_currency(pick.sale_id, amount_without_delivery, 'pricelist_to_company') >= pick.carrier_id.amount:
                        pick.carrier_price = 0.0
                pick._add_delivery_cost_to_so()
                pick._update_tracking_number(res)
            self._post_shipping_information(picks, res)

    def _get_tracking_numbers(self):
        self.ensure_one()
        if not self.carrier_tracking_ref:
            return []
        return re.split(r' *[+,] *', self.carrier_tracking_ref)

    def _update_tracking_number(self, res):
        self.ensure_one()
        if not res.get('tracking_number'):
            return
        add_numbers = re.split(r' *[+,] *', res['tracking_number'])
        related_pickings = self._get_related_pickings()
        without_tracking = related_pickings.filtered(lambda p: not p.carrier_tracking_ref)
        without_tracking.carrier_tracking_ref = ','.join(add_numbers)
        for p in related_pickings - without_tracking:
            current_numbers = p._get_tracking_numbers()
            if new_numbers := [number for number in add_numbers if number not in current_numbers]:
                p.carrier_tracking_ref = ','.join(current_numbers + new_numbers)

    def _remove_tracking_numbers(self):
        self.ensure_one()
        remove_numbers = self._get_tracking_numbers()
        related_pickings = self._get_related_pickings(include_batch=True)
        msg = self.env._("Shipment %s cancelled", self.carrier_tracking_ref)
        for pick in related_pickings:
            if pick.carrier_tracking_ref:
                pick.message_post(body=msg)
                current_numbers = pick._get_tracking_numbers()
                remaining_numbers = [number for number in current_numbers if number not in remove_numbers]
                if current_numbers != remaining_numbers:
                    pick.carrier_tracking_ref = ','.join(remaining_numbers) or False
                if not remaining_numbers and pick.carrier_price:
                    pick.carrier_price = 0.0
        if self.batch_id:
            self.batch_id.message_post(body=msg)

    def _get_related_pickings(self, include_batch=False):
        related_pickings = self
        if include_batch:
            related_pickings = self.batch_id.picking_ids or self
        accessed_moves = previous_moves = related_pickings.move_ids.move_orig_ids
        while previous_moves:
            related_pickings |= previous_moves.picking_id
            previous_moves = previous_moves.move_orig_ids - accessed_moves
            accessed_moves |= previous_moves
        accessed_moves = next_moves = related_pickings.move_ids.move_dest_ids
        while next_moves:
            related_pickings |= next_moves.picking_id
            next_moves = next_moves.move_dest_ids - accessed_moves
            accessed_moves |= next_moves
        return related_pickings

    @api.model
    def _post_shipping_information(self, picks, res):
        if not res or not picks:
            return
        is_return_shipping = picks[:1].is_return_picking
        doc_msg, ret_msg, del_msg, err_msg = "", "", "", ""
        if len(res.get("shipment_docs", [])):
            doc_msg = Markup('<b>%(header)s</b>') % {'header': _("Shipping Documents Attached")}
        if len(res.get("return_labels", [])):
            ret_msg = Markup('<b>%(header)s</b>') % {'header': _("Return Labels Generated")}
        if len(res.get("delivery_labels", [])):
            del_msg = Markup("<b>%(header)s</b>") % {'header': _("Delivery Labels Generated")}
        if len(res.get("error_messages", [])):
            li_elements = [Markup("<li>%s</li>") % error for error in res.get('error_messages', [])]
            errors_html = Markup('<ul class="mb-2">%s</ul>') % Markup("").join(li_elements)
            err_msg = Markup("""
                <div class="alert alert-warning border-warning border-1 p-3" role="alert">
                    <h6 class="alert-heading mb-0 fw-bold">%(header)s</h6>
                    <div class="mb-2">
                        %(error_text)s
                    </div>
                </div>
            """) % {
                'header': _("Notice from %(carrier_name)s", carrier_name=picks.carrier_id.name),
                'error_text': errors_html,
            }

        main_msg = Markup("""
            <h6 class="mb-0 fw-bold">%(header)s</h6>
            <ul class="mb-2">
                <li><b>%(tracking_label)s:</b> %(tracking_ref)s</li>
                <li><b>%(cost_label)s:</b> %(price).2f %(currency)s</li>
            </ul>
        """) % {
            'header': _("Shipment Processed by %(carrier_name)s", carrier_name=picks.carrier_id.name),
            'tracking_label': _("Tracking Number"),
            'tracking_ref': res.get('tracking_number') or _("N/A"),
            'cost_label': _("Cost"),
            'price': sum(picks.mapped('carrier_price')),
            'currency': (picks.sale_id.currency_id or picks.company_id.currency_id).name,
        }

        for pick in [*picks, *picks.batch_id]:
            if doc_msg:
                pick.message_post(body=doc_msg, attachments=res["shipment_docs"])
            if ret_msg:
                pick.message_post(body=ret_msg, attachments=res["return_labels"])
            if del_msg:
                pick.message_post(body=del_msg, attachments=res["delivery_labels"])
            if not is_return_shipping and 'exact_price' in res:
                pick.message_post(body=main_msg)
            if err_msg:
                pick.message_post(body=err_msg)
        if ret_msg and picks.carrier_id.get_return_label_from_portal:
            picks.return_label_ids.generate_access_token()

    def print_return_label(self):
        self.ensure_one()
        if shipment := self.carrier_id._get_shipments_from_pickings(self):
            res = self.carrier_id.get_return_label(shipment[0])
        else:
            res = {'error_messages': [self.env._("There are no products to ship yet: confirm the return and check its availability first.")]}
        self._post_shipping_information(self, res)

    def _get_matching_delivery_lines(self):
        return self.sale_id.order_line.filtered(
            lambda l: l.is_delivery
            and l.currency_id.is_zero(l.price_unit)
            and l.product_id == self.carrier_id.product_id
        )

    def _prepare_sale_delivery_line_vals(self):
        return {
            'price_unit': self.carrier_price,
            # remove the estimated price from the description
            'name': self.carrier_id.with_context(lang=self.partner_id.lang).name,
        }

    def _add_delivery_cost_to_so(self):
        self.ensure_one()
        sale_order = self.sale_id
        if sale_order and self.carrier_id.invoice_policy == 'real' and self.carrier_price:
            delivery_lines = self._get_matching_delivery_lines()
            if not delivery_lines:
                delivery_lines = sale_order._create_delivery_line(self.carrier_id, self.carrier_price)
            vals = self._prepare_sale_delivery_line_vals()
            delivery_lines[0].with_context(allow_delivery_cost_update=True).write(vals)

    def open_website_url(self):
        self.ensure_one()
        if not self.carrier_tracking_url:
            raise UserError(_("Your delivery method has no redirect on courier provider's website to track this order."))

        carrier_trackers = []
        try:
            carrier_trackers = json.loads(self.carrier_tracking_url)
        except ValueError:
            carrier_trackers = self.carrier_tracking_url
        else:
            msg = _("Tracking links for shipment:") + Markup("<br/>")
            for tracker in carrier_trackers:
                msg += Markup('<a href="%s">%s</a><br/>') % (tracker[1], tracker[0])
            self.message_post(body=msg)
            return self.env["ir.actions.actions"]._for_xml_id("stock_delivery.act_delivery_trackers_url")

        client_action = {
            'type': 'ir.actions.act_url',
            'name': "Shipment Tracking Page",
            'target': 'new',
            'url': self.carrier_tracking_url,
        }
        return client_action

    def cancel_shipment(self):
        for picking in self:
            picking.carrier_id.cancel_shipment(picking)

    def _get_estimated_weight(self):
        self.ensure_one()
        weight = 0.0
        for move in self.move_ids:
            weight += move.product_qty * move.product_id.weight
        return weight

    def _get_delivery_pricelist(self):
        self.ensure_one()
        return self.sale_id.pricelist_id if self.sale_id else None

    def _should_generate_commercial_invoice(self):
        self.ensure_one()
        return self.picking_type_id.warehouse_id.partner_id.country_id != self.partner_id.country_id

    def _create_return(self):
        # Prevent copy of the carrier and carrier price when generating return picking
        # (we have no integration of returns for now)
        new_picking = super()._create_return()
        self._reset_carrier_id(new_picking)
        return new_picking

    def _reset_carrier_id(self, picking):
        """ Prevent copy of the carrier and carrier price when generating return picking
        (we have no integration of returns for now).
        """
        picking.write({
            'carrier_id': False,
            'carrier_price': 0.0,
        })

    def _is_auto_batchable(self, picking=None):
        """ Verifies if a picking can be put in a batch with another picking without violating automatic batch constrains.
        """
        res = super()._is_auto_batchable(picking)
        if not picking:
            picking = self.env['stock.picking']
        if self.picking_type_id.batch_max_weight:
            res = res and (self.weight + picking.weight <= self.picking_type_id.batch_max_weight)
        return res

    def _get_auto_batch_description(self):
        description = super()._get_auto_batch_description()
        if self.picking_type_id.batch_group_by_carrier and self.carrier_id:
            description = f"{description}, {self.carrier_id.name}" if description else self.carrier_id.name
        return description

    def _get_carrier_name(self):
        """Return the carrier name used by the shipping provider."""
        self.ensure_one()
        if not self.carrier_id:
            return None
        carrier_key = self.carrier_id._get_delivery_type()
        if carrier_key == "in_house":
            carrier_key = self.carrier_id.name
        return carrier_key

    def _get_autoprint_report_actions(self):
        report_actions = []
        shipping_labels_to_print = self.filtered(lambda p: p.picking_type_id.auto_print_carrier_labels)
        if shipping_labels_to_print:
            action = self.env.ref("stock_delivery.action_report_shipping_labels").report_action(shipping_labels_to_print.ids, config=False)
            clean_action(action, self.env)
            report_actions.append(action)
        shipping_documents_to_print = self.filtered(lambda p: p.picking_type_id.auto_print_export_documents)
        if shipping_documents_to_print:
            action = self.env.ref("stock_delivery.action_report_shipping_docs").report_action(shipping_documents_to_print.ids, config=False)
            clean_action(action, self.env)
            report_actions.append(action)
        return report_actions + super()._get_autoprint_report_actions()

    def _get_possible_pickings_domain(self):
        domain = super()._get_possible_pickings_domain()
        if self.picking_type_id.batch_group_by_carrier:
            domain &= Domain('carrier_id', '=', self.carrier_id.id if self.carrier_id else False)
        return domain

    def _get_possible_batches_domain(self):
        domain = super()._get_possible_batches_domain()
        if self.picking_type_id.batch_group_by_carrier:
            domain &= Domain('picking_ids.carrier_id', '=', self.carrier_id.id if self.carrier_id else False)
        return domain
