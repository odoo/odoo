# Part of Odoo. See LICENSE file for full copyright and licensing details.

from . import const, controllers, models, wizards
from odoo.addons.payment import reset_payment_provider, setup_provider


def post_init_hook(env):
    setup_provider(env, "gift_card")
    setup_provider(env, "ewallet")

    env["loyalty.program"].search([
        ("program_type", "in", const.PROVIDER_CODES)
    ])._publish_payment_providers()


def uninstall_hook(env):
    reset_payment_provider(env, "gift_card")
    reset_payment_provider(env, "ewallet")
