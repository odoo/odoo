# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models
from odoo.fields import Domain


class StockLocation(models.Model):
    _inherit = "stock.location"

    valuation_account_id = fields.Many2one(
        'account.account', 'Stock Valuation Account',
        domain=[('account_type', 'not in', ('asset_receivable', 'liability_payable', 'asset_cash', 'liability_credit_card'))],
        help="Expense account used to re-qualify products removed from stock and sent to this location")
    is_valued = fields.Boolean('Is valued inside the company', compute="_compute_is_valued", search="_search_is_valued")

    def _search_is_valued(self, operator, value):
        if operator not in ['=', '!=']:
            raise NotImplementedError(self.env._("Invalid search operator or value"))
        positive_operator = (operator == '=' and value) or (operator == '!=' and not value)
        domain = Domain([('company_id', 'in', self.env.companies.ids), ('usage', 'in', ['internal', 'transit'])])
        if positive_operator:
            return domain
        return ~domain

    def _compute_is_valued(self):
        for location in self:
            location.is_valued = location._should_be_valued()

    def _should_be_valued(self):
        """ This method returns a boolean reflecting whether the products stored in `self` should
        be considered when valuating the stock of a company.
        """
        self.ensure_one()
        return bool(self.company_id) and self.company_id in self.env.companies and self.usage in ['internal', 'transit']

    def _get_valuation_account(self, company=None):
        """ Return the valuation account of the location. Production locations
        without their own account fall back on the company's Cost of Production
        account.
        """
        self.ensure_one()
        if self.valuation_account_id:
            return self.valuation_account_id
        if self.usage == 'production':
            company = company or self.company_id or self.env.company
            return company.account_cost_of_production_account_id
        return self.env['account.account']
