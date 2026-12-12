# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import BinaryBytes, file_open


class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    type = fields.Selection(
        selection_add=[('gift_card', "Gift Card"), ('ewallet', "eWallet")],
        # Keep the methods that payments reference
        ondelete={'gift_card': 'set bank', 'ewallet': 'set bank'},
    )

    @api.constrains('type', 'journal_id')
    def _check_loyalty_card_journal_is_bank(self):
        for method in self:
            if (
                method.type in ('gift_card', 'ewallet')
                and method.journal_id
                and method.journal_id.type != 'bank'
            ):
                raise ValidationError(self.env._(
                    "The journal of the payment method %s must be a bank journal.", method.name
                ))

    @api.depends('type')
    def _compute_image(self):
        super()._compute_image()
        for method in self:
            if not method.custom_image and method.type in ('gift_card', 'ewallet'):
                with file_open('loyalty/static/img/gift_card.png', 'rb') as image:
                    method.image = BinaryBytes(image.read())

    @api.model
    def _get_or_create_loyalty_payment_method(self, program_type, company):
        """Return the payment method of the company that spends the cards of the program type.

        A new method is booked like a bank method on the first bank journal of the company, and is
        added to the points of sale of the company that are in the company currency and have no
        opened session. No method is created if the company has no bank journal.

        :param str program_type: The program type, `gift_card` or `ewallet`.
        :param res.company company: The company of the payment method.
        :return: The payment method, if any.
        :rtype: pos.payment.method
        """
        payment_method = self.with_context(active_test=False).search(
            [('type', '=', program_type), ('company_id', '=', company.id)], limit=1
        )
        if payment_method:
            return payment_method

        journal = self.env['account.journal'].search(
            [
                ('company_id', '=', company.id),
                ('type', '=', 'bank'),
                ('currency_id', 'in', [False, company.currency_id.id]),
            ],
            limit=1,
        )
        if not journal:
            return self.browse()

        payment_method = self.create({
            'name': (
                self.env._("Gift Card") if program_type == 'gift_card' else self.env._("eWallet")
            ),
            'type': program_type,
            'company_id': company.id,
            'journal_id': journal.id,
            'outstanding_account_id': self._get_default_outstanding_account(company).id,
        })
        payment_method.config_ids = self.env['pos.config'].search(
            [('company_id', '=', company.id)]
        ).filtered(
            lambda config: (
                not config.has_active_session and config.currency_id == company.currency_id
            )
        )
        return payment_method

    def _create_payment_line(
        self, session, amount, account=None, message=None, partner=None, foreign_currency=None,
        amount_currency=None,
    ):
        """Override of `point_of_sale` to book the gift card and eWallet payments like bank ones."""
        if self.type in ('gift_card', 'ewallet'):
            return self._create_bank_payment_line(
                session, amount, account, message, partner, foreign_currency, amount_currency
            )
        return super()._create_payment_line(
            session, amount, account, message, partner, foreign_currency, amount_currency
        )
