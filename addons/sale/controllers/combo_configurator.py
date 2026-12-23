# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict
from datetime import datetime

from odoo.http import Controller, request, route
from odoo.tools import groupby


class SaleComboConfiguratorController(Controller):
    @route(route="/sale/combo_configurator/get_data", type="jsonrpc", auth="user", replica=True)
    def sale_combo_configurator_get_data(
        self,
        product_tmpl_id,
        quantity,
        date,
        currency_id=None,
        company_id=None,
        pricelist_id=None,
        selected_combo_items=None,
        **kwargs,
    ):
        """Return data about the specified combo product.

        :param int product_tmpl_id: The product for which to get data, as a `product.template` id.
        :param int quantity: The quantity of the product.
        :param str date: The date to use to compute prices.
        :param int|None currency_id: The currency to use to compute prices, as a `res.currency` id.
        :param int|None company_id: The company to use, as a `res.company` id.
        :param int|None pricelist_id: The pricelist to use to compute prices, as a
            `product.pricelist` id.
        :param list(dict) selected_combo_items: The selected combo items, in the following format:
            {
                'id': int,
                'no_variant_ptav_ids': list(int),
                'custom_ptavs': list({
                    'id': int,
                    'value': str,
                }),
            }
        :param dict kwargs: Locally unused data passed to `_get_configurator_display_price` and
            `_get_additional_configurator_data`.
        :rtype: dict
        :return: A dict containing data about the combo product.
        """
        if company_id:
            request.update_context(allowed_company_ids=[company_id])
        product_template = self.env["product.template"].browse(product_tmpl_id)
        currency = self.env["res.currency"].browse(currency_id)
        pricelist = self._get_pricelist(pricelist_id)
        date = datetime.fromisoformat(date)
        selected_combo_item_dict = {item["id"]: item for item in selected_combo_items or []}

        return {
            "product_tmpl_id": product_tmpl_id,
            "display_name": product_template.display_name,
            "quantity": quantity,
            "price": product_template._get_configurator_display_price(
                product_template, quantity, date, currency, pricelist, **kwargs
            )[0],
            "combos": [
                {
                    "id": combo.id,
                    "name": combo.name,
                    # `included_qty` is 0 for optional (POS upsell) combos: no selection is
                    # required, every selected item is charged as extra.
                    "included_qty": combo.included_qty,
                    "qty_max": combo.qty_max,
                    "combo_items": [
                        self._get_combo_item_data(
                            combo,
                            combo_item,
                            selected_combo_item_dict.get(combo_item.id, {}),
                            date,
                            currency,
                            pricelist,
                            quantity=quantity,
                            **kwargs,
                        )
                        for combo_item in combo.combo_item_ids
                        if combo_item.product_id.active
                    ],
                }
                for combo in product_template.sudo().combo_ids
            ],
            "currency_id": currency_id,
            **product_template._get_additional_configurator_data(
                product_template, date, currency, pricelist, quantity=quantity, **kwargs
            ),
        }

    @route(route="/sale/combo_configurator/get_price", type="jsonrpc", auth="user", replica=True)
    def sale_combo_configurator_get_price(
        self,
        product_tmpl_id,
        quantity,
        date,
        currency_id=None,
        company_id=None,
        pricelist_id=None,
        selected_combo_items=None,
        **kwargs,
    ):
        """Return the price of the specified combo product.

        :param int product_tmpl_id: The product for which to get the price, as a `product.template`
            id.
        :param int quantity: The quantity of the product.
        :param str date: The date to use to compute the price.
        :param int|None currency_id: The currency to use to compute the price, as a `res.currency`
            id.
        :param int|None company_id: The company to use, as a `res.company` id.
        :param int|None pricelist_id: The pricelist to use to compute the price, as a
            `product.pricelist` id.
        :param list(dict)|None selected_combo_items: The selected combo items, in the following
            format, in selection order:
            {
                'id': int,
                'quantity': int,
            }
        :param dict kwargs: Locally unused data passed to `_get_configurator_display_price`.
        :rtype: float
        :return: The price of the combo product, including the price of the selected combo items.
        """
        if company_id:
            request.update_context(allowed_company_ids=[company_id])
        product_template = self.env["product.template"].browse(product_tmpl_id)
        currency = self.env["res.currency"].browse(currency_id)
        pricelist = self._get_pricelist(pricelist_id)
        date = datetime.fromisoformat(date)

        price = product_template._get_configurator_display_price(
            product_template, quantity, date, currency, pricelist, **kwargs
        )[0]
        if selected_combo_items:
            price += self._get_selected_combo_items_price(
                selected_combo_items, date, currency, pricelist, **kwargs
            )
        return price

    def _get_selected_combo_items_price(
        self, selected_combo_items, date, currency, pricelist, **kwargs
    ):
        """Return the price contributed by the selected combo items, on top of the combo product's
        own price.

        The combo product's own price already accounts for each mandatory combo choice's
        `included_qty` share (see `_get_combo_choice_prices`): nothing more is owed for an item
        selected within that allowance, beyond its own `extra_price`. Only quantity beyond
        `included_qty` (the entirety of an optional combo choice's selection, or any excess on a
        mandatory one) is priced on top, like a standalone product, at the item's own normal sale
        price (no `extra_price` applies to it).

        When several distinct combo items are selected within the same combo choice, the included
        quota is consumed in the order the items were selected (i.e. the order of
        `selected_combo_items`): whichever item was selected first gets priority on the included
        quota.

        :param list(dict) selected_combo_items: The selected combo items, in selection order, in
            the following format: {'id': int, 'quantity': int}.
        :param datetime date: The date to use to compute prices.
        :param res.currency currency: The currency to use to compute prices.
        :param product.pricelist pricelist: The pricelist to use to compute prices.
        :param dict kwargs: Locally unused data passed to `_get_configurator_display_price`.
        :rtype: float
        :return: The price contributed by the selected combo items, on top of the combo product's
            own price.
        """
        combo_items = (
            self
            .env["product.combo.item"]
            .sudo()
            .browse(item["id"] for item in selected_combo_items)
        )
        combo_item_by_id = {combo_item.id: combo_item for combo_item in combo_items}

        selected_items_by_combo = defaultdict(list)
        for item in selected_combo_items:
            combo_item = combo_item_by_id[item["id"]]
            selected_items_by_combo[combo_item.combo_id].append((combo_item, item["quantity"]))

        total = 0.0
        for combo, combo_item_qty_pairs in selected_items_by_combo.items():
            for combo_item, free_qty, extra_qty in combo._split_included_extra_qty(
                combo_item_qty_pairs
            ):
                if free_qty:
                    total += (
                        combo_item.currency_id._convert(
                            combo_item.extra_price, currency, request.env.company, date
                        )
                        * free_qty
                    )
                if extra_qty:
                    # Priced like a standalone product: no combo-specific `extra_price` applies.
                    # `_get_configurator_display_price` returns a per-unit price (`extra_qty` only
                    # picks the applicable pricelist rule), hence the explicit `* extra_qty`.
                    unit_price = self.env["product.template"]._get_configurator_display_price(
                        combo_item.product_id, extra_qty, date, currency, pricelist, **kwargs
                    )[0]
                    total += unit_price * extra_qty
        return total

    def _get_pricelist(self, pricelist_id):
        return self.env["product.pricelist"].browse(pricelist_id)

    def _get_combo_item_data(
        self, combo, combo_item, selected_combo_item, date, currency, pricelist, **kwargs
    ):
        """Return the price of the specified combo product.

        :param product.combo combo: The combo for which to get the data.
        :param product.combo.item combo_item: The combo for which to get the data.
        :param datetime date: The date to use to compute prices.
        :param res.currency currency: The currency to express prices in.
        :param product.pricelist pricelist: The pricelist to use to compute prices.
        :param dict kwargs: Locally unused data passed to `_get_additional_configurator_data`.
        :rtype: dict
        :return: A dict containing data about the combo item.
        """
        # A combo item is configurable if its product variant has:
        # - Configurable `no_variant` PTALs,
        # - Or custom PTAVs.
        is_configurable = any(
            ptal.attribute_id.create_variant == "no_variant" and ptal._is_configurable()
            for ptal in combo_item.product_id.attribute_line_ids
        ) or any(
            ptav.is_custom for ptav in combo_item.product_id.product_template_attribute_value_ids
        )
        # A combo item can be preselected if its combo choice has only one combo item, and that
        # combo item isn't configurable.
        is_preselected = len(combo.combo_item_ids) == 1 and not is_configurable

        return {
            "id": combo_item.id,
            "extra_price": combo_item.currency_id._convert(
                combo_item.extra_price, currency, request.env.company, date
            )
            if currency
            else combo_item.extra_price,
            "is_preselected": is_preselected,
            "is_selected": bool(selected_combo_item) or is_preselected,
            "is_configurable": is_configurable,
            # Default quantity for a pre-selected item; fall back to 1 for upsell combos.
            "quantity": selected_combo_item.get("quantity", combo.included_qty or 1),
            "product": {
                "id": combo_item.product_id.id,
                "product_tmpl_id": combo_item.product_id.product_tmpl_id.id,
                "display_name": combo_item.product_id.display_name,
                "ptals": self._get_ptals_data(
                    combo_item.product_id, selected_combo_item, date, currency
                ),
                "description": combo_item.product_id.description_sale,
                **self.env["product.template"]._get_additional_configurator_data(
                    combo_item.product_id, date, currency, pricelist, **kwargs
                ),
            },
        }

    def _get_ptals_data(self, product, selected_combo_item, date=None, currency=None):
        """Return data about the PTALs of the specified product.

        :param product.product product: The product for which to get the PTALs.
        :param dict selected_combo_item: The selected combo item, in the following format:
            {
                'id': int,
                'no_variant_ptav_ids': list(int),
                'custom_ptavs': list({
                    'id': int,
                    'value': str,
                }),
            }
        :param datetime|None date: The date to use to convert prices.
        :param res.currency|None currency: The currency to express prices in.
        :rtype: list(dict)
        :return: A list of dicts containing data about the specified product's PTALs.
        """
        variant_ptavs = product.product_template_attribute_value_ids
        no_variant_ptavs = self.env["product.template.attribute.value"].browse(
            selected_combo_item.get("no_variant_ptav_ids")
        )
        preselected_ptavs = product.attribute_line_ids.filtered(
            lambda ptal: not ptal._is_configurable()
        ).product_template_value_ids

        ptavs_by_ptal_id = dict(
            groupby(
                variant_ptavs | no_variant_ptavs | preselected_ptavs,
                lambda ptav: ptav.attribute_line_id.id,
            )
        )

        custom_ptavs = selected_combo_item.get("custom_ptavs", [])
        custom_value_by_ptav_id = {ptav["id"]: ptav["value"] for ptav in custom_ptavs}

        return [
            {
                "id": ptal.id,
                "name": ptal.attribute_id.name,
                "create_variant": ptal.attribute_id.create_variant,
                "selected_ptavs": self._get_selected_ptavs_data(
                    ptavs_by_ptal_id.get(ptal.id, []), custom_value_by_ptav_id, date, currency
                ),
            }
            for ptal in product.attribute_line_ids
        ]

    def _get_selected_ptavs_data(
        self, selected_ptavs, custom_value_by_ptav_id, date=None, currency=None
    ):
        """Return data about the selected PTAVs of the specified product.

        :param list(product.template.attribute.value) selected_ptavs: The selected PTAVs.
        :param dict custom_value_by_ptav_id: A mapping from PTAV ids to custom values.
        :param datetime|None date: The date to use to convert prices.
        :param res.currency|None currency: The currency to express prices in.
        :rtype: list(dict)
        :return: A list of dicts containing data about the specified PTAL's selected PTAVs.
        """
        return [
            {
                "id": ptav.id,
                "name": ptav.name,
                "price_extra": ptav.currency_id._convert(
                    ptav.price_extra, currency, request.env.company, date
                )
                if currency
                else ptav.price_extra,
                "custom_value": custom_value_by_ptav_id.get(ptav.id),
            }
            for ptav in selected_ptavs
        ]
