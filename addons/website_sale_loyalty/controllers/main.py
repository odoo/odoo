# Part of Odoo. See LICENSE file for full copyright and licensing details.

from werkzeug.urls import url_encode, url_parse

from odoo.exceptions import UserError
from odoo.http import request, route

from odoo.addons.website_sale.controllers import main


class WebsiteSale(main.WebsiteSale):
    @route()
    def pricelist(self, promo, reward_id=None, **post):
        if not (order_sudo := request.cart):
            return request.redirect("/shop")
        if promo and self._pay_with_gift_card(order_sudo, promo.strip()):
            return request.redirect(post.get("r", "/shop/cart"))
        coupon_status = order_sudo._try_apply_code(promo)
        if coupon_status.get("not_found"):
            return super().pricelist(promo, **post)
        if coupon_status.get("error"):
            request.session["error_promo_code"] = coupon_status["error"]
        elif "error" not in coupon_status:
            reward_successfully_applied = True
            if len(coupon_status) == 1:
                coupon, rewards = next(iter(coupon_status.items()))
                if len(rewards) == 1:
                    reward = rewards
                else:
                    reward = reward_id in rewards.ids and rewards.browse(reward_id)
                if reward and (not reward.multi_product or self.env.context.get("product_id")):
                    reward_successfully_applied = self._apply_reward(order_sudo, reward, coupon)

            if reward_successfully_applied:
                request.session["successful_code"] = promo
        return request.redirect(post.get("r", "/shop/cart"))

    def _pay_with_gift_card(self, order_sudo, code):
        """Hold the balance of the gift card with the given code, if it is used as a payment method.

        :param sale.order order_sudo: The cart to pay.
        :param str code: The code entered by the customer.
        :return: Whether the code is a gift card.
        :rtype: bool
        """
        card_sudo = self.env["loyalty.card"].sudo()._search_gift_card(code, order_sudo.company_id)
        if card_sudo:
            self._pay_with_loyalty_card(order_sudo, card_sudo)
        return bool(card_sudo)

    def _pay_with_loyalty_card(self, order_sudo, card_sudo):
        """Hold the balance of the gift card or eWallet.

        :param sale.order order_sudo: The cart to pay.
        :param loyalty.card card_sudo: The gift card or eWallet to pay with.
        :return: None
        """
        try:
            order_sudo._pay_with_gift_card(card_sudo)
        except UserError as e:
            request.session["error_promo_code"] = str(e)
        else:
            request.session["successful_code"] = card_sudo.code

    @route(
        "/shop/gift_card/remove",
        type="http",
        methods=["POST"],
        auth="public",
        website=True,
        sitemap=False,
    )
    def remove_gift_card(self, transaction_id, r="/shop/cart", **_post):
        if order_sudo := request.cart:
            order_sudo._get_gift_card_holds().filtered(
                lambda tx: tx.id == int(transaction_id)
            )._void_gift_card_holds()
        return request.redirect(r)

    def _get_shop_payment_values(self, order, **kwargs):
        """Override of `website_sale` to adapt the gift card amounts to the final order total."""
        if order._get_pending_gift_card():  # From a coupon link
            if error := order._try_pending_coupon().get("error"):
                request.session.pop("pending_coupon_code")  # Show the error only once
                request.session["error_promo_code"] = error
        order._sync_gift_card_payments()
        return super()._get_shop_payment_values(order, **kwargs)

    @route()
    def shop_payment_validate(self, sale_order_id=None, **post):
        """Override of `website_sale` to confirm the carts that gift cards fully pay."""
        order_sudo = request.cart
        if sale_order_id is None and order_sudo and order_sudo._get_gift_card_holds():
            order_sudo._sync_gift_card_payments()
            if order_sudo._is_paid():
                if redirect := self.env["website.checkout.step"].validate_checkout_progress(
                    "/shop/payment/transaction", order_sudo
                ):
                    return request.redirect(redirect)
                order_sudo._validate_order()
                request.session["sale_last_order_id"] = order_sudo.id
        return super().shop_payment_validate(sale_order_id=sale_order_id, **post)

    @route(["/coupon/<string:code>"], type="http", auth="public", website=True, sitemap=False)
    def activate_coupon(self, code, r="/shop", **_kwargs):
        url_parts = url_parse(r)
        url_query = url_parts.decode_query()
        url_query.pop("coupon_error", False)  # trust only Odoo error message
        url_query.pop("coupon_error_type", False)
        code = code.strip()

        request.session["pending_coupon_code"] = code
        if order_sudo := request.cart:
            result = order_sudo._try_pending_coupon()
            if isinstance(result, dict) and "error" in result:
                url_query["coupon_error"] = result["error"]
            else:
                url_query["notify_coupon"] = code
        elif self.env["loyalty.card"].sudo()._search_gift_card(code, request.website.company_id):
            url_query["coupon_error"] = self.env._(
                "The gift card will be used to pay your order at checkout."
            )
            url_query["coupon_error_type"] = "warning"
        else:
            url_query["coupon_error"] = self.env._(
                "The coupon will be automatically applied when you add something in your cart."
            )
            url_query["coupon_error_type"] = "warning"
        redirect = url_parts.replace(query=url_encode(url_query))
        return request.redirect(redirect.to_url())

    @route("/shop/claimreward", type="http", auth="public", website=True, sitemap=False)
    def claim_reward(self, reward_id, code=None, **post):
        redirect = post.get("r", "/shop/cart")
        if not (order_sudo := request.cart):
            return request.redirect(redirect)

        try:
            reward_id = int(reward_id)
        except ValueError:
            reward_id = None

        reward_sudo = self.env["loyalty.reward"].sudo().browse(reward_id).exists()
        if not reward_sudo:
            return request.redirect(redirect)

        if reward_sudo.multi_product and "product_id" in post:
            request.update_context(product_id=int(post["product_id"]))
        else:
            request.redirect(redirect)

        program_sudo = reward_sudo.program_id
        claimable_rewards = order_sudo._get_claimable_and_showable_rewards()
        coupon = self.env["loyalty.card"]
        for coupon_, rewards in claimable_rewards.items():
            if reward_sudo in rewards:
                coupon = coupon_
                if code == coupon.code and (
                    (
                        program_sudo.trigger == "with_code"
                        and program_sudo.program_type != "promo_code"
                    )
                    or (
                        program_sudo.trigger == "auto"
                        and program_sudo.applies_on == "future"
                        and program_sudo.program_type != "loyalty"
                    )
                ):
                    return self.pricelist(code, reward_id=reward_id)
                # The cards of a program share their rewards, e.g., several coupons
                if code == coupon.code:
                    break
        if coupon:
            self._apply_reward(order_sudo, reward_sudo, coupon)
        return request.redirect(redirect)

    @route(
        "/shop/ewallet/use",
        type="http",
        methods=["POST"],
        auth="public",
        website=True,
        sitemap=False,
    )
    def use_ewallet(self, ewallet_id, r="/shop/cart", **_post):
        """Hold the balance of one of the customer's eWallets to pay the cart.

        :param str ewallet_id: The eWallet to use, as a `loyalty.card` id.
        :param str r: The URL to redirect to.
        """
        if (order_sudo := request.cart) and ewallet_id.isdigit():
            # Only the eWallets that the cart offers can pay it, whatever id was posted
            ewallet_sudo = order_sudo._get_spendable_ewallets().filtered(
                lambda ewallet: ewallet.id == int(ewallet_id)
            )
            if ewallet_sudo:
                self._pay_with_loyalty_card(order_sudo, ewallet_sudo)
        return request.redirect(r)

    def _apply_reward(self, order, reward, coupon):
        """Try to apply the given program reward.

        :returns: whether the reward was successfully applied
        :rtype: bool
        """
        product_id = self.env.context.get("product_id")
        product = product_id and self.env["product.product"].sudo().browse(product_id)
        try:
            reward_status = order._apply_program_reward(reward, coupon, product=product)
        except UserError as e:
            request.session["error_promo_code"] = str(e)
            return False
        if "error" in reward_status:
            request.session["error_promo_code"] = reward_status["error"]
            return False
        order._update_programs_and_rewards()
        if order.carrier_id.free_over:
            # update shipping cost if it's `free_over`
            res = order.carrier_id.rate_shipment(order)
            if res.get("success"):
                order.set_delivery_line(order.carrier_id, res["price"])
            else:
                order._remove_delivery_line()
        return True
