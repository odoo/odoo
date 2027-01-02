# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import datetime, timedelta

from odoo import fields
from odoo.fields import Command
from odoo.addons.event_product.tests.common import TestEventProductCommon
from odoo.addons.sale.tests.common import SaleCommon
from odoo.addons.sales_team.tests.common import TestSalesCommon


class TestEventSaleCommon(TestEventProductCommon, TestSalesCommon):

    @classmethod
    def setUpClass(cls):
        super(TestEventSaleCommon, cls).setUpClass()

        cls.event_0 = cls.env['event.event'].create({
            'name': 'TestEvent',
            'date_begin': fields.Datetime.to_string(datetime.today() + timedelta(days=1)),
            'date_end': fields.Datetime.to_string(datetime.today() + timedelta(days=15)),
            'date_tz': 'Europe/Brussels',
        })


class OnsiteAddressCommon(SaleCommon):
    """Tickets are taxed at their event's venue. The customer is Belgian, so their own address gets
    the export tax, while the local venue gets the local tax."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.belgium = cls.quick_ref('base.be')
        cls.foreign_fiscal_position = cls.env['account.fiscal.position'].create({
            'name': 'Belgium',
            'sequence': 1,
            'auto_apply': True,
            'country_id': cls.belgium.id,
        })
        cls.local_tax = cls.env['account.tax'].create({'name': 'Local Tax', 'amount': 15})
        cls.export_tax = cls.env['account.tax'].create({
            'name': 'Export Tax',
            'amount': 0,
            'fiscal_position_ids': [Command.set(cls.foreign_fiscal_position.ids)],
            'original_tax_ids': [Command.set(cls.local_tax.ids)],
        })
        taxes = [Command.set(cls.local_tax.ids)]
        cls.t_shirt = cls._create_product(name='T-shirt', taxes_id=taxes)
        cls.ticket_product = cls._create_product(
            name='Ticket',
            type='service',
            service_tracking='event',
            taxes_id=taxes,
        )

        cls.venue = cls.env['res.partner'].create({
            'name': 'Venue',
            'street': '1 Venue Street',
            'city': 'Venue City',
            'zip': '2000',
            'country_id': cls.company.country_id.id,
        })
        cls.abroad_venue = cls.env['res.partner'].create({
            'name': 'Abroad Venue',
            'street': '1 Rue du Concert',
            'city': 'Brussels',
            'zip': '1000',
            'country_id': cls.belgium.id,
        })
        cls.event = cls._create_event('Concert', cls.venue)
        cls.abroad_event = cls._create_event('Abroad Concert', cls.abroad_venue)
        cls.online_event = cls._create_event('Webinar', cls.env['res.partner'])

        cls.customer = cls.env['res.partner'].create({
            'name': 'Belgian Customer',
            'country_id': cls.belgium.id,
            'email': 'customer@example.com',
            'phone': '+32 470 12 34 56',
        })
        cls.customer_user = cls.env['res.users'].create({
            'name': cls.customer.name,
            'login': 'belgian_customer',
            'partner_id': cls.customer.id,
            'group_ids': [Command.set(cls.group_portal.ids)],
        })

    @classmethod
    def _create_event(cls, name, venue):
        date_begin = fields.Datetime.now() + timedelta(days=10)
        return cls.env['event.event'].create({
            'name': name,
            # Set even without venue, for online events: the company's address is the default one.
            'address_id': venue.id,
            'date_begin': date_begin,
            'date_end': date_begin + timedelta(hours=3),
            'event_ticket_ids': [
                Command.create({
                    'name': 'Standard',
                    'product_id': cls.ticket_product.id,
                    'price': 100.0,
                }),
            ],
        })

    @classmethod
    def _ticket_line(cls, event, **values):
        """Return the command creating an order line with the event's ticket and the values."""
        return Command.create({
            'product_id': cls.ticket_product.id,
            'event_id': event.id,
            'event_ticket_id': event.event_ticket_ids.id,
            **values,
        })

    @classmethod
    def _line_commands(cls, lines):
        """Return the commands creating the order lines of the products, keeping the commands
        given instead, e.g. by `_ticket_line`."""
        return [
            line if isinstance(line, tuple) else Command.create({'product_id': line.id})
            for line in lines
        ]

    def _set_business_venue_abroad(self):
        """Give the venue abroad a tax ID, so that the venue itself gets a business fiscal
        position, while the customer's copy of it gets the customer's own.

        :return: The business fiscal position and its tax.
        :rtype: tuple(account.fiscal.position, account.tax)
        """
        business_fiscal_position = self.env['account.fiscal.position'].sudo().create({
            'name': 'Belgium B2B',
            'sequence': 0,
            'auto_apply': True,
            'vat_required': True,
            'country_id': self.belgium.id,
        })
        business_tax = self.env['account.tax'].sudo().create({
            'name': 'Business Tax',
            'amount': 0,
            'fiscal_position_ids': [Command.set(business_fiscal_position.ids)],
            'original_tax_ids': [Command.set(self.local_tax.ids)],
        })
        self.abroad_venue.sudo().write({'is_company': True, 'vat': 'BE0477472701'})
        return business_fiscal_position, business_tax

    def assertOnsiteAddress(self, address, place, customer=None):
        """Check that the address is the customer's copy of the place, see
        `sale.order._get_onsite_delivery_address`."""
        customer = customer or self.customer
        self.assertRecordValues(address, [{
            'parent_id': customer.id,
            'type': 'other',
            'is_onsite_address': True,
            'name': place.name,
            'street': place.street,
            'city': place.city,
            'zip': place.zip,
            'country_id': place.country_id.id,
            'email': customer.email,
            'phone': customer.phone,
        }])
