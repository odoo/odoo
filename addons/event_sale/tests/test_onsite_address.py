# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.event_sale.tests.common import OnsiteAddressCommon
from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.sale_management.controllers.portal import CustomerPortal


@tagged('post_install', '-at_install')
class TestEventSaleOnsiteAddress(OnsiteAddressCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # From the company's country: customers without a country get no fiscal position, even
        # delivered abroad, see `_get_fiscal_position`.
        cls.us_customer = cls.env['res.partner'].create({
            'name': 'US Customer',
            'country_id': cls.company.country_id.id,
        })

    def _create_customer_so(self, *lines, customer=None, **values):
        return self.env['sale.order'].create({
            'partner_id': (customer or self.customer).id,
            'order_line': self._line_commands(lines),
            **values,
        })

    def _create_customer_so_with_optional_ticket(self, event):
        """Create an order with a T-shirt and, as an optional product, a ticket for the event that
        the customer didn't pick yet.

        :return: The order and the line of the ticket.
        :rtype: tuple(sale.order, sale.order.line)
        """
        order = self._create_customer_so(
            self.t_shirt,
            Command.create({
                'display_type': 'line_section',
                'name': 'Options',
                'is_optional': True,
            }),
            self._ticket_line(event, product_uom_qty=0),
        )
        return order, order.order_line.filtered('event_id')

    def _show_delivery_address_on_form(self):
        """Enable the "Customer Addresses" setting, which is disabled by default, for the user."""
        self._test_user.sudo().group_ids += self.env.ref('account.group_delivery_invoice_address')

    def test_ticket_taxes_order_at_venue(self):
        order = self._create_customer_so(self.t_shirt, self._ticket_line(self.event))

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(
            order.order_line.tax_ids,
            self.local_tax,
            msg='All the lines are taxed at the venue, the goods included.',
        )

    def test_ticket_of_event_abroad_taxes_order_abroad(self):
        order = self._create_customer_so(
            self.t_shirt,
            self._ticket_line(self.abroad_event),
            customer=self.us_customer,
        )

        self.assertOnsiteAddress(
            order.partner_shipping_id,
            self.abroad_venue,
            customer=self.us_customer,
        )
        self.assertEqual(order.fiscal_position_id, self.foreign_fiscal_position)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

    def test_online_event_ticket_does_not_decide_the_venue(self):
        order = self._create_customer_so(
            self._ticket_line(self.event),
            self._ticket_line(self.online_event),
        )

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_onsite_address_is_reused(self):
        first_order = self._create_customer_so(self._ticket_line(self.event))

        second_order = self._create_customer_so(self._ticket_line(self.event))

        self.assertOnsiteAddress(first_order.partner_shipping_id, self.venue)
        self.assertEqual(second_order.partner_shipping_id, first_order.partner_shipping_id)

    def test_reused_onsite_address_gets_customer_contact_details(self):
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id
        self.customer.sudo().write({'email': 'new@example.com', 'phone': '+32 470 65 43 21'})

        order = self._create_customer_so(self._ticket_line(self.event))

        self.assertEqual(order.partner_shipping_id, address)
        self.assertOnsiteAddress(address, self.venue)

    def test_onsite_address_belongs_to_customer_company(self):
        self.customer.sudo().company_id = self.company

        order = self._create_customer_so(self._ticket_line(self.event))

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.partner_shipping_id.company_id, self.company)

    def test_onsite_address_is_not_offered_portal_access(self):
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id

        wizard = (
            self.env['portal.wizard'].sudo().with_context(active_ids=self.customer.ids).create({})
        )

        self.assertIn(self.customer, wizard.partner_ids)
        self.assertNotIn(address, wizard.partner_ids)

    def test_onsite_address_is_not_the_default_delivery_address(self):
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id
        self.assertOnsiteAddress(address, self.venue)

        order = self._create_customer_so(self.t_shirt)

        self.assertEqual(order.partner_shipping_id, self.customer)

    def test_onsite_address_is_hidden_from_customer(self):
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id

        delivery_addresses = self.env['res.partner'].search(
            self.customer._get_delivery_address_domain()
        )

        self.assertNotIn(address, delivery_addresses)
        self.assertFalse(
            address.with_user(self.customer_user)._can_be_edited_by_current_customer()
        )

    def test_onsite_addresses_are_left_out_of_venue_suggestions(self):
        """The copies, named after their venue, would crowd it out of the suggestions."""
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id
        self.assertOnsiteAddress(address, self.venue)
        # The domain of the suggestions, as the web client evaluates it for the event.
        venue_domain = safe_eval(
            self.env['event.event'].fields_get(['address_id'], ['domain'])['address_id']['domain'],
            {'company_id': self.event.company_id.id},
        )

        suggestions = self.env['res.partner'].name_search('Venue', domain=venue_domain)

        suggested_ids = [partner_id for partner_id, _name in suggestions]
        self.assertIn(self.venue.id, suggested_ids)
        self.assertNotIn(address.id, suggested_ids)

    def test_anonymous_customer_gets_the_venue_itself(self):
        public_partner = self.env.ref('base.public_partner')

        order = self._create_customer_so(self._ticket_line(self.event), customer=public_partner)

        self.assertEqual(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_changing_customer_gives_their_own_onsite_address(self):
        order = self._create_customer_so(self._ticket_line(self.event))

        with Form(order) as order_form:
            order_form.partner_id = self.partner

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue, customer=self.partner)

    def test_last_ticket_decides_the_venue(self):
        order = self._create_customer_so(
            self._ticket_line(self.event),
            self._ticket_line(self.abroad_event),
        )
        self.assertOnsiteAddress(order.partner_shipping_id, self.abroad_venue)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

        local_ticket_line = order.order_line.filtered(lambda line: line.event_id == self.event)
        order.write({'order_line': [Command.update(local_ticket_line.id, {'sequence': 100})]})

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_dragging_lines_switches_the_venue_at_once(self):
        self._show_delivery_address_on_form()
        address = self._create_customer_so(self._ticket_line(self.event)).partner_shipping_id
        order = self._create_customer_so(
            self._ticket_line(self.event),
            self._ticket_line(self.abroad_event),
        )

        with Form(order) as order_form:
            with order_form.order_line.edit(0) as line:
                line.sequence = 100
            self.assertEqual(order_form.partner_shipping_id, address)

        self.assertEqual(order.partner_shipping_id, address)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_removing_ticket_gives_previous_venue_back(self):
        order = self._create_customer_so(
            self._ticket_line(self.event),
            self._ticket_line(self.abroad_event),
        )

        with Form(order) as order_form:
            order_form.order_line.remove(index=1)

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_removing_last_ticket_restores_customer_address(self):
        order = self._create_customer_so(self._ticket_line(self.event), self.t_shirt)
        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)

        with Form(order) as order_form:
            order_form.order_line.remove(index=0)

        self.assertEqual(order.partner_shipping_id, self.customer)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

    def test_delivery_address_changed_by_hand_is_kept(self):
        self._show_delivery_address_on_form()
        order = self._create_customer_so(self._ticket_line(self.event))
        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)

        with Form(order) as order_form:
            order_form.partner_shipping_id = self.customer
            with order_form.order_line.new() as line:
                line.product_id = self.ticket_product
                line.event_id = self.event
                line.event_ticket_id = self.event.event_ticket_ids

        self.assertEqual(order.partner_shipping_id, self.customer)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

    def test_confirmed_order_keeps_its_delivery_address(self):
        order = self._create_customer_so(self._ticket_line(self.event))
        order.action_confirm()

        order.write({'order_line': [self._ticket_line(self.abroad_event)]})

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)

    def test_fiscal_position_set_on_customer_wins(self):
        manual_fiscal_position = self.env['account.fiscal.position'].sudo().create({
            'name': 'Manual',
        })
        self.customer.sudo().property_account_position_id = manual_fiscal_position

        order = self._create_customer_so(self._ticket_line(self.event))

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.fiscal_position_id, manual_fiscal_position)

    def test_fiscal_position_chosen_by_hand_is_kept_at_first_save(self):
        """Until saved, the form delivers the order at the venue itself, which the first save
        replaces by the customer's copy of it: a fiscal position chosen by hand meanwhile stays."""
        hand_fiscal_position = self.env['account.fiscal.position'].sudo().create({
            'name': 'Tax exempt',
        })
        exempt_tax = self.env['account.tax'].sudo().create({
            'name': 'Exempt',
            'amount': 0,
            'fiscal_position_ids': [Command.set(hand_fiscal_position.ids)],
            'original_tax_ids': [Command.set(self.local_tax.ids)],
        })

        with Form(self.env['sale.order']) as order_form:
            order_form.partner_id = self.customer
            with order_form.order_line.new() as line:
                line.product_id = self.ticket_product
                line.event_id = self.event
                line.event_ticket_id = self.event.event_ticket_ids
            order_form.fiscal_position_id = hand_fiscal_position
        order = order_form.record

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.fiscal_position_id, hand_fiscal_position)
        self.assertEqual(order.order_line.tax_ids, exempt_tax)

    def test_first_save_taxes_order_with_the_copy_fiscal_position(self):
        """Until saved, the form delivers the order at the venue itself, whose tax ID gives another
        fiscal position than the customer's copy of the venue."""
        business_fiscal_position, business_tax = self._set_business_venue_abroad()

        # What the form saves: its preview, delivered at the venue itself.
        order = self._create_customer_so(
            self._ticket_line(self.abroad_event, tax_ids=[Command.set(business_tax.ids)]),
            partner_shipping_id=self.abroad_venue.id,
            fiscal_position_id=business_fiscal_position.id,
        )

        self.assertOnsiteAddress(order.partner_shipping_id, self.abroad_venue)
        self.assertEqual(order.fiscal_position_id, self.foreign_fiscal_position)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

    def test_first_save_applies_the_localization_fiscal_position(self):
        """Localizations may compute the fiscal position otherwise, e.g. India's place of supply
        ignores a delivery address of another company, such as the venue until the first save:
        the fiscal position that the localization gives the copy then applies."""
        SaleOrder = type(self.env['sale.order'])
        compute_fiscal_position_id = SaleOrder._compute_fiscal_position_id

        def compute_ignoring_other_companies(orders):
            compute_fiscal_position_id(orders)
            for order in orders:
                delivery_company = order.partner_shipping_id.commercial_partner_id
                if delivery_company != order.partner_id.commercial_partner_id:
                    order.fiscal_position_id = (
                        self.env['account.fiscal.position']._get_fiscal_position(order.partner_id)
                    )

        self.patch(SaleOrder, '_compute_fiscal_position_id', compute_ignoring_other_companies)

        first_order = self._create_customer_so(self._ticket_line(self.event))
        next_order = self._create_customer_so(self._ticket_line(self.event))

        self.assertEqual(first_order.fiscal_position_id, next_order.fiscal_position_id)
        self.assertEqual(first_order.order_line.tax_ids, self.local_tax)

    def test_express_checkout_keeps_the_accepted_taxes(self):
        """Express checkouts set the customer of anonymous carts while the pricelist is protected,
        to keep the amount the customer accepted in their wallet, see `process_express_checkout`
        in `website_sale`. Swapping the venue, whose tax ID gives a business fiscal position, for
        the customer's copy then changes the fiscal position, but not the taxes."""
        self._set_business_venue_abroad()
        order = self._create_customer_so(
            self._ticket_line(self.abroad_event),
            customer=self.env.ref('base.public_partner'),
        )
        self.assertEqual(order.partner_shipping_id, self.abroad_venue)
        accepted_taxes = order.order_line.tax_ids

        with self.env.protecting([order._fields['pricelist_id']], order):
            order.partner_id = self.customer

        self.assertOnsiteAddress(order.partner_shipping_id, self.abroad_venue)
        self.assertEqual(order.fiscal_position_id, self.foreign_fiscal_position)
        self.assertEqual(order.order_line.tax_ids, accepted_taxes)

    def test_unpicked_optional_ticket_does_not_decide_the_venue(self):
        order, _ticket_line = self._create_customer_so_with_optional_ticket(self.abroad_event)

        # Before the optional products' section.
        order.write({'order_line': [self._ticket_line(self.event, sequence=1)]})

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_optional_ticket_added_by_salesperson_taxes_order_at_venue(self):
        order, ticket_line = self._create_customer_so_with_optional_ticket(self.event)

        order.write({'order_line': [Command.update(ticket_line.id, {'product_uom_qty': 1})]})

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

    def test_optional_ticket_picked_in_portal_taxes_order_at_venue(self):
        order, ticket_line = self._create_customer_so_with_optional_ticket(self.event)

        with MockRequest(self.env):
            CustomerPortal().portal_quote_option_update(order.id, ticket_line.id, input_quantity=1)

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)

        with MockRequest(self.env):
            CustomerPortal().portal_quote_option_update(order.id, ticket_line.id, input_quantity=0)

        self.assertEqual(order.partner_shipping_id, self.customer)
        self.assertEqual(order.order_line.tax_ids, self.export_tax)

    def test_unpicked_ticket_follows_whether_its_section_is_optional(self):
        order, _ticket_line = self._create_customer_so_with_optional_ticket(self.event)
        section = order.order_line.filtered('is_optional')

        section.is_optional = False

        self.assertEqual(order.onsite_address_id, self.venue)

        section.is_optional = True

        self.assertFalse(order.onsite_address_id)

    def test_removing_the_optional_section_alone_counts_its_ticket(self):
        """Removing an optional section without its lines, e.g. from code, makes them regular
        lines, which count even at quantity 0."""
        order, _ticket_line = self._create_customer_so_with_optional_ticket(self.event)
        section = order.order_line.filtered('is_optional')

        order.write({'order_line': [Command.delete(section.id)]})

        self.assertOnsiteAddress(order.partner_shipping_id, self.venue)
        self.assertEqual(order.order_line.tax_ids, self.local_tax)
