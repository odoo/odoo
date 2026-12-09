# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class LoyaltyCard(models.Model):
    _name = 'loyalty.card'
    _inherit = ['loyalty.card', 'pos.load.mixin']

    source_pos_order_id = fields.Many2one(
        string="POS Order Reference",
        help="The POS order from which coupon is generated",
        comodel_name="pos.order",
        readonly=True,
        index="btree_not_null",
    )

    @api.model
    def _load_pos_data_domain(self, data):
        return False

    @api.model
    def _load_pos_data_fields(self, config):
        return ['partner_id', 'code', 'points', 'points_display', 'program_id', 'expiration_date', 'write_date', 'source_pos_order_id']

    def _has_source_order(self):
        return super()._has_source_order() or bool(self.source_pos_order_id)

    def _is_new_receipt_coupon(self, orders):
        """
        Whether this card is a coupon ``orders`` issued for a *future* order, to be
        printed with a barcode on the receipt.
        """
        self.ensure_one()
        return (
            self.source_pos_order_id in orders
            and self.program_id.applies_on == 'future'
            and self.program_id.program_type not in ('gift_card', 'ewallet')
        )

    def _compute_use_count(self):
        super()._compute_use_count()
        read_group_res = self.env['pos.order.line']._read_group(
            [('card_id', 'in', self.ids)], ['card_id'], ['__count'])
        count_per_card = {card.id: count for card, count in read_group_res}
        for card in self:
            card.use_count += count_per_card.get(card.id, 0)

    @api.model
    def get_card_status(self, code, config_id):
        config = self.env['pos.config'].browse(config_id)
        card = self.search([('code', '=', code)], limit=1)
        in_config = card.program_id.id in config._get_program_ids().ids
        is_valid_gift_card = card and in_config and (not card.expiration_date or card.expiration_date >= fields.Date.context_today(self)) and card.points > 0
        is_valid_gift_card = is_valid_gift_card and (card.program_id.program_type == 'gift_card') and not card.partner_id
        is_valid_gift_card = is_valid_gift_card and len([id for id in card.history_ids.mapped('order_id') if id != 0]) == 0
        card_fields = self._load_pos_data_fields(config_id)

        return {
            'status': bool(is_valid_gift_card) or not card,
            'loyalty.card': card.read(card_fields, load=False) if in_config else [],
        }

    @api.model
    def get_card_data(self, code, config_id):
        config = self.env['pos.config'].browse(config_id)
        card = self.search([('code', '=', code)], limit=1)
        in_config = card.program_id.id in config._get_program_ids().ids
        vals = card.read(self._load_pos_data_fields(config_id), load=False) if in_config else []
        return {'loyalty.card': vals}

    @api.model
    def get_pos_payment_cards(self, config_id, program_type, code=None, partner_id=None):
        """Return the gift cards or eWallets that can pay an order of the point of sale.

        The cards are found by code, or, for eWallets, by partner.

        :param int config_id: The point of sale, as a `pos.config` id.
        :param str program_type: The program type of the cards, `gift_card` or `ewallet`.
        :param str code: The code of the card.
        :param int partner_id: The partner whose eWallets to return, as a `res.partner` id.
        :return: The POS data of the cards (`cards`), and the ids of the gift cards that no order
            sold (`unsold_card_ids`), to be confirmed by the cashier.
        :rtype: dict
        """
        config = self.env['pos.config'].browse(config_id)
        if code:
            cards = self.search([('code', '=', code.strip())], limit=1)
        elif partner_id and program_type == 'ewallet':
            cards = self._search_ewallets(
                self.env['res.partner'].browse(partner_id), config.company_id, config.currency_id
            )
        else:
            cards = self.browse()
        cards = cards.filtered(
            lambda card: (
                not card._get_pos_payment_error(program_type, config, 0)
                and config.currency_id.compare_amounts(card._get_available_amount(), 0) > 0
            )
        )
        return {
            'cards': self._load_pos_data_read(cards, config),
            'unsold_card_ids': cards.filtered(
                lambda card: card.program_id.program_type == 'gift_card'
                and not card._has_source_order()
            ).ids,
        }

    def _get_pos_payment_error(self, program_type, config, amount):
        """Return why the card can't pay the amount at the point of sale, if it can't.

        A negative amount credits the card back (refund), so it needs no balance.

        Note: self.ensure_one()

        :param str program_type: The program type that the card must have.
        :param pos.config config: The point of sale in which the card must be valid.
        :param float amount: The amount to pay with the card.
        :return: The error message, or an empty string if the card can pay the amount.
        :rtype: str
        """
        self.ensure_one()
        program = self.program_id
        currency = config.currency_id
        if (
            program.program_type != program_type
            or not program.active
            or not program.pos_ok
            or (program.pos_config_ids and config not in program.pos_config_ids)
            or (self.company_id and self.company_id != config.company_id)
            or self.currency_id != currency
        ):
            return self.env._("The card %s can't pay this order.", self.code)
        if self.expiration_date and self.expiration_date < fields.Date.context_today(self):
            return self.env._("The card %s has expired.", self.code)
        if currency.compare_amounts(amount, self._get_available_amount()) > 0:
            return self.env._(
                "The card %(code)s can't pay %(amount)s, its balance is %(balance)s.",
                code=self.code,
                amount=currency.format(amount),
                balance=currency.format(self._get_available_amount()),
            )
        return ""

    def _get_or_create_pos_card(self, program, partner_id=False, code=False, expiration_date=False, source_order=False):
        """
        Get, or create if needed, the loyalty card a POS funding line targets.
        """
        LoyaltyCard = self.env['loyalty.card'].with_context(action_no_send_mail=True).sudo()
        if program.is_nominative:
            if not partner_id:
                raise UserError(_("A customer is required to create a %s card.", program.name))
            card = LoyaltyCard.search([
                ('program_id', '=', program.id),
                ('partner_id', '=', partner_id),
            ], limit=1)
            if card:
                return card
        elif code:
            card = LoyaltyCard.search([('code', '=', code)], limit=1)
            if card:
                return card
        vals = {
            'program_id': program.id,
            'partner_id': partner_id,
            'points': 0,
            'expiration_date': expiration_date or program.date_to or False,
        }
        if code:
            vals['code'] = code
        if source_order:
            vals['source_pos_order_id'] = source_order.id
        return LoyaltyCard.create(vals)

    def _send_creation_communication(self, force_send=False):
        """Override to log a sold gift card's email in its source pos.order's chatter."""
        mail_ids = super()._send_creation_communication(force_send=force_send)
        for mail in self.env['mail.mail'].browse([mid for mid in mail_ids if mid]).exists():
            if mail.model != 'loyalty.card' or mail.res_id not in self.ids:
                continue
            card = self.browse(mail.res_id)
            if card.program_id.program_type == 'gift_card' and card.source_pos_order_id:
                card.source_pos_order_id.message_post(body=mail.body_content)
        return mail_ids
