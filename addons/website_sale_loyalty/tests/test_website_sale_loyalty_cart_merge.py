# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.website_sale.tests.common import WebsiteSaleCommon


@tagged('post_install', '-at_install')
class TestWebsiteSaleLoyaltyCartMerge(HttpCase, WebsiteSaleCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['loyalty.program'].search([]).active = False
        cls.user_portal = cls._create_new_portal_user()

    def setUp(self):
        super().setUp()
        self.abandoned_cart, self.current_cart = (
            self._create_so(
                partner_id=self.user_portal.partner_id.id,
                order_line=[Command.create({
                    'product_id': self.product.id,
                    'product_uom_qty': quantity,
                })],
            )
            for quantity in (3, 5)
        )

    def _create_program(self, *rewards, minimum_qty=1, **values):
        return self.env['loyalty.program'].create({
            'name': "Test Program",
            'program_type': 'promotion',
            'trigger': 'auto',
            'applies_on': 'current',
            'rule_ids': [Command.create({
                'minimum_qty': minimum_qty,
                'reward_point_amount': len(rewards),
            })],
            'reward_ids': [Command.create(reward) for reward in rewards],
            **values,
        })

    def _claim_rewards(self, order, program):
        order._update_programs_and_rewards()
        for reward in program.reward_ids:
            coupon = next(
                coupon
                for coupon, rewards in order._get_claimable_rewards().items()
                if reward in rewards
            )
            order._apply_program_reward(reward, coupon)

    def _merge_carts(self):
        """Merge the abandoned cart into the current one from the recovery link."""
        login = self.user_portal.login
        self.authenticate(login, login, session_extra={'sale_order_id': self.current_cart.id})
        response = self.url_open('/shop/cart', params={
            'id': self.abandoned_cart.id,
            'access_token': self.abandoned_cart._portal_ensure_token(),
            'revive_method': 'merge',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.abandoned_cart.state, 'cancel')
        self.assertEqual(self.current_cart.cart_quantity, 8)

    def test_merge_carts_with_different_promotions(self):
        """The merged cart has the promotion matching its new content."""
        promotion_5 = self._create_program({'discount': 5}, minimum_qty=3)
        promotion_10 = self._create_program({'discount': 10}, minimum_qty=5)
        promotion_20 = self._create_program({'discount': 20}, minimum_qty=8)
        self._claim_rewards(self.abandoned_cart, promotion_5)
        self._claim_rewards(self.current_cart, promotion_10)

        self._merge_carts()

        self.assertEqual(self.current_cart.order_line.reward_id, promotion_20.reward_ids)

    def test_merge_carts_with_loyalty_reward(self):
        """The loyalty reward of the abandoned cart doesn't conflict with the current promotion."""
        loyalty_program = self._create_program(
            {'discount': 5, 'required_points': 100}, program_type='loyalty', applies_on='both',
        )
        self.env['loyalty.card'].create({
            'program_id': loyalty_program.id,
            'partner_id': self.user_portal.partner_id.id,
            'points': 100,
        })
        promotion = self._create_program({'discount': 10}, minimum_qty=5)
        self._claim_rewards(self.abandoned_cart, loyalty_program)
        self._claim_rewards(self.current_cart, promotion)

        self._merge_carts()

        self.assertEqual(self.current_cart.order_line.reward_id, promotion.reward_ids)

    def test_merge_carts_with_several_rewards_of_a_program(self):
        """No reward of the abandoned cart is moved, even if several of them share a coupon."""
        program = self._create_program({'discount': 10}, {'reward_type': 'shipping'})
        self._claim_rewards(self.abandoned_cart, program)
        self.assertEqual(self.abandoned_cart.order_line.reward_id, program.reward_ids)

        self._merge_carts()

        self.assertFalse(self.current_cart.order_line.reward_id)
