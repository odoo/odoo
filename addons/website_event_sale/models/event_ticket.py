from odoo import api, models


class EventEventTicket(models.Model):
    _inherit = 'event.event.ticket'

    @api.depends_context('website_id', 'uid')
    def _compute_total_price_incl(self):
        """Override of `event_product` to strike through the prices of the tickets with the taxes
        of their event's venue as well, see `_compute_total_price_reduce_taxinc`."""
        venue_tickets = self.filtered('event_id.address_id') if self.env.website else self.browse()
        super(EventEventTicket, self - venue_tickets)._compute_total_price_incl()
        for ticket in venue_tickets:
            ticket.total_price_incl = ticket._get_venue_price_taxinc(discounted=False)

    @api.depends_context('website_id', 'uid')
    def _compute_total_price_reduce_taxinc(self):
        """Override of `event_product` to show the tickets with the taxes of their event's venue on
        websites, since they are taxed there, see `event_sale`."""
        venue_tickets = self.filtered('event_id.address_id') if self.env.website else self.browse()
        super(EventEventTicket, self - venue_tickets)._compute_total_price_reduce_taxinc()
        for ticket in venue_tickets:
            ticket.total_price_reduce_taxinc = ticket._get_venue_price_taxinc(discounted=True)

    def _get_venue_price_taxinc(self, *, discounted):
        """Return the price of the ticket and its additional products with the taxes of its event's
        venue for the current customer, see `website._get_onsite_fiscal_position`.

        Note: self.ensure_one()

        :param bool discounted: Whether to apply the discounts of the current pricelist.
        :return: The price, taxes included.
        :rtype: float
        """
        self.ensure_one()
        website = self.env.website
        fiscal_position = website._get_onsite_fiscal_position(self.event_id.address_id)
        currency = self.company_id.currency_id
        price_taxinc = self.product_id._apply_taxes_to_price(
            self.price_reduce if discounted else self.price,
            currency,
            tax_display='total_included',
            website=website,
            fiscal_position=fiscal_position,
        )
        for product in self.additional_product_ids:
            discount = product._get_contextual_discount() if discounted else 0.0
            price_taxinc += product._apply_taxes_to_price(
                (1.0 - discount) * product.lst_price,
                currency or product.currency_id,
                tax_display='total_included',
                website=website,
                fiscal_position=fiscal_position,
            )
        return price_taxinc

    def _show_discount(self):
        """Determine if the discount should be shown on the website for this ticket."""
        self.ensure_one()
        if not self.total_price:
            return False

        product_sudo = self.product_id.sudo()
        pricelist = product_sudo.product_tmpl_id._get_contextual_pricelist()
        if not pricelist:
            return False

        rule_id = pricelist._get_product_rule(
            product=product_sudo,
            quantity=1.0,
        )
        pricelist_item_sudo = self.env['product.pricelist.item'].sudo().browse(rule_id)
        return pricelist_item_sudo._show_discount_on_shop() and (self.total_price - self.total_price_reduce) > 0
