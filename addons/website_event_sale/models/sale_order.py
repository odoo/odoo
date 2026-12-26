# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import Counter

from odoo import _, models
from odoo.exceptions import UserError, ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _compute_website_order_line(self):
        """ Override of `website_sale` to display the lines linked to an event ticket line (e.g.
        the products of the selected answers) right under that ticket line. """
        super()._compute_website_order_line()
        for order in self:
            ticket_linked_lines = order.website_order_line.filtered(
                lambda line: line.linked_line_id.event_ticket_id
            )
            if not ticket_linked_lines:
                continue
            ordered_lines = self.env['sale.order.line']
            for line in order.website_order_line - ticket_linked_lines:
                ordered_lines |= line | (ticket_linked_lines & line.linked_line_ids)
            # Keep the linked lines whose ticket line is not displayed
            order.website_order_line = ordered_lines | ticket_linked_lines

    def _cart_find_product_line(self, *args, event_slot_id=False, event_ticket_id=False, **kwargs):
        lines = super()._cart_find_product_line(
            *args, event_slot_id=event_slot_id, event_ticket_id=event_ticket_id, **kwargs,
        )
        if not event_slot_id and not event_ticket_id:
            return lines

        return lines.filtered(lambda line: line.event_slot_id.id == event_slot_id and line.event_ticket_id.id == event_ticket_id)

    def _verify_updated_quantity(
        self, order_line, product_id, new_qty, uom_id, *, event_slot_id=False, event_ticket_id=False, **kwargs
    ):
        """Restrict quantity updates for event tickets according to available seats."""
        new_qty, warning = super()._verify_updated_quantity(
            order_line,
            product_id,
            new_qty,
            uom_id,
            event_slot_id=event_slot_id,
            event_ticket_id=event_ticket_id,
            **kwargs,
        )

        if not event_ticket_id:
            if not order_line.event_ticket_id or new_qty < order_line.product_uom_qty:
                return new_qty, warning
            else:
                return order_line.product_uom_qty, _("You cannot raise manually the event ticket quantity in your cart")

        # Adding new ticket to the cart (might be automatically linked to an existing line)
        ticket = self.env['event.event.ticket'].browse(event_ticket_id).exists()
        if not ticket:
            raise UserError(_("The provided ticket doesn't exist"))
        slot = self.env['event.slot'].browse(event_slot_id).exists()
        if event_slot_id and not slot:
            raise UserError(_("The provided ticket slot doesn't exist"))

        # TODO TDE consider full cart qty and not only added qty
        # if event seats are not auto confirmed.
        # Since created registrations are automatically reserved
        # We should only consider new added qty and not full quantity
        # when checking for seat availability
        existing_qty = order_line.product_uom_qty if order_line else 0
        qty_added = new_qty - existing_qty
        warning = ''
        ticket_seats_available = ticket.event_id._get_seats_availability([(slot, ticket)])[0] if slot else ticket.seats_available
        if ticket.seats_limited and ticket_seats_available is not None and ticket_seats_available <= 0:
            # Remove existing line if exists and do not add a new one
            # if no ticket is available anymore
            new_qty = existing_qty
            warning = _(
                'Sorry, The %(ticket)s tickets for the %(event)s event are sold out.',
                ticket=ticket.name,
                event=ticket.event_id.name,
            )
        elif ticket.seats_limited and ticket_seats_available is not None and qty_added > ticket_seats_available:
            new_qty = existing_qty + ticket_seats_available
            warning = _(
                'Sorry, only %(remaining_seats)d seats are still available for the %(ticket)s ticket for the %(event)s event%(slot)s.',
                remaining_seats=ticket_seats_available,
                slot=f' on {slot.name}' if slot else '',
                ticket=ticket.name,
                event=ticket.event_id.name,
            )

        return new_qty, warning

    def _prepare_order_line_values(self, product_id, *args, event_slot_id=False, event_ticket_id=False, **kwargs):
        """Add corresponding event to the SOline creation values (if ticket is provided)."""
        values = super()._prepare_order_line_values(
            product_id, *args, event_ticket_id=event_ticket_id, **kwargs,
        )

        if not event_ticket_id:
            return values

        ticket = self.env['event.event.ticket'].browse(event_ticket_id)

        if ticket.product_id.id != product_id:
            raise UserError(_("The ticket doesn't match with this product."))

        values['event_id'] = ticket.event_id.id
        values['event_ticket_id'] = ticket.id
        values['event_slot_id'] = event_slot_id

        return values

    def _cart_update_line_quantity(self, line_id, quantity, **kwargs):
        """ Override of `website_sale` to prevent removing or lowering a line sold with an event
        ticket on its own: the attendees of the ticket would keep what it sells for free. """
        order_line = self.order_line.filtered(lambda sol: sol.id == line_id)
        if order_line._is_sold_with_event_ticket() and quantity < order_line.product_uom_qty:
            return {
                'warning': _(
                    "%(product)s is sold with the %(ticket)s ticket: remove the ticket to remove it.",
                    product=order_line.name_short,
                    ticket=order_line.linked_line_id.name_short,
                ),
            }
        return super()._cart_update_line_quantity(line_id, quantity, **kwargs)

    def _cart_update_order_line(self, order_line, quantity, **kwargs):
        old_qty = order_line.product_uom_qty

        updated_line = super()._cart_update_order_line(order_line, quantity, **kwargs)

        # Remove event registrations on quantity decrease.
        if (
            updated_line
            and updated_line.event_ticket_id
            and (diff := old_qty - updated_line.product_uom_qty) > 0
        ):
            attendees = self.env['event.registration'].search(
                domain=[
                    ('state', '!=', 'cancel'),
                    ('sale_order_id', '=', self.id),
                    ('event_slot_id', '=', order_line.event_slot_id.id),
                    ('event_ticket_id', '=', order_line.event_ticket_id.id),
                ],
                offset=updated_line.product_uom_qty,
                limit=diff,
                order='create_date asc',
            )
            attendees.action_cancel()

            # Lower the lines sold with the ticket like the registration form added them: the
            # additional products of the ticket, and the products of the answers selected by
            # the cancelled attendees
            count_per_product = Counter(dict.fromkeys(updated_line.event_ticket_id.additional_product_ids, diff))
            event_answers = updated_line.event_id.sudo().question_ids.answer_ids.filtered('product_id')
            count_per_product.update(
                answer.value_answer_id.product_id
                for answer in attendees.sudo().registration_answer_ids
                if answer.value_answer_id in event_answers
            )
            for linked_line in updated_line.linked_line_ids:
                if count := count_per_product.get(linked_line.product_id):
                    self._cart_update_order_line(linked_line, linked_line.product_uom_qty - count)

        return updated_line

    def _filter_can_send_abandoned_cart_followup(self):
        # Prevent carts with expired/sold out tickets from being subject of reminder emails
        return super()._filter_can_send_abandoned_cart_followup().filtered(
            lambda so: all(ticket.sale_available for ticket in so.order_line.event_ticket_id),
        )

    def _needs_customer_address(self):
        """Override of `website_sale` to avoid requesting full address details for event
        registrations."""
        res = super()._needs_customer_address()

        if self.order_line and all(line.event_ticket_id for line in self.order_line):
            return self.env["ir.config_parameter"].sudo().get_bool(
                    "website_event_sale.require_billing_details_for_events"
            )

        return res

    def _is_cart_ready_for_checkout(self):
        """Override of `website_sale` to check if the user is trying to order a ticket that is no
        longer available."""
        ready = super()._is_cart_ready_for_checkout()
        if not self.order_line.event_id:
            return ready

        # Check that there are enough seats available per ticket.
        registration_domain = [
            ('sale_order_id', '=', self.id),
            ('event_ticket_id', '!=', False),
            ('state', '!=', 'cancel'),
        ]
        registrations_per_event = self.env['event.registration'].sudo()._read_group(
            registration_domain,
            ['event_id'], ['id:recordset']
        )
        for event, registrations in registrations_per_event:
            count_per_slot_ticket = self.env['event.registration'].sudo()._read_group(
                [('id', 'in', registrations.ids)],
                ['event_slot_id', 'event_ticket_id'], ['__count']
            )
            try:
                event._verify_seats_availability(count_per_slot_ticket)
            except ValidationError as exc:
                self._add_blocking_alert(str(exc))
                # Displayed in a little sign next to the order line.
                registrations.sale_order_line_id._add_warning_alert(str(exc))
                ready = False

            # Check that the answers selected by the attendees are still available.
            count_per_answer = dict(self.env['event.registration.answer'].sudo()._read_group(
                [('registration_id', 'in', registrations.ids), ('value_answer_id', '!=', False)],
                ['value_answer_id'], ['__count']
            ))
            try:
                self.env['event.question.answer'].sudo().union(*count_per_answer)._verify_quantities_availability(
                    event, count_per_answer
                )
            except ValidationError as exc:
                self._add_blocking_alert(str(exc))
                ready = False

        return ready
