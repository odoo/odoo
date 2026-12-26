# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json

from odoo.exceptions import ValidationError
from odoo.http import request, route

from odoo.addons.base.models.ir_qweb_fields import nl2br_enclose
from odoo.addons.website.controllers import main
from odoo.addons.website.controllers.form import WebsiteForm
from odoo.addons.website_sale.models.website import (
    FISCAL_POSITION_SESSION_CACHE_KEY,
    PRICELIST_SELECTED_SESSION_CACHE_KEY,
    PRICELIST_SESSION_CACHE_KEY,
)


class WebsiteSaleForm(WebsiteForm):
    @route(
        "/website/form/shop.sale.order", type="http", auth="public", methods=["POST"], website=True
    )
    def website_form_saleorder(self, **kwargs):
        model_record = self.env.ref("sale.model_sale_order").sudo()
        try:
            data = self.extract_data(model_record, kwargs)
        except ValidationError as e:
            return json.dumps({"error_fields": e.args[0]})

        if not (order_sudo := request.cart):
            return json.dumps({"error": "No order found; please add a product to your cart."})

        if data["record"]:
            order_sudo.write(data["record"])

        if data["custom"]:
            order_sudo._message_log(body=nl2br_enclose(data["custom"], "p"), message_type="comment")

        if data["attachments"]:
            self.insert_attachment(model_record, order_sudo.id, data["attachments"])

        return json.dumps({"id": order_sudo.id})

    def extract_data(self, model_sudo, values):
        parent_name = values.pop("parent_name", None)
        data = super().extract_data(model_sudo, values)
        if model_sudo.model == "res.partner" and parent_name:
            # `parent_name` is a non-stored field, passing it in the record
            # allows to create the parent company during record creation.
            data["record"]["parent_name"] = parent_name
        return data


class Website(main.Website):
    def _login_redirect(self, uid, redirect=None):
        # If we are logging in, clear the current pricelist to be able to find
        # the pricelist that corresponds to the user afterwards.
        request.session.pop(PRICELIST_SESSION_CACHE_KEY, None)
        request.session.pop(FISCAL_POSITION_SESSION_CACHE_KEY, None)
        request.session.pop(PRICELIST_SELECTED_SESSION_CACHE_KEY, None)
        return super()._login_redirect(uid, redirect=redirect)

    @route()
    def autocomplete(
        self,
        search_type=None,
        term=None,
        order=None,
        offset=0,
        limit=5,
        max_nb_chars=999,
        options=None,
    ):
        """Override `website` to add `display_currency` set as the website's currency to the options params.

        Read by `product.template._search_fetch` to format prices.
        """
        options = options or {}
        if "display_currency" not in options:
            options["display_currency"] = self.env.website.currency_id
        data = super().autocomplete(search_type, term, order, offset, limit, max_nb_chars, options)
        if (
            self.env.context.get("website_sale_log_search_no_result")
            and term
            and search_type in ("all", "products")
            # Other results (e.g. a blog post) don't help a visitor looking for a product
            and not data["results"].get("product_template", {}).get("searchCount")
            and not self.env["ir.http"].is_a_bot()
        ):
            self.env["website.sale.search.no.result"].sudo()._log_search(self.env.website, term)
        return data

    @route()
    def hybrid_list(self, search="", limit=24, search_type="all", **kw):
        """Override `website` to count the searches of the whole website that find nothing.

        The search is done by `autocomplete`, which logs it when told so by the context: the
        dropdown of the search bar also calls `autocomplete`, but while the visitor is typing.
        """
        request.update_context(website_sale_log_search_no_result=True)
        return super().hybrid_list(search=search, limit=limit, search_type=search_type, **kw)

    @route()
    def get_current_currency(self, **_kwargs):
        """Return the currency the shop prices are expressed in.

        Override `website` to return the website's currency instead of the company one.

        :return: the currency's `id`, its `symbol` and the `position` of that symbol
            relative to the amount ('before' or 'after').
        :rtype: dict
        """
        return {
            "id": self.env.website.currency_id.id,
            "symbol": self.env.website.currency_id.symbol,
            "position": self.env.website.currency_id.position,
        }

    @route()
    def change_lang(self, lang, **kwargs):
        if cart := request.cart:
            cart.order_line.with_context(lang=lang).mark_to_compute(["name"])
        return super().change_lang(lang, **kwargs)
