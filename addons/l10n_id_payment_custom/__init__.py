# Part of Odoo. See LICENSE file for full copyright and licensing details.

from . import controllers, models


def post_init_hook(env):
    """ Add QRIS to the wire transfer providers that were already copied to the other companies.

    All countries are included, as the providers of new companies are copied from existing ones.
    """
    payment_method = env.ref('l10n_id_payment_custom.payment_method_qris')
    providers = env['payment.provider'].with_context(active_test=False).search([
        ('custom_mode', '=', 'wire_transfer'), ('id', '!=', payment_method.provider_id.id),
    ])
    leftovers = providers.primary_payment_method_ids.filtered(lambda pm: pm.code == 'qris')
    leftovers.active = True  # The module was installed before
    env['payment.method'].create([
        payment_method.copy_data({'provider_id': provider.id})[0]
        for provider in providers - leftovers.provider_id
    ])


def uninstall_hook(env):
    env['payment.method'].search([
        ('code', '=', 'qris'), ('provider_id.custom_mode', '=', 'wire_transfer'),
    ]).active = False
