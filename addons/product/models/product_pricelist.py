# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from typing import Literal, Self

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain


class ProductPricelist(models.Model):
    _name = 'product.pricelist'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = "Pricelist"
    _rec_names_search = ('name', 'currency_id')  # TODO check if should be removed
    _order = "sequence, id, name"
    _check_company_domain = models.check_company_domain_parent_of

    def _default_currency_id(self):
        return self.env.company.currency_id.id

    def _domain_item_ids(self):
        return [
            '|', ('product_tmpl_id', '=', False), ('product_tmpl_id.active', '=', True),
            '|', ('product_id', '=', False), ('product_id.active', '=', True),
        ]

    name = fields.Char(string="Pricelist Name", required=True, translate=True)

    active = fields.Boolean(
        string="Active",
        default=True,
        help="If unchecked, it will allow you to hide the pricelist without removing it.")
    sequence = fields.Integer(default=16)

    currency_id = fields.Many2one(
        comodel_name='res.currency',
        default=lambda self: self._default_currency_id(),
        required=True,
        tracking=1,
    )

    company_id = fields.Many2one(
        comodel_name='res.company',
        tracking=5,
        default=lambda self: self.env.company,
    )

    country_group_ids = fields.Many2many(
        comodel_name='res.country.group',
        relation='res_country_group_pricelist_rel',
        column1='pricelist_id',
        column2='res_country_group_id',
        string="Country Groups",
        tracking=10,
    )

    item_ids = fields.One2many(
        comodel_name='product.pricelist.item',
        inverse_name='pricelist_id',
        string="Pricelist Rules",
        # must be given as lambda for overrides to work
        domain=lambda self: self._domain_item_ids(),
        copy=True)

    # === COMPUTE METHODS === #

    @api.depends('currency_id')
    def _compute_display_name(self):
        for pricelist in self:
            pricelist_name = pricelist.name or pricelist.env._('New')
            pricelist.display_name = f'{pricelist_name} ({pricelist.currency_id.name})'

    # === CRUD METHODS === #

    @api.model_create_multi
    def create(self, vals_list):
        if not vals_list:
            return super().create(vals_list)

        if all(vals.get("company_id") == vals_list[0].get("company_id") for vals in vals_list):
            return super(
                ProductPricelist, self.with_company(vals_list[0].get("company_id"))
            ).create(vals_list).with_env(self.env)

        created_pricelists = self.browse()
        for vals in vals_list:
            created_pricelists += super(
                ProductPricelist, self.with_company(vals.get("company_id"))
            ).create([vals])

        return created_pricelists.with_env(self.env)

    def write(self, vals):
        res = super().write(vals)

        # Make sure that there is no multi-company issue in the existing rules after the company
        # change.
        if 'company_id' in vals and len(self) == 1:
            self.item_ids._check_company()

        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used_as_rule_base(self):
        linked_items = self.env['product.pricelist.item'].sudo().search([
            ('base', '=', 'pricelist'),
            ('base_pricelist_id', 'in', self.ids),
            ('pricelist_id', 'not in', self.ids),
        ])
        if linked_items:
            raise UserError(
                self.env._(
                    "You cannot delete pricelist(s):\n(%(pricelists)s)"
                    "\nThey are used within pricelist(s):\n%(other_pricelists)s",
                    pricelists="\n".join(linked_items.base_pricelist_id.mapped("display_name")),
                    other_pricelists="\n".join(linked_items.pricelist_id.mapped("display_name")),
                )
            )

    @api.model
    def get_import_templates(self):
        return [{
            'label': self.env._('Template for Pricelists'),
            'template': '/product/static/xls/product_pricelist.xls'
        }]

    # === ACTION METHODS === #

    @api.readonly
    def action_open_daily_rates(self) -> dict:
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Daily Rates"),
            "res_model": "product.pricelist.item",
            "view_mode": "calendar,form",
            "views": [
                (self.env.ref("product.product_pricelist_item_calendar").id, "calendar"),
                (False, "form"),
            ],
            "domain": [
                ("pricelist_id", "=", self.id),
                ("date_start", "!=", False),
                ("date_end", "!=", False),
            ],
            "context": {"default_pricelist_id": self.id, "default_compute_price": "discount"},
        }

    @api.readonly
    def action_open_pricelist_report(self) -> dict:
        self.ensure_one()
        return {
            "name": self.env._("Pricelist Report Preview"),
            "type": "ir.actions.client",
            "tag": "generate_pricelist_report",
        }

    # === BUSINESS METHODS === #

    def _get_products_price(self, products, *args, **kwargs) -> dict[int, float]:
        """Compute the pricelist prices for the specified products, quantity & uom.

        Note: self and self.ensure_one()

        :param products: recordset of products (product.product/product.template)
        :param float quantity: quantity of products requested (in given uom)
        :param currency: record of currency (res.currency) (optional)
        :param uom: unit of measure (uom.uom record) (optional)
            If not specified, prices returned are expressed in product uoms
        :param date: date to use for price computation and currency conversions (optional)
        :type date: date or datetime

        :returns: {product_id: product price}, considering the current pricelist if any
        """
        self and self.ensure_one()  # self is at most one record
        return {
            product_id: res_tuple[0]
            for product_id, res_tuple in self._compute_price_rule(products, *args, **kwargs).items()
        }

    def _get_product_price(self, product, *args, **kwargs) -> float:
        """Compute the pricelist price for the specified product, qty & uom.

        Note: self and self.ensure_one()

        :param product: product record (product.product/product.template)
        :param float quantity: quantity of products requested (in given uom)
        :param currency: record of currency (res.currency) (optional)
        :param uom: unit of measure (uom.uom record) (optional)
            If not specified, prices returned are expressed in product uoms
        :param date: date to use for price computation and currency conversions (optional)
        :type date: date or datetime

        :returns: unit price of the product, considering pricelist rules if any
        """
        self and self.ensure_one()  # self is at most one record
        return self._compute_price_rule(product, *args, **kwargs)[product.id][0]

    def _get_product_price_rule(
        self, product, *args, **kwargs
    ) -> tuple[float, int | Literal[False]]:
        """Compute the pricelist price & rule for the specified product, qty & uom.

        Note: self and self.ensure_one()

        :param product: product record (product.product/product.template)
        :param float quantity: quantity of products requested (in given uom)
        :param currency: record of currency (res.currency) (optional)
        :param uom: unit of measure (uom.uom record) (optional)
            If not specified, prices returned are expressed in product uoms
        :param date: date to use for price computation and currency conversions (optional)
        :type date: date or datetime

        :returns: (product unit price, applied pricelist rule id)
        """
        self and self.ensure_one()  # self is at most one record
        price, rule_ids = self._compute_price_rule(product, *args, **kwargs)[product.id]
        return (price, next(iter(rule_ids), False))

    def _get_product_rule(self, product, *args, **kwargs) -> int | Literal[False]:
        """Compute the pricelist price & rule for the specified product, qty & uom.

        Note: self and self.ensure_one()

        :param product: product record (product.product/product.template)
        :param float quantity: quantity of products requested (in given uom)
        :param currency: record of currency (res.currency) (optional)
        :param uom: unit of measure (uom.uom record) (optional)
            If not specified, prices returned are expressed in product uoms
        :param date: date to use for price computation and currency conversions (optional)
        :type date: date or datetime

        :returns: applied pricelist rule id or False if no applicable rule was found
        """
        self and self.ensure_one()  # self is at most one record
        rule_ids = self._compute_price_rule(product, *args, compute_price=False, **kwargs)[
            product.id
        ][1]
        return next(iter(rule_ids), False)

    def _compute_price_rule(
        self, products, quantity, *, currency=None, date=False, **kwargs
    ) -> dict[int, tuple[float, list[int]]]:
        """Low-level method - Mono pricelist, multi products.

        Returns: dict{product_id: (price, suitable_rule) for the given pricelist}

        Note: self and self.ensure_one()

        :param products: recordset of products (product.product/product.template)
        :param float quantity: quantity of products requested (in given uom)
        :param currency: record of currency (res.currency)
                         note: currency.ensure_one()
        :param uom: unit of measure (uom.uom record)
            If not specified, prices returned are expressed in product uoms
        :param date: date to use for price computation and currency conversions
        :type date: date or datetime

        :returns: product_id: (price, rule_ids), only the top level rule id is returned if
            compute_price is False.
        """
        self and self.ensure_one()  # self is at most one record

        currency = currency or self.currency_id or self.env.company.currency_id
        currency.ensure_one()

        if not products:
            return {}

        if not date:
            # Used to fetch pricelist rules and currency rates
            date = fields.Datetime.now()

        # Fetch all rules potentially matching specified products/templates/categories/uom and date
        rules = self._get_applicable_rules(products, quantity, date=date, **kwargs)

        return self._resolve_applicable_rule_and_price(
            rules, products, quantity, date, currency=currency, **kwargs
        )

    def _resolve_applicable_rule_and_price(
        self,
        rule_candidates,
        products,
        quantity,
        date,
        *,
        currency=None,
        uom=None,
        compute_price=True,
        depth=0,
        **kwargs,
    ) -> dict[int, tuple[float, list[int]]]:
        """Pick the first applicable rule per product and optionally compute its price.

        Each product is only checked against the candidates that may apply to it, see
        ``product.pricelist.item._get_applicability_key``.

        :param product.pricelist.item rule_candidates: Candidate rules, already pre-filtered and
            ordered by precedence.
        :param product.product|product.template products: Products/templates to price.
        :param float quantity: Quantity to evaluate against rule's ``min_quantity`` conditions.
        :param datetime date: Pricing/conversion reference date.
        :param res.currency|None currency: Currency used for price computation.
        :param uom.uom|None uom: UoM used for applicability checks and pricing.
            Falls back to each product main UoM when not provided.
        :param bool compute_price: Whether to compute the price, or only resolve the matching rule.
        :param dict kwargs: Extra arguments forwarded to rule applicability and price computation
            hooks.
        :return: Mapping ``product_id -> (price, rule_ids)``, only the top level rule id is returned
            if compute_price is False.
        """
        results = {}
        products_by_rule = defaultdict(list)

        # A rule restricted to a variant, a product or a category may only apply to some products:
        # index the candidates by the key of these products, so that each product is only checked
        # against the rules that may apply to it, in their order of precedence.
        PricelistItem = self.env['product.pricelist.item']
        candidates = list(rule_candidates)
        unrestricted_indexes = []
        restricted_indexes_by_key = defaultdict(list)
        for index, rule in enumerate(candidates):
            if key := rule._get_applicability_key():
                restricted_indexes_by_key[key].append(index)
            else:
                unrestricted_indexes.append(index)
        key_models = {model for model, _record_id in restricted_indexes_by_key}

        for product in products:
            suitable_rule = PricelistItem.browse()

            # If no uom is specified, fallback on the product uom
            quantity_uom = uom or product._get_main_uom()

            candidate_indexes = unrestricted_indexes
            if key_models:
                restricted_indexes = [
                    index
                    for key in PricelistItem._get_applicability_keys(product, key_models)
                    for index in restricted_indexes_by_key.get(key, ())
                ]
                if restricted_indexes:
                    candidate_indexes = sorted(restricted_indexes + unrestricted_indexes)
            for index in candidate_indexes:
                rule = candidates[index]
                if rule._is_applicable_for(product, quantity, uom=quantity_uom, **kwargs):
                    suitable_rule = rule
                    break

            price = 0.0
            if compute_price:
                products_by_rule[suitable_rule].append(product.id)

            results[product.id] = (price, suitable_rule.ids)

        for rule, product_ids in products_by_rule.items():
            products_for_rule = products.browse(product_ids).with_prefetch(
                products._prefetch_ids
            )

            results.update(
                rule._compute_prices(
                    products_for_rule,
                    quantity,
                    uom,
                    date=date,
                    currency=currency,
                    depth=depth,
                    **kwargs,
                )
            )

        return results

    # Split methods to ease (community) overrides
    def _get_applicable_rules(self, products, quantity, date, *, uom=None, **kwargs):
        self and self.ensure_one()  # self is at most one record
        if not self:
            return self.env['product.pricelist.item']

        return self.env['product.pricelist.item'].search(
            self._get_applicable_rules_domain(
                products, date=date, quantity=quantity, uom=uom, **kwargs
            )
        )

    def _get_applicable_rules_domain(
        self, products, *, date=None, quantity=None, uom=None, **_kwargs
    ) -> Domain:
        """Build the base domain used to fetch candidate pricelist rules.

        This method only builds a SQL/search domain. Final applicability checks that require
        conversions or extra business logic are done later by
        ``product.pricelist.item._is_applicable_for``.

        Note: ``self and self.ensure_one()`` self is at most one record

        :param product.product|product.template products: Products/templates for which candidate
            rules are fetched.
        :param datetime|None date: Optional reference date used to pre-filter rules by their period
            of validity.
        :param float|None quantity: Optional quantity used to pre-filter ``min_quantity`` only when
            ``uom`` is not provided (quantity is then expected in product main UoM).
        :param uom.uom|None uom: Optional requested UoM. When provided, only rules for that UoM (or
            no UoM restriction) are kept.
        :param dict _kwargs: Extra keyword arguments forwarded by callers and optional module
            overrides.
        :return: Domain matching rules potentially applicable to the inputs.
        """
        self and self.ensure_one()  # self is at most one record

        if not products:
            return Domain(False)

        if products._name == "product.template":
            templates_domain = Domain("product_tmpl_id", "in", products.ids)
            products_domain = Domain("product_id.product_tmpl_id", "in", products.ids)
        else:
            templates_domain = Domain("product_tmpl_id", "in", products.product_tmpl_id.ids)
            products_domain = Domain("product_id", "in", products.ids)

        domain = Domain.AND([
            Domain("pricelist_id", "=", self.id),
            Domain("categ_id", "=", False) | Domain("categ_id", "parent_of", products.categ_id.ids),
            Domain("product_tmpl_id", "=", False) | templates_domain,
            Domain("product_id", "=", False) | products_domain,
        ])

        if date:
            domain &= Domain.AND([
                Domain("date_start", "=", False) | Domain("date_start", "<=", date),
                Domain("date_end", "=", False) | Domain("date_end", ">=", date),
            ])

        if uom:
            domain &= Domain("uom_id", "=", False) | Domain("uom_id", "=", uom.id)
        elif quantity:
            # ONLY if no uom is given, pre-handle min_qty check as quantity will be in product uom
            # already.
            domain &= Domain("min_quantity", "=", 0) | Domain("min_quantity", "<=", quantity)

        return domain

    def _get_country_pricelist_multi(self, country_ids: list[int]) -> dict[int, Self]:
        """Retrieve the default pricelist for the given countries.

        The pricelists of the current company come first, then those of its parent, and so on up to
        the root company, then the pricelists without company. For a company without parent, the
        pricelists without company share its level. Within each level, the pricelists of a country
        group of the country come before those without country group.

        :param country_ids: `res.country` ids
        :return: a dict {country_id: pricelist}
        """
        company = self.env.company
        company_id = company.id
        pl_domain = self._get_partner_pricelist_multi_search_domain_hook(company_id)

        # check `country_code` context value if we want to default to a country-specific pricelist
        if ctx_code := self.env.context.get('country_code'):
            ctx_country = self.env['res.country'].search([('code', '=', ctx_code)], limit=1)
            if ctx_country and ctx_country.id not in country_ids:
                country_ids = [ctx_country.id, *country_ids]
        else:
            ctx_country = False

        depth = len(company.parent_ids)

        def level(pl):
            """Return the level of the pricelist: 0 for the company, 1 for its parent, etc.

            A pricelist without company comes after the root company. In a company without parent,
            it shares the level of the company instead, as it did before branches existed.
            """
            if pl.company_id:
                return depth - len(pl.company_id.parent_ids)
            return depth if company.parent_id else 0

        pricelists = self.search(pl_domain).sorted(level)

        # get fallback pricelist when no pricelist for a given country
        if not (pl_fallback := pricelists.filtered(lambda pl: not pl.country_group_ids)[:1]):
            # save data in ir.config_parameter instead of ir.default for
            # res.partner.property_product_pricelist
            # otherwise the data will become the default value while
            # creating without specifying the property_product_pricelist
            # however if the property_product_pricelist is not specified
            # the result of the previous line should have high priority
            # when computing
            get_icp_id = self.env['ir.config_parameter'].sudo().get_int
            pl_fallback = (
                self.browse(get_icp_id(f'res.partner.property_product_pricelist_{company_id}'))
                or self.browse(get_icp_id('res.partner.property_product_pricelist'))
                or pricelists[:1]
            )

        result = {}
        for country_id in country_ids:
            # Within a level, the pricelists of the country come before those without country group.
            # Those of other countries are left out.
            pl = pricelists.filtered(
                lambda pl: (
                    not pl.country_group_ids
                    or country_id in pl.country_group_ids.country_ids.ids
                ),
            ).sorted(lambda pl: (level(pl), not pl.country_group_ids))[:1]
            result[country_id] = pl or pl_fallback
        result[False] = result[ctx_country.id] if ctx_country else pl_fallback
        return result

    # res.partner.property_product_pricelist field computation
    @api.model
    def _get_partner_pricelist_multi(self, partner_ids: list[int]) -> dict[int, Self]:
        """Retrieve the applicable pricelist for the given partners.

        It will return the first found pricelist in this order:
        First, the pricelist of the specific property (res_id set), this one
                is created when saving a pricelist on the partner form view.
        Else, it will return the pricelist of the partner country group
        Else, it will return the generic property (res_id not set)
        Else, it will return the first available pricelist if any

        :return: a dict {partner_id: pricelist}
        """
        if not self.env['res.groups']._is_feature_enabled('product.group_product_pricelist'):
            # Skip pricelist computation if pricelists are disabled.
            return dict.fromkeys(partner_ids, self.env['product.pricelist'])

        # `partner_ids` might be ID from inactive users. We should use active_test
        # as we will do a search() later (real case for website public user).
        Partner = self.env['res.partner'].with_context(active_test=False)

        # if no specific property, try to find a fitting pricelist
        result = {}
        remaining_partner_ids = []
        for partner in Partner.browse(partner_ids):
            if partner.specific_property_product_pricelist._get_partner_pricelist_multi_filter_hook():
                result[partner.id] = partner.specific_property_product_pricelist
            else:
                remaining_partner_ids.append(partner.id)

        if remaining_partner_ids:
            # group partners by country, and find a pricelist for each country
            remaining_partners = self.env['res.partner'].browse(remaining_partner_ids)
            partners_by_country = remaining_partners.grouped('country_id')
            country_ids = remaining_partners.country_id.ids
            pricelists_by_country_id = self._get_country_pricelist_multi(country_ids)
            for country, partners in partners_by_country.items():
                pl = pricelists_by_country_id[country.id]
                result.update(dict.fromkeys(partners._ids, pl))

        return result

    def _get_partner_pricelist_multi_search_domain_hook(self, company_id: int) -> Domain:
        return Domain("active", "=", True) & (
            Domain("company_id", "=", False) | Domain("company_id", "parent_of", company_id)
        )

    def _get_partner_pricelist_multi_filter_hook(self) -> Self:
        return self.filtered('active')

    def _get_related_uoms(self, product):
        """Return UoMs from applicable pricelist rules for the given product.

        The method retrieves pricelist items matching the product and current date
        using ``_get_applicable_rules_domain``, then filters out rules without a UoM.

        :param product: Product template or product variant.
        :return: UoMs defined on matching pricelist items.
        :rtype: uom.uom
        """
        domain = self._get_applicable_rules_domain(product, date=fields.Datetime.now())
        # filter out pricelist items without UoM
        domain += [('uom_id', '!=', False)]
        return self.env['product.pricelist.item'].search_fetch(domain, ['uom_id']).uom_id
