# Part of Odoo. See LICENSE file for full copyright and licensing details.

from . import receipt
from . import models


def uninstall_hook(env):
    """Delete loyalty history record accessing pos order on uninstall."""
    env['loyalty.history'].search([('order_model', '=', 'pos.order')]).unlink()


def post_init_hook(env):
    """Create the payment methods of the gift card and eWallet programs that already exist."""
    env['loyalty.program'].search(
        [('program_type', 'in', ('gift_card', 'ewallet'))]
    )._create_pos_payment_methods()
