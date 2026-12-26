# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.tools import SQL, float_round, formatLang
from odoo.exceptions import ValidationError


class AccountCashRounding(models.Model):
    """
    In some countries, we need to be able to make appear on an invoice a rounding line, appearing there only because the
    smallest coinage has been removed from the circulation. For example, in Switzerland invoices have to be rounded to
    0.05 CHF because coins of 0.01 CHF and 0.02 CHF aren't used anymore.
    see https://en.wikipedia.org/wiki/Cash_rounding for more details.
    """
    _name = 'account.cash.rounding'
    _description = 'Account Cash Rounding'
    _order = 'sequence, id'
    _check_company_auto = True
    _check_company_domain = models.check_company_domain_parent_of

    name = fields.Char(string="Name", translate=True, inverse='_inverse_name')
    name_placeholder = fields.Char(compute='_compute_name_placeholder')
    sequence = fields.Integer(required=True, default=10)
    active = fields.Boolean(default=True)

    # Rounding fields
    rounding = fields.Float(
        string="Precision",
        required=True,
        default=1.0,
        help="The smallest value used to round the total amount (e.g., 0.05 or 100).",
    )
    rounding_method = fields.Selection(
        string="Method",
        selection=[
            ('UP', 'Up'),
            ('DOWN', 'Down'),
            ('HALF-UP', 'Nearest'),
        ],
        required=True,
        default='HALF-UP',
        help="The computation rule used to round values (e.g., UP, DOWN, or HALF-UP).",
    )
    strategy = fields.Selection(
        string="Strategy",
        selection=[
            ('biggest_tax', 'Modify tax amount'),
            ('add_invoice_line', 'Add a rounding line'),
        ],
        required=True,
        default='add_invoice_line',
        help="Specify how the rounding difference is applied: add a rounding line or adjust the highest tax amount.",
    )
    profit_account_id = fields.Many2one(
        'account.account',
        string="Profit Account",
        company_dependent=True,
        domain=[('internal_group', '=', 'income')],
        ondelete='restrict',
        inverse='_inverse_profit_account_id',
    )
    loss_account_id = fields.Many2one(
        'account.account',
        string="Loss Account",
        company_dependent=True,
        domain=[('internal_group', '=', 'expense')],
        ondelete='restrict',
        inverse='_inverse_loss_account_id',
    )

    # Conditions fields
    currency_ids = fields.Many2many(comodel_name='res.currency', string="Currency")
    partner_category_ids = fields.Many2many(comodel_name='res.partner.category', string="Partner Category")
    payment_method_line_ids = fields.Many2many(comodel_name='account.payment.method.line', string="Payment Method")
    company_id = fields.Many2one('res.company', string="Company", ondelete='cascade')

    def _inverse_name(self):
        for record in self:
            if not record.name:
                for lang in self.env['res.lang'].get_all():
                    record = record.with_context(lang=lang.code)
                    record.name = record.name_placeholder

    def _inverse_profit_account_id(self):
        for record in self:
            if record.profit_account_id and not record.env.company.cash_rounding_profit_account_id:
                record.env.company.cash_rounding_profit_account_id = record.profit_account_id

    def _inverse_loss_account_id(self):
        for record in self:
            if record.loss_account_id and not record.env.company.cash_rounding_loss_account_id:
                record.env.company.cash_rounding_loss_account_id = record.loss_account_id

    @api.depends_context('lang')
    @api.depends('rounding_method', 'rounding', 'strategy')
    def _compute_name_placeholder(self):
        method_labels, strategy_labels = (dict(self._fields[fname]._description_selection(self.env)) for fname in ('rounding_method', 'strategy'))
        for record in self:
            record.name_placeholder = ' '.join(filter(None, [
                method_labels.get(record.rounding_method),
                formatLang(record.env, record.rounding) if record.rounding else None,
                strategy_labels['biggest_tax'] if record.strategy == 'biggest_tax' else None,
            ]))

    @api.constrains('rounding')
    def validate_rounding(self):
        for record in self:
            if record.rounding <= 0:
                raise ValidationError(_("Please set a strictly positive rounding value."))

    def round(self, amount):
        """Compute the rounding on the amount passed as parameter.

        :param amount: the amount to round
        :return: the rounded amount depending the rounding value and the rounding method
        """
        return float_round(amount, precision_rounding=self.rounding, rounding_method=self.rounding_method)

    def compute_difference(self, currency, amount):
        """Compute the difference between the base_amount and the amount after rounding.
        For example, base_amount=23.91, after rounding=24.00, the result will be 0.09.

        :param currency: The currency.
        :param amount: The amount
        :return: round(difference)
        """
        amount = currency.round(amount)
        difference = self.round(amount) - amount
        return currency.round(difference)

    @api.model
    def _search_applicable(self, companies, currencies, partners, payment_method_lines):
        """Search the rounding methods having at least one condition matched by the given values.

        Rounding methods without any condition are never applied automatically. Pick the rounding
        method of each document with `_get_first_applicable` on the result.

        :param companies: The companies of the documents.
        :param currencies: The currencies of the documents.
        :param partners: The documents' partners, whose categories are checked.
        :param payment_method_lines: The preferred payment methods of the documents.
        :return: The candidate rounding methods.
        """
        return self.search([
            *self._check_company_domain(companies),
            '|', '|',
            ('currency_ids', 'in', currencies.ids),
            ('partner_category_ids.partner_ids', 'in', partners.ids),
            ('payment_method_line_ids', 'in', payment_method_lines.ids),
        ])

    def _get_first_applicable(self, company, currency, partner, payment_method_line):
        """Return the first of these rounding methods whose conditions are all met by a document.

        :param company: The document's company.
        :param currency: The document's currency.
        :param partner: The document's partner, whose categories are checked.
        :param payment_method_line: The document's preferred payment method.
        :return: The matching rounding method, or an empty recordset.
        """
        return next((
            cash_rounding
            for cash_rounding in self
            if (not cash_rounding.company_id or cash_rounding.company_id == company)
            and (not cash_rounding.currency_ids or currency in cash_rounding.currency_ids)
            and (
                not cash_rounding.partner_category_ids
                or partner.category_id & cash_rounding.partner_category_ids
            )
            and (
                not cash_rounding.payment_method_line_ids
                or payment_method_line in cash_rounding.payment_method_line_ids
            )
        ), self.browse())

    @api.model
    def get_dropdown_values(self, company_id, selected_id=False, limit=5):
        """Return the most relevant rounding methods to pick from on a document.

        :param company_id: The document's company, or False to use the current company.
        :param selected_id: The rounding method set on the document, returned first.
        :param limit: The maximum number of rounding methods to return.
        :return: The number of rounding methods available and the returned ones.
        """
        company = self.env['res.company'].browse(company_id) or self.env.company
        query = self._search(
            domain=self._check_company_domain(company),
            order=self._order,
            limit=limit,
        )
        if selected_id:
            query.order = SQL("(%s = %s) DESC, %s", query.table.id, selected_id, query.order)
        rows = self.env.execute_query(query.select(
            query.table.id,
            query.table.name,
            SQL("COUNT(*) OVER ()"),
        ))
        return {
            'total_length': rows[0][2] if rows else 0,
            'records': [
                {'id': rounding_method_id, 'display_name': name}
                for rounding_method_id, name, _count in rows
            ],
        }
