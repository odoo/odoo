# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import Counter, defaultdict

from odoo.exceptions import ValidationError
from odoo.http import request, route
from odoo.tools import float_is_zero

from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.addons.website_event.controllers.main import WebsiteEventController


class WebsiteEventSaleController(WebsiteEventController):

    def _prepare_registration_new_values(self, event, **post):
        values = super()._prepare_registration_new_values(event, **post)
        if values:
            values['answer_quantities_available'] = {
                answer.id: max(quantity, 0)
                for answer, quantity in event.sudo().question_ids.answer_ids._get_quantities_available(event).items()
            }
            # The answers to a question asked once per order are given to every attendee it concerns
            ordered_tickets = [
                (ticket['ticket'] or event.event_ticket_ids.browse(), ticket['quantity'])
                for ticket in values['tickets']
            ]
            values['attendee_count_per_general_question'] = {
                question.id: sum(quantity for ticket, quantity in ordered_tickets if question._filter_for_tickets(ticket))
                for question in event.general_question_ids
            }
        return values

    def _verify_answer_quantities_availability(self, event, registration_data):
        """ Check the answers selected in the registration data do not exceed their maximum.

        :raises ValidationError: if an answer is selected more times than it is still available
        """
        count_per_answer_id = Counter(
            command[2]['value_answer_id']
            for data in registration_data
            for command in data.get('registration_answer_ids', [])
            if command[2].get('value_answer_id')
        )
        answers = event.sudo().question_ids.answer_ids.filtered(lambda answer: answer.id in count_per_answer_id)
        answers._verify_quantities_availability(
            event, {answer: count_per_answer_id[answer.id] for answer in answers}
        )

    def _get_answer_product_count_per_ticket(self, event, registration_data):
        """ Count, per slot & ticket, how many attendees selected each answer having a product.
        Answers to questions asked once per order are given to every attendee, so their product
        is counted once per ticket."""
        event_answers = event.sudo().question_ids.answer_ids.filtered('product_id')
        answer_by_id = {answer.id: answer for answer in event_answers}
        count_per_ticket = defaultdict(lambda: defaultdict(int))
        for data in registration_data:
            if not data.get('event_ticket_id'):
                continue
            for command in data.get('registration_answer_ids', []):
                if answer := answer_by_id.get(command[2].get('value_answer_id')):
                    count_per_ticket[data.get('event_slot_id', False), data['event_ticket_id']][answer] += 1
        return count_per_ticket

    def _process_tickets_form(self, event, form_details):
        """ Add price information on ticket order """
        res = super()._process_tickets_form(event, form_details)
        for item in res:
            item['price'] = item['ticket']['price'] if item['ticket'] else 0
        return res

    def _create_attendees_from_registration_post(self, event, registration_data):
        # we have at least one registration linked to a ticket -> sale mode activate
        if not any(info.get('event_ticket_id') for info in registration_data):
            return super()._create_attendees_from_registration_post(event, registration_data)

        event_ticket_ids = [registration['event_ticket_id'] for registration in registration_data if registration.get('event_ticket_id')]
        event_ticket_by_id = {
            event_ticket.id: event_ticket
            for event_ticket in request.env['event.event.ticket'].sudo().browse(event_ticket_ids)
        }
        answer_count_per_ticket = self._get_answer_product_count_per_ticket(event, registration_data)

        if (
            all(event_ticket.total_price == 0 for event_ticket in event_ticket_by_id.values())
            and not any(answer.product_id.lst_price for count_per_answer in answer_count_per_ticket.values() for answer in count_per_answer)
            and not request.cart.id
        ):
            # all chosen tickets and answer products are free AND no existing SO -> skip SO and payment process
            return super()._create_attendees_from_registration_post(event, registration_data)

        order_sudo = request.cart or self.env.website._create_cart()
        tickets_data = defaultdict(int)
        for data in registration_data:
            event_slot_id = data.get('event_slot_id', False)
            event_ticket_id = data.get('event_ticket_id', False)
            if event_ticket_id:
                tickets_data[event_slot_id, event_ticket_id] += 1

        cart_data = {}
        for (slot_id, ticket_id), count in tickets_data.items():
            ticket_sudo = event_ticket_by_id.get(ticket_id)
            cart_values = order_sudo._cart_add(
                product_id=ticket_sudo.product_id.id,
                quantity=count,
                event_ticket_id=ticket_id,
                event_slot_id=slot_id,
            )
            for product in ticket_sudo.additional_product_ids:
                order_sudo._cart_add(
                    product_id=product.id,
                    quantity=count,
                    linked_line_id=cart_values['line_id'],
                )
            cart_data[slot_id, ticket_id] = cart_values['line_id']

        # Add the products of the selected answers under their ticket line
        for (slot_id, ticket_id), count_per_answer in answer_count_per_ticket.items():
            if not (ticket_line_id := cart_data.get((slot_id, ticket_id))):
                continue
            for answer, count in count_per_answer.items():
                order_sudo._cart_add(
                    product_id=answer.product_id.id,
                    quantity=count,
                    linked_line_id=ticket_line_id,
                )

        for data in registration_data:
            event_slot_id = data.get('event_slot_id', False)
            event_ticket_id = data.get('event_ticket_id', False)
            event_ticket = event_ticket_by_id.get(event_ticket_id)
            if event_ticket:
                data['sale_order_id'] = order_sudo.id
                data['sale_order_line_id'] = cart_data[event_slot_id, event_ticket_id]

        return super()._create_attendees_from_registration_post(event, registration_data)

    @route()
    def registration_confirm(self, event, **post):
        # Like seats, check the answers are still available before creating anything
        try:
            self._verify_answer_quantities_availability(event, self._process_attendees_form(event, post))
        except ValidationError:
            return request.redirect('/event/%s/register?registration_error_code=sold_out_answers' % event.id)
        res = super().registration_confirm(event, **post)

        registrations = self._process_attendees_form(event, post)
        order_sudo = request.cart
        if not any(line.event_ticket_id for line in order_sudo.order_line):
            # order does not contain any tickets, meaning we are confirming a free event
            return res

        # we have at least one registration linked to a ticket -> sale mode activate
        if any(info['event_ticket_id'] for info in registrations):
            # free tickets -> order with amount = 0: auto-confirm, no checkout
            if all(line.event_ticket_id and float_is_zero(line.event_ticket_id.price, precision_digits=2) for line in order_sudo.order_line):
                order_sudo.action_confirm()  # tde notsure: email sending ?
                self.env.website.sale_reset()
                request.session['sale_last_order_id'] = order_sudo.id
                return request.redirect("/shop/confirmation")
            elif order_sudo:
                signup_required = (
                    request.env.user._is_public()
                    and self.env.website.account_on_checkout == 'mandatory'
                )
                # Skip pre-creating a partner when signup will create one itself.
                if order_sudo._is_anonymous_cart() and not signup_required:
                    booked_by_partner, feedback_dict = CustomerPortal()._create_or_update_address(
                        request.env['res.partner'].sudo().with_context(partial_address_before_checkout=True),
                        order_sudo=order_sudo,
                        **registrations[0]
                    )
                    if not feedback_dict.get('invalid_fields'):
                        order_sudo._update_address(booked_by_partner.id, ['partner_id'])
                request.session['sale_last_order_id'] = order_sudo.id
                return request.redirect("/shop/checkout?try_skip_step=true")
        return res
